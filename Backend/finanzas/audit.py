from auditoria.models import ModuloAuditoriaChoices
from auditoria.services import AuditEntity, record_event


def record_transaction(
    action, description, user=None, responsable="", socio=None, amount=None, reference="", detail=None,
    reason="", entity=None,
):
    return record_event(
        ModuloAuditoriaChoices.FINANZAS,
        action,
        description,
        entity=entity or AuditEntity("", None, reference),
        reason=reason,
        authorizer_name=responsable,
        socio=socio,
        amount=amount,
        detail=detail,
        user=user,
    )
