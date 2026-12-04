from __future__ import annotations

import logging
import os
import shutil
from datetime import date
from pathlib import Path
from typing import Any

from celery import shared_task
from celery.signals import task_failure
from django.conf import settings
from django.utils import timezone

from apps.audit.services import record_audit
from apps.collections.models import AgreementInstallment, CollectionStatus, PaymentAgreement, PaymentPromise
from apps.receivables.query import COLLECTIBLE_STATUSES
from apps.notifications.email import send_commitment_default_alert
from shared.dates import format_date

from .locking import task_lock

logger = logging.getLogger(__name__)


def _collect_and_generate_reports() -> tuple[dict[str, object], dict[str, object]]:
    from apps.imports.tasks import collect_all_sources
    from apps.reports.tasks import generate_reports

    collection = collect_all_sources()
    legacy = collection.get("legacy", {})
    if legacy.get("status") != "completed" or legacy.get("imported_rows", 0) <= 0:
        raise RuntimeError("Coleta legada falhou ou não retornou dados; relatórios não foram gerados")

    reports = generate_reports(reference_date=format_date(timezone.localdate()))
    executions = reports.get("executions", [])
    if reports.get("count") != 6 or len(executions) != 6 or any(
        item.get("status") != "completed" for item in executions
    ):
        raise RuntimeError("Geração incompleta dos seis relatórios")
    return collection, reports


@shared_task(bind=True, name="core.tasks.refresh_collection_reports")
def refresh_collection_reports(self: Any) -> dict[str, object]:
    """Replace the current A/Q position and refresh the six Excel files without e-mail."""
    logger.info("collection_refresh_started task_id=%s", self.request.id)
    with task_lock("full_collection_pipeline") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_conflict"}
        collection, reports = _collect_and_generate_reports()
    return {
        "status": "completed", "collection": collection, "reports": reports,
        "completed_at": timezone.now().isoformat(),
    }


@shared_task(bind=True, name="core.tasks.send_daily_report_email")
def send_daily_report_email(self: Any) -> dict[str, object]:
    """Deliver only today's complete reports from the latest successful view load."""
    from apps.imports.models import ImportBatch
    from apps.notifications.tasks import send_all_reports
    from apps.reports.models import ReportExecution

    logger.info("daily_report_email_started task_id=%s", self.request.id)
    with task_lock("daily_report_email") as acquired:
        if not acquired:
            return {"status": "skipped", "reason": "lock_conflict"}

        today = timezone.localdate()
        latest = ImportBatch.objects.filter(source=ImportBatch.Source.LEGACY).order_by("-id").first()
        if not latest or latest.status != ImportBatch.Status.COMPLETED or not latest.finished_at or timezone.localdate(latest.finished_at) != today:
            raise RuntimeError("A carga de cobrança mais recente não foi concluída hoje; e-mails não foram enviados")

        executions = ReportExecution.objects.filter(
            report_date=today, status=ReportExecution.Status.COMPLETED,
            overdue_band="", state__isnull=False,
        ).select_related("state")
        reports = {(item.state.code, item.report_type): item for item in executions}
        expected = {
            (state, report_type)
            for state in ("CE", "BA", "PE")
            for report_type in (ReportExecution.Type.STATE_EXCEL, ReportExecution.Type.UPCOMING_EXCEL)
        }
        if set(reports) != expected or any(
            not item.finished_at or item.finished_at < latest.finished_at
            or not item.file_path or not Path(item.file_path).is_file()
            for item in reports.values()
        ):
            raise RuntimeError("Os seis relatórios da carga mais recente não estão disponíveis; e-mails não foram enviados")

        notification = send_all_reports()
        if notification.get("total_deliveries", 0) == 0:
            raise RuntimeError("Nenhum destinatário configurado para envio dos relatórios")
        if notification.get("failed_deliveries", 0):
            raise RuntimeError(f"Falha no envio de {notification['failed_deliveries']} relatório(s) por e-mail")
        return {"status": "completed", "notification": notification, "report_date": today.isoformat()}


@shared_task(bind=True, name="core.tasks.run_full_collection_pipeline")
def run_full_collection_pipeline(self: Any) -> dict[str, object]:
    logger.info("full_pipeline_started task_id=%s", self.request.id)

    with task_lock("full_collection_pipeline") as acquired:
        if not acquired:
            logger.warning("full_pipeline_skipped task_id=%s reason=lock_conflict", self.request.id)
            return {"status": "skipped", "reason": "lock_conflict"}

        from apps.notifications.tasks import send_all_reports

        collection, reports = _collect_and_generate_reports()

        notification = send_all_reports()
        if notification.get("total_deliveries", 0) == 0:
            raise RuntimeError("Nenhum destinatário configurado para envio dos relatórios")
        if notification.get("failed_deliveries", 0):
            raise RuntimeError(
                f"Falha no envio de {notification['failed_deliveries']} relatório(s) por e-mail"
            )

        result = {
            "status": "completed",
            "phases": {
                "collection": collection,
                "reports": reports,
                "notification": notification,
            },
            "completed_at": timezone.now().isoformat(),
        }
        logger.info("full_pipeline_completed task_id=%s", self.request.id)
        return result


