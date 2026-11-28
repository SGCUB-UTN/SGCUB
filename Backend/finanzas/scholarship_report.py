from decimal import Decimal

from django.db.models import Max, Q, Sum
from django.utils import timezone

from padron.models import ESTADO_ADMINISTRATIVO_ACTIVO, Categoria, Socio

from .delinquency import AFFILIATION_LABELS, NO_CATEGORY, PLAYER_TYPE, SOCIO_TYPE
from .models import Beca, EstadoBecaChoices, ItemCuota

STATE_LABELS = {
    "vigentes": "Activas",
    "finalizadas": "Finalizadas",
    "canceladas": "Canceladas",
    "todas": "Todas",
}
MODE_LABELS = {
    "todas": "Monto fijo y porcentaje",
    "porcentaje": "Porcentaje",
    "monto": "Monto fijo",
}
MONTHS = ["Enero", "Febrero", "Marzo", "Abril", "Mayo", "Junio", "Julio", "Agosto", "Septiembre", "Octubre", "Noviembre", "Diciembre"]
CURRENT = "Vigente"
SCHEDULED = "Programada"
FINISHED = "Finalizada"
CANCELLED = "Cancelada"
SOCIOS_GROUP = "Socios sin categoría deportiva"


class ReporteBecasInvalidoError(Exception):
    pass


def parse_month(value, today):
    if not value:
        return today.strftime("%Y-%m")
    try:
        year, month = (int(part) for part in value.split("-"))
    except ValueError:
        raise ReporteBecasInvalidoError("El mes debe tener el formato AAAA-MM.") from None
    if not 1 <= month <= 12 or not 1900 <= year <= 9999:
        raise ReporteBecasInvalidoError("El mes debe tener el formato AAAA-MM.")
    return f"{year:04d}-{month:02d}"


def parse_scholarship_params(query_params, today=None):
    today = today or timezone.localdate()
    state = query_params.get("estado", "vigentes").strip().lower()
    if state not in STATE_LABELS:
        raise ReporteBecasInvalidoError("El estado debe ser vigentes, finalizadas, canceladas o todas.")
    affiliation = query_params.get("tipo", "todos").strip().lower()
    if affiliation not in AFFILIATION_LABELS:
        raise ReporteBecasInvalidoError("El tipo debe ser todos, socios o jugadores.")
    mode = query_params.get("modalidad", "todas").strip().lower()
    if mode not in MODE_LABELS:
        raise ReporteBecasInvalidoError("La modalidad debe ser todas, porcentaje o monto.")

    params = {
        "state": state,
        "affiliation": affiliation,
        "mode": mode,
        "month": parse_month(query_params.get("mes", "").strip(), today),
    }
    category_id = query_params.get("categoria_id", "").strip()
    if category_id:
        if not category_id.isdigit() or int(category_id) <= 0:
            raise ReporteBecasInvalidoError("Debe indicar una categoría válida.")
        params["category_id"] = int(category_id)
    return params


def effective_state(scholarship, today):
    if scholarship.estado == EstadoBecaChoices.CANCELADA:
        return CANCELLED
    if scholarship.estado == EstadoBecaChoices.FINALIZADA or (scholarship.fecha_fin and scholarship.fecha_fin < today):
        return FINISHED
    if scholarship.fecha_aplicacion > today:
        return SCHEDULED
    return CURRENT


def matches_state(state, label):
    if state == "vigentes":
        return label in (CURRENT, SCHEDULED)
    if state == "finalizadas":
        return label == FINISHED
    if state == "canceladas":
        return label == CANCELLED
    return True


def scope_filter(prefix, affiliation, category_id):
    condition = Q()
    if affiliation == "socios":
        condition &= Q(**{f"{prefix}jugador__isnull": True})
    elif affiliation == "jugadores":
        condition &= Q(**{f"{prefix}jugador__isnull": False})
    if category_id:
        condition &= Q(**{f"{prefix}jugador__categoria_id": category_id}) | Q(**{f"{prefix}jugador__categoria_secundaria_id": category_id})
    return condition


