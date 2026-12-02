"""Short-lived, session-bound email codes for password recovery."""

from __future__ import annotations

from datetime import timedelta
import hmac
import logging
import uuid

from django.contrib.auth.tokens import default_token_generator
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.audit.services import record_audit

from .models import PasswordRecoveryChallenge, User


logger = logging.getLogger(__name__)
CODE_LIFETIME = timedelta(minutes=10)
SEND_COOLDOWN = timedelta(minutes=2)
MAX_SENDS_PER_HOUR = 5
MAX_ATTEMPTS = 5


def _digest(challenge_id: uuid.UUID, code: str) -> str:
    return salted_hmac("accounts.password_recovery", f"{challenge_id}:{code}").hexdigest()


def send_recovery_code(user: User) -> PasswordRecoveryChallenge | None:
    """Issue a challenge and queue delivery through the worker's SMTP connection."""
    if not user.is_active or not user.email or not user.has_usable_password():
        return None
    now = timezone.now()
    with transaction.atomic():
        user = User.objects.select_for_update().get(pk=user.pk)
        if not user.is_active or not user.email or not user.has_usable_password():
            return None
        recent = PasswordRecoveryChallenge.objects.filter(user=user, created_at__gte=now - timedelta(hours=1))
        latest = recent.order_by("-created_at").first()
        if recent.count() >= MAX_SENDS_PER_HOUR or (latest and now - latest.created_at < SEND_COOLDOWN):
            return None
        challenge = PasswordRecoveryChallenge(
            user=user, recipient_email=user.email,
            password_token=default_token_generator.make_token(user),
            expires_at=now + CODE_LIFETIME,
            code_digest="",
        )
        challenge.save()

    try:
        from .tasks import send_recovery_email

        send_recovery_email.delay(str(challenge.pk))
    except Exception:
        logger.exception("password_recovery_queue_failed user_id=%s", user.pk)
        PasswordRecoveryChallenge.objects.filter(pk=challenge.pk).update(used_at=timezone.now())
        return None
    return challenge


def _active_challenge(challenge_id: str | None) -> PasswordRecoveryChallenge | None:
    if not challenge_id:
        return None
    try:
        challenge_uuid = uuid.UUID(challenge_id)
    except (ValueError, TypeError):
        return None

    challenge = PasswordRecoveryChallenge.objects.select_for_update().select_related("user").filter(
        pk=challenge_uuid,
    ).first()
    if challenge is None:
        return None
    latest = PasswordRecoveryChallenge.objects.filter(
        user=challenge.user, used_at__isnull=True,
    ).order_by("-created_at").first()
    if (challenge.used_at or challenge.expires_at <= timezone.now() or challenge.attempts >= MAX_ATTEMPTS
            or latest is None or latest.pk != challenge.pk
            or challenge.recipient_email.casefold() != challenge.user.email.casefold()
            or not challenge.user.is_active
            or not default_token_generator.check_token(challenge.user, challenge.password_token)):
        return None
    return challenge


def verify_recovery_code(challenge_id: str | None, code: str) -> bool:
    with transaction.atomic():
        challenge = _active_challenge(challenge_id)
        if challenge is None or challenge.verified_at or not challenge.code_digest:
            return False
        if not hmac.compare_digest(challenge.code_digest, _digest(challenge.pk, code)):
            challenge.attempts += 1
            challenge.save(update_fields=["attempts"])
            return False
        challenge.verified_at = timezone.now()
        challenge.code_digest = ""
        challenge.save(update_fields=["verified_at", "code_digest"])
        return True


def get_verified_recovery_user(challenge_id: str | None) -> User | None:
    with transaction.atomic():
        challenge = _active_challenge(challenge_id)
        return challenge.user if challenge and challenge.verified_at else None


def reset_password_after_verification(challenge_id: str | None, new_password: str) -> bool:
    with transaction.atomic():
        challenge = _active_challenge(challenge_id)
        if challenge is None or challenge.verified_at is None:
            return False

        now = timezone.now()
        challenge.user.set_password(new_password)
        challenge.user.save(update_fields=["password"])
        challenge.used_at = now
        challenge.save(update_fields=["used_at"])
        record_audit(
            user=challenge.user, action="password_reset", model_name="accounts.User",
            object_id=str(challenge.user.pk), origin="email_recovery",
        )
        return True
