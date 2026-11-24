from datetime import date
from decimal import Decimal

import pytest
from openpyxl import Workbook

from apps.accounts.models import User
from apps.credits.models import CreditRecord, CreditSnapshot
from apps.credits.services import activate_credit_snapshot
from apps.credits.sources import CreditRow, HEADERS, SpreadsheetCreditSource


def credit_row(*, source_row=2, seller="Vendedor A", available="-10.00"):
    return CreditRow(
        source_row=source_row,
        customer_code="00123",
        customer_name="Cliente Exemplo",
        document="00123456000199",
        credit_limit=Decimal("100.00"),
        available_limit=Decimal(available),
        overdue_title_count=1,
        average_overdue_days=5,
        largest_purchase=Decimal("50.00"),
        last_purchase=None,
        seller=seller,
        supervisor="Supervisor A",
        establishments="NOVA CE, NOVA PE",
    )


class RowsSource:
    def __init__(self, rows):
        self.rows = rows

    def read_rows(self):
        return self.rows


def test_spreadsheet_reader_preserves_contract_cases(tmp_path):
    path = tmp_path / "creditos.xlsx"
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Planilha1"
    sheet.append(HEADERS)
    sheet.append([
        123, " Cliente Exemplo ", 123456000199, 100, -10, 1, 5, 50,
        "NULL", "Vendedor A", "Supervisor A", "NOVA CE, NOVA PE",
    ])
    sheet.append([
        123, "Cliente Exemplo", 123456000199, 100, -10, 1, 5, 50,
        date(1900, 1, 1), "Vendedor B", "Supervisor A", "NOVA CE, NOVA PE",
    ])
    workbook.save(path)

    rows = SpreadsheetCreditSource(path).read_rows()

    assert len(rows) == 2
    assert rows[0].customer_name == "Cliente Exemplo"
    assert rows[0].available_limit == Decimal("-10")
    assert rows[0].last_purchase is None
    assert rows[1].last_purchase == date(1900, 1, 1)
    assert rows[0].customer_code == rows[1].customer_code == "123"


@pytest.mark.django_db
def test_credit_api_is_paginated_filtered_and_read_only(client):
    snapshot = activate_credit_snapshot(
        RowsSource([credit_row(), credit_row(source_row=3, seller="Vendedor B", available="80.00")]),
        source_name="synthetic.xlsx", checksum="a" * 64,
    )
    manager = User.objects.create_user(username="credit-manager", password="test-password", role=User.Role.MANAGER)
    assert client.get("/api/credits/").status_code == 403
    client.force_login(manager)

    response = client.get("/api/credits/", {"q": "00123", "page_size": 1, "ordering": "-available_limit"})
    assert response.status_code == 200
    assert response.data["count"] == 2
    assert len(response.data["results"]) == 1
    assert response.data["results"][0]["seller"] == "Vendedor B"
    assert response.data["results"][0]["document"] == "00123456000199"
    assert response.data["next"] is not None

    filtered = client.get("/api/credits/", {"seller": "Vendedor A", "establishment": "NOVA PE"})
    assert filtered.data["count"] == 1
    assert filtered.data["results"][0]["available_limit"] == "-10.00"
    assert client.get("/api/credits/", {"ordering": "invalid"}).status_code == 400
    assert client.get(f"/api/credits/{filtered.data['results'][0]['id']}/").status_code == 200
    assert client.post("/api/credits/", {}).status_code == 405

    status = client.get("/api/credits/status/")
    assert status.data["available"] is True
    assert status.data["row_count"] == snapshot.row_count == 2
    assert status.data["loaded_at"] is not None


@pytest.mark.django_db
def test_invalid_replacement_keeps_previous_snapshot():
    first = activate_credit_snapshot(RowsSource([credit_row()]), source_name="first.xlsx", checksum="a" * 64)

    class BrokenSource:
        def read_rows(self):
            raise ValueError("coluna inválida")

    with pytest.raises(ValueError, match="coluna inválida"):
        activate_credit_snapshot(BrokenSource(), source_name="broken.xlsx", checksum="b" * 64)
    assert CreditSnapshot.objects.get(pk=first.pk).is_active
    assert CreditRecord.objects.filter(snapshot=first).count() == 1

    second = activate_credit_snapshot(
        RowsSource([credit_row(source_row=4)]), source_name="second.xlsx", checksum="b" * 64,
    )
    assert not CreditSnapshot.objects.get(pk=first.pk).is_active
    assert second.is_active
    assert CreditRecord.objects.filter(snapshot__is_active=True).count() == 1
