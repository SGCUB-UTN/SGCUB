from django.apps import apps
from rest_framework import serializers

from .catalog import action_tone, is_automatic
from .models import EntidadAuditoriaChoices, EventoAuditoria
from .services import display_name

PAYMENT_ENTITIES = (EntidadAuditoriaChoices.PAGO, EntidadAuditoriaChoices.INGRESO)


def receipt_ids(events):
    payments = {event.entidad_id for event in events if event.entidad_tipo in PAYMENT_ENTITIES and event.entidad_id}
    if not payments:
        return {}
    Comprobante = apps.get_model("finanzas", "Comprobante")
    return dict(Comprobante.objects.filter(pago_id__in=payments).values_list("pago_id", "comprobante_id"))


def with_related(events):
    return [
        related
        for event in events
        for related in (event, *([event.causa] if event.causa_id else []), *event.consecuencias.all())
    ]


def user_summary(user, name=""):
    if user is None:
        return {"id": None, "nombre": name, "activo": True} if name else None
    return {"id": user.pk, "nombre": name or display_name(user), "activo": user.is_active}


def socio_summary(socio):
    if socio is None:
        return None
    person = socio.persona
    return {
        "id": socio.pk,
        "nombre": f"{person.nombre} {person.apellido}",
        "numero": socio.numero_socio,
        "dni": person.dni,
    }


class EventoAuditoriaSerializer(serializers.ModelSerializer):
    modulo_nombre = serializers.CharField(source="get_modulo_display", read_only=True)
    accion_nombre = serializers.CharField(source="get_accion_display", read_only=True)
    tono = serializers.SerializerMethodField()
    automatica = serializers.SerializerMethodField()
    migrado = serializers.SerializerMethodField()
    usuario = serializers.SerializerMethodField()
    autorizante = serializers.SerializerMethodField()
    socio = serializers.SerializerMethodField()
    entidad = serializers.SerializerMethodField()
    consecuencias_count = serializers.SerializerMethodField()
    comprobante_id = serializers.SerializerMethodField()

    class Meta:
        model = EventoAuditoria
        fields = [
            "evento_id",
            "fecha",
            "modulo",
            "modulo_nombre",
            "accion",
            "accion_nombre",
            "tono",
            "automatica",
            "migrado",
            "descripcion",
            "motivo",
            "usuario",
            "autorizante",
            "socio",
            "monto",
            "entidad",
            "causa_id",
            "consecuencias_count",
            "cambios",
            "detalle",
            "comprobante_id",
        ]

    def get_tono(self, event):
        return action_tone(event.accion)

    def get_automatica(self, event):
        return is_automatic(event)

    def get_migrado(self, event):
        return "migrado_de" in event.detalle

    def get_usuario(self, event):
        return user_summary(event.usuario)

    def get_autorizante(self, event):
        return user_summary(event.autorizante, event.autorizante_nombre)

    def get_socio(self, event):
        return socio_summary(event.socio)

    def get_entidad(self, event):
        if not event.entidad_tipo:
            return None
        return {
            "tipo": event.entidad_tipo,
            "tipo_nombre": event.get_entidad_tipo_display(),
            "id": event.entidad_id,
            "etiqueta": event.entidad_etiqueta,
        }

    def get_consecuencias_count(self, event):
        count = getattr(event, "consecuencias_count", None)
        return count if count is not None else event.consecuencias.count()

    def get_comprobante_id(self, event):
        if event.entidad_tipo not in PAYMENT_ENTITIES or not event.entidad_id:
            return None
        receipts = self.context.get("comprobantes")
        if receipts is None:
            receipts = receipt_ids([event])
        return receipts.get(event.entidad_id)


class EventoConConsecuenciasSerializer(EventoAuditoriaSerializer):
    causa = serializers.SerializerMethodField()
    consecuencias = serializers.SerializerMethodField()

    class Meta(EventoAuditoriaSerializer.Meta):
        fields = [*EventoAuditoriaSerializer.Meta.fields, "causa", "consecuencias"]

    def get_causa(self, event):
        return EventoAuditoriaSerializer(event.causa, context=self.context).data if event.causa_id else None

    def get_consecuencias(self, event):
        return EventoAuditoriaSerializer(event.consecuencias.all(), many=True, context=self.context).data

    def get_consecuencias_count(self, event):
        return len(event.consecuencias.all())
