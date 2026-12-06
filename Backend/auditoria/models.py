from django.conf import settings
from django.db import models
from django.utils import timezone


class ImmutableEventError(Exception):
    pass


class ModuloAuditoriaChoices(models.TextChoices):
    FINANZAS = "Finanzas", "Finanzas"
    PADRON = "Padron", "Padrón"
    CONFIGURACION = "Configuracion", "Configuración"
    AUTOMATIZACIONES = "Automatizaciones", "Automatizaciones"


class AccionAuditoriaChoices(models.TextChoices):
    CUOTA_CREADA = "CuotaCreada", "Cuota creada"
    CUOTA_REPROGRAMADA = "CuotaReprogramada", "Cuota reprogramada"
    CUOTA_ELIMINADA = "CuotaEliminada", "Cuota eliminada"
    RECARGO_APLICADO = "RecargoAplicado", "Recargo por mora aplicado"
    CONDONACION_MORA = "CondonacionMora", "Recargo por mora condonado"
    DESCUENTO_ASIGNADO = "DescuentoAsignado", "Descuento asignado"
    DESCUENTO_MODIFICADO = "DescuentoModificado", "Descuento modificado"
    ITEM_ANULADO = "ItemAnulado", "Concepto de cuota quitado"
    BECA_OTORGADA = "BecaOtorgada", "Beca otorgada"
    BECA_MODIFICADA = "BecaModificada", "Beca modificada"
    BECA_CANCELADA = "BecaCancelada", "Beca cancelada"
    BECA_FINALIZADA = "BecaFinalizada", "Beca finalizada"
    CONFIGURACION_VERSIONADA = "ConfiguracionVersionada", "Nueva versión de la configuración financiera"
    CONFIGURACION_REVERTIDA = "ConfiguracionRevertida", "Versión de la configuración financiera revertida"
    CONFIGURACION_MODIFICADA = "ConfiguracionModificada", "Configuración modificada"
    CATEGORIA_EXENCION = "CategoriaExencion", "Exención de pago de categoría modificada"
    CATALOGO_ALTA = "CatalogoAlta", "Alta en catálogo"
    CATALOGO_MODIFICADO = "CatalogoModificado", "Catálogo modificado"
    CATALOGO_ELIMINADO = "CatalogoEliminado", "Baja en catálogo"
    PAGO_REGISTRADO = "PagoRegistrado", "Pago de cuotas registrado"
    PAGO_REVERTIDO = "PagoRevertido", "Pago de cuotas revertido"
    INGRESO_REGISTRADO = "IngresoRegistrado", "Ingreso registrado"
    INGRESO_ANULADO = "IngresoAnulado", "Ingreso anulado"
    NOTA_CREDITO_EMITIDA = "NotaCreditoEmitida", "Nota de crédito emitida"
    DEVOLUCION_REGISTRADA = "DevolucionRegistrada", "Devolución manual registrada"
    DEVOLUCION_CANCELADA = "DevolucionCancelada", "Devolución cancelada"
    SOCIO_ALTA = "SocioAlta", "Alta de socio"
    SOCIO_BAJA = "SocioBaja", "Baja de socio"
    SOCIO_REACTIVADO = "SocioReactivado", "Socio reactivado"
    JUGADOR_ALTA = "JugadorAlta", "Alta de jugador"
    JUGADOR_BAJA = "JugadorBaja", "Baja de jugador"
    JUGADOR_BAJA_PARCIAL = "JugadorBajaParcial", "Baja parcial de jugador"
    JUGADOR_REACTIVADO = "JugadorReactivado", "Jugador reactivado"
    JUGADOR_CATEGORIA = "JugadorCategoria", "Cambio de categoría"
    DOCENTE_ALTA = "DocenteAlta", "Alta de docente"
    DOCENTE_BAJA = "DocenteBaja", "Baja de docente"
    DOCENTE_REACTIVADO = "DocenteReactivado", "Docente reactivado"


class EntidadAuditoriaChoices(models.TextChoices):
    PAGO = "Pago", "Pago de cuotas"
    INGRESO = "Ingreso", "Ingreso"
    DEVOLUCION = "Devolucion", "Devolución"
    BECA = "Beca", "Beca"
    CUOTA = "Cuota", "Cuota"
    CONFIGURACION_FINANCIERA = "ConfiguracionFinanciera", "Configuración financiera"
    CONFIGURACION_GENERAL = "ConfiguracionGeneral", "Configuración general"
    CATALOGO = "Catalogo", "Catálogo"
    CATEGORIA = "Categoria", "Categoría"
    SOCIO = "Socio", "Socio"
    JUGADOR = "Jugador", "Jugador"
    DOCENTE = "Docente", "Docente"


class EventoAuditoriaQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableEventError("Los eventos de auditoría no se pueden modificar.")

    def delete(self):
        raise ImmutableEventError("Los eventos de auditoría no se pueden eliminar.")


class EventoAuditoria(models.Model):
    evento_id = models.AutoField(primary_key=True)
    fecha = models.DateTimeField(default=timezone.now, db_index=True)
    modulo = models.CharField(max_length=20, choices=ModuloAuditoriaChoices.choices)
    accion = models.CharField(max_length=40, choices=AccionAuditoriaChoices.choices)
    descripcion = models.CharField(max_length=300)
    motivo = models.CharField(max_length=300, blank=True)
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="eventos_auditoria",
        null=True,
        blank=True,
    )
    autorizante = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="eventos_auditoria_autorizados",
        null=True,
        blank=True,
    )
    autorizante_nombre = models.CharField(max_length=120, blank=True)
    entidad_tipo = models.CharField(max_length=30, choices=EntidadAuditoriaChoices.choices, blank=True)
    entidad_id = models.PositiveIntegerField(null=True, blank=True)
    entidad_etiqueta = models.CharField(max_length=80, blank=True)
    socio = models.ForeignKey(
        "padron.Socio",
        on_delete=models.PROTECT,
        related_name="eventos_auditoria",
        null=True,
        blank=True,
    )
    monto = models.DecimalField(max_digits=12, decimal_places=2, null=True, blank=True)
    causa = models.ForeignKey(
        "self",
        on_delete=models.PROTECT,
        related_name="consecuencias",
        null=True,
        blank=True,
    )
    cambios = models.JSONField(default=list, blank=True)
    detalle = models.JSONField(default=dict, blank=True)

    objects = EventoAuditoriaQuerySet.as_manager()

    class Meta:
        db_table = "evento_auditoria"
        ordering = ["-fecha", "-evento_id"]
        indexes = [
            models.Index(fields=["entidad_tipo", "entidad_id"], name="evento_auditoria_entidad"),
            models.Index(fields=["socio", "fecha"], name="evento_auditoria_socio"),
            models.Index(fields=["accion", "fecha"], name="evento_auditoria_accion"),
            models.Index(fields=["usuario", "fecha"], name="evento_auditoria_usuario"),
        ]

    def __str__(self):
        return f"{self.get_accion_display()} - {self.fecha:%d/%m/%Y %H:%M}"

    def save(self, *args, **kwargs):
        if not self._state.adding:
            raise ImmutableEventError("Los eventos de auditoría no se pueden modificar.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableEventError("Los eventos de auditoría no se pueden eliminar.")
