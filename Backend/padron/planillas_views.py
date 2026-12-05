from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view
from rest_framework.response import Response

from .models import Categoria, Jugador, Liga, TIPO_BAJA_COMPLETA
from .planillas_eligibility import apto_fisico_vencimiento, tiene_apto_fisico_vigente
from .planillas_pdf import generar_planilla_jugador_pdf, generar_planillas_categoria_pdf
from .services import ACTIVE_OR_PARTIAL_LEAVE, LeagueScopeError, category_scope, league_scope


@extend_schema(tags=["Padron / Planillas"])
@api_view(["GET"])
def estado_jugador_planilla_view(request, pk):
    """Devuelve si el jugador cuenta con apto físico vigente y habilitación para descargar su planilla."""
    jugador = get_object_or_404(Jugador.objects.select_related("socio__estado_administrativo", "estado"), pk=pk)
    if jugador.deactivation_type == TIPO_BAJA_COMPLETA:
        return Response({
            "jugador_id": jugador.pk,
            "apto_fisico_vigente": False,
            "motivo": "Bloqueado: el jugador se encuentra dado de baja completa.",
            "vencimiento": apto_fisico_vencimiento(jugador),
        })
    puede, motivo = tiene_apto_fisico_vigente(jugador)
    vencimiento = apto_fisico_vencimiento(jugador)

    return Response({
        "jugador_id": jugador.pk,
        "apto_fisico_vigente": puede,
        "motivo": motivo,
        "vencimiento": vencimiento,
    })


@extend_schema(tags=["Padron / Planillas"])
@api_view(["GET", "POST"])
def exportar_planilla_jugador_view(request, pk):
    """
    Genera y descarga la planilla de datos de un jugador en formato PDF.
    Bloquea con 400 si está de baja completa o no posee apto físico vigente.
    """
    jugador = get_object_or_404(
        Jugador.objects.select_related(
            "socio__persona__genero",
            "socio__persona__domicilio__localidad",
            "socio__estado_administrativo",
            "categoria",
            "categoria_secundaria",
            "estado",
        ),
        pk=pk,
    )

    if jugador.deactivation_type == TIPO_BAJA_COMPLETA:
        return Response(
            {"detail": "No se puede descargar la planilla de un jugador con baja completa."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    puede, motivo = tiene_apto_fisico_vigente(jugador)
    if not puede:
        return Response(
            {"detail": motivo or "El jugador no posee apto físico vigente cargado."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    pdf_bytes = generar_planilla_jugador_pdf(jugador)
    dni = jugador.socio.persona.dni or str(jugador.pk)
    apellido = jugador.socio.persona.apellido.strip().replace(" ", "_") or "jugador"

    response = HttpResponse(pdf_bytes, content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="planilla_jugador_{dni}_{apellido}.pdf"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition"
    return response


PLANILLA_RELATED = (
    "socio__persona__genero",
    "socio__persona__domicilio__localidad",
    "socio__estado_administrativo",
    "categoria",
    "categoria_secundaria",
    "estado",
)


def planillas_response(jugadores_qs, group_label, file_slug):
    jugadores = list(
        jugadores_qs.filter(ACTIVE_OR_PARTIAL_LEAVE)
        .select_related(*PLANILLA_RELATED)
        .order_by("socio__persona__apellido", "socio__persona__nombre")
    )
    aptos = [j for j in jugadores if tiene_apto_fisico_vigente(j)[0]]
    if not aptos:
        return Response(
            {"detail": f"No hay jugadores en {group_label} con apto físico vigente."},
            status=status.HTTP_400_BAD_REQUEST,
        )

    response = HttpResponse(generar_planillas_categoria_pdf(aptos), content_type="application/pdf")
    response["Content-Disposition"] = f'attachment; filename="planillas_jugadores_{file_slug}.pdf"'
    response["Access-Control-Expose-Headers"] = "Content-Disposition, X-Total-Aptos, X-Total-Excluidos"
    response["X-Total-Aptos"] = str(len(aptos))
    response["X-Total-Excluidos"] = str(len(jugadores) - len(aptos))
    return response


@extend_schema(tags=["Padron / Planillas"])
@api_view(["GET"])
def exportar_planillas_categoria_view(request, pk):
    categoria = get_object_or_404(Categoria, pk=pk)
    try:
        scope = category_scope(categoria, request.query_params.get("jugadores"))
    except LeagueScopeError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    return planillas_response(scope.jugadores, scope.label, scope.slug)


@extend_schema(tags=["Padron / Planillas"])
@api_view(["GET"])
def exportar_planillas_liga_view(request, pk):
    liga = get_object_or_404(Liga, pk=pk)
    try:
        scope = league_scope(liga, request.query_params.get("jugadores"))
    except LeagueScopeError as error:
        return Response({"detail": str(error)}, status=status.HTTP_400_BAD_REQUEST)
    return planillas_response(scope.jugadores, scope.label, scope.slug)
