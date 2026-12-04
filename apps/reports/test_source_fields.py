from dataclasses import replace
from datetime import date, timedelta
from decimal import Decimal

import pytest
from openpyxl import load_workbook

from apps.accounts.models import User
from apps.imports.adapters.sql import LegacySqlAdapter
from apps.imports.records import NormalizedReceivableRecord
from apps.imports.services import persist_records
from apps.imports.tasks import build_legacy_query
from apps.receivables.models import Receivable
from apps.reports.generators.excel import generate_state_excel, generate_upcoming_excel


@pytest.mark.django_db
def test_supervisor_and_observation_flow_from_view_to_collection_reports(client, tmp_path, monkeypatch):
    monkeypatch.setenv("REPORTS_DIR", str(tmp_path))
    columns = {
        "Cod_Documento", "boleto_pacela", "CNPJ", "Razao_Social", "Estabecimento",
        "UF", "Vlr_Documento", "Vlr_Atual", "Dat_Vencimento", "Dat_Emissao",
        "Vlr_Jrs+Mult", "Gp_Cliente", "Dias_Atraso", "Per_Juros",
        "Supervisor", "Observacao",
    }
    query = build_legacy_query(columns)
    assert "[Supervisor] AS varchar(160)" in query
    assert "[Observacao] AS varchar(max)" in query
    assert "NULL AS supervisor" in build_legacy_query(columns - {"Supervisor", "Observacao"})
    assert "NULL AS source_observation" in build_legacy_query(columns - {"Supervisor", "Observacao"})

    row = [None] * 28
    row[26] = "SUP CAPITAL"
    row[27] = "Cliente solicitou retorno"
    source = LegacySqlAdapter._to_record((
        "T-1", "1", "C-1", "Cliente", "Empresa CE", "CE", 100, 80,
        date.today() - timedelta(days=10), date.today() - timedelta(days=30),
        *row[10:26], row[26], row[27],
    ))
    assert source.supervisor == "SUP CAPITAL"
    assert source.source_observation == "Cliente solicitou retorno"

    record = NormalizedReceivableRecord(
        title_number="T-1", installment="1", customer_identifier="C-1",
        customer_name="Cliente", company="Empresa CE", state="CE",
        original_amount=Decimal("100"), outstanding_amount=Decimal("80"),
        due_date=date.today() - timedelta(days=10), source_status="A",
        supervisor=source.supervisor, source_observation=source.source_observation,
    )
    persist_records([record])
    title = Receivable.objects.get(title_number="T-1")
    assert (title.supervisor, title.source_observation) == (
        "SUP CAPITAL", "Cliente solicitou retorno",
    )

    user = User.objects.create_user(username="source-fields-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(user)
    grouped = client.get("/receivables/")
    assert grouped.status_code == 200
    customer_row = grouped.context["page"].object_list[0]
    assert customer_row["supervisor_summary"] == "SUP CAPITAL"
    assert customer_row["observation_summary"] == "Cliente solicitou retorno"
    customer_detail = client.get(f"/receivables/customers/{title.customer_id}/")
    assert b"SUP CAPITAL" in customer_detail.content
    assert b"Cliente solicitou retorno" in customer_detail.content
    title_detail = client.get(f"/receivables/{title.pk}/")
    assert b"SUP CAPITAL" in title_detail.content
    assert b"Cliente solicitou retorno" in title_detail.content
    api_detail = client.get(f"/api/receivables/{title.pk}/")
    assert api_detail.data["supervisor"] == "SUP CAPITAL"
    assert api_detail.data["source_observation"] == "Cliente solicitou retorno"

    for execution in (
        generate_state_excel("CE", date.today()),
        generate_upcoming_excel("CE", date.today() - timedelta(days=20)),
    ):
        workbook = load_workbook(execution.file_path, read_only=True)
        sheet = workbook["Todas as duplicatas"] if "Todas as duplicatas" in workbook else workbook["A vencer"]
        header = list(next(sheet.values))
        values = list(sheet.values)[1]
        assert values[header.index("Supervisor")] == "SUP CAPITAL"
        assert values[header.index("Observações")] == "Cliente solicitou retorno"
        workbook.close()

    persist_records([replace(record, supervisor=None, source_observation=None)])
    title.refresh_from_db()
    assert (title.supervisor, title.source_observation) == (
        "SUP CAPITAL", "Cliente solicitou retorno",
    )
    persist_records([replace(record, supervisor="", source_observation="")])
    title.refresh_from_db()
    assert (title.supervisor, title.source_observation) == ("", "")
