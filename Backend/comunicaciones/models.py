from django.conf import settings
from django.db import models


class CanalNotificacion(models.TextChoices):
    WHATSAPP = "WHATSAPP", "WhatsApp"
    MAIL = "MAIL", "mail"


class EstadoNotificacion(models.TextChoices):
    ENVIADA = "ENVIADA", "Enviada"
    PROGRAMADA = "PROGRAMADA", "Programada"
    FALLIDA = "FALLIDA", "Fallida"
    CANCELADA = "CANCELADA", "Cancelada"
    #RECIBIDO = "RECIBIDO", "Recibido"
    #LEIDO = "LEIDO", "Leido"


class OrigenNotificacion(models.TextChoices):
    MANUAL = "MANUAL", "Manual"
    AUTOMATICA = "AUTOMATICA", "Automática"


class PrioridadEnvio(models.IntegerChoices):
    CRITICA = 0, "Crítica"
    ALTA = 1, "Alta"
    MASIVA = 2, "Masiva"


class TipoNotificacion(models.TextChoices):
    MANUAL = "MANUAL", "Manual"
    GENERACION_CUOTA = "GENERACION_CUOTA", "Generación de cuota"
    RECORDATORIO_VENCIMIENTO = "RECORDATORIO_VENCIMIENTO", "Recordatorio de vencimiento"
    CUOTA_VENCIDA = "CUOTA_VENCIDA", "Cuota vencida"
    MODIFICACION_CUOTA = "MODIFICACION_CUOTA", "Modificación de cuota"
    COMPROBANTE_PAGO = "COMPROBANTE_PAGO", "Comprobante de pago"
    CUMPLEANOS = "CUMPLEANOS", "Cumpleaños"
    DOCUMENTACION = "DOCUMENTACION", "Vencimiento de documentación"


class Notificacion(models.Model):
    titulo = models.CharField(max_length=150)
    asunto = models.CharField(max_length=150, blank=True, null=True)
    contenido = models.TextField()
    estado = models.CharField(
        max_length=20,
        choices=EstadoNotificacion.choices,
        default=EstadoNotificacion.ENVIADA,
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="notificaciones_creadas",
    )
    origen = models.CharField(
        max_length=20,
        choices=OrigenNotificacion.choices,
        default=OrigenNotificacion.MANUAL,
    )
    tipo = models.CharField(max_length=30, choices=TipoNotificacion.choices, blank=True)
    fecha_creacion = models.DateTimeField(auto_now_add=True)


class EnvioNotificacion(models.Model):
    socio = models.ForeignKey(
        "padron.Socio",
        related_name="envios_notificacion",
        on_delete=models.CASCADE,
        null=True,
        blank=True,
    )
    destinatario = models.EmailField(blank=True)
    notificacion = models.ForeignKey(Notificacion, related_name='envios', on_delete=models.CASCADE)
    canal = models.CharField(
        max_length=20,
        choices=CanalNotificacion.choices,
        default=CanalNotificacion.WHATSAPP,
    )
    estado = models.CharField(
        max_length=20,
        choices=EstadoNotificacion.choices,
        default=EstadoNotificacion.ENVIADA,
    )
    detalle_fallo = models.TextField(blank=True, null=True)
    fecha_envio = models.DateTimeField(null=True, blank=True, db_index=True)
    prioridad = models.PositiveSmallIntegerField(choices=PrioridadEnvio.choices, default=PrioridadEnvio.ALTA)
    intentos = models.PositiveSmallIntegerField(default=0)
    proximo_intento = models.DateTimeField(null=True, blank=True)
    expira_en = models.DateTimeField(null=True, blank=True)
    cuota = models.ForeignKey(
        "finanzas.Cuota",
        related_name="envios_notificacion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    comprobante = models.ForeignKey(
        "finanzas.Comprobante",
        related_name="envios_notificacion",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
    )
    #fecha_lectura = models.DateTimeField(blank=True, null=True) NO SE SABE SI SE USARA
    #fecha_recibido = models.DateTimeField(blank=True, null=True)


class EstadoDespachoMail(models.Model):
    pausado_hasta = models.DateTimeField(null=True, blank=True)
    motivo_pausa = models.CharField(max_length=300, blank=True)

    @classmethod
    def load(cls):
        state = cls.objects.order_by("pk").first()
        return state or cls.objects.create()
