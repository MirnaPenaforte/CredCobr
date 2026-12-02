"""Read the credit position from its dedicated, read-only SQL Server view."""

from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import os
import re

from .sources import CreditRow, _count, _text


DEFAULT_CREDIT_VIEW = "VW_DASH_FIN_BOL_B_"
TEXT_TYPES = {"char", "varchar", "nchar", "nvarchar"}
INTEGER_TYPES = {"tinyint", "smallint", "int", "bigint"}
MONEY_TYPES = {"decimal", "numeric", "money", "smallmoney"}
DATE_TYPES = {"date", "datetime", "datetime2", "smalldatetime"}
EXPECTED_TYPES = {
    "Cod. Cliente": INTEGER_TYPES,
    "Razão Social": TEXT_TYPES,
    "CNPJ": TEXT_TYPES | INTEGER_TYPES,
    "Cod. Estabelecimento": INTEGER_TYPES,
    "Estabelecimento": TEXT_TYPES,
    "Limite de Crédito": MONEY_TYPES,
    "Limite Disponível": MONEY_TYPES,
    "Cod. Vendedor": INTEGER_TYPES,
    "Cod. Supervisor": INTEGER_TYPES,
    "Supervisor": TEXT_TYPES,
    "Qtd. Parcelas Atrasadas": INTEGER_TYPES,
    "Média Dias Atraso": MONEY_TYPES,
    "Maior Atraso (Dias)": INTEGER_TYPES,
    "Maior Valor Compra": MONEY_TYPES,
    "Data Última Compra": DATE_TYPES,
}
VIEW_COLUMNS = tuple(EXPECTED_TYPES)
DECIMAL_SCALE = {
    "Limite de Crédito": 4,
    "Limite Disponível": 4,
    "Média Dias Atraso": 6,
    "Maior Valor Compra": 4,
}


def _payload(row: CreditRow) -> str:
    return json.dumps([
        row.customer_code, row.customer_name, row.document,
        str(row.credit_limit) if row.credit_limit is not None else None,
        str(row.available_limit) if row.available_limit is not None else None,
        row.overdue_title_count, str(row.average_overdue_days), row.largest_overdue_days,
        str(row.largest_purchase), row.last_purchase.isoformat() if row.last_purchase else None,
        row.seller, row.supervisor, row.supervisor_code,
        row.establishments, row.establishment_code,
    ], ensure_ascii=False, separators=(",", ":"))


def _sql_decimal(value: object, field: str, row: int, *, scale: int, allow_negative: bool = False,
                 nullable: bool = False) -> Decimal | None:
    if value is None and nullable:
        return None
    try:
        amount = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise ValueError(f"Linha {row}: {field} não é decimal válido") from None
    if not amount.is_finite() or amount.as_tuple().exponent < -scale:
        raise ValueError(f"Linha {row}: {field} excede {scale} casas decimais")
    if amount < 0 and not allow_negative:
        raise ValueError(f"Linha {row}: {field} não pode ser negativo")
    return amount


def _optional_text(value: object) -> str:
    return "" if value is None else str(value).strip()


