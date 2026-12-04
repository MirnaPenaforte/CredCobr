from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from apps.accounts.models import User
from apps.collections.models import CollectionStatus
from apps.imports.records import NormalizedReceivableRecord
from apps.imports.services import persist_records
from apps.processing.services import calculate_indicators
from apps.receivables.models import Receivable
from apps.reports.generators.excel import generate_state_excel, generate_upcoming_excel


@pytest.mark.django_db
def test_source_status_a_to_q_removes_paid_title_from_collection(client, tmp_path, monkeypatch):
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path))
    record = NormalizedReceivableRecord(
        title_number="T-STATUS", installment="1", customer_identifier="C-STATUS",
        customer_name="Cliente Status", company="Empresa CE", state="CE",
        original_amount=Decimal("100"), outstanding_amount=Decimal("80"),
        balance_with_interest=Decimal("90"), due_date=date.today() - timedelta(days=40),
        source_status="A", economic_group="CLIENTES GERAL",
    )
    user = User.objects.create_user(username="status-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(user)

    persist_records([record])
    title = Receivable.objects.get(title_number="T-STATUS")
    CollectionStatus.objects.create(receivable=title)
    assert title.financial_status == Receivable.FinancialStatus.OPEN
    assert len(client.get("/api/receivables/").data) == 1
    assert client.get("/receivables/").context["page"].paginator.count == 1
    assert len(client.get("/api/dashboards/top-groups/").data) == 1

    persist_records([replace(record, source_status="Q")])
    title.refresh_from_db()
    assert title.source_status == "Q"
    assert title.financial_status == Receivable.FinancialStatus.PAID
    assert len(client.get("/api/receivables/").data) == 0
    assert len(client.get("/api/collections/").data) == 0
    assert client.patch(f"/api/collections/{title.pk}/status/", {"status": "contacted"}).status_code == 404
    assert client.get(f"/api/receivables/{title.pk}/").status_code == 404
    assert client.get(f"/receivables/{title.pk}/").status_code == 404
    assert client.get("/receivables/").context["page"].paginator.count == 0
    assert not client.get(f"/receivables/customers/{title.customer_id}/").context["receivables"].exists()
    assert client.get("/").context["indicators"]["portfolio_total"] == Decimal("0")
    assert client.get("/states/CE/").context["indicators"]["portfolio_total"] == Decimal("0")
    assert client.get("/api/dashboards/summary/").data["portfolio_total"] == "0"
    assert client.get("/api/dashboards/top-groups/").data == []
    assert client.get("/api/dashboards/top-customers/").data == []
    assert calculate_indicators(Receivable.objects.all(), date.today())["title_count"] == 0

    execution = generate_state_excel("CE", date.today())
    workbook = load_workbook(execution.file_path, read_only=True)
    assert workbook["Resumo"]["B5"].value == 0
    assert workbook["Todas as duplicatas"].max_row == 1
    workbook.close()

    persist_records([replace(record, source_status="Q", due_date=date.today() + timedelta(days=5))])
    upcoming = generate_upcoming_excel("CE", date.today())
    workbook = load_workbook(upcoming.file_path, read_only=True)
    assert workbook["A vencer"].max_row == 1
    workbook.close()

    persist_records([replace(record, source_status="")])
    title.refresh_from_db()
    assert title.source_status == "Q"
    assert title.financial_status == Receivable.FinancialStatus.PAID
    with pytest.raises(ValueError, match="Status_Documento desconhecido"):
        persist_records([replace(record, source_status="X")])

    persist_records([record])
    title.refresh_from_db()
    assert title.source_status == "A"
    assert title.financial_status == Receivable.FinancialStatus.OPEN
    assert len(client.get("/api/receivables/").data) == 1
