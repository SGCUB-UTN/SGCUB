from rest_framework import serializers

from .catalog import action_tone, is_automatic
from .models import EventoAuditoria
from .services import display_name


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


class EventoConConsecuenciasSerializer(EventoAuditoriaSerializer):
    causa = serializers.SerializerMethodField()
    consecuencias = serializers.SerializerMethodField()

    class Meta(EventoAuditoriaSerializer.Meta):
        fields = [*EventoAuditoriaSerializer.Meta.fields, "causa", "consecuencias"]

    def get_causa(self, event):
        return EventoAuditoriaSerializer(event.causa).data if event.causa_id else None

    def get_consecuencias(self, event):
        return EventoAuditoriaSerializer(event.consecuencias.all(), many=True).data

    def get_consecuencias_count(self, event):
        return len(event.consecuencias.all())
