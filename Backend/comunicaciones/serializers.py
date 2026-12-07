from rest_framework import serializers

from .models import CanalNotificacion, EnvioNotificacion, Notificacion


class EnvioNotificacionSerializer(serializers.ModelSerializer):
    destinatario_contacto = serializers.SerializerMethodField()
    socio_nombre = serializers.SerializerMethodField()
    socio_dni = serializers.CharField(source="socio.persona.dni", read_only=True)
    socio_numero = serializers.IntegerField(source="socio.numero_socio", read_only=True)
    canal_display = serializers.CharField(source="get_canal_display", read_only=True)
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)

    def get_socio_nombre(self, envio):
        if envio.socio_id is None:
            return envio.destinatario
        persona = getattr(envio.socio, "persona", None)
        if not persona:
            return f"Socio #{envio.socio_id}"
        return f"{persona.nombre} {persona.apellido}".strip()

    def get_destinatario_contacto(self, envio):
        if envio.destinatario:
            return envio.destinatario
        if envio.canal == CanalNotificacion.MAIL:
            from .services import obtener_contacto_socio

            email, _, _ = obtener_contacto_socio(envio.socio)
            if email:
                return email
            return getattr(getattr(envio.socio, "persona", None), "email", "") or ""
        return getattr(getattr(envio.socio, "persona", None), "telefono", "") or ""

    class Meta:
        model = EnvioNotificacion
        fields = [
            "id",
            "notificacion",
            "socio",
            "socio_nombre",
            "socio_dni",
            "socio_numero",
            "destinatario_contacto",
            "canal",
            "canal_display",
            "estado",
            "estado_display",
            "detalle_fallo",
            "fecha_envio",
            "prioridad",
            "intentos",
        ]
        extra_kwargs = {"socio": {"required": True, "allow_null": False}}
        read_only_fields = [
            "id",
            "socio_nombre",
            "socio_dni",
            "socio_numero",
            "destinatario_contacto",
            "canal_display",
            "estado_display",
            "fecha_envio",
            "prioridad",
            "intentos",
        ]


class NotificacionSerializer(serializers.ModelSerializer):
    envios = EnvioNotificacionSerializer(many=True, read_only=True)
    estado_display = serializers.CharField(source="get_estado_display", read_only=True)
    usuario_nombre = serializers.SerializerMethodField()
    usuario_email = serializers.CharField(source="usuario.email", read_only=True, default="")

    class Meta:
        model = Notificacion
        fields = [
            "id",
            "titulo",
            "asunto",
            "contenido",
            "estado",
            "estado_display",
            "tipo",
            "origen",
            "usuario",
            "usuario_nombre",
            "usuario_email",
            "fecha_creacion",
            "envios",
        ]
        read_only_fields = [
            "id",
            "estado_display",
            "tipo",
            "origen",
            "usuario",
            "usuario_nombre",
            "usuario_email",
            "fecha_creacion",
            "envios",
        ]

    def validate(self, attrs):
        from .services import MAIL_VARIABLES, unknown_variables

        allowed = ", ".join(f"{{{name}}}" for name in MAIL_VARIABLES)
        errors = {}
        for field in ("titulo", "asunto", "contenido"):
            unknown = unknown_variables(attrs.get(field))
            if unknown:
                names = ", ".join(f"{{{name}}}" for name in unknown)
                errors[field] = [f"No existe la variable {names}. Podés usar {allowed}."]
        if errors:
            raise serializers.ValidationError(errors)
        return attrs

    def get_usuario_nombre(self, obj):
        if not obj.usuario:
            return ""
        nombre = f"{obj.usuario.first_name} {obj.usuario.last_name}".strip()
        return nombre or obj.usuario.username