class DatabaseCreditSource:
    def __init__(self, *, connection_factory=None, view: str | None = None):
        self.view = view or os.getenv("CREDIT_DATABASE_VIEW", DEFAULT_CREDIT_VIEW)
        if not re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*", self.view):
            raise ValueError("CREDIT_DATABASE_VIEW deve ser um único identificador SQL")
        self.connection_factory = connection_factory
        self.checksum = ""
        self.column_types: dict[str, str] = {}

    def _connect(self):
        if os.getenv("DB_DRIVER", "").lower() != "mssql":
            raise ValueError("A origem de créditos exige DB_DRIVER=mssql")
        if not all(os.getenv(name) for name in ("DB_HOST", "DB_NAME", "DB_USER", "DB_PASS")):
            raise ValueError("Configure DB_HOST, DB_NAME, DB_USER e DB_PASS para consultar créditos")
        if self.connection_factory is None:
            import pymssql

            factory = pymssql.connect
        else:
            factory = self.connection_factory
        return factory(
            server=os.environ["DB_HOST"], port=int(os.getenv("DB_PORT", "1433")),
            user=os.environ["DB_USER"], password=os.environ["DB_PASS"],
            database=os.environ["DB_NAME"], login_timeout=8, timeout=60,
        )

    def read_rows(self) -> list[CreditRow]:
        with self._connect() as connection:
            with connection.cursor() as cursor:
                # TOP 0 confirms SELECT permission before accessing metadata or rows.
                cursor.execute(f"SELECT TOP 0 * FROM [dbo].[{self.view}]")
                actual = {str(column[0]).lower(): str(column[0]) for column in cursor.description}
                missing = [name for name in VIEW_COLUMNS if name.lower() not in actual]
                if missing:
                    raise ValueError(f"Colunas obrigatórias ausentes na view de créditos: {', '.join(missing)}")

                cursor.execute(
                    "SELECT c.name, t.name, c.scale FROM sys.columns c "
                    "JOIN sys.types t ON t.user_type_id = c.user_type_id "
                    "WHERE c.object_id = OBJECT_ID(%s, 'V')",
                    (f"dbo.{self.view}",),
                )
                types = {str(name).lower(): (str(sql_type).lower(), scale) for name, sql_type, scale in cursor.fetchall()}
                for name in VIEW_COLUMNS:
                    info = types.get(name.lower())
                    if info is None:
                        raise ValueError(f"Tipo da coluna {name} não está visível no catálogo SQL")
                    sql_type, scale = info
                    if sql_type not in EXPECTED_TYPES[name] or (
                        name in DECIMAL_SCALE and sql_type in {"decimal", "numeric"}
                        and scale > DECIMAL_SCALE[name]
                    ):
                        raise ValueError(f"Tipo incompatível em {name}: {sql_type}({scale})")
                    self.column_types[name] = sql_type

                selected = ", ".join(f"[{actual[name.lower()]}]" for name in VIEW_COLUMNS)
                cursor.execute(f"SELECT {selected} FROM [dbo].[{self.view}]")
                values = cursor.fetchall()

        rows = []
        for number, values in enumerate(values, start=1):
            data = dict(zip(VIEW_COLUMNS, values, strict=True))
            last_purchase = data["Data Última Compra"]
            if isinstance(last_purchase, datetime):
                last_purchase = last_purchase.date()
            if last_purchase is not None and not isinstance(last_purchase, date):
                raise ValueError(f"Linha {number}: Data Última Compra não é data SQL válida")
            row = CreditRow(
                source_row=number,
                customer_code=_text(data["Cod. Cliente"], "Cod. Cliente", number),
                customer_name=_text(data["Razão Social"], "Razão Social", number),
                document=_optional_text(data["CNPJ"]),
                establishment_code=_text(data["Cod. Estabelecimento"], "Cod. Estabelecimento", number),
                establishments=_optional_text(data["Estabelecimento"]),
                credit_limit=_sql_decimal(data["Limite de Crédito"], "Limite de Crédito", number, scale=4, nullable=True),
                available_limit=_sql_decimal(data["Limite Disponível"], "Limite Disponível", number, scale=4, allow_negative=True, nullable=True),
                seller=_optional_text(data["Cod. Vendedor"]),
                supervisor_code=_optional_text(data["Cod. Supervisor"]),
                supervisor=_optional_text(data["Supervisor"]),
                overdue_title_count=_count(data["Qtd. Parcelas Atrasadas"], "Qtd. Parcelas Atrasadas", number),
                average_overdue_days=_sql_decimal(data["Média Dias Atraso"], "Média Dias Atraso", number, scale=6),
                largest_overdue_days=_count(data["Maior Atraso (Dias)"], "Maior Atraso (Dias)", number),
                largest_purchase=_sql_decimal(data["Maior Valor Compra"], "Maior Valor Compra", number, scale=4),
                last_purchase=last_purchase,
            )
            for field, maximum in (("customer_code", 80), ("customer_name", 180),
                                   ("document", 18), ("seller", 160), ("supervisor", 160),
                                   ("supervisor_code", 80), ("establishments", 500),
                                   ("establishment_code", 80)):
                if len(getattr(row, field)) > maximum:
                    raise ValueError(f"Linha {number}: {field} excede {maximum} caracteres")
            rows.append(row)
        if not rows:
            raise ValueError("A view de créditos não retornou registros")

        # A view has no guaranteed row order; sort before hashing and assigning source_row.
        ordered = sorted(((_payload(row), row) for row in rows), key=lambda item: item[0])
        self.checksum = sha256((self.view + "\n" + "\n".join(item[0] for item in ordered)).encode()).hexdigest()
        return [replace(row, source_row=number) for number, (_, row) in enumerate(ordered, start=1)]
