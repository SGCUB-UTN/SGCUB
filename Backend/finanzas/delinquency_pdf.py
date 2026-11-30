from decimal import Decimal
from io import BytesIO
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, TableStyle

from configuracion.services import club_name

from .pdf_header import report_header
from .pdf_utils import format_amount, table

PAGE_SIZE = landscape(A4)
MARGIN = 15 * mm
COLUMN_SHARES = (0.24, 0.09, 0.08, 0.18, 0.13, 0.14, 0.14)
PERIOD_COLUMN_SHARES = (0.21, 0.08, 0.07, 0.17, 0.11, 0.12, 0.12, 0.12)
HEADERS = ["Socio / Jugador", "DNI", "Tipo", "Categoría", "Cuotas adeudadas", "Recargos por mora", "Monto deuda"]


def headers_for(report):
    if not report.get("periodo_corto"):
        return HEADERS
    return [*HEADERS, f"Deuda de {report['periodo_corto']}"]


def delinquency_filename(report):
    return f"reporte-morosidad-{report['fecha']:%Y%m%d-%H%M}.pdf"


def report_rows(rows, styles, with_period=False):
    def cell(text):
        return Paragraph(escape(str(text or "—")), styles["Normal"])

    return [
        [
            cell(f"{row['apellido']}, {row['nombre']}{'' if row.get('socio_activo', True) else ' (de baja)'}"),
            row["dni"],
            row["tipo"],
            cell(row["categorias"]) if row["tipo"] == "Jugador" else "—",
            str(row["cuotas_vencidas"]),
            format_amount(row["recargos"]),
            format_amount(row["monto_adeudado"]),
            *([format_amount(row["monto_periodo"])] if with_period else []),
        ]
        for row in rows
    ]


def total_row(rows, with_period=False):
    total_debt = sum((row["monto_adeudado"] for row in rows), Decimal("0.00"))
    total_cuotas = sum(row["cuotas_vencidas"] for row in rows)
    total_fees = sum((row["recargos"] for row in rows), Decimal("0.00"))
    total = [f"Total: {len(rows)} morosos", "", "", "", str(total_cuotas), format_amount(total_fees), format_amount(total_debt)]
    if with_period:
        total.append(format_amount(sum((row["monto_periodo"] for row in rows), Decimal("0.00"))))
    return total


def summary_text(report):
    monto_total = report.get("monto_total", Decimal("0.00"))
    padron = report.get("padron", len(report.get("filas", [])))
    porcentaje = report.get("porcentaje_morosidad", Decimal("0.00"))
    categorias = report.get("categorias_afectadas", [])
    parts = [f"Deuda de {report['periodo_corto']}: {format_amount(report['monto_periodo'])}"] if report.get("periodo_corto") else []
    parts += [
        f"Deuda total de estos socios: {format_amount(monto_total)}" if report.get("periodo_corto") else f"Monto total adeudado: {format_amount(monto_total)}",
        f"Morosos: {report.get('morosos_activos', len(report.get('filas', [])))} de {padron} socios activos",
        f"Morosidad: {porcentaje}%".replace(".", ","),
    ]
    if report.get("morosos_de_baja"):
        parts.append(f"Socios de baja con deuda: {report['morosos_de_baja']}")
    if categorias:
        category = categorias[0]
        parts.append(f"Categoría más afectada: {category['nombre']} ({format_amount(category['monto'])})")
    return " · ".join(parts)


def render_delinquency_pdf(report):
    styles = getSampleStyleSheet()
    subtitle = ParagraphStyle("Subtitulo", parent=styles["Normal"], textColor=colors.HexColor("#5f6368"))

    width = PAGE_SIZE[0] - 2 * MARGIN
    rows = report["filas"]
    tipo = report.get("tipo", "Socios y jugadores")
    periodo = report.get("periodo", "Todos los períodos")
    header_parts = [
        f"Generado el {report['fecha']:%d/%m/%Y %H:%M}",
        f"Tipo: {tipo}",
    ]
    if report.get("alcance_codigo") != "activos":
        header_parts.append(f"Alcance: {report['alcance']}")
    header_parts.append(f"Período: {periodo}")
    if report.get("incluye_bajas"):
        header_parts.append("Incluye socios de baja")

    story = [
        *report_header("Reporte de morosidad", [" · ".join(header_parts)], width),
        Spacer(1, 3 * mm),
        Paragraph(escape(summary_text(report)), styles["Normal"]),
        Spacer(1, 6 * mm),
    ]

    if rows:
        with_period = bool(report.get("periodo_corto"))
        content = table(
            [headers_for(report)] + report_rows(rows, styles, with_period) + [total_row(rows, with_period)],
            [width * share for share in (PERIOD_COLUMN_SHARES if with_period else COLUMN_SHARES)],
            total_row=True,
            right_aligned_from=4,
        )
        content.setStyle(TableStyle([("SPAN", (0, -1), (3, -1))]))
        story.append(content)
    else:
        story.append(Paragraph("No hay socios con deuda vencida para los filtros seleccionados.", styles["Normal"]))

    if report["sin_cuenta"]:
        story += [
            Spacer(1, 4 * mm),
            Paragraph(f"{report['sin_cuenta']} socio(s) del alcance no tienen cuenta corriente y no se incluyeron.", subtitle),
        ]

    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title="Reporte de morosidad",
        author=club_name(),
        pageCompression=0,
    ).build(story)
    return buffer.getvalue()
