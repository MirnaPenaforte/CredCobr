from django.contrib.auth.models import AbstractUser
from django.core.validators import RegexValidator
from django.conf import settings
from django.db import models
from django.utils import timezone
import uuid


whatsapp_validator = RegexValidator(
    regex=r"^\+[1-9]\d{7,14}$",
    message="Informe o WhatsApp no formato internacional, por exemplo: +5585999999999.",
)


class User(AbstractUser):
    class Role(models.TextChoices):
        ADMINISTRATOR = "administrator", "Administrador"
        MANAGER = "manager", "Gestor"

    role = models.CharField(max_length=20, choices=Role.choices, default=Role.MANAGER)
    whatsapp_number = models.CharField(
        "WhatsApp",
        max_length=16,
        default="",
        validators=[whatsapp_validator],
        help_text="Use o formato internacional com +, código do país e DDD. Ex.: +5585999999999.",
    )
    report_states = models.ManyToManyField(
        "companies.State",
        blank=True,
        related_name="report_recipients",
        verbose_name="Estados dos relatórios por e-mail",
        help_text="Selecione os estados cujos dois relatórios devem ser enviados para este usuário.",
    )

    def save(self, *args, **kwargs):
        if self.is_superuser:
            self.role = self.Role.ADMINISTRATOR
        self.is_staff = self.role == self.Role.ADMINISTRATOR
        super().save(*args, **kwargs)


class PasswordRecoveryChallenge(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="password_recovery_challenges")
    code_digest = models.CharField(max_length=64)
    password_token = models.CharField(max_length=128)
    recipient_email = models.EmailField()
    created_at = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField()
    attempts = models.PositiveSmallIntegerField(default=0)
    verified_at = models.DateTimeField(null=True, blank=True)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "created_at"], name="recovery_user_created_idx")]
