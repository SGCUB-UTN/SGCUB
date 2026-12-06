from django.db import models as django_models, transaction
from django.db.models import BooleanField, Count, Exists, ExpressionWrapper, OuterRef, Prefetch, ProtectedError, Q
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.decorators import api_view, parser_classes
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema, inline_serializer
from auditoria.services import audit_context, with_request_user
from configuracion.services import Seccion, record_catalog_created, record_catalog_deleted, record_catalog_renamed
from documental.models import Documento
from documental.services import PERFIL_DOCENTE, PERFIL_JUGADOR, documentation_statuses
from finanzas.services import account_debt_summaries, sports_leave_period, stop_sports_charge
from .list_export import ListExportSerializer, list_filename, render_list_pdf
from .report_export import render_report_csv, render_report_pdf, report_filename
from .reports import ReportFilterError, build_report, parse_report_filters
from .search import normalize_text, normalized_field
from rest_framework.parsers import MultiPartParser, FormParser, JSONParser
from rest_framework import serializers as drf_serializers

from .models import CargoDocente, Persona, Socio, Categoria, Jugador, Docente, EstadoDeportivo, VinculoFamiliar, EstadoAdministrativo, Genero, Localidad, Barrio, DocenteCategoria, ESTADO_ADMINISTRATIVO_ACTIVO, ESTADO_ADMINISTRATIVO_INACTIVO, ESTADO_DEPORTIVO_ACTIVO, Liga, ObraSocial, TalleIndumentaria, TipoRelacionFamiliar
from .serializers import (
    CargoDocenteSerializer,
    DocenteCategoriaSerializer,
    PersonaSerializer,
    SocioListSerializer,
    SocioSerializer,
    CategoriaSerializer,
    CategoriaListSerializer,
    EstadoDeportivoSerializer,
    JugadorSerializer,
    JugadorListSerializer,
    JugadorTableSerializer,
    JugadorSerializerDetail,
    DocenteSerializer,
    DocenteTableSerializer,
    VinculoFamiliarSerializer,
    EstadoAdministrativoSerializer,
    GeneroSerializer,
    LocalidadSerializer,
    BarrioSerializer,
    LigaSerializer,
    ObraSocialSerializer,
    TalleIndumentariaSerializer,
    TipoRelacionFamiliarSerializer,
    persona_serializer_prefetches,
    player_contacts_error,
    resize_uploaded_image,
)

PERSONA_SEARCH_LIMIT = 10
LIST_VIEW = "listado"


def request_user(request):
    return request.user if getattr(request, "user", None) and request.user.is_authenticated else None


def talle_sort_key(nombre):
    name = (nombre or "").strip().upper()
    if name.isdigit():
        return (0, int(name), "")
    letter_ranks = {
        "XXXS": 1, "XXS": 2, "XS": 3, "S": 4, "M": 5, "L": 6,
        "XL": 7, "XXL": 8, "2XL": 8, "XXXL": 9, "3XL": 9, "4XL": 10,
    }
    if name in letter_ranks:
        return (1, letter_ranks[name], "")
    return (2, 0, name)


