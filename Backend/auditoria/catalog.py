from django.db.models import Q

from .models import AccionAuditoriaChoices as Accion
from .models import ModuloAuditoriaChoices as Modulo

TONO_NEUTRO = "neutro"
TONO_ALERTA = "alerta"
TONO_ERROR = "error"

ACTION_MODULES = {
    Modulo.FINANZAS: [
        Accion.PAGO_REGISTRADO,
        Accion.PAGO_REVERTIDO,
        Accion.INGRESO_REGISTRADO,
        Accion.INGRESO_ANULADO,
        Accion.NOTA_CREDITO_EMITIDA,
        Accion.DEVOLUCION_REGISTRADA,
        Accion.DEVOLUCION_CANCELADA,
        Accion.BECA_OTORGADA,
        Accion.BECA_MODIFICADA,
        Accion.BECA_CANCELADA,
        Accion.BECA_FINALIZADA,
        Accion.DESCUENTO_ASIGNADO,
        Accion.DESCUENTO_MODIFICADO,
        Accion.ITEM_ANULADO,
        Accion.CONDONACION_MORA,
        Accion.RECARGO_APLICADO,
        Accion.CUOTA_CREADA,
        Accion.CUOTA_REPROGRAMADA,
        Accion.CUOTA_ELIMINADA,
        Accion.CONFIGURACION_VERSIONADA,
        Accion.CONFIGURACION_REVERTIDA,
    ],
    Modulo.PADRON: [
        Accion.SOCIO_ALTA,
        Accion.SOCIO_BAJA,
        Accion.SOCIO_REACTIVADO,
        Accion.JUGADOR_ALTA,
        Accion.JUGADOR_BAJA,
        Accion.JUGADOR_BAJA_PARCIAL,
        Accion.JUGADOR_REACTIVADO,
        Accion.JUGADOR_CATEGORIA,
        Accion.DOCENTE_ALTA,
        Accion.DOCENTE_BAJA,
        Accion.DOCENTE_REACTIVADO,
    ],
    Modulo.CONFIGURACION: [
        Accion.CONFIGURACION_MODIFICADA,
        Accion.CATEGORIA_EXENCION,
        Accion.CATALOGO_ALTA,
        Accion.CATALOGO_MODIFICADO,
        Accion.CATALOGO_ELIMINADO,
    ],
}

ACTION_TONES = {
    **dict.fromkeys(
        [
            Accion.PAGO_REVERTIDO,
            Accion.INGRESO_ANULADO,
            Accion.DEVOLUCION_CANCELADA,
            Accion.BECA_CANCELADA,
            Accion.ITEM_ANULADO,
            Accion.CUOTA_ELIMINADA,
            Accion.CONFIGURACION_REVERTIDA,
            Accion.CATALOGO_ELIMINADO,
            Accion.SOCIO_BAJA,
            Accion.JUGADOR_BAJA,
            Accion.JUGADOR_BAJA_PARCIAL,
            Accion.DOCENTE_BAJA,
        ],
        TONO_ERROR,
    ),
    **dict.fromkeys(
        [
            Accion.BECA_MODIFICADA,
            Accion.DESCUENTO_MODIFICADO,
            Accion.CONDONACION_MORA,
            Accion.CUOTA_REPROGRAMADA,
            Accion.CONFIGURACION_VERSIONADA,
            Accion.CONFIGURACION_MODIFICADA,
            Accion.CATEGORIA_EXENCION,
            Accion.CATALOGO_MODIFICADO,
        ],
        TONO_ALERTA,
    ),
}

ROUTINE_ACTIONS = [Accion.CUOTA_CREADA, Accion.RECARGO_APLICADO, Accion.BECA_FINALIZADA]


def action_tone(action):
    return ACTION_TONES.get(action, TONO_NEUTRO)


MIGRATED_KEY = "migrado_de"


def automatic_events():
    no_one = Q(usuario__isnull=True, autorizante__isnull=True, autorizante_nombre="") & ~Q(detalle__has_key=MIGRATED_KEY)
    return no_one | Q(accion__in=ROUTINE_ACTIONS)


def is_automatic(event):
    no_one = event.usuario_id is None and event.autorizante_id is None and not event.autorizante_nombre
    return (no_one and MIGRATED_KEY not in event.detalle) or event.accion in ROUTINE_ACTIONS
