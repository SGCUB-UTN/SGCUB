import logging
import smtplib
import time
from contextlib import contextmanager
from datetime import datetime, timedelta
from datetime import time as day_time

from django.conf import settings
from django.core.mail import get_connection
from django.db import connection as db_connection
from django.db import transaction
from django.db.models import Count, Q
from django.utils import timezone

from auditoria.services import display_name
from configuracion.models import ConfiguracionGeneral

from .models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoDespachoMail,
    EstadoNotificacion,
    Notificacion,
    OrigenNotificacion,
    PrioridadEnvio,
    TipoNotificacion,
)
from .services import build_email_message, obtener_contacto_socio, personalize, socio_variables

logger = logging.getLogger(__name__)

DISPATCH_TASK = "comunicaciones.tasks.dispatch_mail_queue"
DISPATCH_LOCK_KEY = 731_042_026
BATCH_SIZE = 30
MAX_ATTEMPTS = 5
MAX_CONSECUTIVE_ERRORS = 3
RETRY_DELAY = timedelta(minutes=5)
QUOTA_PAUSE = timedelta(hours=1)
AUTH_PAUSE = timedelta(hours=1)
SENDING_WINDOW = timedelta(hours=24)
QUOTA_MARKERS = ("5.4.5", "4.7.28", "sending limit", "sending quota")

CUOTA_TYPES = {
    TipoNotificacion.GENERACION_CUOTA,
    TipoNotificacion.RECORDATORIO_VENCIMIENTO,
    TipoNotificacion.CUOTA_VENCIDA,
    TipoNotificacion.MODIFICACION_CUOTA,
}

AUTH_ERROR = "auth"
QUOTA_ERROR = "quota"
TRANSIENT_ERROR = "transient"
PERMANENT_ERROR = "permanent"


def day_start(day):
    return timezone.make_aware(datetime.combine(day, day_time.min))


def day_end(day):
    return day_start(day + timedelta(days=1))


def sent_mails(now=None):
    now = now or timezone.now()
    return EnvioNotificacion.objects.filter(
        canal=CanalNotificacion.MAIL,
        estado=EstadoNotificacion.ENVIADA,
        fecha_envio__gte=now - SENDING_WINDOW,
    ).count()


def quota_status(now=None):
    configuration = ConfiguracionGeneral.load()
    limit = configuration.email_limite_diario
    reserve = min(configuration.email_reserva_critica, limit)
    used = sent_mails(now)
    return {
        "limite_total": limit,
        "reserva_critica": reserve,
        "enviados_24h": used,
        "cupo_general_disponible": max(0, limit - reserve - used),
        "cupo_critico_disponible": max(0, limit - used),
    }


def queued_mails():
    return EnvioNotificacion.objects.filter(canal=CanalNotificacion.MAIL, estado=EstadoNotificacion.PROGRAMADA)


def due_mails(now=None):
    now = now or timezone.now()
    return queued_mails().filter(Q(proximo_intento__isnull=True) | Q(proximo_intento__lte=now))


def queue_summary(now=None):
    now = now or timezone.now()
    counts = dict(queued_mails().values_list("prioridad").annotate(total=Count("pk")))
    state = EstadoDespachoMail.load()
    paused = bool(state.pausado_hasta and state.pausado_hasta > now)
    return {
        **quota_status(now),
        "pendientes_en_cola": sum(counts.values()),
        "pendientes_por_prioridad": {
            priority.name.lower(): counts.get(priority.value, 0) for priority in PrioridadEnvio
        },
        "pausado_hasta": state.pausado_hasta if paused else None,
        "motivo_pausa": state.motivo_pausa if paused else "",
    }


def refresh_notification_state(notificacion_id):
    states = set(EnvioNotificacion.objects.filter(notificacion_id=notificacion_id).values_list("estado", flat=True))
    if not states or EstadoNotificacion.ENVIADA in states and EstadoNotificacion.PROGRAMADA not in states:
        state = EstadoNotificacion.ENVIADA
    elif EstadoNotificacion.PROGRAMADA in states:
        state = EstadoNotificacion.PROGRAMADA
    elif EstadoNotificacion.FALLIDA in states:
        state = EstadoNotificacion.FALLIDA
    else:
        state = EstadoNotificacion.CANCELADA
    Notificacion.objects.filter(pk=notificacion_id).exclude(estado=state).update(estado=state)
    return state


