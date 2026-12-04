from datetime import date

from apps.imports import tasks
from apps.imports.adapters.sql import LegacySqlAdapter


def test_dash_a_view_maps_boleto_identity_and_extra_columns(monkeypatch):
    monkeypatch.setattr(tasks, "LEGACY_DATABASE_VIEW", "VW_DASH_FIN_BOL_A_")
    columns = tasks.LEGACY_COLUMNS
    query = tasks.build_legacy_query(columns)
    assert "FROM [dbo].[VW_DASH_FIN_BOL_A_]" in query
    assert "CAST([Cod_Documento] AS varchar(100)) AS title_number" in query
    assert "CONCAT(LTRIM(RTRIM(CAST([Num_Documento] AS varchar(15)))), LTRIM(RTRIM(CAST([Par_Documento] AS varchar(1))))) AS installment" in query
    assert "WHEN 3 THEN 'NOVA MULT'" in query
    assert "[Status_Documento]" in query
    assert "[Supervisor] AS varchar(160)" in query
    assert "[Observacao] AS varchar(max)" in query

    normalized_row = (
        "4937668", "NG00023F", "12345678901234", "Cliente", "NOVA CE", "CE",
        100, 80, date(2026, 12, 3), date(2026, 11, 1), 0, 0,
        "Grupo", 0, "4937668", 0, 80, 0, "A", "12345678901234", "",
        "Vendedor", "1", "341", "0", "1", "SUP CAPITAL", "Observação da origem",
    )
    executed = []

    class Cursor:
        description = [(name,) for name in columns]

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def execute(self, sql):
            executed.append(sql)

        def fetchall(self):
            return [normalized_row]

    class Connection:
        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

        def cursor(self):
            return Cursor()

    adapter = LegacySqlAdapter(
        driver="mssql", host="db", port=1433, database="DMD", user="reader", password="test",
        schema_view="VW_DASH_FIN_BOL_A_", query_builder=tasks.build_legacy_query,
        connection_factory=lambda **_: Connection(),
    )
    [record] = adapter.fetch()
    assert executed[0] == "SELECT TOP 0 * FROM [dbo].[VW_DASH_FIN_BOL_A_]"
    assert executed[1] == query
    assert (record.title_number, record.installment, record.company) == ("4937668", "NG00023F", "NOVA CE")
    assert (record.source_status, record.supervisor, record.source_observation) == (
        "A", "SUP CAPITAL", "Observação da origem",
    )


def test_dash_a_view_uses_original_columns_when_both_layouts_are_present(monkeypatch):
    monkeypatch.setattr(tasks, "LEGACY_DATABASE_VIEW", "VW_DASH_FIN_BOL_A_")
    columns = tasks.LEGACY_COLUMNS | {
        "boleto_pacela", "CNPJ", "Cidade", "Gp_Cliente", "Estabecimento",
    }
    query = tasks.build_legacy_query(columns)

    assert "CAST([Cod_Documento] AS varchar(100)) AS title_number" in query
    assert "CAST([boleto_pacela] AS varchar(30)) AS installment" in query
    assert "CAST([CNPJ] AS varchar(80)) AS customer_identifier" in query
    assert "CAST([Gp_Cliente] AS varchar(160)) AS economic_group" in query
    assert "CAST([Estabecimento] AS varchar(160)) AS company" in query
    assert "CAST([Cidade] AS varchar(120)) AS customer_city" in query
    assert "[Status_Documento]" in query
    assert "[Supervisor] AS varchar(160)" in query
    assert "[Observacao] AS varchar(max)" in query
