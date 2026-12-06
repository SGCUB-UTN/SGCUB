from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers
from rest_framework_simplejwt.serializers import TokenObtainPairSerializer

from .dni import normalize_dni
from .dni import validate_dni as check_dni_format
from .models import must_change_password, set_must_change_password

User = get_user_model()


class LoginSerializer(TokenObtainPairSerializer):
    def validate(self, attrs):
        attrs[self.username_field] = normalize_dni(attrs.get(self.username_field))
        return super().validate(attrs)


class UsuarioActualSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    username = serializers.CharField()
    full_name = serializers.SerializerMethodField()
    is_superuser = serializers.BooleanField()
    must_change_password = serializers.SerializerMethodField()

    def get_full_name(self, user) -> str:
        return user.get_full_name() or user.username

    def get_must_change_password(self, user) -> bool:
        return must_change_password(user)


class CambioPasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True, required=False)
    new_password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, attrs):
        user = self.context["request"].user
        if must_change_password(user):
            return attrs
        current_password = attrs.get("current_password")
        if not current_password:
            raise serializers.ValidationError({"current_password": "Este campo es requerido."})
        if not user.check_password(current_password):
            raise serializers.ValidationError({"current_password": "La contraseña actual es incorrecta."})
        return attrs


def _to_drf_error(validator, value):
    try:
        validator(value)
    except DjangoValidationError as error:
        raise serializers.ValidationError(error.messages)


class AuthorizerField(serializers.PrimaryKeyRelatedField):
    default_error_messages = {
        "required": "Elegí quién autoriza.",
        "null": "Elegí quién autoriza.",
        "does_not_exist": "El usuario elegido no existe o está dado de baja.",
        "incorrect_type": "El usuario elegido no es válido.",
    }

    def __init__(self, **kwargs):
        kwargs.setdefault("queryset", User.objects.filter(is_active=True))
        super().__init__(**kwargs)


class AutorizanteSerializer(serializers.Serializer):
    id = serializers.IntegerField()
    full_name = serializers.SerializerMethodField()

    def get_full_name(self, user) -> str:
        return user.get_full_name() or user.username


class UsuarioSerializer(serializers.ModelSerializer):
    dni = serializers.CharField(source="username", max_length=12)
    full_name = serializers.SerializerMethodField()
    must_change_password = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = [
            "id", "dni", "first_name", "last_name", "full_name", "email",
            "is_active", "must_change_password", "last_login", "date_joined",
        ]
        read_only_fields = ["is_active", "last_login", "date_joined"]
        extra_kwargs = {
            "first_name": {"required": True, "allow_blank": False},
            "last_name": {"required": True, "allow_blank": False},
            "email": {"required": True, "allow_blank": False},
        }

    def get_full_name(self, user) -> str:
        return user.get_full_name() or user.username

    def get_must_change_password(self, user) -> bool:
        return must_change_password(user)

    def _other_users(self):
        users = User.objects.all()
        return users.exclude(pk=self.instance.pk) if self.instance else users

    def validate_dni(self, value):
        dni = normalize_dni(value)
        _to_drf_error(check_dni_format, dni)
        if self._other_users().filter(username=dni).exists():
            raise serializers.ValidationError("Ya existe un usuario con este DNI.")
        return dni

    def validate_email(self, value):
        email = value.strip().lower()
        if self._other_users().filter(email__iexact=email).exists():
            raise serializers.ValidationError("Ya existe un usuario con este correo.")
        return email

    def create(self, validated_data):
        user = User(**validated_data)
        # La clave inicial es el DNI; el usuario la cambia después de ingresar
        user.set_password(user.username)
        user.save()
        set_must_change_password(user)
        return user