def invalid_view_response():
    return Response({"vista": f"Debe ser '{LIST_VIEW}'."}, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Genero"], request=GeneroSerializer, responses=GeneroSerializer)
@api_view(["GET"])
def genero_list(request):
    genders = Genero.objects.all()
    return Response(GeneroSerializer(genders, many=True).data)


@extend_schema(tags=["Padron / Localidad"], request=LocalidadSerializer, responses=LocalidadSerializer)
@api_view(["GET", "POST"])
def localidad_list(request):
    if request.method == "GET":
        localities = Localidad.objects.order_by("nombre")
        return Response(LocalidadSerializer(localities, many=True).data)

    serializer = LocalidadSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    locality = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Localidad {locality.nombre}", request_user(request))
    return Response(LocalidadSerializer(locality).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / Localidad"], request=LocalidadSerializer, responses=LocalidadSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def localidad_detail(request, pk):
    localidad = get_object_or_404(Localidad, pk=pk)

    if request.method == "GET":
        return Response(LocalidadSerializer(localidad).data)

    if request.method in ["PUT", "PATCH"]:
        old_name = localidad.nombre
        old_cp = localidad.codigo_postal
        serializer = LocalidadSerializer(localidad, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        localidad = serializer.save()
        before_str = f"{old_name}" + (f" (CP {old_cp})" if old_cp else "")
        after_str = f"{localidad.nombre}" + (f" (CP {localidad.codigo_postal})" if localidad.codigo_postal else "")
        if before_str != after_str:
            record_catalog_renamed(Seccion.PERSONAS, f"Localidad {old_name}", before_str, after_str, request_user(request))
        return Response(LocalidadSerializer(localidad).data)

    if request.method == "DELETE":
        if localidad.domicilios.exists() or localidad.barrios.exists():
            return Response(
                {"detail": "No se puede eliminar la localidad porque tiene barrios o domicilios asociados."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = localidad.nombre
        localidad.delete()
        record_catalog_deleted(Seccion.PERSONAS, f"Localidad {nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / Barrio"], request=BarrioSerializer, responses=BarrioSerializer)
@api_view(["GET", "POST"])
def barrio_list_create(request):
    if request.method == "GET":
        neighborhoods = Barrio.objects.all()
        locality_id = request.query_params.get("localidad")
        if locality_id:
            neighborhoods = neighborhoods.filter(localidad_id=locality_id)
        return Response(BarrioSerializer(neighborhoods, many=True).data)

    serializer = BarrioSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    neighborhood = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Barrio {neighborhood.nombre}", request_user(request), f"Alta ({neighborhood.localidad.nombre})")
    return Response(BarrioSerializer(neighborhood).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / Barrio"], request=BarrioSerializer, responses=BarrioSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def barrio_detail(request, pk):
    barrio = get_object_or_404(Barrio, pk=pk)

    if request.method == "GET":
        return Response(BarrioSerializer(barrio).data)

    if request.method in ["PUT", "PATCH"]:
        old_name = barrio.nombre
        old_loc = barrio.localidad.nombre
        serializer = BarrioSerializer(barrio, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        barrio = serializer.save()
        before_str = f"{old_name} ({old_loc})"
        after_str = f"{barrio.nombre} ({barrio.localidad.nombre})"
        if before_str != after_str:
            record_catalog_renamed(Seccion.PERSONAS, f"Barrio {old_name}", before_str, after_str, request_user(request))
        return Response(BarrioSerializer(barrio).data)

    if request.method == "DELETE":
        if barrio.domicilios.exists():
            return Response(
                {"detail": "No se puede eliminar el barrio porque tiene domicilios asociados."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = f"{barrio.nombre} ({barrio.localidad.nombre})"
        barrio.delete()
        record_catalog_deleted(Seccion.PERSONAS, f"Barrio {nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / EstadoAdministrativo"], request=EstadoAdministrativoSerializer, responses=EstadoAdministrativoSerializer)
@api_view(["GET"])
def estado_administrativo_list_create(request):
    member_statuses = EstadoAdministrativo.objects.all()
    serializer = EstadoAdministrativoSerializer(member_statuses, many=True)
    return Response(serializer.data)


@extend_schema(tags=["Padron / EstadoAdministrativo"], request=EstadoAdministrativoSerializer, responses=EstadoAdministrativoSerializer)
@api_view(["GET"])
def estado_administrativo_detail(request, pk):
    member_status = get_object_or_404(EstadoAdministrativo, pk=pk)
    serializer = EstadoAdministrativoSerializer(member_status)
    return Response(serializer.data)


@extend_schema(tags=["Padron / Persona"], request=PersonaSerializer, responses=PersonaSerializer)
@api_view(["GET", "POST"])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def persona_list_create(request):
    if request.method == "GET":
        people = Persona.objects.select_related(
            "genero", "domicilio__localidad", "domicilio__barrio", "socio__jugador", "docente"
        ).prefetch_related("vinculos_familiares__jugador__socio__persona", "vinculos_familiares__docente__persona")
        dni = request.query_params.get("dni")
        dni_prefix = request.query_params.get("dni_prefix")
        search = request.query_params.get("q", "").strip()
        if dni:
            people = people.filter(dni=dni)
        elif dni_prefix:
            people = people.filter(dni__startswith=dni_prefix).order_by("dni")[:5]
        elif search:
            people = people.annotate(
                normalized_name=normalized_field("nombre"),
                normalized_surname=normalized_field("apellido"),
            )
            for term in normalize_text(search).split():
                term_filter = (
                    Q(dni__startswith=term)
                    | Q(normalized_name__contains=term)
                    | Q(normalized_surname__contains=term)
                )
                if term.isdigit():
                    term_filter |= Q(socio__numero_socio=int(term))
                people = people.filter(term_filter)
            people = people.order_by("apellido", "nombre")[:PERSONA_SEARCH_LIMIT]
        serializer = PersonaSerializer(people, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = PersonaSerializer(data=request.data, context={"request": request})
    if serializer.is_valid():
        person = serializer.save()
        return Response(PersonaSerializer(person, context={"request": request}).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Persona"], request=inline_serializer("FotoUpload", {"foto": drf_serializers.ImageField()}), responses=PersonaSerializer)
@api_view(["POST", "DELETE"])
@parser_classes([MultiPartParser, FormParser])
def persona_foto(request, pk):
    person = get_object_or_404(Persona, pk=pk)

    if request.method == "DELETE":
        if person.foto:
            person.foto.delete(save=False)
            person.foto = None
            person.save(update_fields=["foto"])
        return Response(status=status.HTTP_204_NO_CONTENT)

    file = request.FILES.get("foto")
    if not file:
        return Response({"foto": ["Debe adjuntar un archivo."]}, status=status.HTTP_400_BAD_REQUEST)

    try:
        person.foto = resize_uploaded_image(file)
    except drf_serializers.ValidationError as exc:
        return Response({"foto": exc.detail if isinstance(exc.detail, list) else [str(exc.detail)]},
                        status=status.HTTP_400_BAD_REQUEST)

    person.save(update_fields=["foto"])
    return Response(PersonaSerializer(person, context={"request": request}).data)


@extend_schema(tags=["Padron / Persona"], request=PersonaSerializer, responses=PersonaSerializer)
@api_view(["GET", "PUT", "PATCH"])
@parser_classes([MultiPartParser, FormParser, JSONParser])
def persona_detail(request, pk):
    person = get_object_or_404(Persona, pk=pk)

    if request.method == "GET":
        serializer = PersonaSerializer(person, context={"request": request})
        return Response(serializer.data)

    serializer = PersonaSerializer(person, data=request.data, partial=True)
    if serializer.is_valid():
        person = serializer.save()
        return Response(PersonaSerializer(person, context={"request": request}).data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Socio"], request=SocioSerializer, responses=SocioSerializer)
@api_view(["GET", "POST"])
@with_request_user
def socio_list_create(request):
    if request.method == "GET":
        view = request.query_params.get("vista")
        if view not in (None, LIST_VIEW):
            return invalid_view_response()
        if view == LIST_VIEW:
            members = Socio.objects.select_related("persona", "estado_administrativo", "jugador__estado")
        else:
            members = Socio.objects.select_related(
                "persona__genero", "persona__domicilio__localidad", "persona__domicilio__barrio", "estado_administrativo", "jugador__estado"
            )
        is_player = request.query_params.get("es_jugador")
        if is_player is not None:
            if is_player not in ("true", "false"):
                return Response({"es_jugador": "Debe ser 'true' o 'false'."}, status=status.HTTP_400_BAD_REQUEST)
            members_only = Q(jugador__isnull=True) | (
                Q(estado_administrativo__nombre=ESTADO_ADMINISTRATIVO_ACTIVO) & ~Q(jugador__estado__nombre=ESTADO_DEPORTIVO_ACTIVO)
            )
            members = members.exclude(members_only) if is_player == "true" else members.filter(members_only)
        if view == LIST_VIEW:
            members = list(members)
            context = {"request": request, "account_summaries": account_debt_summaries([member.pk for member in members])}
            return Response(SocioListSerializer(members, many=True, context=context).data)
        serializer = SocioSerializer(members, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = SocioSerializer(data=request.data)

    if serializer.is_valid():
        member = serializer.save()
        return Response(
            SocioSerializer(member, context={"request": request}).data,
            status=status.HTTP_201_CREATED
        )

    return Response(
        serializer.errors,
        status=status.HTTP_400_BAD_REQUEST
    )


@extend_schema(tags=["Padron / Socio"], request=SocioSerializer, responses=SocioSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
@with_request_user
def socio_detail(request, pk):
    member = get_object_or_404(Socio, pk=pk)

    if request.method == "GET":
        serializer = SocioSerializer(member, context={"request": request})
        return Response(serializer.data)

    if request.method == "DELETE":
        # Baja lógica: el registro se conserva con estado Inactivo
        member.deactivate()
        return Response(SocioSerializer(member, context={"request": request}).data)

    serializer = SocioSerializer(member, data=request.data, partial=True)
    if serializer.is_valid():
        member = serializer.save()
        return Response(SocioSerializer(member, context={"request": request}).data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


def format_names(names, limit=3):
    """Lista hasta `limit` nombres y resume el resto: 'A, B, C y 2 más'."""
    if len(names) <= limit:
        return ", ".join(names)
    return f"{', '.join(names[:limit])} y {len(names) - limit} más"


def players_have_documentation(group_field):
    active_or_partial = (
        Q(estado__nombre=ESTADO_DEPORTIVO_ACTIVO)
        | ~Q(socio__estado_administrativo__nombre=ESTADO_ADMINISTRATIVO_INACTIVO)
    )
    active_or_partial_doc = (
        Q(persona__socio__jugador__estado__nombre=ESTADO_DEPORTIVO_ACTIVO)
        | ~Q(persona__socio__estado_administrativo__nombre=ESTADO_ADMINISTRATIVO_INACTIVO)
    )
    has_photo = Jugador.objects.filter(
        active_or_partial,
        **{group_field: OuterRef("pk")},
        socio__persona__foto__isnull=False,
    ).exclude(socio__persona__foto="")
    has_doc = Documento.objects.filter(
        active_or_partial_doc,
        Q(fecha_vencimiento__isnull=True) | Q(fecha_vencimiento__gte=timezone.now()),
        **{f"persona__socio__jugador__{group_field}": OuterRef("pk")},
        archivoUrl__isnull=False,
    ).exclude(archivoUrl="").exclude(estado_documento__nombre="Vencido")
    return ExpressionWrapper(Exists(has_photo) | Exists(has_doc), output_field=BooleanField())


def _categories_with_counts():
    return Categoria.objects.annotate(
        main_players_count=Count("jugadores", distinct=True),
        secondary_players_count=Count("jugadores_secundarios", distinct=True),
        cantidad_docentes=Count("docentes_categoria", distinct=True),
        tiene_documentacion=players_have_documentation("categoria"),
    )


@extend_schema(tags=["Padron / Categoria"], request=CategoriaSerializer, responses=CategoriaListSerializer)
@api_view(["GET", "POST"])
def categoria_list_create(request):
    if request.method == "GET":
        serializer = CategoriaListSerializer(_categories_with_counts(), many=True)
        return Response(serializer.data)

    serializer = CategoriaSerializer(data=request.data)
    if serializer.is_valid():
        category = serializer.save()
        return Response(CategoriaSerializer(category).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Categoria"], request=CategoriaSerializer, responses=CategoriaListSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def categoria_detail(request, pk):
    if request.method == "GET":
        category = get_object_or_404(_categories_with_counts(), pk=pk)
        return Response(CategoriaListSerializer(category).data)

    category = get_object_or_404(Categoria, pk=pk)

    if request.method == "PUT":
        serializer = CategoriaSerializer(category, data=request.data, partial=True)
        if serializer.is_valid():
            category = serializer.save()
            return Response(CategoriaSerializer(category).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    if request.method == "PATCH":
        serializer = CategoriaSerializer(category, data=request.data, partial=True)
        if serializer.is_valid():
            category = serializer.save()
            return Response(CategoriaSerializer(category).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    with transaction.atomic():
        players = [
            str(player.socio.persona)
            for player in Jugador.objects.filter(Q(categoria=category) | Q(categoria_secundaria=category))
            .select_related("socio__persona")
            .distinct()
        ]
        if players:
            noun = "1 jugador asignado" if len(players) == 1 else f"{len(players)} jugadores asignados"
            return Response(
                {"detail": f"No se puede eliminar {category.nombre}: tiene {noun} ({format_names(players)}). "
                           "Reasignalos a otra categoría antes de eliminarla."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        teachers_left_without_assignments = [
            str(assignment.docente.persona)
            for assignment in category.docentes_categoria.select_related("docente__persona", "docente__estado")
            if not assignment.docente.is_inactive
            and not assignment.docente.has_assignments(exclude={"categoria": category})
        ]
        if teachers_left_without_assignments:
            return Response(
                {"detail": f"No se puede eliminar {category.nombre}: es la única categoría de "
                           f"{format_names(teachers_left_without_assignments)}. "
                           "Asignales otra categoría o debe darlo de baja antes de eliminarla."},
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            category.delete()
        except ProtectedError:
            return Response(
                {"detail": f"No se puede eliminar {category.nombre}: tiene registros asociados."},
                status=status.HTTP_400_BAD_REQUEST,
            )
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / EstadoDeportivo"], request=EstadoDeportivoSerializer, responses=EstadoDeportivoSerializer)
@api_view(["GET", "POST"])
def estado_list_create(request):
    if request.method == "GET":
        sport_statuses = EstadoDeportivo.objects.all()
        serializer = EstadoDeportivoSerializer(sport_statuses, many=True)
        return Response(serializer.data)

    serializer = EstadoDeportivoSerializer(data=request.data)
    if serializer.is_valid():
        sport_status = serializer.save()
        return Response(EstadoDeportivoSerializer(sport_status).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / EstadoDeportivo"], request=EstadoDeportivoSerializer, responses=EstadoDeportivoSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def estado_detail(request, pk):
    sport_status = get_object_or_404(EstadoDeportivo, pk=pk)

    if request.method == "GET":
        serializer = EstadoDeportivoSerializer(sport_status)
        return Response(serializer.data)

    if request.method == "PUT":
        serializer = EstadoDeportivoSerializer(sport_status, data=request.data, partial=True)
        if serializer.is_valid():
            sport_status = serializer.save()
            return Response(EstadoDeportivoSerializer(sport_status).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    if request.method == "PATCH":
        serializer = EstadoDeportivoSerializer(sport_status, data=request.data, partial=True)
        if serializer.is_valid():
            sport_status = serializer.save()
            return Response(EstadoDeportivoSerializer(sport_status).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    sport_status.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / Jugador"], request=JugadorSerializer, responses={200: JugadorListSerializer, 201: JugadorListSerializer})
@api_view(["GET", "POST"])
@with_request_user
def jugador_list_create(request):
    if request.method == "GET":
        view = request.query_params.get("vista")
        if view not in (None, LIST_VIEW):
            return invalid_view_response()
        if view == LIST_VIEW:
            players = Jugador.objects.select_related(
                "socio__persona", "socio__estado_administrativo", "categoria", "categoria_secundaria", "estado",
            )
        else:
            players = Jugador.objects.select_related(
                "socio__persona__genero", "socio__persona__domicilio__localidad", "socio__persona__domicilio__barrio", "socio__estado_administrativo",
                "categoria", "categoria_secundaria", "estado",
            ).prefetch_related(
                *persona_serializer_prefetches("vinculos_familiares__persona"),
            )
        players = players.prefetch_related("ligas")
        category_id = request.query_params.get("categoria")
        if category_id:
            if not category_id.isdigit():
                return Response({"categoria": "Debe ser un número."}, status=status.HTTP_400_BAD_REQUEST)
            players = players.filter(Q(categoria_id=category_id) | Q(categoria_secundaria_id=category_id))
        league_id = request.query_params.get("liga")
        if league_id:
            if not league_id.isdigit():
                return Response({"liga": "Debe ser un número."}, status=status.HTTP_400_BAD_REQUEST)
            players = players.filter(ligas=league_id)
        if view == LIST_VIEW:
            players = list(players)
            persona_ids = [player.socio.persona_id for player in players]
            with_photo = set(
                Persona.objects.filter(pk__in=persona_ids, foto__isnull=False)
                .exclude(foto="")
                .values_list("pk", flat=True)
            )
            with_doc = set(
                Documento.objects.filter(
                    Q(fecha_vencimiento__isnull=True) | Q(fecha_vencimiento__gte=timezone.now()),
                    persona_id__in=persona_ids,
                    archivoUrl__isnull=False,
                )
                .exclude(archivoUrl="")
                .exclude(estado_documento__nombre="Vencido")
                .values_list("persona_id", flat=True)
            )
            context = {
                "request": request,
                "account_summaries": account_debt_summaries([player.socio_id for player in players]),
                "document_statuses": documentation_statuses(persona_ids, PERFIL_JUGADOR),
                "personas_with_docs": with_photo | with_doc,
            }
            return Response(JugadorTableSerializer(players, many=True, context=context).data)
        serializer = JugadorListSerializer(players, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = JugadorSerializer(data=request.data)
    if serializer.is_valid():
        player = serializer.save()
        return Response(JugadorSerializerDetail(player, context={"request": request}).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Jugador"], request=JugadorSerializer, responses={200: JugadorSerializerDetail, 201: JugadorSerializerDetail})
@api_view(["GET", "PUT", "PATCH", "DELETE"])
@with_request_user
def jugador_detail(request, pk):
    player = get_object_or_404(Jugador, pk=pk)

    if request.method == "GET":
        serializer = JugadorSerializerDetail(player, context={"request": request})
        return Response(serializer.data)

    if request.method == "PUT":
        serializer = JugadorSerializer(player, data=request.data, partial=False)
        if serializer.is_valid():
            player = serializer.save()
            return Response(JugadorSerializerDetail(player, context={"request": request}).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    if request.method == "PATCH":
        serializer = JugadorSerializer(player, data=request.data, partial=True)
        if serializer.is_valid():
            player = serializer.save()
            return Response(JugadorSerializerDetail(player, context={"request": request}).data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    # Baja lógica: el registro se conserva con estado deportivo Inactivo
    if request.query_params.get("completa") == "true":
        player.deactivate_completely()
        player.refresh_from_db()
    else:
        try:
            social_only_from = sports_leave_period(request.query_params.get("cobro_social_desde"))
        except ValueError as error:
            return Response({"cobro_social_desde": [str(error)]}, status=status.HTTP_400_BAD_REQUEST)
        with transaction.atomic():
            player.deactivate(social_only_from)
            with audit_context(cause=player.status_event):
                stop_sports_charge(player.socio_id, social_only_from, request.user)
    return Response(JugadorSerializerDetail(player, context={"request": request}).data)


@extend_schema(tags=["Padron / Docente"], request=DocenteSerializer, responses=DocenteSerializer)
@api_view(["GET", "POST"])
@with_request_user
def docente_list_create(request):
    if request.method == "GET":
        view = request.query_params.get("vista")
        if view not in (None, LIST_VIEW):
            return invalid_view_response()
        if view == LIST_VIEW:
            teachers = list(Docente.objects.select_related("persona", "estado").prefetch_related(
                "categorias_docente__cargo",
                "categorias_docente__categoria",
            ))
            context = {
                "request": request,
                "document_statuses": documentation_statuses([teacher.persona_id for teacher in teachers], PERFIL_DOCENTE),
            }
            return Response(DocenteTableSerializer(teachers, many=True, context=context).data)
        teachers = Docente.objects.select_related(
            "persona__genero", "persona__domicilio__localidad", "persona__domicilio__barrio", "persona__socio__jugador", "estado"
        ).prefetch_related(
            "categorias_docente__cargo",
            "categorias_docente__categoria",
            "vinculos_familiares__persona__genero",
            "vinculos_familiares__persona__domicilio__localidad",
            "vinculos_familiares__persona__domicilio__barrio",
        )
        serializer = DocenteSerializer(teachers, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = DocenteSerializer(data=request.data)
    if serializer.is_valid():
        teacher = serializer.save()
        return Response(DocenteSerializer(teacher, context={"request": request}).data, status=status.HTTP_201_CREATED)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Docente"], request=DocenteSerializer, responses=DocenteSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
@with_request_user
def docente_detail(request, pk):
    teacher = get_object_or_404(Docente, pk=pk)

    if request.method == "GET":
        serializer = DocenteSerializer(teacher, context={"request": request})
        return Response(serializer.data)

    if request.method == "DELETE":
        # Baja lógica: el registro se conserva con estado Inactivo
        teacher.deactivate()
        return Response(DocenteSerializer(teacher, context={"request": request}).data)

    serializer = DocenteSerializer(teacher, data=request.data, partial=True)
    if serializer.is_valid():
        teacher = serializer.save()
        return Response(DocenteSerializer(teacher, context={"request": request}).data)
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Docente"], request=CargoDocenteSerializer, responses=CargoDocenteSerializer)
@api_view(["GET", "POST"])
def cargo_docente_list(request):
    if request.method == "GET":
        positions = CargoDocente.objects.order_by("nombre")
        return Response(CargoDocenteSerializer(positions, many=True).data)

    serializer = CargoDocenteSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    cargo = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Cargo docente {cargo.nombre}", request_user(request))
    return Response(CargoDocenteSerializer(cargo).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / Docente"], request=CargoDocenteSerializer, responses=CargoDocenteSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def cargo_docente_detail(request, pk):
    cargo = get_object_or_404(CargoDocente, pk=pk)

    if request.method == "GET":
        return Response(CargoDocenteSerializer(cargo).data)

    if request.method in ["PUT", "PATCH"]:
        old_name = cargo.nombre
        serializer = CargoDocenteSerializer(cargo, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        cargo = serializer.save()
        if old_name != cargo.nombre:
            record_catalog_renamed(Seccion.PERSONAS, f"Cargo docente {old_name}", old_name, cargo.nombre, request_user(request))
        return Response(CargoDocenteSerializer(cargo).data)

    if request.method == "DELETE":
        if cargo.asignaciones.exists():
            return Response(
                {"detail": "No se puede eliminar el cargo porque está asignado a docentes."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = cargo.nombre
        cargo.delete()
        record_catalog_deleted(Seccion.PERSONAS, f"Cargo docente {nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / VinculoFamiliar"], request=TipoRelacionFamiliarSerializer, responses=TipoRelacionFamiliarSerializer)
@api_view(["GET", "POST"])
def tipo_relacion_familiar_list_create(request):
    if request.method == "GET":
        relaciones = TipoRelacionFamiliar.objects.annotate(
            is_otro=django_models.Case(
                django_models.When(nombre__iexact="Otro", then=django_models.Value(1)),
                default=django_models.Value(0),
                output_field=django_models.IntegerField(),
            )
        ).order_by("is_otro", "nombre")
        return Response(TipoRelacionFamiliarSerializer(relaciones, many=True).data)

    serializer = TipoRelacionFamiliarSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    relacion = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Vínculo familiar {relacion.nombre}", request_user(request))
    return Response(TipoRelacionFamiliarSerializer(relacion).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / VinculoFamiliar"], request=TipoRelacionFamiliarSerializer, responses=TipoRelacionFamiliarSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def tipo_relacion_familiar_detail(request, pk):
    relacion = get_object_or_404(TipoRelacionFamiliar, pk=pk)

    if request.method == "GET":
        return Response(TipoRelacionFamiliarSerializer(relacion).data)

    if relacion.nombre.strip().lower() == "otro":
        return Response(
            {"detail": "La relación 'Otro' es un valor fijo del sistema y no se puede modificar ni eliminar."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if request.method in ["PUT", "PATCH"]:
        old_name = relacion.nombre
        serializer = TipoRelacionFamiliarSerializer(relacion, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        relacion = serializer.save()
        if old_name != relacion.nombre:
            VinculoFamiliar.objects.filter(relacion__iexact=old_name).update(relacion=relacion.nombre)
            record_catalog_renamed(Seccion.PERSONAS, f"Vínculo familiar {old_name}", old_name, relacion.nombre, request_user(request))
        return Response(TipoRelacionFamiliarSerializer(relacion).data)

    if request.method == "DELETE":
        if VinculoFamiliar.objects.filter(relacion__iexact=relacion.nombre).exists():
            return Response(
                {"detail": "No se puede eliminar la relación porque está en uso por vínculos familiares."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = relacion.nombre
        relacion.delete()
        record_catalog_deleted(Seccion.PERSONAS, f"Vínculo familiar {nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


def obra_social_sort_key(nombre):
    norm = (nombre or "").strip().lower()
    if norm == "sin obra social":
        return (0, "")
    return (1, norm)


@extend_schema(tags=["Padron / Jugador"], request=ObraSocialSerializer, responses=ObraSocialSerializer)
@api_view(["GET", "POST"])
def obra_social_list_create(request):
    if request.method == "GET":
        obras = sorted(ObraSocial.objects.all(), key=lambda o: obra_social_sort_key(o.nombre))
        return Response(ObraSocialSerializer(obras, many=True).data)

    serializer = ObraSocialSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    obra = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Obra social {obra.nombre}", request_user(request))
    return Response(ObraSocialSerializer(obra).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / Jugador"], request=ObraSocialSerializer, responses=ObraSocialSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def obra_social_detail(request, pk):
    obra = get_object_or_404(ObraSocial, pk=pk)

    if request.method == "GET":
        return Response(ObraSocialSerializer(obra).data)

    if obra.nombre.strip().lower() == "sin obra social":
        return Response(
            {"detail": "La opción 'Sin obra social' es un valor fijo del sistema y no se puede modificar ni eliminar."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    if request.method in ["PUT", "PATCH"]:
        old_name = obra.nombre
        serializer = ObraSocialSerializer(obra, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        obra = serializer.save()
        if old_name != obra.nombre:
            Jugador.objects.filter(obra_social__iexact=old_name).update(obra_social=obra.nombre)
            record_catalog_renamed(Seccion.PERSONAS, f"Obra social {old_name}", old_name, obra.nombre, request_user(request))
        return Response(ObraSocialSerializer(obra).data)

    if request.method == "DELETE":
        if Jugador.objects.filter(obra_social__iexact=obra.nombre).exists():
            return Response(
                {"detail": "No se puede eliminar la obra social porque está asignada a jugadores."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = obra.nombre
        obra.delete()
        record_catalog_deleted(Seccion.PERSONAS, f"Obra social {nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


def leagues_with_counts():
    return Liga.objects.annotate(
        total_jugadores=Count("jugadores", distinct=True),
        jugadores_visibles=Count(
            "jugadores",
            filter=Q(jugadores__socio__estado_administrativo__nombre=ESTADO_ADMINISTRATIVO_ACTIVO),
            distinct=True,
        ),
        tiene_documentacion=players_have_documentation("ligas"),
    )


@extend_schema(tags=["Padron / Liga"], request=LigaSerializer, responses=LigaSerializer)
@api_view(["GET", "POST"])
def liga_list_create(request):
    if request.method == "GET":
        return Response(LigaSerializer(leagues_with_counts().order_by("nombre"), many=True).data)

    serializer = LigaSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    league = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Liga {league.nombre}", request_user(request))
    return Response(LigaSerializer(league).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / Liga"], request=LigaSerializer, responses=LigaSerializer)
@api_view(["GET", "PATCH", "DELETE"])
def liga_detail(request, pk):
    league = get_object_or_404(leagues_with_counts(), pk=pk)

    if request.method == "GET":
        return Response(LigaSerializer(league).data)

    if request.method == "PATCH":
        old_name = league.nombre
        serializer = LigaSerializer(league, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        league = serializer.save()
        if old_name != league.nombre:
            record_catalog_renamed(Seccion.PERSONAS, f"Liga {old_name}", old_name, league.nombre, request_user(request))
        return Response(LigaSerializer(league).data)

    if league.jugadores.exists():
        return Response(
            {"detail": "No se puede eliminar la liga porque tiene jugadores registrados."},
            status=status.HTTP_400_BAD_REQUEST,
        )
    name = league.nombre
    league.delete()
    record_catalog_deleted(Seccion.PERSONAS, f"Liga {name}", request_user(request))
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / Jugador"], request=TalleIndumentariaSerializer, responses=TalleIndumentariaSerializer)
@api_view(["GET", "POST"])
def talle_indumentaria_list_create(request):
    if request.method == "GET":
        talles = sorted(TalleIndumentaria.objects.all(), key=lambda t: talle_sort_key(t.nombre))
        return Response(TalleIndumentariaSerializer(talles, many=True).data)

    serializer = TalleIndumentariaSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    talle = serializer.save()
    record_catalog_created(Seccion.PERSONAS, f"Talle {talle.nombre}", request_user(request))
    return Response(TalleIndumentariaSerializer(talle).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Padron / Jugador"], request=TalleIndumentariaSerializer, responses=TalleIndumentariaSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def talle_indumentaria_detail(request, pk):
    talle = get_object_or_404(TalleIndumentaria, pk=pk)

    if request.method == "GET":
        return Response(TalleIndumentariaSerializer(talle).data)

    if request.method in ["PUT", "PATCH"]:
        old_name = talle.nombre
        old_desc = talle.descripcion
        serializer = TalleIndumentariaSerializer(talle, data=request.data, partial=True)
        serializer.is_valid(raise_exception=True)
        talle = serializer.save()
        if old_name != talle.nombre:
            Jugador.objects.filter(tallaIndumentaria__iexact=old_name).update(tallaIndumentaria=talle.nombre)
        before_str = f"{old_name}" + (f" ({old_desc})" if old_desc else "")
        after_str = f"{talle.nombre}" + (f" ({talle.descripcion})" if talle.descripcion else "")
        if before_str != after_str:
            record_catalog_renamed(Seccion.PERSONAS, f"Talle {old_name}", before_str, after_str, request_user(request))
        return Response(TalleIndumentariaSerializer(talle).data)

    if request.method == "DELETE":
        if Jugador.objects.filter(tallaIndumentaria__iexact=talle.nombre).exists():
            return Response(
                {"detail": "No se puede eliminar el talle porque está asignado a jugadores."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        nombre = talle.nombre
        talle.delete()
        record_catalog_deleted(Seccion.PERSONAS, f"Talle {nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / VinculoFamiliar"], request=VinculoFamiliarSerializer, responses=VinculoFamiliarSerializer)
@api_view(["GET", "POST"])
def vinculo_familiar_list_create(request):
    if request.method == "GET":
        contacts = VinculoFamiliar.objects.select_related(
            "persona__genero",
            "persona__domicilio__localidad",
            "persona__domicilio__barrio",
            "jugador",
            "docente",
        )

        serializer = VinculoFamiliarSerializer(contacts, many=True, context={"request": request})
        return Response(serializer.data)

    serializer = VinculoFamiliarSerializer(data=request.data)

    if serializer.is_valid():
        contact = serializer.save()

        return Response(
            VinculoFamiliarSerializer(contact, context={"request": request}).data,
            status=status.HTTP_201_CREATED,
        )

    return Response(
        serializer.errors,
        status=status.HTTP_400_BAD_REQUEST,
    )


@extend_schema(tags=["Padron / VinculoFamiliar"], request=VinculoFamiliarSerializer, responses=VinculoFamiliarSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def vinculo_familiar_detail(request, pk):
    contact = get_object_or_404(
        VinculoFamiliar.objects.select_related(
            "persona__genero",
            "persona__domicilio__localidad",
            "persona__domicilio__barrio",
            "jugador",
            "docente",
        ),
        pk=pk,
    )

    if request.method == "GET":
        serializer = VinculoFamiliarSerializer(contact, context={"request": request})
        return Response(serializer.data)

    if request.method in ["PUT", "PATCH"]:
        serializer = VinculoFamiliarSerializer(
            contact,
            data=request.data,
            partial=request.method == "PATCH",
        )

        if serializer.is_valid():
            contact = serializer.save()
            return Response(VinculoFamiliarSerializer(contact, context={"request": request}).data)

        return Response(
            serializer.errors,
            status=status.HTTP_400_BAD_REQUEST,
        )

    player = contact.jugador
    if player is not None:
        remaining_flags = list(
            player.vinculos_familiares.exclude(pk=contact.pk).values_list("responsable_legal", flat=True)
        )
        error = player_contacts_error(player.socio.persona.fecha_nacimiento, remaining_flags)
        if error:
            return Response({"detail": error}, status=status.HTTP_400_BAD_REQUEST)
    contact.delete()
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(tags=["Padron / DocenteCategoria"], request=DocenteCategoriaSerializer, responses=DocenteCategoriaSerializer)
@api_view(["GET", "POST"])
def docente_categoria_list(request):
    if request.method == "POST":
        serializer = DocenteCategoriaSerializer(data=request.data)
        if serializer.is_valid():
            teacher_category = serializer.save()
            return Response(
                DocenteCategoriaSerializer(teacher_category).data,
                status=status.HTTP_201_CREATED,
            )
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    teacher_categories = DocenteCategoria.objects.select_related(
        "docente__persona__genero",
        "docente__persona__domicilio__localidad",
        "docente__persona__domicilio__barrio",
        "docente__persona__socio__jugador",
        "docente__estado",
        "categoria",
    ).prefetch_related(
        Prefetch(
            "cargo",
            queryset=CargoDocente.objects.annotate(
                en_uso=Exists(DocenteCategoria.objects.filter(cargo=OuterRef("pk")))
            ),
        ),
        "docente__categorias_docente__cargo",
        "docente__categorias_docente__categoria",
        "docente__persona__vinculos_familiares__jugador__socio__persona",
        "docente__persona__vinculos_familiares__docente__persona",
        *persona_serializer_prefetches("docente__vinculos_familiares__persona"),
    ).order_by("pk")

    teacher_id = (
        request.query_params.get("idDocente")
        or request.query_params.get("docente_id")
        or request.query_params.get("docente")
    )
    category_id = (
        request.query_params.get("idCategoria")
        or request.query_params.get("categoria_id")
        or request.query_params.get("categoria")
    )

    if teacher_id:
        teacher_categories = teacher_categories.filter(docente_id=teacher_id)
    if category_id:
        teacher_categories = teacher_categories.filter(categoria_id=category_id)

    serializer = DocenteCategoriaSerializer(teacher_categories, many=True)
    return Response(serializer.data)


@extend_schema(tags=["Padron / DocenteCategoria"], responses=DocenteCategoriaSerializer)
@api_view(["GET", "DELETE"])
def docente_categoria_detail(request, pk):
    teacher_category = get_object_or_404(
        DocenteCategoria.objects.select_related("docente", "categoria", "cargo"),
        pk=pk,
    )
    if request.method == "DELETE":
        teacher = teacher_category.docente
        if not teacher.is_inactive and not teacher.has_assignments(exclude={"pk": teacher_category.pk}):
            return Response(
                {"detail": "Es la única categoría del docente: debe tener al menos un cargo con una categoría."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        teacher_category.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

    serializer = DocenteCategoriaSerializer(teacher_category)
    return Response(serializer.data)


@extend_schema(tags=["Padron / DocenteCategoria"], request=DocenteCategoriaSerializer, responses=DocenteCategoriaSerializer)
@api_view(["POST"])
def docente_categoria_create(request):
    serializer = DocenteCategoriaSerializer(data=request.data)
    if serializer.is_valid():
        teacher_category = serializer.save()
        return Response(
            DocenteCategoriaSerializer(teacher_category).data,
            status=status.HTTP_201_CREATED,
        )
    return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)


@extend_schema(tags=["Padron / Reportes"], summary="Reporte del padrón agrupado por criterios")
@api_view(["GET"])
def padron_report(request):
    try:
        filters = parse_report_filters(request.query_params)
    except ReportFilterError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(build_report(filters))


def report_download(request, extension, content_type, render):
    try:
        filters = parse_report_filters(request.query_params)
    except ReportFilterError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    generated_at = timezone.localtime()
    response = HttpResponse(render(build_report(filters), filters, generated_at), content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{report_filename(generated_at, extension)}"'
    return response


@extend_schema(tags=["Padron / Listados"], summary="Listado filtrado en PDF", request=ListExportSerializer, responses={(200, "application/pdf"): bytes})
@api_view(["POST"])
def padron_list_pdf(request):
    serializer = ListExportSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    generated_at = timezone.localtime()
    response = HttpResponse(render_list_pdf(serializer.validated_data, generated_at), content_type="application/pdf")
    response["Content-Disposition"] = (
        f'attachment; filename="{list_filename(serializer.validated_data["archivo"], generated_at, serializer.validated_data["incluir_fecha"])}"'
    )
    return response


@extend_schema(tags=["Padron / Reportes"], summary="Reporte del padrón en PDF", responses={(200, "application/pdf"): bytes})
@api_view(["GET"])
def padron_report_pdf(request):
    return report_download(request, "pdf", "application/pdf", render_report_pdf)


@extend_schema(tags=["Padron / Reportes"], summary="Listado del reporte del padrón en CSV", responses={(200, "text/csv"): bytes})
@api_view(["GET"])
def padron_report_csv(request):
    return report_download(request, "csv", "text/csv; charset=utf-8", lambda report, filters, generated_at: render_report_csv(report))