def queue_mail(notificacion, socio=None, destinatario="", prioridad=PrioridadEnvio.ALTA, **extra):
    envio = EnvioNotificacion(
        notificacion=notificacion,
        socio=socio,
        destinatario=destinatario,
        canal=CanalNotificacion.MAIL,
        estado=EstadoNotificacion.PROGRAMADA,
        prioridad=prioridad,
        **extra,
    )
    address, error = mail_recipient(envio)
    if not address:
        envio.estado = EstadoNotificacion.FALLIDA
        envio.detalle_fallo = error
    envio.save()
    return envio


def enqueue_notification(
    titulo,
    asunto,
    contenido,
    tipo,
    socios=(),
    destinatarios=(),
    prioridad=PrioridadEnvio.ALTA,
    cuota=None,
    comprobante=None,
    expira_en=None,
):
    notificacion = Notificacion.objects.create(
        titulo=titulo,
        asunto=asunto,
        contenido=contenido,
        estado=EstadoNotificacion.PROGRAMADA,
        origen=OrigenNotificacion.AUTOMATICA,
        tipo=tipo,
    )
    extra = {"cuota": cuota, "comprobante": comprobante, "expira_en": expira_en}
    for socio in socios:
        queue_mail(notificacion, socio=socio, prioridad=prioridad, **extra)
    for address in destinatarios:
        queue_mail(notificacion, destinatario=address, prioridad=prioridad, **extra)
    notificacion.estado = refresh_notification_state(notificacion.pk)
    request_mail_dispatch()
    return notificacion


def queue_manual_notification(notificacion):
    now = timezone.now()
    for envio in notificacion.envios.select_related("socio__persona"):
        if envio.canal == CanalNotificacion.WHATSAPP:
            if not (envio.socio.persona.telefono or "").strip():
                envio.estado = EstadoNotificacion.FALLIDA
                envio.detalle_fallo = "El socio no posee número de teléfono registrado"
            elif envio.estado == EstadoNotificacion.ENVIADA and envio.fecha_envio is None:
                envio.fecha_envio = now
            envio.save(update_fields=["estado", "detalle_fallo", "fecha_envio"])
            continue
        address, error = mail_recipient(envio)
        envio.prioridad = PrioridadEnvio.ALTA
        envio.estado = EstadoNotificacion.PROGRAMADA if address else EstadoNotificacion.FALLIDA
        envio.detalle_fallo = "" if address else error
        envio.save(update_fields=["prioridad", "estado", "detalle_fallo"])
    Notificacion.objects.filter(pk=notificacion.pk).update(tipo=TipoNotificacion.MANUAL)
    refresh_notification_state(notificacion.pk)
    request_mail_dispatch()


def start_dispatch():
    from django_q.tasks import async_task

    try:
        async_task(DISPATCH_TASK, save=False)
    except Exception:
        logger.exception("No se pudo encolar el despacho de mails")


def request_mail_dispatch():
    connection = transaction.get_connection()
    if connection.in_atomic_block and any(callback is start_dispatch for _, callback, _ in connection.run_on_commit):
        return
    transaction.on_commit(start_dispatch)


def mail_recipient(envio):
    if envio.destinatario:
        return envio.destinatario, None
    if envio.socio_id is None:
        return None, "El envío no tiene destinatario"
    email, _, error = obtener_contacto_socio(envio.socio)
    if email and "@" in email:
        return email, None
    return None, error or "Formato de dirección de correo electrónico inválido"


def cuota_is_paid(cuota):
    from finanzas.services import pending_amounts

    return pending_amounts([cuota]).get(cuota.pk, 0) <= 0


def cancellation_reason(envio, now):
    from finanzas.models import EstadoComprobanteChoices

    if envio.expira_en and envio.expira_en <= now:
        return "Venció el plazo para enviarlo"
    tipo = envio.notificacion.tipo
    if tipo in CUOTA_TYPES:
        if envio.cuota_id is None:
            return "La cuota ya no existe"
        if cuota_is_paid(envio.cuota):
            return "La cuota ya está paga"
    if tipo == TipoNotificacion.COMPROBANTE_PAGO:
        if envio.comprobante_id is None or envio.comprobante.estado != EstadoComprobanteChoices.VIGENTE:
            return "El comprobante fue anulado"
    return None


