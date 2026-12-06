from .tasks import refresh_document_states
from django.shortcuts import get_object_or_404
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response
from drf_spectacular.utils import extend_schema
from django.db.models import Max, OuterRef, Subquery

from configuracion.models import ConfiguracionGeneral
from configuracion.services import Seccion, record_catalog_created, record_catalog_deleted, record_catalog_update

from padron.models import Persona
from padron.services import LeagueScopeError, league_scope, name_slug
from .models import Documento, TipoDocumento, EstadoDocumento, PlantillaDocumento
from .serializers import (
    DocumentoSerializer,
    EstadoDocumentoSerializer,
    PlantillaDocumentoSerializer,
    TipoDocumentoSerializer,
    has_template,
)
from .padron_pdf import padron_filename, render_padron_pdf
from .services import (
    PadronFilterError,
    TemplateSubjectError,
    build_padron_documental,
    default_template_legend,
    padron_summary,
    parse_padron_filters,
    template_recipient,
    template_subject,
)
from .template_pdf import FULL, SCOPES, pdf_pages_to_png, render_template_pdf, template_filename

@extend_schema(tags=["Documental / Documentos"], request=DocumentoSerializer, responses=DocumentoSerializer)
@api_view(["GET", "POST"])
def documento_list_create(request):
    refresh_document_states(enviar_alertas=False)
    if request.method == "GET":
        persona_id = request.query_params.get('persona_id')
        documentos = Documento.objects.select_related(
            'persona',
            'persona__socio__jugador__estado',
            'persona__socio__jugador__categoria',
            'persona__socio__estado_administrativo',
            'persona__docente__estado',
        )
        if persona_id:
            documentos = documentos.filter(persona_id=persona_id)
        else:
            documentos = documentos.all()
        serializer = DocumentoSerializer(documentos, many=True)
        return Response(serializer.data)
    elif request.method == "POST":
        serializer = DocumentoSerializer(data=request.data)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data, status=status.HTTP_201_CREATED)
        print("SERIALIZER ERRORS:", serializer.errors)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

@extend_schema(tags=["Documental / Documentos"], responses=DocumentoSerializer)
@api_view(["GET", "PUT", "PATCH", "DELETE"])
def documento_detail(request, pk):
    documento = get_object_or_404(Documento, pk=pk)
    if request.method == "GET":
        serializer = DocumentoSerializer(documento)
        return Response(serializer.data)
    elif request.method in ["PUT", "PATCH"]:
        serializer = DocumentoSerializer(documento, data=request.data, partial=True)
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    elif request.method == "DELETE":
        documento.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)

DOCUMENT_TYPE_FIELDS = {
    "nombre": "Nombre",
    "activo": "Habilitado",
    "obligatorio": "Obligatorio",
    "aplica_jugador": "Aplica a jugadores",
    "aplica_socio": "Aplica a socios",
    "aplica_docente": "Aplica a docentes",
    "requiere_vencimiento": "Requiere vencimiento",
    "vigencia_meses": "Vigencia (meses)",
}


def request_user(request):
    return request.user if request.user.is_authenticated else None


@extend_schema(tags=["Documental / Tipos"], request=TipoDocumentoSerializer, responses=TipoDocumentoSerializer)
@api_view(["GET", "POST"])
def tipo_documento_list(request):
    if request.method == "GET":
        tipos = TipoDocumento.objects.select_related('plantilla').order_by('nombre')
        if request.query_params.get('activos') in ('1', 'true'):
            tipos = tipos.filter(activo=True)
        return Response(TipoDocumentoSerializer(tipos, many=True).data)

    serializer = TipoDocumentoSerializer(data=request.data)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    tipo = serializer.save()
    record_catalog_created(Seccion.DOCUMENTACION, f"Tipo de documento {tipo.nombre}", request_user(request))
    return Response(TipoDocumentoSerializer(tipo).data, status=status.HTTP_201_CREATED)


