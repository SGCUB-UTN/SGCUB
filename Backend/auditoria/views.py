from datetime import datetime

from django.apps import apps
from django.contrib.auth import get_user_model
from django.core.paginator import Paginator
from django.http import HttpResponse
from django.db.models import Count, Exists, OuterRef, Prefetch, Q
from django.shortcuts import get_object_or_404
from django.utils import timezone
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from padron.search import normalize_text, normalized_field

from .catalog import ACTION_MODULES, ROUTINE_ACTIONS, action_tone, automatic_events
from .export import audit_filename, render_audit_csv, render_audit_pdf
from .models import AccionAuditoriaChoices, EntidadAuditoriaChoices, EventoAuditoria, ModuloAuditoriaChoices
from .serializers import (
    EventoAuditoriaSerializer,
    EventoConConsecuenciasSerializer,
    receipt_ids,
    socio_summary,
    user_summary,
    with_related,
)

PAGE_SIZE = 50
EXPORT_LIMIT = 5000
SEARCH_FIELDS = (
    "descripcion",
    "motivo",
    "entidad_etiqueta",
    "autorizante_nombre",
    "socio__persona__nombre",
    "socio__persona__apellido",
)


class FilterError(Exception):
    def __init__(self, field, message):
        super().__init__(message)
        self.errors = {field: [message]}


def events():
    return EventoAuditoria.objects.select_related("usuario", "autorizante", "socio__persona")


def with_consequences(queryset):
    consequences = events().annotate(consecuencias_count=Count("consecuencias")).order_by("fecha", "evento_id")
    return queryset.select_related("causa__usuario", "causa__autorizante", "causa__socio__persona").prefetch_related(
        Prefetch("consecuencias", queryset=consequences),
    )


def positive_id(params, field, message):
    value = params.get(field)
    if not value:
        return None
    if not value.isdecimal() or int(value) < 1:
        raise FilterError(field, message)
    return int(value)


def date_param(params, field):
    value = params.get(field)
    if not value:
        return None
    try:
        return datetime.strptime(value, "%Y-%m-%d").date()
    except ValueError:
        raise FilterError(field, "Ingresá la fecha con el formato AAAA-MM-DD.")


def choice_param(params, field, choices, message):
    value = params.get(field)
    if value and value not in choices.values:
        raise FilterError(field, message)
    return value


def requested_actions(params):
    actions = [action for value in params.getlist("accion") for action in value.split(",") if action]
    invalid = [action for action in actions if action not in AccionAuditoriaChoices.values]
    if invalid:
        raise FilterError("accion", f"La acción {invalid[0]} no existe.")
    return actions


def search_filter(text):
    words = normalize_text(text).split()
    query = Q()
    for word in words:
        matches = Q(socio__persona__dni__icontains=word)
        for field in SEARCH_FIELDS:
            matches |= Q(**{f"{field}_normalizado__contains": word})
        query &= matches
    return query


def with_search_fields(queryset):
    return queryset.annotate(**{f"{field}_normalizado": normalized_field(field) for field in SEARCH_FIELDS})


def event_filters(params):
    """Filters on the event itself: they match the action or any of its consequences."""
    match = Q()
    module = choice_param(params, "modulo", ModuloAuditoriaChoices, "Elegí un módulo válido.")
    if module:
        match &= Q(modulo=module)
    actions = requested_actions(params)
    if actions:
        match &= Q(accion__in=actions)
    for field, lookup, message in (
        ("usuario", "usuario_id", "Elegí un usuario válido."),
        ("autorizante", "autorizante_id", "Elegí un autorizante válido."),
        ("socio_id", "socio_id", "El socio indicado no es válido."),
        ("entidad_id", "entidad_id", "La transacción indicada no es válida."),
    ):
        value = positive_id(params, field, message)
        if value:
            match &= Q(**{lookup: value})
    entity_type = choice_param(params, "entidad_tipo", EntidadAuditoriaChoices, "Elegí un tipo de transacción válido.")
    if entity_type:
        match &= Q(entidad_tipo=entity_type)
    text = params.get("q", "").strip()
    return match, search_filter(text) if text else Q(), bool(actions)


def root_events(params):
    match, search, explicit_actions = event_filters(params)
    roots = EventoAuditoria.objects.filter(causa__isnull=True)
    since, until = date_param(params, "desde"), date_param(params, "hasta")
    if since and until and until < since:
        raise FilterError("hasta", "La fecha final no puede ser anterior a la inicial.")
    if since:
        roots = roots.filter(fecha__date__gte=since)
    if until:
        roots = roots.filter(fecha__date__lte=until)
    if params.get("excluir_rutina") in ("true", "1"):
        roots = roots.exclude(accion__in=ROUTINE_ACTIONS)
    elif params.get("incluir_automaticas") not in ("true", "1") and not explicit_actions:
        roots = roots.exclude(automatic_events())
    if match or search:
        consequences = with_search_fields(EventoAuditoria.objects.filter(causa=OuterRef("pk"))).filter(match, search)
        roots = with_search_fields(roots).filter(Q(match, search) | Exists(consequences))
    return roots


def scholarship_root(scholarship_id):
    Beca = apps.get_model("finanzas", "Beca")
    root = scholarship_id
    while previous := Beca.objects.filter(pk=root).values_list("beca_anterior_id", flat=True).first():
        root = previous
    return root


