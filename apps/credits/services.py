from __future__ import annotations

from dataclasses import asdict

from django.db import transaction
from django.utils import timezone

from .models import CreditRecord, CreditSnapshot
from .sources import CreditSource


def activate_credit_snapshot(
    source: CreditSource, *, source_name: str, checksum: str | None = None,
    source_kind: str = CreditSnapshot.Source.SPREADSHEET,
) -> CreditSnapshot:
    """Validate the complete source before atomically replacing the active position."""
    rows = source.read_rows()
    checksum = checksum or getattr(source, "checksum", "")
    if not checksum:
        raise ValueError("A origem de créditos não forneceu um identificador de conteúdo")
    with transaction.atomic():
        current = CreditSnapshot.objects.select_for_update().filter(is_active=True).first()
        if current and current.checksum == checksum:
            return current

        previous = CreditSnapshot.objects.filter(checksum=checksum).first()
        if current:
            current.is_active = False
            current.save(update_fields=["is_active"])
        if previous:
            previous.is_active = True
            previous.imported_at = timezone.now()
            previous.save(update_fields=["is_active", "imported_at"])
            return previous

        snapshot = CreditSnapshot.objects.create(
            source=source_kind,
            source_name=source_name,
            checksum=checksum,
            row_count=len(rows),
            is_active=True,
        )
        CreditRecord.objects.bulk_create(
            [CreditRecord(snapshot=snapshot, **asdict(row)) for row in rows],
            batch_size=1000,
        )
        return snapshot
