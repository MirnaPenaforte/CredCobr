from datetime import date
from dataclasses import replace
from decimal import Decimal
from io import BytesIO

import pytest
from django.core import mail
from django.test import override_settings
from openpyxl import Workbook, load_workbook

from apps.accounts.models import User
from apps.credits.database_source import DatabaseCreditSource, VIEW_COLUMNS
from apps.credits.export import EXPORT_COLUMNS
from apps.credits.models import CreditRecord, CreditSnapshot
from apps.credits.services import activate_credit_snapshot
from apps.credits.sources import CreditRow, HEADERS, SpreadsheetCreditSource


@pytest.fixture(autouse=True)
def staticfiles_without_manifest():
    with override_settings(STORAGES={
        "default": {"BACKEND": "django.core.files.storage.FileSystemStorage"},
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }):
        yield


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


def test_database_credit_source_validates_types_and_preserves_rows(monkeypatch):
    types = [
        "int", "varchar", "varchar", "int", "varchar", "numeric", "numeric",
        "int", "int", "varchar", "int", "decimal", "int", "numeric", "smalldatetime",
    ]
    values = [
        (123, "Cliente Exemplo", "00123456000199", 1, "NOVA CE", Decimal("100.0000"),
         Decimal("-10.0000"), 20, 30, "Supervisor A", 1, Decimal("5.333333"), 10,
         Decimal("50.0000"), date(2026, 11, 20)),
        (123, "Cliente Exemplo", "00123456000199", 1, "NOVA CE", None,
         None, 10, 30, "Supervisor A", 1, Decimal("5.333333"), 10,
         Decimal("50.0000"), date(2026, 11, 20)),
    ]

    class FakeCursor:
        description = [(name,) for name in VIEW_COLUMNS]

        def __init__(self, rows):
            self.rows = rows
            self.query = ""

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def execute(self, query, params=None):
            self.query = query

        def fetchall(self):
            if "sys.columns" in self.query:
                return [(name, sql_type, 6 if name == "Média Dias Atraso" else 4 if sql_type == "numeric" else 0)
                        for name, sql_type in zip(VIEW_COLUMNS, types, strict=True)]
            return self.rows

    class FakeConnection:
        def __init__(self, rows):
            self.rows = rows

        def __enter__(self):
            return self

        def __exit__(self, *_):
            pass

        def cursor(self):
            return FakeCursor(self.rows)

    for key, value in {"DB_DRIVER": "mssql", "DB_HOST": "example", "DB_NAME": "example",
                       "DB_USER": "example", "DB_PASS": "example"}.items():
        monkeypatch.setenv(key, value)
    source = DatabaseCreditSource(connection_factory=lambda **kwargs: FakeConnection(values))
    records = source.read_rows()
    assert {row.seller for row in records} == {"10", "20"}
    assert next(row for row in records if row.seller == "10").available_limit is None
    assert records[0].document == "00123456000199"
    assert records[0].source_row == 1
    assert records[0].average_overdue_days == Decimal("5.333333")
    assert records[0].establishment_code == "1"
    assert next(row for row in records if row.seller == "20").credit_limit == Decimal("100.0000")
    assert records[1].largest_overdue_days == 10
    reversed_source = DatabaseCreditSource(connection_factory=lambda **kwargs: FakeConnection(values[::-1]))
    reversed_source.read_rows()
    assert source.checksum == reversed_source.checksum
    duplicate_source = DatabaseCreditSource(connection_factory=lambda **kwargs: FakeConnection([values[0], values[0]]))
    assert len(duplicate_source.read_rows()) == 2

    types[5] = "float"
    with pytest.raises(ValueError, match="Tipo incompatível em Limite de Crédito"):
        source.read_rows()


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
    assert filtered.data["results"][0]["available_limit"] == "-10.0000"
    assert client.get("/api/credits/", {"ordering": "invalid"}).status_code == 400
    assert client.get(f"/api/credits/{filtered.data['results'][0]['id']}/").status_code == 200
    assert client.post("/api/credits/", {}).status_code == 405

    status = client.get("/api/credits/status/")
    assert status.data["available"] is True
    assert status.data["row_count"] == snapshot.row_count == 2
    assert status.data["loaded_at"] is not None


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_export_downloads_all_filtered_rows_without_sending_email(client):
    rows = [
        replace(
            credit_row(source_row=number, seller="10" if number <= 28 else "20"),
            supervisor="Norte" if number <= 28 else "Sul",
            supervisor_code="101" if number <= 28 else "202",
            establishments="NOVA CE" if number <= 28 else "NOVA BA",
            customer_name="=HYPERLINK(\"https://example.com\")" if number == 2 else "Cliente Exemplo",
            credit_limit=None if number == 2 else Decimal("100.0000"),
            available_limit=Decimal("-10.0050") if number == 2 else Decimal("-10.00"),
            largest_purchase=Decimal("50.0050") if number == 2 else Decimal("50.00"),
        )
        for number in range(2, 32)
    ]
    activate_credit_snapshot(RowsSource(rows), source_name="synthetic.xlsx", checksum="2" * 64)
    url = "/credits/export/"
    assert client.get(url).status_code == 302
    manager = User.objects.create_user(username="credit-export-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(manager)

    params = {"seller": "10", "supervisor": "101", "establishment": "NOVA CE", "page": "2"}
    page_html = client.get("/credits/", {"seller": "10"}).content.decode()
    assert "R$ -10,01" in page_html
    assert "R$ 50,01" in page_html
    response = client.get(url, params)
    assert response.status_code == 200
    assert response["Content-Type"] == "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    assert "attachment;" in response["Content-Disposition"]
    assert "creditos_filtrados_" in response["Content-Disposition"]
    assert "no-store" in response["Cache-Control"]
    workbook = load_workbook(BytesIO(b"".join(response.streaming_content)), read_only=True, data_only=False)
    sheet = workbook.active
    exported = list(sheet.values)
    assert exported[0] == tuple(column[0] for column in EXPORT_COLUMNS)
    assert len(exported) == 28  # Header plus 27 matching records, even with page=2.
    assert all(row[7] == 10 and row[8] == 101 and row[4] == "NOVA CE" for row in exported[1:])
    assert any(row[5] is None for row in exported[1:])
    assert any(row[1] == '=HYPERLINK("https://example.com")' for row in exported[1:])
    rounded = next(row for row in exported[1:] if row[1] == '=HYPERLINK("https://example.com")')
    assert rounded[6] == pytest.approx(-10.01)
    assert rounded[13] == pytest.approx(50.01)
    formula_cell = next(cell for row in sheet.iter_rows(min_row=2, min_col=2, max_col=2)
                        for cell in row if cell.value == '=HYPERLINK("https://example.com")')
    assert formula_cell.data_type == "s"
    workbook.close()
    assert mail.outbox == []
    assert client.get(url, {"ordering": "invalid"}).status_code == 400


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


@pytest.mark.django_db
def test_credit_pages_are_read_only_and_keep_filters(client):
    rows = [credit_row(source_row=number, available=str(number)) for number in range(2, 28)]
    snapshot = activate_credit_snapshot(RowsSource(rows), source_name="synthetic.xlsx", checksum="c" * 64)
    manager = User.objects.create_user(username="credit-page-manager", password="test-password", role=User.Role.MANAGER)

    assert client.get("/credits/").status_code == 302
    client.force_login(manager)
    response = client.get("/credits/", {"q": "00123", "seller": "Vendedor A", "ordering": "-available_limit"})
    assert response.status_code == 200
    assert response.context["page"].paginator.count == 26
    assert len(response.context["page"].object_list) == 25
    assert "q=00123" in response.context["query_string"]
    assert "seller=Vendedor+A" in response.context["query_string"]
    assert "page=2" in response.content.decode()
    assert "R$ 27,00" in response.content.decode()
    assert "NOVA CE, NOVA PE" in response.content.decode()
    assert client.post("/credits/").status_code == 405

    second_page = client.get("/credits/", {"q": "00123", "seller": "Vendedor A", "page": 2})
    assert second_page.status_code == 200
    assert len(second_page.context["page"].object_list) == 1

    record = CreditRecord.objects.filter(snapshot=snapshot).first()
    detail = client.get(f"/credits/{record.pk}/", {"q": "00123", "page": 2})
    assert detail.status_code == 200
    assert detail.context["other_associations"].count() == 25
    assert "q=00123&amp;page=2" in detail.content.decode()
    assert client.post(f"/credits/{record.pk}/").status_code == 405


@pytest.mark.django_db
@override_settings(EMAIL_BACKEND="django.core.mail.backends.locmem.EmailBackend")
def test_association_expands_on_detail_and_pdf_includes_customer_rows(client):
    rows = [
        replace(credit_row(source_row=2, seller="344"), establishment_code="3", supervisor_code="21", largest_overdue_days=37),
        replace(credit_row(source_row=3, seller="406", available="80.00"), establishment_code="4", supervisor_code="19", supervisor="Conquista", largest_overdue_days=52),
    ]
    activate_credit_snapshot(RowsSource(rows), source_name="synthetic.xlsx", checksum="3" * 64)
    record = CreditRecord.objects.get(snapshot__is_active=True, seller="344")
    detail_url = f"/credits/{record.pk}/"
    pdf_url = f"/credits/{record.pk}/pdf/"
    assert client.get(pdf_url).status_code == 302
    manager = User.objects.create_user(username="credit-pdf-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(manager)

    detail = client.get(detail_url)
    html = detail.content.decode()
    assert detail.status_code == 200
    assert '<table class="credit-associations-table">' in html
    assert '<th>Cod. Estabelecimento</th><th>Cod. Vendedor</th><th>Supervisor</th><th>Ação</th>' in html
    assert 'class="credit-association-row" hidden' in html
    assert 'aria-expanded="false"' in html
    assert "Ver associação" in html
    assert "<td>406</td>" in html
    assert "R$ 80,00" in html
    assert "Maior Atraso (Dias)" in html
    assert f'href="{pdf_url}"' in html

    pdf = client.get(pdf_url)
    assert pdf.status_code == 200
    assert pdf["Content-Type"] == "application/pdf"
    assert "attachment;" in pdf["Content-Disposition"]
    assert "no-store" in pdf["Cache-Control"]
    assert b"".join(pdf.streaming_content).startswith(b"%PDF-")
    assert mail.outbox == []
    assert client.post(pdf_url).status_code == 405


@pytest.mark.django_db
def test_credit_pages_have_empty_state_and_hide_inactive_records(client):
    manager = User.objects.create_user(username="credit-empty-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(manager)
    empty = client.get("/credits/")
    assert empty.status_code == 200
    assert "Nenhum dado de crédito disponível" in empty.content.decode()

    previous = activate_credit_snapshot(RowsSource([credit_row()]), source_name="one.xlsx", checksum="d" * 64)
    old_record = CreditRecord.objects.get(snapshot=previous)
    activate_credit_snapshot(RowsSource([credit_row(source_row=3)]), source_name="two.xlsx", checksum="e" * 64)
    assert client.get(f"/credits/{old_record.pk}/").status_code == 404
    assert client.get("/credits/", {"ordering": "invalid"}).status_code == 400


@pytest.mark.django_db
def test_filter_suggestions_follow_other_filters(client):
    rows = [
        replace(credit_row(source_row=2, seller="Ana"), supervisor="Norte", supervisor_code="101", establishments="NOVA CE"),
        replace(credit_row(source_row=3, seller="Alice"), supervisor="Sul", supervisor_code="202", establishments="NOVA CE"),
        replace(credit_row(source_row=4, seller="Bruno"), supervisor="Sul", supervisor_code="202", establishments="NOVA BA"),
    ]
    activate_credit_snapshot(RowsSource(rows), source_name="synthetic.xlsx", checksum="f" * 64)
    url = "/api/credits/filter-options/"
    assert client.get(url, {"field": "seller", "term": "A"}).status_code == 403
    manager = User.objects.create_user(username="credit-options-manager", password="test-password", role=User.Role.MANAGER)
    client.force_login(manager)

    sellers = client.get(url, {"field": "seller", "seller": "Ana", "supervisor": "Sul", "term": "A"})
    assert sellers.status_code == 200
    assert sellers.data["options"] == ["Alice"]
    assert sellers["Cache-Control"] == "private, no-store"
    supervisors = client.get(url, {"field": "supervisor", "seller": "Ana", "term": "N"})
    assert supervisors.data["options"] == ["Norte"]
    supervisor_codes = client.get(url, {"field": "supervisor", "seller": "Ana", "term": "10"})
    assert supervisor_codes.data["options"] == ["101"]
    supervisor_browse = client.get(url, {"field": "supervisor", "seller": "Ana", "browse": "1"})
    assert supervisor_browse.data["options"] == ["101", "Norte"]
    assert client.get("/api/credits/", {"supervisor": "202"}).data["count"] == 2
    assert client.get("/api/credits/", {"supervisor": "Sul"}).data["count"] == 2
    assert client.get("/api/credits/", {"supervisor": "101", "seller": "Ana"}).data["count"] == 1
    establishments = client.get(url, {"field": "establishment", "seller": "Bruno", "term": "NOVA"})
    assert establishments.data["options"] == ["NOVA BA"]
    customers = client.get(url, {"field": "q", "seller": "Ana", "term": "Cliente"})
    assert customers.data["options"] == ["Cliente Exemplo"]
    reopened = client.get(url, {"field": "seller", "seller": "Ana", "supervisor": "Sul", "browse": "1"})
    assert reopened.data == {"options": ["Alice", "Bruno"], "has_more": False}
    customer_list = client.get(url, {"field": "q", "seller": "Ana", "browse": "1"})
    assert customer_list.data["options"] == ["Cliente Exemplo"]
    assert client.get(url, {"field": "invalid"}).status_code == 400
    assert client.get(url, {"field": "seller", "browse": "1", "offset": "-1"}).status_code == 400
    assert client.post(url, {}).status_code == 405

    many_rows = [
        replace(credit_row(source_row=number), seller=f"Vendedor {number:03}")
        for number in range(2, 107)
    ]
    activate_credit_snapshot(RowsSource(many_rows), source_name="many.xlsx", checksum="1" * 64)
    first = client.get(url, {"field": "seller", "browse": "1"})
    second = client.get(url, {"field": "seller", "browse": "1", "offset": "100"})
    assert len(first.data["options"]) == 100
    assert first.data["has_more"] is True
    assert len(second.data["options"]) == 5
    assert second.data["has_more"] is False

    page = client.get("/credits/")
    html = page.content.decode()
    assert "Supervisor ou cód. supervisor" in html
    assert 'data-credit-autocomplete' in html
    assert 'data-options-url="/api/credits/filter-options/"' in html
    assert "js/credits.js" in html
