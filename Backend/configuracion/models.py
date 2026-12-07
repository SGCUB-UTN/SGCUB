from django.conf import settings
from django.core.validators import FileExtensionValidator
from django.db import models
from django.utils import timezone

from finanzas.models import OrigenEjecucionChoices

LOGO_EXTENSIONS = ["png", "jpg", "jpeg", "webp", "svg"]


class SeccionConfiguracionChoices(models.TextChoices):
    CLUB = "Club", "Datos del club"
    FINANZAS = "Finanzas", "Finanzas y facturación"
    PERSONAS = "Personas", "Personas"
    DOCUMENTACION = "Documentacion", "Documentación"
    COMUNICACIONES = "Comunicaciones", "Comunicaciones"
    BACKUP = "Backup", "Backup"


class ConfiguracionGeneral(models.Model):
    """Settings that apply as soon as they are saved. Cuota parameters live in finanzas.ConfiguracionFinanciera,
    which is versioned by period."""

    configuracion_general_id = models.AutoField(primary_key=True)

    club_nombre = models.CharField(max_length=120, default="Club Universitario de Berisso")
    club_cuit = models.CharField(max_length=13, blank=True)
    club_logo = models.FileField(
        upload_to="configuracion/logo/",
        blank=True,
        validators=[FileExtensionValidator(LOGO_EXTENSIONS)],
    )
    club_domicilio = models.ForeignKey(
        "padron.Domicilio",
        on_delete=models.SET_NULL,
        related_name="+",
        null=True,
        blank=True,
    )
    club_telefono = models.CharField(max_length=30, blank=True)
    club_email = models.EmailField(blank=True)

    cuotas_vencidas_morosidad = models.PositiveSmallIntegerField(default=1)

    dias_alerta_documentos = models.PositiveSmallIntegerField(default=30)

    notificar_generacion_cuota = models.BooleanField(default=False)
    notificar_recordatorio_vencimiento = models.BooleanField(default=False)
    notificar_cuota_vencida = models.BooleanField(default=False)
    notificar_modificacion_cuota = models.BooleanField(default=False)
    notificar_comprobante_pago = models.BooleanField(default=False)
    notificar_cumpleanos = models.BooleanField(default=False)
    mensaje_cumpleanos = models.TextField(
        max_length=1500,
        default="¡Hola {nombre}!\n\nDesde el {club} te enviamos nuestros saludos en este día tan especial. Esperamos que disfrutes de un muy feliz cumpleaños rodeado de tus seres queridos.\n\n¡Muchas gracias por ser parte de nuestra familia!\n\nComisión Directiva",
        blank=True,
    )
    dias_recordatorio_vencimiento = models.PositiveSmallIntegerField(default=3)
    email_nombre_remitente = models.CharField(max_length=80, default="Club Universitario de Berisso")
    email_firma = models.TextField(max_length=500, default="Club Social y Deportivo - SGCUB")
    email_limite_diario = models.PositiveSmallIntegerField(default=450)
    email_reserva_critica = models.PositiveSmallIntegerField(default=100)

    ruta_backup = models.CharField(max_length=260, blank=True)

    class Meta:
        db_table = "configuracion_general"

    def __str__(self):
        return "Configuración general"

    @classmethod
    def load(cls):
        configuration = cls.objects.order_by("pk").first()
        return configuration or cls.objects.create()


class EjecucionBackup(models.Model):
    ejecucion_id = models.AutoField(primary_key=True)
    fecha_inicio = models.DateTimeField(default=timezone.now)
    fecha_fin = models.DateTimeField(null=True, blank=True)
    origen = models.CharField(
        max_length=20,
        choices=OrigenEjecucionChoices.choices,
        default=OrigenEjecucionChoices.AUTOMATICA,
    )
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        related_name="ejecuciones_backup",
        null=True,
        blank=True,
    )
    exitosa = models.BooleanField(null=True, blank=True)
    ruta = models.CharField(max_length=260, blank=True)
    archivo = models.CharField(max_length=260, blank=True)
    tamano = models.BigIntegerField(null=True, blank=True)
    documentos_copiados = models.PositiveIntegerField(default=0)
    documentos_eliminados = models.PositiveIntegerField(default=0)
    error = models.TextField(blank=True)

    class Meta:
        db_table = "ejecucion_backup"
        ordering = ["-fecha_inicio", "-ejecucion_id"]

    def __str__(self):
        return f"Backup {self.fecha_inicio:%Y-%m-%d %H:%M}"
