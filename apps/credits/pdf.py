"""Build an on-demand PDF for one customer and all of its credit rows."""

from datetime import date
from decimal import Decimal, ROUND_HALF_UP
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import reportlab
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import HRFlowable, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from .export import EXPORT_COLUMNS


def _register_fonts():
    if "CreditVera" in pdfmetrics.getRegisteredFontNames():
        return
    fonts = Path(reportlab.__file__).parent / "fonts"
    pdfmetrics.registerFont(TTFont("CreditVera", str(fonts / "Vera.ttf")))
    pdfmetrics.registerFont(TTFont("CreditVeraBold", str(fonts / "VeraBd.ttf")))
    pdfmetrics.registerFontFamily("CreditVera", normal="CreditVera", bold="CreditVeraBold")


def _number(value: Decimal, places: int) -> str:
    rounded = value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)
    text = f"{rounded:,.{places}f}"
    return text.replace(",", "#").replace(".", ",").replace("#", ".")


def _value(record, field: str, kind: str) -> str:
    value = getattr(record, field)
    if value is None or value == "":
        return "-"
    if kind == "money":
        return f"R$ {_number(value, 2)}"
    if kind == "average":
        return f"{format(value.normalize(), 'f').replace('.', ',')} dias"
    if kind == "date" and isinstance(value, date):
        return value.strftime("%d/%m/%Y")
    return str(value)


def build_credit_pdf(record, associations) -> BytesIO:
    _register_fonts()
    output = BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=A4, rightMargin=36, leftMargin=36,
        topMargin=42, bottomMargin=42,
        title=f"Crédito do cliente {record.customer_code}",
        author="CRED-COBR",
    )
    normal = ParagraphStyle("CreditNormal", fontName="CreditVera", fontSize=8.5, leading=12, textColor=colors.HexColor("#1F1B17"))
    label = ParagraphStyle("CreditLabel", parent=normal, fontName="CreditVeraBold", textColor=colors.HexColor("#6E4B2E"))
    title = ParagraphStyle("CreditTitle", parent=normal, fontName="CreditVeraBold", fontSize=17, leading=22)
    section = ParagraphStyle("CreditSection", parent=normal, fontName="CreditVeraBold", fontSize=11, leading=16)
    footer = ParagraphStyle("CreditFooter", parent=normal, fontSize=7.5, alignment=TA_CENTER)

    story = [
        Paragraph("Relatório de créditos", title),
        Spacer(1, 5),
        Paragraph(f"Cliente: {escape(str(record.customer_name))} (código {escape(str(record.customer_code))})", normal),
        Paragraph(f"Posição local carregada em {timezone.localtime(record.snapshot.imported_at):%d/%m/%Y às %H:%M}", normal),
        Spacer(1, 10),
        HRFlowable(width="100%", thickness=1, color=colors.HexColor("#D9CFC4")),
    ]
    for index, item in enumerate([record, *associations]):
        if index:
            story.extend([
                PageBreak(),
                Paragraph(f"Cliente: {escape(str(record.customer_name))} (código {escape(str(record.customer_code))})", normal),
                HRFlowable(width="100%", thickness=1, color=colors.HexColor("#D9CFC4")),
            ])
        story.extend([
            Spacer(1, 12),
            Paragraph("Linha atual" if index == 0 else f"Outra associação {index}", section),
            Spacer(1, 5),
        ])
        rows = []
        for heading, field, kind, _ in EXPORT_COLUMNS:
            rows.append([
                Paragraph(escape(heading), label),
                Paragraph(escape(_value(item, field, kind)), normal),
            ])
        table = Table(rows, colWidths=[170, 353], hAlign="LEFT", repeatRows=0)
        table.setStyle(TableStyle([
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 8),
            ("RIGHTPADDING", (0, 0), (-1, -1), 8),
            ("TOPPADDING", (0, 0), (-1, -1), 5),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
            ("ROWBACKGROUNDS", (0, 0), (-1, -1), [colors.white, colors.HexColor("#F5F2ED")]),
            ("LINEBELOW", (0, -1), (-1, -1), 0.5, colors.HexColor("#D9CFC4")),
        ]))
        story.append(table)

    def draw_footer(canvas, doc):
        canvas.saveState()
        canvas.setFont("CreditVera", 7)
        canvas.setFillColor(colors.HexColor("#7A7067"))
        canvas.drawCentredString(A4[0] / 2, 25, f"CRED-COBR | Página {doc.page} | Consulta local")
        canvas.restoreState()

    document.build(story, onFirstPage=draw_footer, onLaterPages=draw_footer)
    output.seek(0)
    return output