@extend_schema(tags=["Auditoría"], responses=EventoAuditoriaSerializer(many=True))
@api_view(["GET"])
def evento_list(request):
    """Actions taken in the system, newest first. Consequences are folded under the action that caused them."""
    try:
        roots = root_events(request.query_params)
        page_number = request.query_params.get("page", "1")
        if not page_number.isdecimal() or int(page_number) < 1:
            raise FilterError("page", "Ingresá un número de página mayor que cero.")
    except FilterError as error:
        return Response(error.errors, status=status.HTTP_400_BAD_REQUEST)

    listed = events().filter(pk__in=roots.values("pk")).annotate(consecuencias_count=Count("consecuencias"))
    page = Paginator(listed.order_by("-fecha", "-evento_id"), PAGE_SIZE).get_page(page_number)
    return Response({
        "results": EventoAuditoriaSerializer(
            page.object_list, many=True, context={"comprobantes": receipt_ids(page.object_list)},
        ).data,
        "count": page.paginator.count,
        "page": page.number,
        "page_size": PAGE_SIZE,
        "total_pages": page.paginator.num_pages,
    })


def export_summary(params):
    return {
        "desde": date_param(params, "desde"),
        "hasta": date_param(params, "hasta"),
        "modulo": params.get("modulo"),
        "acciones": requested_actions(params),
        "usuario": positive_id(params, "usuario", ""),
        "autorizante": positive_id(params, "autorizante", ""),
        "socio_id": positive_id(params, "socio_id", ""),
        "q": params.get("q", "").strip(),
        "automaticas": params.get("incluir_automaticas") in ("true", "1"),
    }


def audit_download(request, extension, content_type, render):
    try:
        roots = root_events(request.query_params)
    except FilterError as error:
        return Response(error.errors, status=status.HTTP_400_BAD_REQUEST)

    listed = events().filter(pk__in=roots.values("pk")).annotate(consecuencias_count=Count("consecuencias"))
    if listed.count() > EXPORT_LIMIT:
        return Response(
            {"detail": f"Hay más de {EXPORT_LIMIT} acciones con estos filtros. Acotá el período o filtrá más para exportar."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    generated_at = timezone.now()
    content = render(list(listed.order_by("-fecha", "-evento_id")), export_summary(request.query_params), generated_at)
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{audit_filename(timezone.localtime(generated_at), extension)}"'
    return response


@extend_schema(tags=["Auditoría"], responses={(200, "application/pdf"): bytes})
@api_view(["GET"])
def evento_list_pdf(request):
    """The listed actions, with the same filters, as a PDF."""
    return audit_download(request, "pdf", "application/pdf", render_audit_pdf)


@extend_schema(tags=["Auditoría"], responses={(200, "text/csv"): bytes})
@api_view(["GET"])
def evento_list_csv(request):
    """The listed actions, with the same filters, as a CSV for Excel."""
    return audit_download(request, "csv", "text/csv; charset=utf-8", render_audit_csv)


@extend_schema(tags=["Auditoría"], responses=EventoConConsecuenciasSerializer)
@api_view(["GET"])
def evento_detail(request, pk):
    event = get_object_or_404(with_consequences(events()), pk=pk)
    context = {"comprobantes": receipt_ids(with_related([event]))}
    return Response(EventoConConsecuenciasSerializer(event, context=context).data)


@extend_schema(tags=["Auditoría"], responses=EventoConConsecuenciasSerializer(many=True))
@api_view(["GET"])
def historial(request):
    """Every step of one transaction, oldest first, each with the consequences it caused."""
    params = request.query_params
    try:
        entity_type = choice_param(params, "entidad_tipo", EntidadAuditoriaChoices, "Elegí un tipo de transacción válido.")
        entity_id = positive_id(params, "entidad_id", "La transacción indicada no es válida.")
    except FilterError as error:
        return Response(error.errors, status=status.HTTP_400_BAD_REQUEST)
    label = params.get("etiqueta", "").strip()
    if not entity_type or not (entity_id or label):
        return Response(
            {"detail": "Indicá el tipo de transacción y su número o su etiqueta."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if entity_type == EntidadAuditoriaChoices.BECA and entity_id:
        entity_id = scholarship_root(entity_id)
    steps = events().filter(entidad_tipo=entity_type)
    steps = steps.filter(entidad_id=entity_id) if entity_id else steps.filter(entidad_id__isnull=True, entidad_etiqueta=label)
    steps = list(with_consequences(steps).order_by("fecha", "evento_id"))
    if not steps:
        return Response({"detail": "No hay acciones registradas para esta transacción."}, status=status.HTTP_404_NOT_FOUND)

    latest = steps[-1]
    socio = next((step.socio for step in reversed(steps) if step.socio_id), None)
    return Response({
        "entidad": {
            "tipo": entity_type,
            "tipo_nombre": latest.get_entidad_tipo_display(),
            "id": entity_id,
            "etiqueta": latest.entidad_etiqueta,
        },
        "socio": socio_summary(socio),
        "eventos": EventoConConsecuenciasSerializer(
            steps, many=True, context={"comprobantes": receipt_ids(with_related(steps))},
        ).data,
    })


@extend_schema(tags=["Auditoría"])
@api_view(["GET"])
def opciones(request):
    users = get_user_model().objects.filter(
        Q(pk__in=EventoAuditoria.objects.values("usuario")) | Q(pk__in=EventoAuditoria.objects.values("autorizante"))
    ).order_by("first_name", "last_name", "username")
    return Response({
        "modulos": [{"valor": value, "nombre": label} for value, label in ModuloAuditoriaChoices.choices if value in ACTION_MODULES],
        "acciones": [
            {"valor": action, "nombre": AccionAuditoriaChoices(action).label, "modulo": module, "tono": action_tone(action)}
            for module, actions in ACTION_MODULES.items()
            for action in actions
        ],
        "entidades": [{"valor": value, "nombre": label} for value, label in EntidadAuditoriaChoices.choices],
        "usuarios": [user_summary(user) for user in users],
    })