def mail_attachments(envio):
    if envio.comprobante_id is None:
        return []
    from finanzas.receipts import receipt_filename, render_receipt_pdf

    return [(receipt_filename(envio.comprobante), render_receipt_pdf(envio.comprobante), "application/pdf")]


def smtp_error_text(exc):
    if isinstance(exc, smtplib.SMTPRecipientsRefused):
        code, message = next(iter(exc.recipients.values()), (550, b""))
    elif isinstance(exc, smtplib.SMTPResponseException):
        code, message = exc.smtp_code, exc.smtp_error
    else:
        return None, str(exc)
    if isinstance(message, bytes):
        message = message.decode("utf-8", errors="replace")
    return code, f"{code} {message}"


def classify_error(exc):
    if isinstance(exc, smtplib.SMTPAuthenticationError):
        return AUTH_ERROR
    if isinstance(exc, (smtplib.SMTPServerDisconnected, smtplib.SMTPConnectError)):
        return TRANSIENT_ERROR
    code, text = smtp_error_text(exc)
    if code is None:
        is_network_error = isinstance(exc, OSError) and not isinstance(exc, smtplib.SMTPException)
        return TRANSIENT_ERROR if is_network_error else PERMANENT_ERROR
    if any(marker in text.lower() for marker in QUOTA_MARKERS):
        return QUOTA_ERROR
    return TRANSIENT_ERROR if code < 500 else PERMANENT_ERROR


def error_detail(exc):
    return smtp_error_text(exc)[1][:500] or exc.__class__.__name__


def update_queued(envio, **fields):
    EnvioNotificacion.objects.filter(pk=envio.pk, estado=EstadoNotificacion.PROGRAMADA).update(**fields)
    refresh_notification_state(envio.notificacion_id)


def mark_sent(envio, now):
    update_queued(
        envio,
        estado=EstadoNotificacion.ENVIADA,
        fecha_envio=now,
        detalle_fallo="",
        intentos=envio.intentos + 1,
        proximo_intento=None,
    )


def mark_failed(envio, detail):
    update_queued(envio, estado=EstadoNotificacion.FALLIDA, detalle_fallo=detail[:500])


def mark_cancelled(envio, reason):
    update_queued(envio, estado=EstadoNotificacion.CANCELADA, detalle_fallo=reason)


def cancel_queued(notificacion_id, user=None, envio_ids=None):
    queued = EnvioNotificacion.objects.filter(notificacion_id=notificacion_id, estado=EstadoNotificacion.PROGRAMADA)
    if envio_ids is not None:
        queued = queued.filter(pk__in=envio_ids)
    name = display_name(user) if getattr(user, "is_authenticated", False) else ""
    reason = f"Cancelado por {name}" if name else "Cancelado antes de enviarse"
    cancelled = queued.update(estado=EstadoNotificacion.CANCELADA, detalle_fallo=reason, proximo_intento=None)
    if cancelled:
        refresh_notification_state(notificacion_id)
    return cancelled


def still_queued(envio):
    return EnvioNotificacion.objects.filter(pk=envio.pk, estado=EstadoNotificacion.PROGRAMADA).exists()


def schedule_retry(envio, detail, now):
    attempts = envio.intentos + 1
    if attempts >= MAX_ATTEMPTS:
        update_queued(
            envio,
            estado=EstadoNotificacion.FALLIDA,
            intentos=attempts,
            detalle_fallo=f"Falló después de {attempts} intentos: {detail}"[:500],
        )
        return
    EnvioNotificacion.objects.filter(pk=envio.pk).update(
        intentos=attempts,
        proximo_intento=now + RETRY_DELAY * 2 ** (attempts - 1),
        detalle_fallo=detail[:500],
    )


def pause_dispatch(duration, reason):
    state = EstadoDespachoMail.load()
    state.pausado_hasta = timezone.now() + duration
    state.motivo_pausa = reason
    state.save(update_fields=["pausado_hasta", "motivo_pausa"])
    logger.warning("Despacho de mails pausado: %s", reason)