@extend_schema(tags=["Documental / Tipos"], request=TipoDocumentoSerializer, responses=TipoDocumentoSerializer)
@api_view(["PATCH", "DELETE"])
def tipo_documento_detail(request, pk):
    tipo = get_object_or_404(TipoDocumento, pk=pk)
    if request.method == "DELETE":
        if has_template(tipo):
            return Response(
                {"detail": "El tipo tiene una plantilla para generar el documento: deshabilitalo en lugar de eliminarlo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        if tipo.documentos.exists():
            return Response(
                {"detail": "El tipo ya tiene documentos cargados: deshabilitalo en lugar de eliminarlo."},
                status=status.HTTP_400_BAD_REQUEST,
            )
        tipo.delete()
        record_catalog_deleted(Seccion.DOCUMENTACION, f"Tipo de documento {tipo.nombre}", request_user(request))
        return Response(status=status.HTTP_204_NO_CONTENT)

    before = {field: getattr(tipo, field) for field in DOCUMENT_TYPE_FIELDS}
    serializer = TipoDocumentoSerializer(tipo, data=request.data, partial=True)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    tipo = serializer.save()
    record_catalog_update(
        Seccion.DOCUMENTACION,
        f"Tipo de documento {before['nombre']}",
        before,
        {field: getattr(tipo, field) for field in DOCUMENT_TYPE_FIELDS},
        DOCUMENT_TYPE_FIELDS,
        request_user(request),
    )
    return Response(TipoDocumentoSerializer(tipo).data)

TEMPLATE_FIELDS = {
    "titulo": "Título",
    "cuerpo": "Contenido",
    "talon_leyenda": "Leyenda del talón",
    "firma_jugador_menor": "Firma del jugador menor",
    "mostrar_categoria": "Mostrar categoría",
}


def template_for(tipo_id):
    return get_object_or_404(PlantillaDocumento.objects.select_related("tipo_documento"), tipo_documento_id=tipo_id)


def create_template(request, tipo_id):
    tipo = get_object_or_404(TipoDocumento, pk=tipo_id)
    if has_template(tipo):
        return Response({"detail": "El tipo ya tiene una plantilla."}, status=status.HTTP_400_BAD_REQUEST)
    plantilla = PlantillaDocumento.objects.create(
        tipo_documento=tipo,
        titulo=tipo.nombre,
        talon_leyenda=default_template_legend(tipo.nombre),
    )
    record_catalog_created(Seccion.DOCUMENTACION, f"Plantilla {tipo.nombre}", request_user(request))
    return Response(PlantillaDocumentoSerializer(plantilla).data, status=status.HTTP_201_CREATED)


def _parse_guardian_ids(request):
    raw = request.query_params.get("responsables")
    if raw is None or not raw.strip():
        return None
    try:
        return {int(part.strip()) for part in raw.split(",") if part.strip()}
    except ValueError:
        raise TemplateSubjectError("Los responsables seleccionados no son válidos.")


def template_with_subject(tipo_id, persona_id, guardian_ids=None):
    plantilla = template_for(tipo_id)
    persona = get_object_or_404(Persona.objects.select_related("socio__jugador__categoria", "docente"), pk=persona_id)
    return plantilla, template_subject(plantilla.tipo_documento, persona, guardian_ids=guardian_ids)


@extend_schema(tags=["Documental / Plantillas"], request=PlantillaDocumentoSerializer, responses=PlantillaDocumentoSerializer)
@api_view(["GET", "POST", "PATCH", "DELETE"])
def plantilla_documento_detail(request, pk):
    if request.method == "POST":
        return create_template(request, pk)

    plantilla = template_for(pk)
    label = f"Plantilla {plantilla.tipo_documento.nombre}"
    if request.method == "GET":
        return Response(PlantillaDocumentoSerializer(plantilla).data)
    if request.method == "DELETE":
        plantilla.delete()
        record_catalog_deleted(Seccion.DOCUMENTACION, label, request_user(request), "Eliminada")
        return Response(status=status.HTTP_204_NO_CONTENT)

    before = {field: getattr(plantilla, field) for field in TEMPLATE_FIELDS}
    serializer = PlantillaDocumentoSerializer(plantilla, data=request.data, partial=True)
    if not serializer.is_valid():
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
    plantilla = serializer.save()
    record_catalog_update(
        Seccion.DOCUMENTACION,
        label,
        before,
        {field: getattr(plantilla, field) for field in TEMPLATE_FIELDS},
        TEMPLATE_FIELDS,
        request_user(request),
    )
    return Response(PlantillaDocumentoSerializer(plantilla).data)


@extend_schema(tags=["Documental / Plantillas"], responses={(200, "application/pdf"): bytes})
@api_view(["GET"])
def plantilla_documento_pdf(request, pk, persona_id):
    scope = request.query_params.get("alcance", FULL)
    if scope not in SCOPES:
        return Response({"detail": "El alcance debe ser completo o talon."}, status=status.HTTP_400_BAD_REQUEST)
    try:
        guardian_ids = _parse_guardian_ids(request)
        plantilla, subject = template_with_subject(pk, persona_id, guardian_ids=guardian_ids)
    except TemplateSubjectError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    response = HttpResponse(render_template_pdf(plantilla, subject, scope), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{template_filename(plantilla, subject, scope)}"'
    return response


@extend_schema(tags=["Documental / Plantillas"], responses={(200, "image/png"): bytes})
@api_view(["GET"])
def plantilla_documento_imagen(request, pk, persona_id):
    try:
        guardian_ids = _parse_guardian_ids(request)
        plantilla, subject = template_with_subject(pk, persona_id, guardian_ids=guardian_ids)
    except TemplateSubjectError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    response = HttpResponse(pdf_pages_to_png(render_template_pdf(plantilla, subject)), content_type="image/png")
    response["Content-Disposition"] = f'inline; filename="{template_filename(plantilla, subject, FULL)}.png"'
    return response


@extend_schema(tags=["Documental / Plantillas"])
@api_view(["GET"])
def plantilla_documento_destinatario(request, pk, persona_id):
    try:
        _, subject = template_with_subject(pk, persona_id)
    except TemplateSubjectError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    return Response(template_recipient(subject))


@extend_schema(tags=["Documental / Estados"], request=EstadoDocumentoSerializer, responses=EstadoDocumentoSerializer)
@api_view(["GET"])
def estado_documento_list(request):
    estados = EstadoDocumento.objects.all()
    serializer = EstadoDocumentoSerializer(estados, many=True)
    return Response(serializer.data)

from django.utils import timezone

@extend_schema(tags=["Documental / Alertas"])
@api_view(["GET"])
def alertas_count(request):
    refresh_document_states(enviar_alertas=False)
    hoy = timezone.now().date()
    dias_alerta = ConfiguracionGeneral.load().dias_alerta_documentos
    
    # Subquery to get the most recently uploaded document per persona+tipo
    latest_docs = Documento.objects.filter(
        persona=OuterRef('persona'),
        tipo_documento=OuterRef('tipo_documento')
    ).order_by('-id_documento')

    documentos = Documento.objects.filter(
        id_documento=Subquery(latest_docs.values('id_documento')[:1])
    ).exclude(fecha_vencimiento__isnull=True).select_related(
        'persona', 
        'persona__socio', 
        'persona__socio__jugador', 
        'persona__socio__jugador__estado',
        'persona__socio__estado_administrativo',
        'persona__docente',
        'persona__docente__estado'
    )
    
    vencidos = 0
    proximos = 0
    
    for doc in documentos:
        # Check active status
        persona = doc.persona
        is_active = False
        if hasattr(persona, 'socio') and hasattr(persona.socio, 'jugador'):
            if persona.socio.jugador.estado and persona.socio.jugador.estado.nombre == 'Activo':
                is_active = True
        elif hasattr(persona, 'socio'):
            if persona.socio.estado_administrativo and persona.socio.estado_administrativo.nombre == 'Activo':
                is_active = True
                
        if hasattr(persona, 'docente'):
            if persona.docente.estado and persona.docente.estado.nombre == 'Activo':
                is_active = True
                
        if not is_active:
            continue
            
        vencimiento = timezone.localtime(doc.fecha_vencimiento).date()
        dias = (vencimiento - hoy).days
        if dias < 0:
            vencidos += 1
        elif dias <= dias_alerta:
            proximos += 1

    return Response({
        "vencidos": vencidos,
        "proximos": proximos
    })


@extend_schema(tags=["Documental / Padrón"])
@api_view(["GET"])
def padron_documental(request):
    padron = build_padron_documental()
    return Response({**padron, "resumen": padron_summary(padron["personas"])})


@extend_schema(tags=["Documental / Padrón"], responses={(200, "application/pdf"): bytes})
@api_view(["GET"])
def padron_documental_pdf(request):
    try:
        filters = parse_padron_filters(request.query_params)
    except PadronFilterError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)

    generated_at = timezone.localtime()
    pdf = render_padron_pdf(build_padron_documental()["personas"], filters, generated_at)
    response = HttpResponse(pdf, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="{padron_filename(generated_at, filters["situacion"])}"'
    return response

import zipfile
import io
import os
from django.http import HttpResponse

ZIP_VIGENTES = "vigentes"
ZIP_HISTORIAL = "historial"


def documents_in_scope(persona_id, scope):
    documentos = Documento.objects.filter(persona_id=persona_id)
    if scope:
        latest_ids = documentos.values("tipo_documento").annotate(latest=Max("id_documento")).values("latest")
        documentos = documentos.filter(id_documento__in=latest_ids) if scope == ZIP_VIGENTES else documentos.exclude(id_documento__in=latest_ids)
    return documentos.exclude(archivoUrl='')


@extend_schema(tags=["Documental / Exportar"])
@api_view(["GET"])
def download_zip(request, persona_id):
    scope = request.query_params.get("alcance", "")
    if scope not in ("", ZIP_VIGENTES, ZIP_HISTORIAL):
        return Response({'detail': 'El alcance debe ser vigentes o historial.'}, status=400)
    documentos = documents_in_scope(persona_id, scope)

    person = Persona.objects.filter(pk=persona_id).first()
    include_photo = bool(
        scope in ("", ZIP_VIGENTES)
        and person
        and person.foto
        and person.foto.storage.exists(person.foto.name)
    )

    if not documentos.exists() and not include_photo:
        return Response({'detail': 'No hay documentos con archivos adjuntos.'}, status=404)

    zip_buffer = io.BytesIO()
    files_added = 0
    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        if include_photo:
            photo_path = person.foto.path
            ext = os.path.splitext(photo_path)[1] or ".jpg"
            clean_name = f"Foto_Carnet_{person.apellido}_{person.nombre}".strip("_")
            zip_file.write(photo_path, arcname=f"{clean_name}{ext}")
            files_added += 1

        for doc in documentos:
            if doc.archivoUrl and doc.archivoUrl.storage.exists(doc.archivoUrl.name):
                file_path = doc.archivoUrl.path
                file_name = os.path.basename(file_path)
                zip_file.write(file_path, arcname=file_name)
                files_added += 1

    if files_added == 0:
        return Response({'detail': 'No hay documentos físicos válidos para descargar.'}, status=404)

    response = HttpResponse(zip_buffer.getvalue(), content_type='application/zip')
    suffix = f"_{scope}" if scope else ""
    response['Content-Disposition'] = f'attachment; filename="documentos_persona_{persona_id}{suffix}.zip"'
    return response


def _is_document_expired(doc, now):
    if doc.estado_documento and doc.estado_documento.nombre == "Vencido":
        return True
    return doc.fecha_vencimiento is not None and doc.fecha_vencimiento < now


def players_zip_response(jugadores_qs, group_label, file_name):
    jugadores = list(jugadores_qs.select_related("socio__persona"))

    zip_buffer = io.BytesIO()
    files_added = 0
    expired_omitted = 0
    now = timezone.now()

    with zipfile.ZipFile(zip_buffer, "w", zipfile.ZIP_DEFLATED) as zip_file:
        for jugador in jugadores:
            persona = jugador.socio.persona
            folder_name = f"{persona.apellido}_{persona.nombre}_{persona.dni}".strip("_")
            docs = documents_in_scope(persona.pk, ZIP_VIGENTES)

            if persona.foto and persona.foto.storage.exists(persona.foto.name):
                photo_path = persona.foto.path
                ext = os.path.splitext(photo_path)[1] or ".jpg"
                zip_file.write(
                    photo_path,
                    arcname=f"{folder_name}/Foto_Carnet_{persona.apellido}_{persona.nombre}{ext}",
                )
                files_added += 1

            for doc in docs:
                if doc.archivoUrl and doc.archivoUrl.storage.exists(doc.archivoUrl.name):
                    if _is_document_expired(doc, now):
                        expired_omitted += 1
                        continue
                    file_path = doc.archivoUrl.path
                    tipo_slug = doc.tipo_documento.nombre.strip().replace(" ", "_") if doc.tipo_documento else "Documento"
                    ext = os.path.splitext(file_path)[1] or ""
                    doc_name = f"{tipo_slug}_{persona.apellido}_{persona.nombre}{ext}"
                    zip_file.write(file_path, arcname=f"{folder_name}/{doc_name}")
                    files_added += 1

    if files_added == 0:
        detail = (
            f'Todos los documentos cargados para los jugadores de {group_label} están vencidos.'
            if expired_omitted > 0
            else f'No hay documentos ni fotos cargadas para los jugadores de {group_label}.'
        )
        return Response({'detail': detail}, status=status.HTTP_404_NOT_FOUND)

    response = HttpResponse(zip_buffer.getvalue(), content_type='application/zip')
    response['Content-Disposition'] = f'attachment; filename="{file_name}"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition, X-Documentos-Vencidos"
    response["X-Documentos-Vencidos"] = str(expired_omitted)
    return response


@extend_schema(tags=["Documental / Exportar"])
@api_view(["GET"])
def download_categoria_zip(request, categoria_id):
    from padron.models import Categoria
    from padron.services import category_scope
    categoria = get_object_or_404(Categoria, pk=categoria_id)
    try:
        scope = category_scope(categoria, request.query_params.get("jugadores"))
    except LeagueScopeError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    return players_zip_response(scope.jugadores, scope.label, f"documentacion_{scope.slug}.zip")


@extend_schema(tags=["Documental / Exportar"])
@api_view(["GET"])
def download_liga_zip(request, liga_id):
    from padron.models import Liga
    liga = get_object_or_404(Liga, pk=liga_id)
    try:
        scope = league_scope(liga, request.query_params.get("jugadores"))
    except LeagueScopeError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    return players_zip_response(scope.jugadores, scope.label, f"documentacion_{scope.slug}.zip")