def short_category_label(category):
    if not category:
        return None
    return f"{category.nombre} ({category.genero})" if category.genero else category.nombre


def player_categories(player):
    labels = [short_category_label(category) for category in (player.categoria, player.categoria_secundaria)]
    return [label for label in labels if label]


def period_of(value):
    return value.strftime("%Y-%m") if value else None


def filter_scholarships(affiliation, mode, category_id=None):
    scholarships = (
        Beca.objects.filter(scope_filter("socio__", affiliation, category_id), reemplazo__isnull=True)
        .select_related(
            "socio__persona",
            "socio__estado_administrativo",
            "socio__jugador__categoria",
            "socio__jugador__categoria_secundaria",
        )
    )
    if mode == "porcentaje":
        scholarships = scholarships.filter(porcentaje__isnull=False)
    elif mode == "monto":
        scholarships = scholarships.filter(monto__isnull=False)
    return scholarships.order_by("socio__persona__apellido", "socio__persona__nombre", "-fecha_aplicacion")


def lineage_ids(scholarship, by_id):
    ids = []
    current = scholarship
    while current is not None:
        ids.append(current.pk)
        current = by_id.get(current.beca_anterior_id) if current.beca_anterior_id else None
    return ids


def discounted_by_scholarship(scholarship_ids, period_filter):
    totals = (
        ItemCuota.objects.filter(beca_id__in=scholarship_ids, es_descuento=True, **period_filter)
        .values("beca_id")
        .annotate(total=Sum("monto"))
    )
    return {row["beca_id"]: row["total"] for row in totals}


def last_applied_by_scholarship(scholarship_ids):
    rows = (
        ItemCuota.objects.filter(beca_id__in=scholarship_ids, es_descuento=True)
        .values("beca_id")
        .annotate(last=Max("cuota__periodo"))
    )
    return {row["beca_id"]: row["last"] for row in rows}


def last_applied_for(lineage, last_periods):
    periods = [last_periods[scholarship_id] for scholarship_id in lineage if last_periods.get(scholarship_id)]
    return max(periods) if periods else None


def discount_label(scholarship):
    if scholarship.porcentaje is not None:
        return f"{scholarship.porcentaje.normalize():f}%".replace(".", ",")
    return None


def report_row(scholarship, state_label, month_amount, year_amount, last_applied=None):
    socio = scholarship.socio
    player = getattr(socio, "jugador", None)
    categories = player_categories(player) if player else []
    return {
        "beca_id": scholarship.beca_id,
        "socio_id": socio.socio_id,
        "jugador_id": player.jugador_id if player else None,
        "numero_socio": socio.numero_socio,
        "nombre": socio.persona.nombre,
        "apellido": socio.persona.apellido,
        "dni": socio.persona.dni,
        "tipo": PLAYER_TYPE if player else SOCIO_TYPE,
        "categoria_id": player.categoria_id if player and player.categoria_id else None,
        "categoria_principal": categories[0] if categories else NO_CATEGORY,
        "categoria_deportiva": ", ".join(categories) or NO_CATEGORY,
        "socio_activo": socio.estado_administrativo.nombre == ESTADO_ADMINISTRATIVO_ACTIVO,
        "modalidad": "Porcentaje" if scholarship.porcentaje is not None else "MontoFijo",
        "porcentaje": scholarship.porcentaje,
        "monto": scholarship.monto,
        "descuento": discount_label(scholarship),
        "bonificado_mes": month_amount,
        "bonificado_anio": year_amount,
        "fecha_aplicacion": scholarship.fecha_aplicacion,
        "fecha_fin": scholarship.fecha_fin,
        "periodo_desde": period_of(scholarship.fecha_aplicacion),
        "periodo_hasta": period_of(scholarship.fecha_fin),
        "ultimo_periodo_aplicado": last_applied,
        "motivo": scholarship.motivo,
        "autorizado_por": scholarship.autorizado_por,
        "estado": state_label,
        "motivo_cancelacion": scholarship.motivo_cancelacion,
        "fecha_cancelacion": timezone.localtime(scholarship.fecha_cancelacion).date() if scholarship.fecha_cancelacion else None,
        "cancelado_por": scholarship.cancelado_por,
    }


