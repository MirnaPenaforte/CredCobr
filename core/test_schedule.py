from contextlib import contextmanager
from datetime import timedelta

import pytest
from django.conf import settings
from django.utils import timezone

from apps.companies.models import State
from apps.imports.models import ImportBatch
from apps.reports.models import ReportExecution
from core.tasks import refresh_collection_reports, send_daily_report_email


@pytest.fixture
def unlocked_tasks(monkeypatch):
    @contextmanager
    def unlocked(_name):
        yield True

    monkeypatch.setattr("core.tasks.task_lock", unlocked)


def test_collection_refresh_runs_every_four_hours_and_email_once_daily(monkeypatch, unlocked_tasks):
    assert "core.tasks" in settings.CELERY_IMPORTS
    assert settings.CELERY_TASK_DEFAULT_QUEUE == "default"
    refresh = settings.CELERY_BEAT_SCHEDULE["collection-refresh-every-four-hours"]
    daily = settings.CELERY_BEAT_SCHEDULE["morning-collection-pipeline"]
    assert refresh["task"] == "core.tasks.refresh_collection_reports"
    assert refresh["schedule"].hour == {0, 4, 8, 12, 16, 20}
    assert refresh["schedule"].minute == {0}
    assert daily["task"] == "core.tasks.send_daily_report_email"
    assert daily["schedule"].hour == {7}

    monkeypatch.setattr(
        "core.tasks._collect_and_generate_reports",
        lambda: ({"legacy": {"status": "completed", "imported_rows": 2}}, {"count": 6}),
    )
    monkeypatch.setattr(
        "apps.notifications.tasks.send_all_reports",
        lambda: pytest.fail("A atualização de 4 horas não pode enviar e-mail"),
    )
    assert refresh_collection_reports()["status"] == "completed"


@pytest.mark.django_db
def test_daily_email_requires_fresh_complete_position_and_six_reports(tmp_path, monkeypatch, unlocked_tasks):
    now = timezone.now()
    batch = ImportBatch.objects.create(
        source=ImportBatch.Source.LEGACY, status=ImportBatch.Status.COMPLETED,
        started_at=now - timedelta(minutes=2), finished_at=now - timedelta(minutes=1),
        imported_rows=2,
    )
    for code in ("CE", "BA", "PE"):
        state = State.objects.create(code=code, name=code)
        for report_type in (ReportExecution.Type.STATE_EXCEL, ReportExecution.Type.UPCOMING_EXCEL):
            path = tmp_path / f"{code}-{report_type}.xlsx"
            path.write_bytes(b"report")
            ReportExecution.objects.create(
                state=state, report_type=report_type, report_date=timezone.localdate(),
                status=ReportExecution.Status.COMPLETED, file_path=str(path), finished_at=now,
            )

    calls = []
    monkeypatch.setattr(
        "apps.notifications.tasks.send_all_reports",
        lambda: calls.append(True) or {"total_deliveries": 1, "failed_deliveries": 0},
    )
    assert send_daily_report_email()["status"] == "completed"
    assert len(calls) == 1

    ImportBatch.objects.create(
        source=ImportBatch.Source.LEGACY, status=ImportBatch.Status.FAILED,
        started_at=now, finished_at=now,
    )
    with pytest.raises(RuntimeError, match="carga de cobrança mais recente"):
        send_daily_report_email()
    assert len(calls) == 1

    batch.refresh_from_db()
    assert batch.status == ImportBatch.Status.COMPLETED