@shared_task(bind=True, name="core.tasks.verify_expired_promises")
def verify_expired_promises(self: Any) -> dict[str, object]:
    logger.info("verify_expired_promises_started task_id=%s", self.request.id)

    with task_lock("verify_expired_promises") as acquired:
        if not acquired:
            logger.warning("verify_expired_promises_skipped task_id=%s reason=lock_conflict", self.request.id)
            return {"status": "skipped", "reason": "lock_conflict"}

        today = date.today()
        expired = PaymentPromise.objects.select_related("receivable").filter(
            promised_date__lt=today,
            status=PaymentPromise.Status.PENDING,
            receivable__is_current=True,
        )
        count = expired.count()

        for promise in expired:
            if promise.receivable.financial_status == promise.receivable.FinancialStatus.PAID:
                promise.status = PaymentPromise.Status.KEPT
                promise.save(update_fields=["status", "updated_at"])
                continue
            promise.status = PaymentPromise.Status.BROKEN
            promise.save(update_fields=["status", "updated_at"])
            collection, _ = CollectionStatus.objects.get_or_create(receivable=promise.receivable)
            collection.status = CollectionStatus.Status.BROKEN_PROMISE
            collection.notes = "Promessa de pagamento não cumprida."
            collection.save(update_fields=["status", "notes", "updated_at"])
            send_commitment_default_alert(
                operator=promise.receivable.operator or promise.created_by,
                receivable=promise.receivable,
                commitment_type="Promessa de pagamento",
                commitment_id=promise.pk,
            )

        overdue_installments = AgreementInstallment.objects.select_related(
            "agreement__receivable__customer", "agreement__receivable__operator", "agreement__created_by"
        ).filter(
            agreement__status=PaymentAgreement.Status.ACTIVE,
            agreement__receivable__is_current=True,
            agreement__receivable__financial_status__in=COLLECTIBLE_STATUSES,
            due_date__lt=today,
            paid_at__isnull=True,
        ).order_by("agreement_id", "due_date")
        broken_agreement_ids: set[int] = set()
        for installment in overdue_installments:
            agreement = installment.agreement
            if agreement.pk in broken_agreement_ids:
                continue
            broken_agreement_ids.add(agreement.pk)
            collection, _ = CollectionStatus.objects.get_or_create(receivable=agreement.receivable)
            collection.status = CollectionStatus.Status.BROKEN_AGREEMENT
            collection.notes = "Acordo não cumprido: existe parcela vencida sem pagamento."
            collection.save(update_fields=["status", "notes", "updated_at"])
            send_commitment_default_alert(
                operator=agreement.receivable.operator or agreement.created_by,
                receivable=agreement.receivable,
                commitment_type="Acordo",
                commitment_id=agreement.pk,
            )

        logger.info(
            "verify_expired_promises_completed task_id=%s promises=%s agreements=%s",
            self.request.id, count, len(broken_agreement_ids),
        )
        return {"status": "completed", "expired_count": count, "broken_agreement_count": len(broken_agreement_ids)}


@shared_task(bind=True, name="core.tasks.run_daily_backup")
def run_daily_backup(self: Any) -> dict[str, object]:
    logger.info("daily_backup_started task_id=%s", self.request.id)

    with task_lock("daily_backup") as acquired:
        if not acquired:
            logger.warning("daily_backup_skipped task_id=%s reason=lock_conflict", self.request.id)
            return {"status": "skipped", "reason": "lock_conflict"}

        backup_dir = Path(os.getenv("BACKUPS_DIR", str(settings.BASE_DIR / "backups")))
        backup_dir.mkdir(parents=True, exist_ok=True)
        timestamp = timezone.now().strftime("%Y%m%d_%H%M%S")

        try:
            db_settings = settings.DATABASES["default"]
            if db_settings["ENGINE"] == "django.db.backends.sqlite3":
                db_path = Path(db_settings["NAME"])
                if db_path.is_file():
                    backup_path = backup_dir / f"db_backup_{timestamp}.sqlite3"
                    shutil.copy2(db_path, backup_path)
                    logger.info("sqlite_backup_created path=%s", backup_path)
                    return {"status": "completed", "path": str(backup_path), "engine": "sqlite3"}
            else:
                media_dir = Path(settings.MEDIA_ROOT) if settings.MEDIA_ROOT else None
                if media_dir and media_dir.exists():
                    media_backup = backup_dir / f"media_backup_{timestamp}.zip"
                    shutil.make_archive(str(media_backup.with_suffix("")), "zip", media_dir)
                    logger.info("media_backup_created path=%s", media_backup)
                    return {"status": "completed", "path": str(media_backup), "engine": "postgresql_media_only"}

            logger.warning("daily_backup_nothing_to_do task_id=%s", self.request.id)
            return {"status": "completed", "note": "nothing_to_backup"}
        except Exception:
            logger.exception("daily_backup_failed task_id=%s", self.request.id)
            raise


def _record_task_failure(task_id: str, task_name: str, exception: Exception) -> None:
    try:
        record_audit(
            user=None,
            action="TASK_FAILURE",
            model_name="celery_task",
            object_id=task_id,
            new_value={"task_name": task_name, "error": str(exception)},
            origin="celery",
            reason=f"Task {task_name} failed",
        )
    except Exception:
        logger.exception("failed_to_record_task_failure_audit")


@task_failure.connect
def handle_task_failure(sender: Any = None, task_id: str | None = None, exception: Exception | None = None, **kwargs: Any) -> None:  # noqa: ARG001
    task_name = getattr(sender, "name", str(sender)) if sender else "unknown"
    task_id_str = task_id or "unknown"
    logger.error("celery_task_failure task_name=%s task_id=%s error=%s", task_name, task_id_str, exception)
    _record_task_failure(task_id_str, task_name, exception or Exception("unknown"))