def amount_for(lineage, totals):
    return sum((totals.get(scholarship_id, Decimal("0.00")) for scholarship_id in lineage), Decimal("0.00"))


def by_category(rows):
    groups = {}
    for row in rows:
        name = row["categoria_principal"] if row["tipo"] == PLAYER_TYPE else SOCIOS_GROUP
        group = groups.setdefault(name, {"nombre": name, "becados": set(), "monto": Decimal("0.00")})
        group["becados"].add(row["socio_id"])
        group["monto"] += row["bonificado_mes"]
    result = [{**group, "becados": len(group["becados"])} for group in groups.values()]
    return sorted(result, key=lambda group: (-group["becados"], -group["monto"], group["nombre"]))


def roster_size(affiliation, category_id):
    return Socio.objects.filter(
        estado_administrativo__nombre__iexact=ESTADO_ADMINISTRATIVO_ACTIVO,
    ).filter(scope_filter("", affiliation, category_id)).count()


def share_of(part, total):
    if not total:
        return Decimal("0.0")
    return (Decimal(part * 100) / Decimal(total)).quantize(Decimal("0.1"))


def month_label(month):
    year, number = month.split("-")
    return f"{MONTHS[int(number) - 1]} {year}"


def scope_label(affiliation, category_id=None):
    if category_id:
        category = Categoria.objects.filter(pk=category_id).first()
        if category:
            return f"Categoría {short_category_label(category)}"
    return AFFILIATION_LABELS[affiliation]


def scholarship_report(state, affiliation, mode, month, category_id=None, today=None):
    today = today or timezone.localdate()
    all_scholarships = list(Beca.objects.only("beca_id", "beca_anterior_id"))
    by_id = {scholarship.pk: scholarship for scholarship in all_scholarships}
    scholarships = list(filter_scholarships(affiliation, mode, category_id))
    lineages = {scholarship.pk: lineage_ids(scholarship, by_id) for scholarship in scholarships}
    tracked = [scholarship_id for lineage in lineages.values() for scholarship_id in lineage]
    month_totals = discounted_by_scholarship(tracked, {"cuota__periodo": month})
    year = month[:4]
    year_totals = discounted_by_scholarship(tracked, {"cuota__periodo__gte": f"{year}-01", "cuota__periodo__lte": f"{year}-12"})
    last_periods = last_applied_by_scholarship(tracked)

    all_rows = []
    for scholarship in scholarships:
        lineage = lineages[scholarship.pk]
        label = effective_state(scholarship, today)
        all_rows.append(report_row(
            scholarship, label, amount_for(lineage, month_totals), amount_for(lineage, year_totals), last_applied_for(lineage, last_periods),
        ))
    rows = [row for row in all_rows if matches_state(state, row["estado"])]
    active_rows = [row for row in all_rows if matches_state("vigentes", row["estado"])]
    current_socios = {row["socio_id"] for row in active_rows if row["socio_activo"]}

    roster = roster_size(affiliation, category_id)
    return {
        "filas": rows,
        "fecha": timezone.localtime(),
        "estado": STATE_LABELS[state],
        "tipo": AFFILIATION_LABELS[affiliation],
        "alcance": scope_label(affiliation, category_id),
        "modalidad": MODE_LABELS[mode],
        "mes": month,
        "mes_label": month_label(month),
        "becados": len({row["socio_id"] for row in rows}),
        "becados_vigentes": len(current_socios),
        "padron": roster,
        "porcentaje_padron": share_of(len(current_socios), roster),
        "bonificado_mes": sum((row["bonificado_mes"] for row in all_rows), Decimal("0.00")),
        "bonificado_anio": sum((row["bonificado_anio"] for row in all_rows), Decimal("0.00")),
        "categorias": by_category(active_rows),
    }
