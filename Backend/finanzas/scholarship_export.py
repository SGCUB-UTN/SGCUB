import csv
from decimal import Decimal
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from configuracion.services import club_name

from .delinquency import PLAYER_TYPE
from .pdf_utils import format_amount, table
from .receipts import get_club_logo_flowable
from .scholarship_report import MODE_LABELS

PAGE_SIZE = landscape(A4)
MARGIN = 15 * mm
LOGO_COLUMN = 30 * mm
MUTED = colors.HexColor("#5f6368")
COLUMN_SHARES = (0.18, 0.05, 0.07, 0.12, 0.09, 0.13, 0.13, 0.13, 0.10)
INACTIVE_NOTE = " (de baja)"
BOM = "﻿".encode("utf-8")
CSV_HEADERS = [
    "Apellido", "Nombre", "DNI", "N° de socio", "Tipo", "Categoría", "Estado del socio", "Descuento",
    "Bonificado en el mes", "Bonificado en el año", "Desde", "Hasta", "Motivo", "Autorizó", "Estado de la beca",
    "Motivo de cancelación",
]


def scholarship_filename(report, extension):
    return f"reporte-becados-{report['fecha']:%Y%m%d-%H%M}.{extension}"


def format_date(value):
    return f"{value:%d/%m/%Y}" if value else ""


def discount_text(row):
    return row["descuento"] or format_amount(row["monto"])


def validity_text(row):
    start = format_date(row["fecha_aplicacion"])
    return f"{start} – {format_date(row['fecha_fin'])}" if row["fecha_fin"] else f"Desde {start}"


def person_text(row):
    return f"{row['apellido']}, {row['nombre']}{'' if row['socio_activo'] else INACTIVE_NOTE}"


def filter_parts(report):
    parts = [f"Estado: {report['estado']}", report["alcance"]]
    if report["modalidad"] != MODE_LABELS["todas"]:
        parts.append(f"Modalidad: {report['modalidad']}")
    parts.append(f"Mes: {report['mes_label']}")
    return parts


def summary_text(report):
    year = report["mes"][:4]
    share = f"{report['porcentaje_padron']}%".replace(".", ",")
    return " · ".join([
        f"Becados vigentes: {report['becados_vigentes']} de {report['padron']} socios activos ({share})",
        f"Bonificado en {report['mes_label'].lower()}: {format_amount(report['bonificado_mes'])}",
        f"Bonificado en {year}: {format_amount(report['bonificado_anio'])}",
    ])


def header_block(report, styles, width):
    club_style = ParagraphStyle("Club", parent=styles["Normal"], textColor=MUTED)
    title_style = ParagraphStyle("Titulo", parent=styles["Title"], alignment=0, spaceBefore=0, spaceAfter=2)
    meta_style = ParagraphStyle("Meta", parent=styles["Normal"], textColor=MUTED)
    meta = [f"Generado el {report['fecha']:%d/%m/%Y %H:%M}", *filter_parts(report)]
    text = [
        Paragraph(escape(club_name()), club_style),
        Paragraph("Reporte de becados", title_style),
        Paragraph(escape(" · ".join(meta)), meta_style),
    ]
    logo = get_club_logo_flowable(max_width=24 * mm, max_height=24 * mm)
    if logo is None:
        return text
    block = Table([[logo, text]], colWidths=[LOGO_COLUMN, width - LOGO_COLUMN], hAlign="LEFT")
    block.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return [block]


def report_rows(rows, styles):
    def cell(text):
        return Paragraph(escape(str(text or "—")), styles["Normal"])

    return [
        [
            cell(person_text(row)),
            str(row["numero_socio"] or "—"),
            row["tipo"],
            cell(row["categoria_deportiva"]) if row["tipo"] == PLAYER_TYPE else "—",
            discount_text(row),
            format_amount(row["bonificado_mes"]),
            cell(validity_text(row)),
            cell(row["motivo"]),
            row["estado"],
        ]
        for row in rows
    ]


def total_row(rows):
    total = sum((row["bonificado_mes"] for row in rows), Decimal("0.00"))
    label = "1 beca" if len(rows) == 1 else f"{len(rows)} becas"
    return [f"Total: {label}", "", "", "", "", format_amount(total), "", "", ""]


def render_scholarship_pdf(report):
    styles = getSampleStyleSheet()
    width = PAGE_SIZE[0] - 2 * MARGIN
    rows = report["filas"]
    headers = ["Socio / Jugador", "N°", "Tipo", "Categoría", "Descuento", "Bonificado del mes", "Vigencia", "Motivo", "Estado"]

    story = [
        *header_block(report, styles, width),
        Spacer(1, 3 * mm),
        Paragraph(escape(summary_text(report)), styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    if rows:
        content = table(
            [headers] + report_rows(rows, styles) + [total_row(rows)],
            [width * share for share in COLUMN_SHARES],
            total_row=True,
        )
        content.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("ALIGN", (4, 0), (5, -1), "RIGHT"),
            ("SPAN", (0, -1), (4, -1)),
        ]))
        story.append(content)
    else:
        story.append(Paragraph("No hay becas para los filtros seleccionados.", styles["Normal"]))

    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title="Reporte de becados",
        author=club_name(),
        pageCompression=0,
    ).build(story)
    return buffer.getvalue()


def csv_amount(value):
    return "" if value is None else f"{value:.2f}".replace(".", ",")


def render_scholarship_csv(report):
    buffer = StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(CSV_HEADERS)
    for row in report["filas"]:
        writer.writerow([
            row["apellido"], row["nombre"], row["dni"], row["numero_socio"] or "", row["tipo"],
            row["categoria_deportiva"] if row["tipo"] == PLAYER_TYPE else "",
            "Activo" if row["socio_activo"] else "De baja",
            row["descuento"] or csv_amount(row["monto"]),
            csv_amount(row["bonificado_mes"]), csv_amount(row["bonificado_anio"]),
            format_date(row["fecha_aplicacion"]), format_date(row["fecha_fin"]),
            row["motivo"], row["autorizado_por"], row["estado"], row["motivo_cancelacion"],
        ])
    return BOM + buffer.getvalue().encode("utf-8")
