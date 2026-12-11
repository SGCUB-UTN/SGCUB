import json

from django.db import transaction
from django_q.tasks import async_task
from drf_spectacular.utils import extend_schema
from rest_framework import serializers, status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.parsers import FormParser, JSONParser, MultiPartParser
from rest_framework.response import Response

from finanzas.models import ConfiguracionFinanciera, OrigenEjecucionChoices
from finanzas.serializers import ConfiguracionFinancieraSerializer, VersionConfiguracionFinancieraSerializer
from finanzas.services import create_configuration_version
from padron.models import Categoria
from usuarios.serializers import AuthorizerField

from .backup import BACKUP_TASK, BackupError, BackupInProgress, backup_overview, restore_backup, start_backup
from .models import ConfiguracionGeneral
from .serializers import ConfiguracionGeneralSerializer, HistorialConfiguracionSerializer
from .services import configuration_events, update_exempt_categories, update_general_configuration


@extend_schema(tags=["Configuracion"], responses=ConfiguracionGeneralSerializer)
@api_view(["GET"])
def configuracion_general(request):
    return Response(ConfiguracionGeneralSerializer(ConfiguracionGeneral.load(), context={"request": request}).data)


@extend_schema(tags=["Configuracion"], responses=HistorialConfiguracionSerializer(many=True))
@api_view(["GET"])
def historial_configuracion(request):
    changes = configuration_events(request.query_params.get("seccion"))
    return Response(HistorialConfiguracionSerializer(changes[:500], many=True).data)


def read_payload(request):
    """JSON body, or multipart with the data as JSON in `datos` and the logo as a file."""
    if "datos" not in request.data:
        return dict(request.data)
    try:
        payload = json.loads(request.data["datos"])
    except (TypeError, ValueError):
        raise ValueError("Los datos enviados no son válidos.") from None
    if not isinstance(payload, dict):
        raise ValueError("Los datos enviados no son válidos.")
    return payload


def validate_financial_changes(changes):
    """Validated parameters of the new version, or the errors. Fields not sent keep the version in force."""
    base = ConfiguracionFinanciera.load(changes.get("periodo_vigencia"))
    serializer = ConfiguracionFinancieraSerializer(data={**base.parameters(), **changes})
    if not serializer.is_valid():
        return None, serializer.errors
    if all(serializer.validated_data[field] == value for field, value in base.parameters().items()):
        return None, {"detail": ["No hay cambios en los aranceles ni en el calendario de facturación."]}
    return serializer.validated_data, None


def validate_exempt_categories(changes):
    try:
        values = {int(pk): value for pk, value in changes.items()}
    except (TypeError, ValueError):
        return None, ["Las categorías enviadas no son válidas."]
    if not all(isinstance(value, bool) for value in values.values()):
        return None, ["Las categorías enviadas no son válidas."]
    categories = Categoria.objects.in_bulk(list(values))
    if len(categories) != len(values):
        return None, ["Alguna de las categorías enviadas no existe."]
    return [(categories[pk], value) for pk, value in values.items() if categories[pk].exenta_cuota != value], None


@extend_schema(tags=["Configuracion"])
@api_view(["POST"])
@parser_classes([JSONParser, MultiPartParser, FormParser])
def guardar_configuracion(request):
    """Saves every change of the configuration screen at once, with the person responsible for it.

    Body: {"responsable": str, "general": {...}, "quitar_logo": bool, "financiera": {"periodo_vigencia": "YYYY-MM", ...},
           "categorias_exentas": {"<categoria_id>": bool}}
    """
    try:
        payload = read_payload(request)
    except ValueError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    general_changes = payload.get("general") or {}
    financial_changes = payload.get("financiera") or None
    exempt_changes = payload.get("categorias_exentas") or {}
    if (
        not isinstance(general_changes, dict)
        or not isinstance(financial_changes, (dict, type(None)))
        or not isinstance(exempt_changes, dict)
    ):
        return Response({"detail": "Los datos enviados no son válidos."}, status=status.HTTP_400_BAD_REQUEST)
    general_changes = dict(general_changes)
    remove_logo = bool(payload.get("quitar_logo"))
    if "club_logo" in request.FILES:
        general_changes["club_logo"] = request.FILES["club_logo"]

    errors = {}
    exempt_categories, exempt_errors = validate_exempt_categories(exempt_changes)
    if exempt_errors:
        errors["categorias_exentas"] = exempt_errors
    try:
        responsable = AuthorizerField().run_validation(payload.get("responsable"))
    except serializers.ValidationError as error:
        errors["responsable"] = error.detail
    if not (general_changes or financial_changes or remove_logo or exempt_categories or exempt_errors):
        errors["detail"] = ["No hay cambios para guardar."]

    configuration = ConfiguracionGeneral.load()
    general_serializer = ConfiguracionGeneralSerializer(configuration, data=general_changes, partial=True)
    if not general_serializer.is_valid():
        errors["general"] = general_serializer.errors

    financial_values = None
    if financial_changes:
        financial_values, financial_errors = validate_financial_changes(dict(financial_changes))
        if financial_errors:
            errors["financiera"] = financial_errors

    if errors:
        return Response(errors, status=status.HTTP_400_BAD_REQUEST)

    user = request.user if request.user.is_authenticated else None
    with transaction.atomic():
        configuration = update_general_configuration(general_serializer.validated_data, user, responsable, remove_logo)
        version = create_configuration_version(financial_values, user, responsable) if financial_values else None
        annulled = update_exempt_categories(exempt_categories or [], user, responsable)

    return Response({
        "general": ConfiguracionGeneralSerializer(configuration, context={"request": request}).data,
        "financiera": VersionConfiguracionFinancieraSerializer(version).data if version else None,
        "cuotas_anuladas": annulled,
    })


@extend_schema(tags=["Configuracion"], summary="Estado del backup")
@api_view(["GET"])
def backup_status(request):
    return Response(backup_overview())


@extend_schema(tags=["Configuracion"], summary="Hacer un backup ahora")
@api_view(["POST"])
def backup_run(request):
    if not ConfiguracionGeneral.load().ruta_backup:
        return Response(
            {"detail": "Configurá la carpeta de backup antes de ejecutarlo."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    user = request.user if request.user.is_authenticated else None
    try:
        execution = start_backup(OrigenEjecucionChoices.MANUAL, user)
    except BackupInProgress:
        return Response({"detail": "Ya hay un backup en curso."}, status=status.HTTP_409_CONFLICT)
    transaction.on_commit(lambda: async_task(BACKUP_TASK, execution.pk))
    return Response(backup_overview(), status=status.HTTP_202_ACCEPTED)


def _as_bool(value):
    if isinstance(value, bool):
        return value
    return str(value).strip().lower() in {"1", "true", "t", "si", "yes"}


@extend_schema(tags=["Configuracion"], summary="Restaurar un backup")
@api_view(["POST"])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def backup_restore(request):
    uploaded_file = request.FILES.get("archivo")
    filename = str(request.data.get("archivo_nombre") or "").strip()
    restore_documents = _as_bool(request.data.get("restaurar_documentacion", False))

    if uploaded_file is None and not filename:
        return Response(
            {"detail": "Subí un archivo .dump o elegí un backup de la carpeta configurada."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    try:
        result = restore_backup(
            uploaded_file=uploaded_file,
            filename=filename,
            restore_documents=restore_documents,
        )
    except BackupInProgress:
        return Response({"detail": "Hay un backup en curso. Esperá a que termine."}, status=status.HTTP_409_CONFLICT)
    except BackupError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    return Response({**result, "status": backup_overview()}, status=status.HTTP_200_OK)
