from decimal import Decimal

from django.db.models import Q
from django.utils import timezone

from configuracion.models import ConfiguracionGeneral
from padron.models import ESTADO_ADMINISTRATIVO_ACTIVO, Categoria, Socio

from .models import OVERDUE_CUOTA_STATES, Cuota, EstadoCuotaChoices
from .services import pending_amounts, unpaid_late_fees

SCOPE_LABELS = {
    "activos": "Todos los socios",
    "categoria": "Categoría",
}
GENDER_LABELS = {
    "M": "Todas las masculinas",
    "F": "Todas las femeninas",
}
AFFILIATION_LABELS = {
    "todos": "Socios y jugadores",
    "socios": "Solo socios",
    "jugadores": "Solo jugadores",
}
PERIOD_LABELS = {
    "mensual": "Mensual",
    "trimestral": "Trimestral",
    "anual": "Anual",
}
MONTH_NAMES = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre", "octubre", "noviembre", "diciembre"]
NO_CATEGORY = "Sin categoría"
PLAYER_TYPE = "Jugador"
SOCIO_TYPE = "Socio"


class ReporteMorosidadInvalidoError(Exception):
    pass


def parse_positive_int(value, message):
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ReporteMorosidadInvalidoError(message) from None
    if number <= 0:
        raise ReporteMorosidadInvalidoError(message)
    return number


def parse_period_window(period_type, reference):
    """Returns the first and last cuota period (AAAA-MM) the report covers, and its label."""
    reference = reference.strip().upper()
    try:
        if period_type == "mensual":
            year, month = (int(part) for part in reference.split("-"))
            if not 1 <= month <= 12:
                raise ValueError
            start = end = (year, month)
            label = f"{month:02d}/{year}"
            short = f"{MONTH_NAMES[month - 1]} {year}"
        elif period_type == "trimestral":
            year, quarter = reference.split("-T")
            year, quarter = int(year), int(quarter)
            if not 1 <= quarter <= 4:
                raise ValueError
            start, end = (year, quarter * 3 - 2), (year, quarter * 3)
            label = f"{quarter}° trimestre {year}"
            short = label
        else:
            year = int(reference)
            start, end = (year, 1), (year, 12)
            label = str(year)
            short = label
    except ValueError:
        raise ReporteMorosidadInvalidoError("La referencia del período no es válida.") from None
    if not 1900 <= year <= 9999:
        raise ReporteMorosidadInvalidoError("La referencia del período no es válida.")
    return {
        "start": f"{start[0]:04d}-{start[1]:02d}",
        "end": f"{end[0]:04d}-{end[1]:02d}",
        "label": f"{PERIOD_LABELS[period_type]} · {label}",
        "short": short,
    }


def parse_delinquency_params(query_params):
    scope = query_params.get("alcance", "activos").strip().lower()
    if scope not in SCOPE_LABELS:
        raise ReporteMorosidadInvalidoError("El alcance debe ser activos o categoria.")
    affiliation = query_params.get("tipo", "todos").strip().lower()
    if affiliation not in AFFILIATION_LABELS:
        raise ReporteMorosidadInvalidoError("El tipo debe ser todos, socios o jugadores.")

    include_inactive = query_params.get("bajas", "").strip().lower()
    if include_inactive not in ("", "0", "1", "true", "false"):
        raise ReporteMorosidadInvalidoError("El filtro de socios de baja debe ser 1 o 0.")

    params = {"scope": scope, "affiliation": affiliation, "include_inactive": include_inactive in ("1", "true")}
    if scope == "categoria":
        params["category_id"] = parse_positive_int(query_params.get("categoria_id"), "Debe indicar una categoría válida.")

    genero = query_params.get("genero", "").strip().upper()
    if genero:
        if genero not in GENDER_LABELS:
            raise ReporteMorosidadInvalidoError("El género debe ser M o F.")
        params["genero"] = genero

    period_type = query_params.get("periodo", "").strip().lower()
    if period_type:
        if period_type not in PERIOD_LABELS:
            raise ReporteMorosidadInvalidoError("El período debe ser mensual, trimestral o anual.")
        params["period"] = parse_period_window(period_type, query_params.get("referencia", ""))
    return params


def is_active(socio):
    return socio.estado_administrativo.nombre.lower() == ESTADO_ADMINISTRATIVO_ACTIVO.lower()


def filter_socios(scope, category_id=None, affiliation="todos", genero=None):
    socios = Socio.objects.select_related(
        "persona",
        "estado_administrativo",
        "jugador__categoria",
        "jugador__categoria_secundaria",
        "cuenta_corriente",
    )

    if scope == "categoria":
        socios = socios.filter(Q(jugador__categoria_id=category_id) | Q(jugador__categoria_secundaria_id=category_id))
    if genero:
        socios = socios.filter(jugador__categoria__genero=genero)

    if affiliation == "socios":
        socios = socios.filter(jugador__isnull=True)
    elif affiliation == "jugadores":
        socios = socios.filter(jugador__isnull=False)
    return socios


def in_period(cuota, period):
    return period is None or period["start"] <= cuota.periodo <= period["end"]


def overdue_cuotas_by_account(socios):
    overdue = Cuota.objects.filter(
        movimiento__cuenta_corriente__socio__in=[socio.pk for socio in socios],
        estado_cuota__in=OVERDUE_CUOTA_STATES,
    )
    overdue = list(overdue.select_related("movimiento").prefetch_related("items"))
    pending = pending_amounts(overdue)
    by_account = {}
    for cuota in overdue:
        if pending[cuota.pk] > 0:
            by_account.setdefault(cuota.movimiento.cuenta_corriente_id, []).append(cuota)
    return by_account, pending


