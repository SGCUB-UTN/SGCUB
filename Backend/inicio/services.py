import json
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path

from django.conf import settings
from django.db.models import Count, Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from comunicaciones.models import CanalNotificacion, EnvioNotificacion, EstadoNotificacion, OrigenNotificacion
from documental.services import (
    FALTANTE,
    PERFIL_DOCENTE,
    PERFIL_JUGADOR,
    POR_VENCER,
    PROFILES,
    VENCIDO,
    VIGENTE,
    build_padron_documental,
)
from finanzas.financial_summary import month_income
from finanzas.generators import PERIOD_FORMAT
from finanzas.models import EjecucionTareaCuota, OrigenEjecucionChoices, TipoTareaCuotaChoices
from finanzas.period_summary import cuota_situation
from finanzas.tasks import MEMBER_GROUPS, active_socios, member_group
from padron.models import RecategorizacionEjecucion, get_anio_actual
from padron.services import categories_status, mark_stale_runs_as_failed

MAIL_FAILURE_DAYS = 7
BACKUP_STALE_HOURS = 36
BACKUP_STATUS_FILE = "backup_status.json"


def member_counts():
    counts = dict.fromkeys(MEMBER_GROUPS, 0)
    for socio in active_socios():
        counts[member_group(socio)] += 1
    return counts


def recategorization_status(year):
    mark_stale_runs_as_failed()
    latest = (
        RecategorizacionEjecucion.objects.filter(anio=year)
        .exclude(estado=RecategorizacionEjecucion.EstadoChoices.FALLIDA)
        .order_by("-fecha_inicio", "-pk")
        .first()
    )
    return {"executed": latest is not None, "status": latest.estado if latest else None}


def last_generation():
    run = EjecucionTareaCuota.objects.filter(
        tipo=TipoTareaCuotaChoices.GENERACION,
        origen=OrigenEjecucionChoices.AUTOMATICA,
    ).first()
    if run is None:
        return None
    return {
        "period": run.periodo,
        "executed_at": run.fecha_inicio,
        "successful": run.exitosa,
        "summary": run.resumen,
    }


def mail_failures(now):
    failures = EnvioNotificacion.objects.filter(
        canal=CanalNotificacion.MAIL,
        estado=EstadoNotificacion.FALLIDA,
        notificacion__origen=OrigenNotificacion.AUTOMATICA,
        fecha_envio__gte=now - timedelta(days=MAIL_FAILURE_DAYS),
    ).aggregate(count=Count("pk"), last_failure_at=Max("fecha_envio"))
    return {"days": MAIL_FAILURE_DAYS, **failures}


def latest_dump(backup_dir):
    dumps = list((backup_dir / "db").glob("*.dump"))
    return max(dumps, key=lambda dump: dump.stat().st_mtime, default=None)


def last_backup_attempt(backup_dir):
    try:
        data = json.loads((backup_dir / BACKUP_STATUS_FILE).read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    return {
        "successful": data.get("successful") is True,
        "finished_at": parse_datetime(str(data.get("finished_at") or "")),
        "error": data.get("error"),
    }


def backup_status(now):
    if not settings.BACKUP_DIR:
        return {"configured": False}
    backup_dir = Path(settings.BACKUP_DIR)
    dump = latest_dump(backup_dir)
    last_backup_at = None
    if dump is not None:
        last_backup_at = datetime.fromtimestamp(dump.stat().st_mtime, tz=timezone.get_current_timezone())
    return {
        "configured": True,
        "stale_hours": BACKUP_STALE_HOURS,
        "last_backup_at": last_backup_at,
        "last_backup_size": dump.stat().st_size if dump else None,
        "stale": last_backup_at is None or now - last_backup_at > timedelta(hours=BACKUP_STALE_HOURS),
        "last_attempt": last_backup_attempt(backup_dir),
    }


def documentation_status():
    personas = build_padron_documental()["personas"]
    profiles = {perfil: {"total": 0, "up_to_date": 0} for perfil in PROFILES}
    documents = Counter()
    for persona in personas:
        profiles[persona["perfil"]]["total"] += 1
        profiles[persona["perfil"]]["up_to_date"] += int(persona["habilitado"])
        documents.update(documento["estado"] for documento in persona["documentos"])
    return {
        "players": profiles[PERFIL_JUGADOR],
        "teachers": profiles[PERFIL_DOCENTE],
        "documents": {
            "valid": documents[VIGENTE],
            "expiring": documents[POR_VENCER],
            "missing": documents[FALTANTE],
            "expired": documents[VENCIDO],
        },
    }


def home_summary():
    now = timezone.now()
    year = get_anio_actual()
    period = timezone.localdate().strftime(PERIOD_FORMAT)
    return {
        "members": member_counts(),
        "cuotas": cuota_situation(period),
        "income": month_income(period),
        "alerts": {
            "categories_updated": categories_status()["actualizadas"],
            "recategorization": recategorization_status(year),
            "last_generation": last_generation(),
            "mail_failures": mail_failures(now),
            "backup": backup_status(now),
        },
        "documentation": documentation_status(),
    }