@contextmanager
def dispatch_lock():
    if db_connection.vendor != "postgresql":
        yield True
        return
    with db_connection.cursor() as cursor:
        cursor.execute("SELECT pg_try_advisory_lock(%s)", [DISPATCH_LOCK_KEY])
        acquired = cursor.fetchone()[0]
    try:
        yield acquired
    finally:
        if acquired:
            with db_connection.cursor() as cursor:
                cursor.execute("SELECT pg_advisory_unlock(%s)", [DISPATCH_LOCK_KEY])


def close_quietly(connection):
    if connection is None:
        return
    try:
        connection.close()
    except Exception:
        logger.warning("No se pudo cerrar la conexión SMTP", exc_info=True)


def dispatch_batch():
    now = timezone.now()
    result = {"enviados": 0, "cancelados": 0, "fallidos": 0, "reintentos": 0, "continuar": False, "motivo": ""}
    state = EstadoDespachoMail.load()
    if state.pausado_hasta and state.pausado_hasta > now:
        result["motivo"] = f"Despacho pausado: {state.motivo_pausa}"
        return result

    quota = quota_status(now)
    general_room = quota["cupo_general_disponible"]
    critical_room = quota["cupo_critico_disponible"]
    candidates = list(
        due_mails(now)
        .select_related("notificacion", "socio__persona", "cuota__movimiento", "comprobante")
        .order_by("prioridad", "pk")[:BATCH_SIZE]
    )
    interval = getattr(settings, "EMAIL_SEND_INTERVAL", 1.0)
    connection = None
    consecutive_errors = 0
    stopped = False
    try:
        for envio in candidates:
            room = critical_room if envio.prioridad == PrioridadEnvio.CRITICA else general_room
            if room <= 0:
                result["motivo"] = "Se alcanzó el límite de emails de las últimas 24 horas"
                stopped = True
                break

            if not still_queued(envio):
                continue

            reason = cancellation_reason(envio, now)
            if reason:
                mark_cancelled(envio, reason)
                result["cancelados"] += 1
                continue

            address, error = mail_recipient(envio)
            if not address:
                mark_failed(envio, error)
                result["fallidos"] += 1
                continue

            try:
                if connection is None:
                    connection = get_connection(fail_silently=False)
                    connection.open()
                notificacion = envio.notificacion
                values = socio_variables(envio.socio)
                build_email_message(
                    address,
                    personalize(notificacion.asunto or notificacion.titulo, values),
                    personalize(notificacion.contenido, values),
                    mail_attachments(envio),
                    connection,
                ).send(fail_silently=False)
            except Exception as exc:
                kind = classify_error(exc)
                detail = error_detail(exc)
                logger.warning("Fallo al enviar el mail %s a %s (%s): %s", envio.pk, address, kind, detail)
                if kind == AUTH_ERROR:
                    pause_dispatch(AUTH_PAUSE, "Gmail rechazó el usuario o la contraseña de aplicación")
                    result["motivo"] = "Gmail rechazó las credenciales"
                    stopped = True
                    break
                if kind == QUOTA_ERROR:
                    pause_dispatch(QUOTA_PAUSE, f"Gmail informó que se alcanzó el límite de envíos ({detail})")
                    result["motivo"] = "Gmail informó que se alcanzó el límite de envíos"
                    stopped = True
                    break
                if kind == TRANSIENT_ERROR:
                    schedule_retry(envio, detail, now)
                    result["reintentos"] += 1
                    close_quietly(connection)
                    connection = None
                    consecutive_errors += 1
                    if consecutive_errors >= MAX_CONSECUTIVE_ERRORS:
                        result["motivo"] = "Demasiados errores seguidos del servidor de email"
                        stopped = True
                        break
                    continue
                mark_failed(envio, detail)
                result["fallidos"] += 1
                continue

            now = timezone.now()
            mark_sent(envio, now)
            result["enviados"] += 1
            general_room -= 1
            critical_room -= 1
            consecutive_errors = 0
            if interval:
                time.sleep(interval)
    finally:
        close_quietly(connection)

    result["continuar"] = not stopped and len(candidates) == BATCH_SIZE
    return result


def dispatch_mail_queue():
    with dispatch_lock() as acquired:
        if not acquired:
            return {"enviados": 0, "motivo": "Hay otro despacho en curso"}
        result = dispatch_batch()
    if result.pop("continuar"):
        request_mail_dispatch()
    result["pendientes"] = queued_mails().count()
    return result
