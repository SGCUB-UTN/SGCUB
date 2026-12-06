import csv
from io import BytesIO, StringIO
from xml.sax.saxutils import escape

from django.contrib.auth import get_user_model
from django.utils import timezone
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, TableStyle

from configuracion.services import club_name
from finanzas.pdf_header import report_header
from finanzas.pdf_utils import format_amount, table
from padron.models import Socio

from .catalog import is_automatic
from .models import AccionAuditoriaChoices, ModuloAuditoriaChoices
from .services import display_name

PAGE_SIZE = landscape(A4)
MARGIN = 15 * mm
COLUMN_SHARES = (0.12, 0.15, 0.31, 0.15, 0.17, 0.10)
BOM = "﻿".encode("utf-8")
TITLE = "Auditoría"
AUTOMATIC = "Automático (sistema)"
CSV_HEADERS = [
    "Fecha", "Hora", "Módulo", "Acción", "Descripción", "Motivo", "Registró", "Autorizó",
    "Socio N°", "Socio", "DNI", "Monto", "Transacción", "Cambios automáticos", "Automática",
]


def audit_filename(generated_at, extension):
    return f"auditoria-{generated_at:%Y%m%d-%H%M}.{extension}"


def local(moment):
    return timezone.localtime(moment)


def registered_by(event):
    if event.usuario_id:
        return display_name(event.usuario)
    return AUTOMATIC if is_automatic(event) else ""


def authorized_by(event):
    return display_name(event.autorizante) if event.autorizante_id else event.autorizante_nombre


def socio_name(socio):
    return f"{socio.persona.nombre} {socio.persona.apellido}" if socio else ""


def user_name(user_id):
    user = get_user_model().objects.filter(pk=user_id).first()
    return display_name(user) if user else ""


def filter_parts(params):
    since, until = params.get("desde"), params.get("hasta")
    period = "Todo el historial"
    if since and until:
        period = f"Del {since:%d/%m/%Y} al {until:%d/%m/%Y}"
    elif since:
        period = f"Desde el {since:%d/%m/%Y}"
    elif until:
        period = f"Hasta el {until:%d/%m/%Y}"
    parts = [period]
    if params.get("modulo"):
        parts.append(f"Módulo: {ModuloAuditoriaChoices(params['modulo']).label}")
    if params.get("acciones"):
        parts.append(f"Acción: {', '.join(AccionAuditoriaChoices(action).label for action in params['acciones'])}")
    if params.get("usuario"):
        parts.append(f"Registró: {user_name(params['usuario'])}")
    if params.get("autorizante"):
        parts.append(f"Autorizó: {user_name(params['autorizante'])}")
    if params.get("socio_id"):
        socio = Socio.objects.select_related("persona").filter(pk=params["socio_id"]).first()
        if socio:
            parts.append(f"Socio: {socio_name(socio)}")
    if params.get("q"):
        parts.append(f"Búsqueda: «{params['q']}»")
    if params.get("automaticas"):
        parts.append("Incluye acciones automáticas")
    return parts


def total_text(events):
    return "Total: 1 acción" if len(events) == 1 else f"Total: {len(events)} acciones"


def report_rows(events, styles):
    def cell(text):
        return Paragraph(escape(str(text or "—")), styles["Normal"])

    def lines(*texts):
        content = [escape(text) for text in texts if text]
        return Paragraph("<br/>".join(content), styles["Normal"]) if content else "—"

    rows = []
    for event in events:
        consequences = event.consecuencias_count
        reason = f"Motivo: {event.motivo}" if event.motivo else ""
        followups = f"Generó {consequences} cambio{'s' if consequences != 1 else ''} automático{'s' if consequences != 1 else ''}" if consequences else ""
        authorizer = authorized_by(event)
        rows.append([
            f"{local(event.fecha):%d/%m/%Y %H:%M}",
            cell(event.get_accion_display()),
            lines(event.descripcion, reason, followups),
            lines(socio_name(event.socio), f"N° {event.socio.numero_socio}" if event.socio else ""),
            lines(
                f"Registró: {registered_by(event)}" if registered_by(event) else "",
                f"Autorizó: {authorizer}" if authorizer else "",
            ),
            format_amount(event.monto) if event.monto is not None else "—",
        ])
    return rows


def render_audit_pdf(events, params, generated_at):
    styles = getSampleStyleSheet()
    width = PAGE_SIZE[0] - 2 * MARGIN
    meta = " · ".join([f"Generado el {local(generated_at):%d/%m/%Y %H:%M}", *filter_parts(params)])
    story = [*report_header(TITLE, [meta], width), Spacer(1, 6 * mm)]
    if events:
        headers = ["Fecha y hora", "Acción", "Detalle", "Socio", "Quién", "Monto"]
        content = table([headers] + report_rows(events, styles), [width * share for share in COLUMN_SHARES])
        content.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "LEFT"),
            ("ALIGN", (5, 0), (5, -1), "RIGHT"),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ]))
        story += [content, Spacer(1, 3 * mm), Paragraph(total_text(events), styles["Normal"])]
    else:
        story.append(Paragraph("No hay acciones registradas con estos filtros.", styles["Normal"]))

    buffer = BytesIO()
    SimpleDocTemplate(
        buffer,
        pagesize=PAGE_SIZE,
        leftMargin=MARGIN,
        rightMargin=MARGIN,
        topMargin=MARGIN,
        bottomMargin=MARGIN,
        title=TITLE,
        author=club_name(),
        pageCompression=0,
    ).build(story)
    return buffer.getvalue()


def csv_amount(value):
    return "" if value is None else f"{value:.2f}".replace(".", ",")


def render_audit_csv(events, params, generated_at):
    buffer = StringIO()
    writer = csv.writer(buffer, delimiter=";")
    writer.writerow(CSV_HEADERS)
    for event in events:
        moment = local(event.fecha)
        writer.writerow([
            f"{moment:%d/%m/%Y}", f"{moment:%H:%M}",
            event.get_modulo_display(), event.get_accion_display(), event.descripcion, event.motivo,
            registered_by(event), authorized_by(event),
            event.socio.numero_socio if event.socio else "", socio_name(event.socio),
            event.socio.persona.dni if event.socio else "",
            csv_amount(event.monto), event.entidad_etiqueta, event.consecuencias_count,
            "Sí" if is_automatic(event) else "No",
        ])
    return BOM + buffer.getvalue().encode("utf-8")
