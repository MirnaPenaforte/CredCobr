from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from apps.accounts.models import User
from apps.imports.models import ImportBatch
from apps.imports.records import NormalizedReceivableRecord
from apps.imports.tasks import _run_adapter
from apps.processing.services import calculate_indicators
from apps.receivables.models import Receivable
from apps.receivables.query import for_collection
from apps.reports.generators.excel import generate_state_excel


class Source:
    def __init__(self, records):
        self.records = records

    def fetch(self):
        return self.records


@pytest.mark.django_db
def test_new_view_snapshot_replaces_old_position_without_losing_history(client, tmp_path, monkeypatch):
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path))
    base = NormalizedReceivableRecord(
        title_number="T-1", installment="A", customer_identifier="C-1",
        customer_name="Cliente", company="NOVA CE", state="CE",
        original_amount=Decimal("100"), outstanding_amount=Decimal("80"),
        due_date=date.today() - timedelta(days=10), source_status="A",
        supervisor="Supervisor 1", source_observation="Posição inicial",
    )
    records = [
        base,
        replace(base, title_number="T-2", installment="B"),
        replace(base, title_number="T-3", installment="C", source_status="Q"),
        replace(base, title_number="T-4", installment="D"),
    ]
    first = _run_adapter(ImportBatch.Source.LEGACY, Source(records))
    assert first["status"] == ImportBatch.Status.COMPLETED
    assert for_collection(Receivable.objects.all()).count() == 3

    second = _run_adapter(ImportBatch.Source.LEGACY, Source([
        replace(records[0], source_status="Q"),
        replace(records[1], source_observation="Posição atual"),
    ]))
    assert second["status"] == ImportBatch.Status.COMPLETED
    titles = {item.title_number: item for item in Receivable.objects.all()}
    assert titles["T-1"].is_current and titles["T-1"].financial_status == Receivable.FinancialStatus.PAID
    assert titles["T-2"].is_current and titles["T-2"].source_observation == "Posição atual"
    assert not titles["T-3"].is_current
    assert not titles["T-4"].is_current
    assert for_collection(Receivable.objects.all()).count() == 1
    assert calculate_indicators(Receivable.objects.all(), date.today())["title_count"] == 1

    user = User.objects.create_user(username="snapshot-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(user)
    assert len(client.get("/api/receivables/").data) == 1
    assert client.get(f"/api/receivables/{titles['T-4'].pk}/").status_code == 404
    assert client.get(f"/receivables/{titles['T-4'].pk}/").status_code == 404

    report = generate_state_excel("CE", date.today())
    workbook = load_workbook(report.file_path, read_only=True)
    sheet = workbook["Todas as duplicatas"]
    assert [row[0] for row in list(sheet.values)[1:]] == ["T-2"]
    workbook.close()

    with pytest.raises(ValueError, match="Status_Documento desconhecido"):
        _run_adapter(ImportBatch.Source.LEGACY, Source([replace(base, source_status="X")]))
    with pytest.raises(ValueError, match="não retornou boletos válidos"):
        _run_adapter(ImportBatch.Source.LEGACY, Source([]))
    assert for_collection(Receivable.objects.all()).count() == 1
    assert Receivable.objects.get(title_number="T-2").is_current

    _run_adapter(ImportBatch.Source.LEGACY, Source([replace(records[3], source_observation="Retornou")]))
    revived = Receivable.objects.get(title_number="T-4")
    assert revived.is_current and revived.source_observation == "Retornou"
    assert for_collection(Receivable.objects.all()).count() == 1
