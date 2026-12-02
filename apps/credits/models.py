from django.db import models
from django.db.models import Q


class CreditSnapshot(models.Model):
    class Source(models.TextChoices):
        SPREADSHEET = "spreadsheet", "Planilha"
        DATABASE_VIEW = "database_view", "View do banco"

    source = models.CharField(max_length=20, choices=Source.choices)
    source_name = models.CharField(max_length=255)
    checksum = models.CharField(max_length=64, unique=True)
    imported_at = models.DateTimeField(auto_now_add=True)
    row_count = models.PositiveIntegerField()
    is_active = models.BooleanField(default=False)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=["is_active"],
                condition=Q(is_active=True),
                name="unique_active_credit_snapshot",
            ),
        ]
        ordering = ["-imported_at", "-pk"]


class CreditRecord(models.Model):
    snapshot = models.ForeignKey(CreditSnapshot, on_delete=models.CASCADE, related_name="records")
    source_row = models.PositiveIntegerField()
    customer_code = models.CharField(max_length=80, db_index=True)
    customer_name = models.CharField(max_length=180, db_index=True)
    document = models.CharField(max_length=18, db_index=True)
    credit_limit = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    available_limit = models.DecimalField(max_digits=20, decimal_places=4, null=True, blank=True)
    overdue_title_count = models.PositiveIntegerField()
    average_overdue_days = models.DecimalField(max_digits=38, decimal_places=6)
    largest_overdue_days = models.PositiveIntegerField(null=True, blank=True)
    largest_purchase = models.DecimalField(max_digits=20, decimal_places=4)
    last_purchase = models.DateField(null=True, blank=True)
    seller = models.CharField(max_length=160, db_index=True)
    supervisor = models.CharField(max_length=160, db_index=True)
    establishments = models.CharField(max_length=500)
    establishment_code = models.CharField(max_length=80, default="", blank=True)
    supervisor_code = models.CharField(max_length=80, default="", blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=["snapshot", "source_row"], name="unique_credit_source_row"),
        ]
        ordering = ["customer_name", "pk"]
