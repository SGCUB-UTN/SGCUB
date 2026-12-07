import logging
from django.utils import timezone
from configuracion.models import ConfiguracionGeneral
from comunicaciones.mail_queue import day_end, enqueue_notification
from comunicaciones.models import TipoNotificacion
from .models import ESTADO_ADMINISTRATIVO_ACTIVO, Socio

logger = logging.getLogger(__name__)


def send_scheduled_birthday_greetings(today=None):
    """
    Tarea programada diaria (HU-22 / #78):
    Cruza la fecha actual con las fechas de nacimiento del padrón y despacha
    el mensaje de felicitación por email a los socios activos que cumplen años hoy.
    Registra obligatoriamente el resultado en Notificacion / EnvioNotificacion,
    asentando como fallida a aquellos socios que carezcan de contacto válido.
    """
    today = today or timezone.localdate()
    config = ConfiguracionGeneral.load()
    if not config.notificar_cumpleanos:
        logger.info("Saludos de cumpleaños desactivados en Configuración")
        return {"cumpleanieros": 0, "despachados": 0, "motivo": "notificar_cumpleanos desactivado"}

    club = config.club_nombre

    socios_cumple = list(
        Socio.objects.filter(
            estado_administrativo__nombre__iexact=ESTADO_ADMINISTRATIVO_ACTIVO,
            persona__fecha_nacimiento__month=today.month,
            persona__fecha_nacimiento__day=today.day,
        ).select_related("persona")
    )

    if not socios_cumple:
        logger.info("Saludos de cumpleaños: no hay socios de cumpleaños hoy (%s)", today)
        return {"cumpleanieros": 0, "despachados": 0, "fecha": today.isoformat()}

    plantilla = (config.mensaje_cumpleanos or "").strip()
    if not plantilla:
        plantilla = (
            "¡Hola {nombre}!\n\n"
            "Desde el {club} te enviamos nuestros saludos en este día tan especial. "
            "Esperamos que disfrutes de un muy feliz cumpleaños rodeado de tus seres queridos.\n\n"
            "¡Muchas gracias por ser parte de nuestra familia!\n\n"
            "Comisión Directiva"
        )

    from comunicaciones.models import EnvioNotificacion

    # Evitar saludos duplicados para socios que ya fueron saludados en el año actual
    ya_saludados = set(
        EnvioNotificacion.objects.filter(
            socio__in=socios_cumple,
            notificacion__titulo="¡Feliz Cumpleaños!",
            notificacion__fecha_creacion__year=today.year,
        ).values_list("socio_id", flat=True)
    )

    enviados = 0
    for socio in socios_cumple:
        if socio.pk in ya_saludados:
            continue

        nombre = socio.persona.nombre
        titulo = "¡Feliz Cumpleaños!"
        asunto = f"¡Feliz Cumpleaños te desea {club}!"

        contenido = plantilla.replace("{nombre}", nombre).replace("{club}", club)

        enqueue_notification(
            titulo=titulo,
            asunto=asunto,
            contenido=contenido,
            tipo=TipoNotificacion.CUMPLEANOS,
            socios=[socio],
            expira_en=day_end(today),
        )
        enviados += 1

    logger.info("Saludos de cumpleaños despachados para %d socios", enviados)
    return {"cumpleanieros": len(socios_cumple), "despachados": enviados, "fecha": today.isoformat()}

