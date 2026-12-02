from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Protocol

from openpyxl import load_workbook


HEADERS = (
    "Cod_Cliente", "Razao_Social", "CNPJ", "Limite_Credito", "Limite_Disponivel",
    "Qtd_Titulos_Atrasados", "Atraso_Medio_Dias", "Maior_Compra", "Ultima_Compra",
    "Vendedor", "Supervisor", "Estabelecimentos",
)


@dataclass(frozen=True, slots=True)
class CreditRow:
    source_row: int
    customer_code: str
    customer_name: str
    document: str
    credit_limit: Decimal | None
    available_limit: Decimal | None
    overdue_title_count: int
    average_overdue_days: Decimal
    largest_purchase: Decimal
    last_purchase: date | None
    seller: str
    supervisor: str
    establishments: str
    establishment_code: str = ""
    supervisor_code: str = ""
    largest_overdue_days: int | None = None


class CreditSource(Protocol):
    def read_rows(self) -> list[CreditRow]: ...


def _text(value: object, field: str, row: int) -> str:
    if value is None or isinstance(value, bool):
        raise ValueError(f"Linha {row}: {field} está vazio ou inválido")
    if isinstance(value, float) and not value.is_integer():
        raise ValueError(f"Linha {row}: {field} deve ser texto ou inteiro")
    result = str(int(value) if isinstance(value, float) else value).strip()
    if not result:
        raise ValueError(f"Linha {row}: {field} está vazio")
    return result


def _money(value: object, field: str, row: int, *, allow_negative: bool = False) -> Decimal:
    try:
        result = Decimal(str(value))
    except (InvalidOperation, TypeError):
        raise ValueError(f"Linha {row}: {field} não é valor monetário válido") from None
    if not result.is_finite() or result.as_tuple().exponent < -2:
        raise ValueError(f"Linha {row}: {field} deve ter até duas casas decimais")
    if result < 0 and not allow_negative:
        raise ValueError(f"Linha {row}: {field} não pode ser negativo")
    return result


def _count(value: object, field: str, row: int) -> int:
    if isinstance(value, bool) or value is None:
        raise ValueError(f"Linha {row}: {field} deve ser inteiro não negativo")
    try:
        number = Decimal(str(value))
    except InvalidOperation:
        raise ValueError(f"Linha {row}: {field} deve ser inteiro não negativo") from None
    if not number.is_finite() or number < 0 or number != number.to_integral_value():
        raise ValueError(f"Linha {row}: {field} deve ser inteiro não negativo")
    return int(number)


def _date(value: object, row: int) -> date | None:
    if value is None or (isinstance(value, str) and value.strip().upper() in {"", "NULL"}):
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return date.fromisoformat(value.strip())
        except ValueError:
            pass
    raise ValueError(f"Linha {row}: Ultima_Compra não é uma data válida")


class SpreadsheetCreditSource:
    def __init__(self, path: Path):
        self.path = path

    def read_rows(self) -> list[CreditRow]:
        workbook = load_workbook(self.path, read_only=True, data_only=True)
        try:
            if "Planilha1" not in workbook.sheetnames:
                raise ValueError("A aba Planilha1 não foi encontrada")
            rows = workbook["Planilha1"].iter_rows(values_only=True)
            actual_headers = next(rows, ())
            if tuple(actual_headers) != HEADERS:
                raise ValueError("As colunas da Planilha1 diferem do contrato de créditos")
            result = []
            for row_number, values in enumerate(rows, start=2):
                if all(value is None for value in values):
                    continue
                data = dict(zip(HEADERS, values, strict=True))
                result.append(CreditRow(
                    source_row=row_number,
                    customer_code=_text(data["Cod_Cliente"], "Cod_Cliente", row_number),
                    customer_name=_text(data["Razao_Social"], "Razao_Social", row_number),
                    document=_text(data["CNPJ"], "CNPJ", row_number),
                    credit_limit=_money(data["Limite_Credito"], "Limite_Credito", row_number),
                    available_limit=_money(data["Limite_Disponivel"], "Limite_Disponivel", row_number, allow_negative=True),
                    overdue_title_count=_count(data["Qtd_Titulos_Atrasados"], "Qtd_Titulos_Atrasados", row_number),
                    average_overdue_days=Decimal(_count(data["Atraso_Medio_Dias"], "Atraso_Medio_Dias", row_number)),
                    largest_purchase=_money(data["Maior_Compra"], "Maior_Compra", row_number),
                    last_purchase=_date(data["Ultima_Compra"], row_number),
                    seller=_text(data["Vendedor"], "Vendedor", row_number),
                    supervisor=_text(data["Supervisor"], "Supervisor", row_number),
                    establishments=_text(data["Estabelecimentos"], "Estabelecimentos", row_number),
                ))
            if not result:
                raise ValueError("A Planilha1 não contém registros de crédito")
            return result
        finally:
            workbook.close()
