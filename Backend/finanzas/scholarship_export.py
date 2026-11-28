import csv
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
from .scholarship_report import MODE_LABELS, SCHEDULED

PAGE_SIZE = landscape(A4)
MARGIN = 15 * mm
LOGO_COLUMN = 30 * mm
MUTED = colors.HexColor("#5f6368")
COLUMN_SHARES = (0.24, 0.09, 0.20, 0.10, 0.17, 0.20)
CANCELLED_COLUMN_SHARES = (0.18, 0.07, 0.15, 0.08, 0.14, 0.16, 0.22)
CANCELLED = "Cancelada"
SHORT_MONTHS = ["Ene.", "Feb.", "Mar.", "Abr.", "May.", "Jun.", "Jul.", "Ago.", "Sep.", "Oct.", "Nov.", "Dic."]
INACTIVE_NOTE = " (de baja)"
BOM = "﻿".encode("utf-8")
CSV_HEADERS = [
    "Apellido", "Nombre", "DNI", "Tipo", "Categoría", "Estado del socio", "Descuento",
    "Bonificado en el mes", "Bonificado en el año", "Desde (período)", "Hasta (período)", "Motivo", "Autorizó", "Estado de la beca",
    "Último período aplicado", "Fecha de cancelación", "Canceló", "Motivo de cancelación",
]


def scholarship_filename(report, extension):
    return f"reporte-becados-{report['fecha']:%Y%m%d-%H%M}.{extension}"


def discount_text(row):
    return row["descuento"] or format_amount(row["monto"])


def period_text(period):
    year, month = period.split("-")
    return f"{SHORT_MONTHS[int(month) - 1]} {year}"


def period_range(row):
    start = period_text(row["periodo_desde"])
    if not row["periodo_hasta"]:
        return f"Desde {start}"
    if row["periodo_hasta"] == row["periodo_desde"]:
        return start
    return f"{start} a {period_text(row['periodo_hasta'])}"


def applied_range(row):
    last = row["ultimo_periodo_aplicado"]
    if not last:
        return "Sin aplicar"
    start = period_text(row["periodo_desde"])
    return start if last == row["periodo_desde"] else f"{start} a {period_text(last)}"


def validity_text(row):
    if row["estado"] == CANCELLED:
        return applied_range(row)
    text = period_range(row)
    return f"{text} (programada)" if row["estado"] == SCHEDULED else text


def csv_period(period):
    if not period:
        return ""
    year, month = period.split("-")
    return f"{month}/{year}"


def person_text(row):
    return f"{row['apellido']}, {row['nombre']}{'' if row['socio_activo'] else INACTIVE_NOTE}"


def filter_parts(report):
    parts = [f"Becas: {report['estado']}", report["alcance"]]
    if report["modalidad"] != MODE_LABELS["todas"]:
        parts.append(f"Modalidad: {report['modalidad']}")
    parts.append(f"Mes: {report['mes_label']}")
    return parts


def summary_text(report):
    year = report["mes"][:4]
    share = f"{report['porcentaje_padron']}%".replace(".", ",")
    return " · ".join([
        f"Becados activos: {report['becados_vigentes']} de {report['padron']} socios activos ({share})",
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


def format_date(value):
    return f"{value:%d/%m/%Y}" if value else ""


def cancellation_lines(row):
    by = f"Por {row['cancelado_por']}" if row["cancelado_por"] else ""
    return [line for line in (row["motivo_cancelacion"], by) if line]


def report_rows(rows, styles, with_cancellation):
    def cell(text):
        return Paragraph(escape(str(text or "—")), styles["Normal"])

    def cancellation_cell(row):
        lines = cancellation_lines(row)
        return Paragraph("<br/>".join(escape(line) for line in lines), styles["Normal"]) if lines else "—"

    return [
        [
            cell(person_text(row)),
            row["tipo"],
            cell(row["categoria_deportiva"]) if row["tipo"] == PLAYER_TYPE else "—",
            discount_text(row),
            cell(validity_text(row)),
            cell(row["motivo"]),
            *([cancellation_cell(row)] if with_cancellation else []),
        ]
        for row in rows
    ]


def total_text(rows):
    return "Total: 1 beca" if len(rows) == 1 else f"Total: {len(rows)} becas"


def render_scholarship_pdf(report):
    styles = getSampleStyleSheet()
    width = PAGE_SIZE[0] - 2 * MARGIN
    rows = report["filas"]
    with_cancellation = any(row["estado"] == CANCELLED for row in rows)
    headers = ["Socio / Jugador", "Tipo", "Categoría", "Descuento", "Aplicación" if with_cancellation else "Vigencia", "Motivo"]
    if with_cancellation:
        headers.append("Cancelación")
    shares = CANCELLED_COLUMN_SHARES if with_cancellation else COLUMN_SHARES

    story = [
        *header_block(report, styles, width),
        Spacer(1, 3 * mm),
        Paragraph(escape(summary_text(report)), styles["Normal"]),
        Spacer(1, 6 * mm),
    ]
    if rows:
        content = table([headers] + report_rows(rows, styles, with_cancellation), [width * share for share in shares])
        content.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("ALIGN", (3, 0), (3, -1), "RIGHT"),
        ]))
        story += [content, Spacer(1, 3 * mm), Paragraph(total_text(rows), styles["Normal"])]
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
            row["apellido"], row["nombre"], row["dni"], row["tipo"],
            row["categoria_deportiva"] if row["tipo"] == PLAYER_TYPE else "",
            "Activo" if row["socio_activo"] else "De baja",
            row["descuento"] or csv_amount(row["monto"]),
            csv_amount(row["bonificado_mes"]), csv_amount(row["bonificado_anio"]),
            csv_period(row["periodo_desde"]), csv_period(row["periodo_hasta"]),
            row["motivo"], row["autorizado_por"], row["estado"],
            csv_period(row["ultimo_periodo_aplicado"]), format_date(row["fecha_cancelacion"]), row["cancelado_por"], row["motivo_cancelacion"],
        ])
    return BOM + buffer.getvalue().encode("utf-8")