def count_by_state(cuotas, state):
    return sum(1 for cuota in cuotas if cuota.estado_cuota == state)


def format_category_label(category):
    if not category:
        return NO_CATEGORY
    if category.genero:
        return f"{category.nombre} ({category.get_genero_display()})"
    return category.nombre


def short_category_label(category):
    if not category:
        return None
    return f"{category.nombre} ({category.genero})" if category.genero else category.nombre


def player_categories_text(player):
    labels = [short_category_label(category) for category in (player.categoria, player.categoria_secundaria)]
    return ", ".join(label for label in labels if label) or NO_CATEGORY


def report_row(socio, cuotas, pending, today, period=None):
    player = getattr(socio, "jugador", None)
    debt = sum((pending[cuota.pk] for cuota in cuotas), Decimal("0.00"))
    late_fees = sum(
        (min(unpaid_late_fees(cuota, list(cuota.items.all()), pending[cuota.pk]), pending[cuota.pk]) for cuota in cuotas),
        Decimal("0.00"),
    )
    return {
        "socio_id": socio.socio_id,
        "jugador_id": player.jugador_id if player else None,
        "numero_socio": socio.numero_socio,
        "nombre": socio.persona.nombre,
        "apellido": socio.persona.apellido,
        "dni": socio.persona.dni,
        "email": socio.persona.email or "",
        "tipo": PLAYER_TYPE if player else SOCIO_TYPE,
        "socio_activo": is_active(socio),
        "categoria_id": player.categoria_id if player and player.categoria_id else None,
        "categoria": player.categoria.nombre if player and player.categoria else None,
        "categoria_genero": player.categoria.genero if player and player.categoria else None,
        "categoria_deportiva": format_category_label(player.categoria) if player else NO_CATEGORY,
        "categorias": player_categories_text(player) if player else NO_CATEGORY,
        "monto_adeudado": debt,
        "capital": debt - late_fees,
        "recargos": late_fees,
        "cuotas_vencidas": len(cuotas),
        "cuotas_periodo": sum(1 for cuota in cuotas if in_period(cuota, period)),
        "monto_periodo": sum((pending[cuota.pk] for cuota in cuotas if in_period(cuota, period)), Decimal("0.00")),
        "cuotas_vencidas_1": count_by_state(cuotas, EstadoCuotaChoices.VENCIDA_1),
        "cuotas_vencidas_2": count_by_state(cuotas, EstadoCuotaChoices.VENCIDA_2),
        "dias_mora": max((today - cuota.fecha_venc1).days for cuota in cuotas),
    }


def affected_categories(rows):
    by_category = {}
    for row in rows:
        if row["tipo"] == PLAYER_TYPE and row["categoria_deportiva"] != NO_CATEGORY:
            name = row["categoria_deportiva"]
            category = by_category.setdefault(name, {"nombre": name, "morosos": 0, "monto": Decimal("0.00")})
            category["morosos"] += 1
            category["monto"] += row["monto_periodo"]
    return sorted(by_category.values(), key=lambda category: (-category["monto"], category["nombre"]))


def delinquency_percentage(delinquent, roster):
    if not roster:
        return Decimal("0.0")
    return (Decimal(delinquent * 100) / Decimal(roster)).quantize(Decimal("0.1"))


def scope_label(scope, category_id=None, genero=None, **_):
    if scope == "categoria":
        category = Categoria.objects.filter(pk=category_id).first()
        if category:
            return f"Categoría {format_category_label(category)}"
    if genero in GENDER_LABELS:
        return GENDER_LABELS[genero]
    return SCOPE_LABELS[scope]


def delinquency_report(scope, period=None, include_inactive=False, **filters):
    today = timezone.localdate()
    socios = list(filter_socios(scope, **filters).order_by("persona__apellido", "persona__nombre"))
    cuotas_by_account, pending = overdue_cuotas_by_account(socios)
    # Overdue cuotas a socio needs to count as delinquent
    threshold = ConfiguracionGeneral.load().cuotas_vencidas_morosidad

    rows = []
    without_account = 0
    roster = 0
    for socio in socios:
        active = is_active(socio)
        roster += active
        account = getattr(socio, "cuenta_corriente", None)
        if account is None:
            without_account += active
            continue
        if not active and not include_inactive:
            continue
        cuotas = cuotas_by_account.get(account.pk)
        if not cuotas or not any(in_period(cuota, period) for cuota in cuotas):
            continue
        if len(cuotas) >= threshold or not active:
            rows.append(report_row(socio, cuotas, pending, today, period))
    active_rows = [row for row in rows if row["socio_activo"]]

    return {
        "filas": rows,
        "fecha": timezone.localtime(),
        "alcance": scope_label(scope, **filters),
        "alcance_codigo": "genero" if filters.get("genero") else scope,
        "tipo": AFFILIATION_LABELS[filters.get("affiliation", "todos")],
        "periodo": period["label"] if period else "Todos los períodos",
        "periodo_corto": period["short"] if period else None,
        "sin_cuenta": without_account,
        "cuotas_vencidas_minimas": threshold,
        "padron": roster,
        "incluye_bajas": include_inactive,
        "morosos_activos": len(active_rows),
        "morosos_de_baja": len(rows) - len(active_rows),
        "monto_total": sum((row["monto_adeudado"] for row in rows), Decimal("0.00")),
        "monto_periodo": sum((row["monto_periodo"] for row in rows), Decimal("0.00")),
        "porcentaje_morosidad": delinquency_percentage(len(active_rows), roster),
        "categorias_afectadas": affected_categories(rows) if scope != "categoria" else [],
    }
