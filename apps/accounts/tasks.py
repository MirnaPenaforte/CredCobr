"""Email delivery for short-lived password recovery codes."""

import logging
import secrets
import uuid

from celery import shared_task
from django.conf import settings
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone

from .models import PasswordRecoveryChallenge
from .recovery import _digest


logger = logging.getLogger(__name__)


@shared_task(name="apps.accounts.tasks.send_recovery_email")
def send_recovery_email(challenge_id: str) -> None:
    try:
        challenge_uuid = uuid.UUID(challenge_id)
    except (ValueError, TypeError):
        return
    with transaction.atomic():
        challenge = PasswordRecoveryChallenge.objects.select_for_update().select_related("user").filter(pk=challenge_uuid).first()
        if not challenge or challenge.used_at or challenge.expires_at <= timezone.now() or challenge.code_digest:
            return
        if (not challenge.user.is_active or not challenge.user.has_usable_password()
                or challenge.recipient_email.casefold() != challenge.user.email.casefold()
                or not default_token_generator.check_token(challenge.user, challenge.password_token)):
            challenge.used_at = timezone.now()
            challenge.save(update_fields=["used_at"])
            return
        code = f"{secrets.randbelow(10000):04d}"
        challenge.code_digest = _digest(challenge.pk, code)
        challenge.save(update_fields=["code_digest"])

    try:
        delivered = send_mail(
            "Código para recuperar sua senha — CRED-COBR",
            f"Seu código de recuperação é {code}. Ele expira em 10 minutos. "
            "Se você não solicitou a troca de senha, ignore este e-mail.",
            settings.DEFAULT_FROM_EMAIL,
            [challenge.recipient_email],
            fail_silently=False,
        )
        if delivered != 1:
            raise RuntimeError("O servidor de e-mail não confirmou o envio")
    except Exception:
        logger.exception("password_recovery_email_failed user_id=%s", challenge.user_id)
        PasswordRecoveryChallenge.objects.filter(pk=challenge.pk).update(used_at=timezone.now())
