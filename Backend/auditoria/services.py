import contextvars
import logging
from contextlib import contextmanager
from dataclasses import dataclass
from decimal import Decimal
from functools import wraps
from typing import NamedTuple

from .models import EventoAuditoria

logger = logging.getLogger("auditoria")


class AuditEntity(NamedTuple):
    kind: str
    pk: int | None = None
    label: str = ""


@dataclass(frozen=True)
class AuditState:
    user: object = None
    cause: EventoAuditoria | None = None


_state = contextvars.ContextVar("audit_state", default=AuditState())


def json_safe(value):
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, dict):
        return {key: json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [json_safe(item) for item in value]
    if hasattr(value, "isoformat"):
        return value.isoformat()
    return value


def acting_user(user):
    return user if getattr(user, "is_authenticated", False) else None


def display_name(user):
    if user is None:
        return ""
    return (user.get_full_name().strip() or user.get_username())[:120]


def current_user():
    return _state.get().user


def current_cause():
    return _state.get().cause


@contextmanager
def audit_context(user=None, cause=None):
    outer = _state.get()
    token = _state.set(AuditState(
        user=acting_user(user) or outer.user,
        cause=outer.cause or cause,
    ))
    try:
        yield
    finally:
        _state.reset(token)


def with_request_user(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        with audit_context(request.user):
            return view(request, *args, **kwargs)
    return wrapper


def preserve_audit_context(func):
    context = contextvars.copy_context()
    return lambda *args, **kwargs: context.run(func, *args, **kwargs)


def record_event(
    module,
    action,
    description,
    *,
    entity=None,
    reason="",
    authorizer=None,
    authorizer_name="",
    socio=None,
    amount=None,
    changes=None,
    detail=None,
    user=None,
):
    state = _state.get()
    user = acting_user(user) or state.user
    if isinstance(authorizer, str):
        authorizer, authorizer_name = None, authorizer_name or authorizer
    authorizer = acting_user(authorizer)
    entity = entity or AuditEntity("")
    event = EventoAuditoria.objects.create(
        modulo=module,
        accion=action,
        descripcion=description[:300],
        motivo=(reason or "")[:300],
        usuario=user,
        autorizante=authorizer,
        autorizante_nombre=(display_name(authorizer) or authorizer_name or "")[:120],
        entidad_tipo=entity.kind,
        entidad_id=entity.pk,
        entidad_etiqueta=(entity.label or "")[:80],
        socio=socio,
        monto=amount,
        causa=state.cause,
        cambios=json_safe(changes or []),
        detalle=json_safe(detail or {}),
    )
    logger.info(
        "%s | %s | usuario=%s | autorizante=%s | motivo=%s | entidad=%s#%s | socio=%s | monto=%s | causa=%s",
        action,
        event.descripcion,
        display_name(user) or "Sistema",
        event.autorizante_nombre or "-",
        event.motivo or "-",
        event.entidad_tipo or "-",
        event.entidad_id or "-",
        getattr(socio, "pk", None) or "-",
        amount if amount is not None else "-",
        event.causa_id or "-",
    )
    return event
