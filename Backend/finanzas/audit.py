from auditoria.models import EntidadAuditoriaChoices as Entidad
from auditoria.models import ModuloAuditoriaChoices
from auditoria.services import AuditEntity, record_event


def cuota_entity(cuota):
    return AuditEntity(Entidad.CUOTA, cuota.pk, f"Cuota {cuota.periodo}")


def payment_entity(payment, code, income=False):
    return AuditEntity(Entidad.INGRESO if income else Entidad.PAGO, payment.pk, code)


def refund_entity(refund, code):
    return AuditEntity(Entidad.DEVOLUCION, refund.pk, code)


def scholarship_entity(scholarship):
    root = scholarship
    while root.beca_anterior_id:
        root = root.beca_anterior
    return AuditEntity(Entidad.BECA, root.pk, f"Beca #{root.pk}")


def configuration_entity(configuration):
    return AuditEntity(
        Entidad.CONFIGURACION_FINANCIERA, configuration.pk, f"Configuración desde {configuration.periodo_vigencia}",
    )


def record_transaction(
    action, description, user=None, responsable="", socio=None, amount=None, detail=None, reason="", entity=None,
):
    return record_event(
        ModuloAuditoriaChoices.FINANZAS,
        action,
        description,
        entity=entity,
        reason=reason,
        authorizer_name=responsable,
        socio=socio,
        amount=amount,
        detail=detail,
        user=user,
    )
