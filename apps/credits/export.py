"""Generate an on-demand XLSX from the selected local credit position."""

from io import BytesIO
from decimal import Decimal, ROUND_HALF_UP

from openpyxl import Workbook
from openpyxl.cell import WriteOnlyCell
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter


EXPORT_COLUMNS = (
    ("Cod. Cliente", "customer_code", "code", 16),
    ("Razão Social", "customer_name", "text", 42),
    ("CNPJ", "document", "text", 20),
    ("Cod. Estabelecimento", "establishment_code", "code", 24),
    ("Estabelecimento", "establishments", "text", 24),
    ("Limite de Crédito", "credit_limit", "money", 22),
    ("Limite Disponível", "available_limit", "money", 22),
    ("Cod. Vendedor", "seller", "code", 18),
    ("Cod. Supervisor", "supervisor_code", "code", 20),
    ("Supervisor", "supervisor", "text", 28),
    ("Qtd. Parcelas Atrasadas", "overdue_title_count", "integer", 26),
    ("Média Dias Atraso", "average_overdue_days", "average", 22),
    ("Maior Atraso (Dias)", "largest_overdue_days", "integer", 22),
    ("Maior Valor Compra", "largest_purchase", "money", 22),
    ("Data Última Compra", "last_purchase", "date", 22),
)


def _text_cell(sheet, value):
    cell = WriteOnlyCell(sheet, value=value or "")
    # Keep client data as text, even when it begins with an Excel formula prefix.
    cell.data_type = "s"
    cell.number_format = "@"
    return cell


def build_credit_workbook(records) -> BytesIO:
    workbook = Workbook(write_only=True)
    sheet = workbook.create_sheet("Créditos")
    sheet.freeze_panes = "A2"
    for index, (_, _, _, width) in enumerate(EXPORT_COLUMNS, start=1):
        sheet.column_dimensions[get_column_letter(index)].width = width

    heading = []
    for label, _, _, _ in EXPORT_COLUMNS:
        cell = WriteOnlyCell(sheet, value=label)
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="6E4B2E")
        heading.append(cell)
    sheet.append(heading)

    count = 0
    for record in records.iterator(chunk_size=1000):
        values = []
        for _, field, kind, _ in EXPORT_COLUMNS:
            value = getattr(record, field)
            if kind == "text":
                cell = _text_cell(sheet, value)
            elif kind == "code":
                code = str(value) if value is not None else ""
                if code.isdecimal() and (code == "0" or not code.startswith("0")):
                    cell = WriteOnlyCell(sheet, value=int(code))
                else:
                    cell = _text_cell(sheet, code)
            else:
                if kind == "money" and value is not None:
                    value = value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
                cell = WriteOnlyCell(sheet, value=value)
                if kind == "money":
                    cell.number_format = '#,##0.00;[Red]-#,##0.00'
                elif kind == "average":
                    cell.number_format = "0.000000"
                elif kind == "date":
                    cell.number_format = "dd/mm/yyyy"
            values.append(cell)
        sheet.append(values)
        count += 1
    sheet.auto_filter.ref = f"A1:O{count + 1}"

    output = BytesIO()
    workbook.save(output)
    output.seek(0)
    return output
