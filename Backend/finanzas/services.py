from calendar import monthrange
from datetime import date, datetime, timedelta
from decimal import Decimal

from django.db import transaction
from django.db.models import Max, Prefetch, Q, Sum
from django.utils import timezone

from auditoria.models import AccionAuditoriaChoices as Accion
from padron.contacts import family_contacts
from padron.models import ESTADO_ADMINISTRATIVO_ACTIVO, Socio

from .allocation import allocate_payment, charge_order, concept_totals
from .audit import (
    configuration_entity,
    cuota_entity,
    payment_entity,
    record_transaction,
    refund_entity,
    scholarship_entity,
)
from .generators import PERIOD_FORMAT, GeneradorItemsCuota, benefit_reason, exempt_category, scholarships_for_period
from .models import (
    Beca,
    Comprobante,
    ConceptoItemChoices,
    ConfiguracionFinanciera,
    CuentaCorriente,
    Cuota,
    DesenlaceReversionChoices,
    DetalleImputacion,
    Devolucion,
    EstadoBecaChoices,
    EstadoComprobanteChoices,
    EstadoCuotaChoices,
    EstadoDevolucionChoices,
    EstadoItemCuotaChoices,
    EstadoPagoChoices,
    ExclusionBeca,
    Imputacion,
    ItemCuota,
    ItemPago,
    ModalidadMontoChoices,
    MovimientoCuenta,
    OVERDUE_CUOTA_STATES,
    Pago,
    SecuenciaComprobante,
    TipoComprobanteChoices,
    TipoDevolucionChoices,
    TipoMovimientoChoices,
)
from .pdf_utils import format_amount, format_receipt_number


class CuotaDuplicadaError(Exception):
    pass


class SocioInactivoError(Exception):
    pass


class CategoriaExentaError(Exception):
    pass


class PagoInvalidoError(Exception):
    pass


class CuotaConPagosError(Exception):
    pass


class BeneficioInvalidoError(Exception):
    pass


class ComprobanteInvalidoError(Exception):
    pass


class DevolucionInvalidaError(Exception):
    pass


def next_receipt_number(kind=TipoComprobanteChoices.RECIBO):
    sequence, _ = SecuenciaComprobante.objects.select_for_update().get_or_create(tipo=kind)
    sequence.ultimo_numero += 1
    sequence.save(update_fields=["ultimo_numero"])
    return sequence.ultimo_numero


def net_amount(items):
    return sum(
        ((-item.monto if item.es_descuento else item.monto) for item in items),
        Decimal("0.00"),
    )


def parse_period(period):
    try:
        return datetime.strptime(str(period).strip(), PERIOD_FORMAT).date()
    except ValueError:
        raise ValueError("El período debe tener el formato AAAA-MM.") from None


def due_date(first_day, day):
    return first_day.replace(day=min(day, monthrange(first_day.year, first_day.month)[1]))


CUOTA_WINDOW_MONTHS = 12


def generation_periods(base_date=None, months=CUOTA_WINDOW_MONTHS):
    first_day = (base_date or timezone.localdate()).replace(day=1)
    periods = []
    for _ in range(months):
        periods.append(first_day.strftime(PERIOD_FORMAT))
        first_day = (first_day + timedelta(days=32)).replace(day=1)
    return periods


def lock_account(socio):
    account, _ = CuentaCorriente.objects.get_or_create(socio=socio)
    return CuentaCorriente.objects.select_for_update().get(pk=account.pk)


def has_previous_sports_cuota(socio, period):
    return ItemCuota.all_objects.filter(
        cuota__movimiento__cuenta_corriente__socio_id=socio.pk,
        cuota__periodo__lt=period,
        concepto=ConceptoItemChoices.CUOTA_DEPORTIVA,
    ).exists()


MOTIVO_INSCRIPCION = "Inscripción"


def registration_item_for_first_sports_cuota(socio, period, first_day, configuration):
    if configuration.monto_inscripcion <= 0 or has_previous_sports_cuota(socio, period):
        return None
    return ItemCuota(
        concepto=ConceptoItemChoices.OTRO,
        fecha_aplicacion=first_day,
        monto=configuration.monto_inscripcion,
        motivo=MOTIVO_INSCRIPCION,
    )


def lock_cuota_charge(cuota):
    account_id = MovimientoCuenta.objects.values_list("cuenta_corriente_id", flat=True).get(cuota=cuota)
    account = CuentaCorriente.objects.select_for_update().get(pk=account_id)
    movement = MovimientoCuenta.objects.select_for_update().get(cuota=cuota)
    return account, movement


@transaction.atomic
def create_cuota(socio, period, first_due_date=None, second_due_date=None, configuration=None, today=None, user=None, apply_surcharges_on_creation=True):
    today = today or timezone.localdate()
    first_day = parse_period(period)
    period = first_day.strftime(PERIOD_FORMAT)
    configuration = configuration or ConfiguracionFinanciera.load(period)
    category = exempt_category(socio)
    if category is not None:
        raise CategoriaExentaError(
            f"El jugador juega en la categoría {category.nombre}, exenta de pago; no corresponde generar cuota."
        )
    items = GeneradorItemsCuota(socio, first_day, configuration).build_items()
    if not items:
        raise SocioInactivoError("El socio no está activo; no corresponde generar cuota.")

    account = lock_account(socio)
    if account.cuotas.filter(periodo=period).exists():
        raise CuotaDuplicadaError(f"El socio ya tiene una cuota para el período {period}.")

    if any(item.concepto == ConceptoItemChoices.CUOTA_DEPORTIVA for item in items):
        registration_item = registration_item_for_first_sports_cuota(
            socio, period, first_day, configuration
        )
        if registration_item:
            items.append(registration_item)

    cuota = Cuota.objects.create(
        periodo=period,
        fecha_venc1=first_due_date or due_date(first_day, configuration.dia_vencimiento_1),
        fecha_venc2=second_due_date or due_date(first_day, configuration.dia_vencimiento_2),
    )
    for item in items:
        item.cuota = cuota
    ItemCuota.objects.bulk_create(items)

    amount = net_amount(items)
    MovimientoCuenta.objects.create(
        cuenta_corriente=account,
        cuota=cuota,
        tipo_movimiento=TipoMovimientoChoices.CARGO,
        fecha=timezone.now(),
        monto=amount,
        concepto=f"Cuota {period}",
    )
    record_transaction(
        Accion.CUOTA_CREADA,
        f"Cuota {period} generada",
        user,
        socio=socio,
        amount=amount,
        entity=cuota_entity(cuota),
        detail={"cuota_id": cuota.pk, "items": [{"concepto": item.concepto, "monto": item.monto} for item in items]},
    )
    if amount <= 0:
        refresh_cuota_state(cuota, amount)
    elif apply_surcharges_on_creation and today > cuota.fecha_venc1:
        # A cuota created with due dates already past gets its surcharges and state now,
        # instead of waiting for the daily task.
        apply_cuota_surcharges(cuota.pk, today, configuration, user)
        cuota.refresh_from_db()
    elif not apply_surcharges_on_creation:
        # Initial cuota for a newly registered socio/player: waive past surcharges
        # so daily tasks won't apply surcharges retroactively for dates prior to registration.
        passed_surcharges = 2 if today > cuota.fecha_venc2 else (1 if today > cuota.fecha_venc1 else 0)
        if passed_surcharges > 0:
            cuota.recargos_aplicados = passed_surcharges
            cuota.save(update_fields=["recargos_aplicados"])
    return cuota


def create_first_cuota(socio, today=None):
    today = today or timezone.localdate()
    created = []
    for period in generation_periods(today):
        try:
            created.append(create_cuota(socio, period, today=today, apply_surcharges_on_creation=False))
        except CuotaDuplicadaError:
            continue
        except (SocioInactivoError, CategoriaExentaError):
            return None
    return created[0] if created else None


def _ensure_player_cuota_for_period(socio, period, today):
    cuota = Cuota.objects.filter(
        movimiento__cuenta_corriente__socio_id=socio.pk,
        periodo=period,
    ).first()
    if cuota is None:
        try:
            return create_cuota(socio, period, today=today, apply_surcharges_on_creation=False)
        except SocioInactivoError:
            return None

    cuota = lock_cuota(cuota.pk)
    if has_active_payments(cuota) or is_paid_with_money(cuota):
        return cuota

    period_start = parse_period(period)
    configuration = ConfiguracionFinanciera.load(period)
    generated_items = GeneradorItemsCuota(socio, period_start, configuration).build_items()
    sports_item = next(
        (item for item in generated_items if item.concepto == ConceptoItemChoices.CUOTA_DEPORTIVA),
        None,
    )
    if sports_item is None or cuota.items.filter(concepto=ConceptoItemChoices.CUOTA_DEPORTIVA).exists():
        return cuota

    sports_item.cuota = cuota
    sports_item.save()
    registration_item = registration_item_for_first_sports_cuota(
        socio, period, period_start, configuration
    )
    if registration_item and not cuota.items.filter(
        concepto=ConceptoItemChoices.OTRO,
        motivo=MOTIVO_INSCRIPCION,
    ).exists():
        registration_item.cuota = cuota
        registration_item.save()
    _refresh_cuota_after_items_change(cuota, socio.pk, "Beca recalculada por el alta de la cuota deportiva")
    return cuota


@transaction.atomic
def create_or_update_player_current_cuota(socio_id):
    today = timezone.localdate()
    socio = Socio.objects.select_related("estado_administrativo", "jugador__estado", "jugador__categoria").get(pk=socio_id)
    if exempt_category(socio) is not None:
        annul_exempt_cuotas([socio.pk], today)
        return None
    results = [_ensure_player_cuota_for_period(socio, period, today) for period in generation_periods(today)]
    return results[0] if results else None


@transaction.atomic
def update_category_exemption(category, exempt, user=None):
    category.exenta_cuota = exempt
    category.save(update_fields=["exenta_cuota"])
    socio_ids = list(category.jugadores.values_list("socio_id", flat=True))
    if exempt:
        return annul_exempt_cuotas(socio_ids, user=user)
    for socio_id in socio_ids:
        create_or_update_player_current_cuota(socio_id)
    return 0


def schedule_exemption_sync(socio_id, previous_category, category):
    if previous_category.exenta_cuota != category.exenta_cuota:
        transaction.on_commit(lambda: create_or_update_player_current_cuota(socio_id))


def cuotas_from(socio_ids, from_period):
    return (
        Cuota.objects.filter(movimiento__cuenta_corriente__socio_id__in=socio_ids, periodo__gte=from_period)
        .select_related("movimiento")
        .order_by("periodo", "pk")
    )


def unpaid_cuotas_from(socio_ids, from_period):
    return cuotas_from(socio_ids, from_period).exclude(estado_cuota=EstadoCuotaChoices.PAGA)


@transaction.atomic
def annul_unpaid_cuotas(socio_ids, from_period, user=None):
    annulled = 0
    for cuota in unpaid_cuotas_from(socio_ids, from_period):
        if is_locked(cuota):
            continue
        delete_cuota(cuota, user)
        annulled += 1
    return annulled


def annul_exempt_cuotas(socio_ids, today=None, user=None):
    return annul_unpaid_cuotas(socio_ids, (today or timezone.localdate()).strftime(PERIOD_FORMAT), user)


def following_period(period):
    return generation_periods(parse_period(period), months=2)[1]


@transaction.atomic
def cancel_scholarships_on_leave(socio, user=None):
    active = list(
        Beca.objects.select_for_update().filter(socio=socio, estado=EstadoBecaChoices.APLICADA)
    )
    if not active:
        return 0
    now = timezone.now()
    actor = user_name(user)
    for scholarship in active:
        scholarship.estado = EstadoBecaChoices.CANCELADA
        scholarship.fecha_cancelacion = now
        scholarship.motivo_cancelacion = "Baja del socio"
        scholarship.cancelado_por = actor
        scholarship.usuario_cancelacion = user
        scholarship.save(update_fields=[
            "estado", "fecha_cancelacion", "motivo_cancelacion", "cancelado_por", "usuario_cancelacion",
        ])
        record_scholarship(Accion.BECA_CANCELADA, scholarship, "Baja del socio", user, user, socio)
    return len(active)


@transaction.atomic
def annul_cuotas_after_leave(socio, user=None):
    cancel_scholarships_on_leave(socio, user)
    limit = payment_period_limit(socio)
    if not limit:
        return 0
    annulled = 0
    for cuota_id in cuotas_from([socio.pk], following_period(limit)).values_list("pk", flat=True):
        cuota = lock_cuota(cuota_id)
        if has_active_payments(cuota) or is_paid_with_money(cuota):
            continue
        if cuota.estado_cuota == EstadoCuotaChoices.PAGA:
            annul_settlement_receipts(cuota)
            cuota.estado_cuota = EstadoCuotaChoices.EN_FECHA
            cuota.save(update_fields=["estado_cuota"])
        delete_cuota(cuota, user)
        annulled += 1
    return annulled


def sync_cuotas_with_member_state(socio_id, user=None):
    socio = Socio.objects.get(pk=socio_id)
    if socio.is_inactive:
        return annul_cuotas_after_leave(socio, user)
    return create_or_update_player_current_cuota(socio_id)


SPORTS_LEAVE_REASON = "Baja deportiva"
SPORTS_LEAVE_START = {"actual": 0, "siguiente": 1}


def sports_leave_period(option, today=None):
    if option not in SPORTS_LEAVE_START:
        raise ValueError("Indicá desde qué mes se cobra solo la cuota social: 'actual' o 'siguiente'.")
    return generation_periods(today or timezone.localdate(), months=2)[SPORTS_LEAVE_START[option]]


def _refresh_cuota_after_items_change(cuota, socio_id, reason, user=None):
    was_settled = cuota.estado_cuota == EstadoCuotaChoices.PAGA and settlement_imputations(cuota).exists()
    refresh_cuota_scholarships(cuota, socio_id, reason, user=user)
    sync_cuota_charge(cuota)
    if was_settled and cuota.estado_cuota == EstadoCuotaChoices.PAGA:
        annul_settlement_receipts(cuota)
        issue_settlement_receipt(cuota, user)


@transaction.atomic
def stop_sports_charge(socio_id, from_period, user=None):
    updated = 0
    for cuota_id in cuotas_from([socio_id], from_period).values_list("pk", flat=True):
        cuota = lock_cuota(cuota_id)
        if has_active_payments(cuota) or is_paid_with_money(cuota):
            continue
        items = list(cuota.items.filter(concepto=ConceptoItemChoices.CUOTA_DEPORTIVA))
        if not items:
            continue
        for item in items:
            annul_item(item, SPORTS_LEAVE_REASON, user=user)
        _refresh_cuota_after_items_change(cuota, socio_id, "Beca recalculada por la baja deportiva", user=user)
        record_transaction(
            Accion.ITEM_ANULADO,
            f"Cuota deportiva quitada de la cuota {cuota.periodo}",
            user,
            socio=cuota.movimiento.cuenta_corriente.socio,
            amount=sum((item.monto for item in items), Decimal("0.00")),
            reason=SPORTS_LEAVE_REASON,
            entity=cuota_entity(cuota),
            detail={"cuota_id": cuota.pk, "item_cuota_ids": [item.pk for item in items]},
        )
        updated += 1
    return updated


def active_imputations():
    """Imputations of payments still credited: a reverted payment no longer pays its cuotas."""
    return Imputacion.objects.filter(movimiento_origen__pago__estado_pago=EstadoPagoChoices.ACREDITADO)


def has_imputations(cuota):
    movement = getattr(cuota, "movimiento", None)
    if not movement:
        return False
    return (
        active_imputations().filter(movimiento_destino=movement).exists()
        or active_imputations().filter(movimiento_origen=movement).exists()
    )


def is_locked(cuota):
    return cuota.estado_cuota == EstadoCuotaChoices.PAGA or has_active_payments(cuota) or has_imputations(cuota)


def applied_amount(cuota):
    return active_imputations().filter(
        movimiento_destino__cuota=cuota,
    ).aggregate(total=Sum("monto_aplicado"))["total"] or Decimal("0.00")


def ensure_cuota_without_payments(cuota):
    if is_locked(cuota):
        raise CuotaConPagosError("La cuota está paga o tiene pagos aplicados y no puede modificarse.")


@transaction.atomic
def sync_cuota_charge(cuota):
    was_paid = cuota.estado_cuota == EstadoCuotaChoices.PAGA
    _, movement = lock_cuota_charge(cuota)
    amount = net_amount(ItemCuota.objects.filter(cuota=cuota))
    movement.monto = amount
    movement.save(update_fields=["monto"])
    refresh_cuota_state(cuota, amount - applied_amount(cuota))
    is_paid = cuota.estado_cuota == EstadoCuotaChoices.PAGA
    if is_paid and not was_paid:
        issue_settlement_receipt(cuota)
    elif was_paid and not is_paid:
        annul_settlement_receipts(cuota)


SETTLEMENT_CONCEPT = "Cuota saldada con beca o descuento"
NO_PAYMENT_METHOD = "-"


def settlement_imputations(cuota):
    """Zero-amount imputations: the receipts of cuotas settled with a scholarship or a discount."""
    return active_imputations().filter(movimiento_destino__cuota=cuota, monto_aplicado=0)


def issue_settlement_receipt(cuota, user=None):
    """A cuota settled with a scholarship or a discount gets its receipt, for $0 and without payment
    methods, so the benefit shows in it like in any other receipt."""
    if settlement_imputations(cuota).exists():
        return None
    lines = imputation_lines(cuota, Decimal("0.00"))
    if not lines:
        return None
    account = cuota.movimiento.cuenta_corriente
    payment, receipt, movement = create_payment(account, [], Decimal("0.00"), "", user, f"{SETTLEMENT_CONCEPT} {cuota.periodo}")
    imputation = Imputacion.objects.create(
        movimiento_origen=movement,
        movimiento_destino=cuota.movimiento,
        periodo=cuota.periodo,
        fecha=timezone.now(),
        monto_aplicado=Decimal("0.00"),
        saldo_pendiente=Decimal("0.00"),
    )
    DetalleImputacion.objects.bulk_create([
        DetalleImputacion(imputacion=imputation, concepto=concept, monto=line_amount)
        for concept, line_amount in lines.items()
    ])
    record_transaction(
        Accion.PAGO_REGISTRADO,
        f"Cuota {cuota.periodo} saldada con beca o descuento",
        user,
        socio=account.socio,
        amount=Decimal("0.00"),
        entity=payment_entity(payment, receipt_code(receipt)),
        detail={"pago_id": payment.pk, "cuota_id": cuota.pk},
    )
    return receipt


def annul_settlement_receipts(cuota):
    for imputation in settlement_imputations(cuota).select_related("movimiento_origen__pago"):
        payment = imputation.movimiento_origen.pago
        payment.estado_pago = EstadoPagoChoices.ANULADO
        payment.motivo_anulacion = "Se revirtió el saldo de la cuota con beca o descuento"
        payment.fecha_anulacion = timezone.now()
        payment.save(update_fields=["estado_pago", "motivo_anulacion", "fecha_anulacion"])
        Comprobante.objects.filter(pago=payment).update(estado=EstadoComprobanteChoices.ANULADO)


@transaction.atomic
def delete_cuota(cuota, user=None):
    account, movement = lock_cuota_charge(cuota)
    ensure_cuota_without_payments(cuota)
    record_transaction(
        Accion.CUOTA_ELIMINADA,
        f"Cuota {cuota.periodo} eliminada",
        user,
        socio=account.socio,
        amount=movement.monto,
        entity=cuota_entity(cuota),
        detail={"cuota_id": cuota.pk},
    )
    Imputacion.objects.filter(movimiento_destino=movement).update(periodo=cuota.periodo, movimiento_destino=None)
    cuota.delete()


def user_name(user):
    if user is None:
        return "Sistema"
    return (user.get_full_name().strip() or user.username)[:120]


def authorizer_name(authorizer):
    return authorizer[:120] if isinstance(authorizer, str) else user_name(authorizer)


def affected_cuotas(period):
    """Cuotas a version from `period` applies to: up to the next scheduled version and not fully paid."""
    cuotas = (
        Cuota.objects.filter(movimiento__isnull=False, periodo__gte=period)
        .exclude(estado_cuota=EstadoCuotaChoices.PAGA)
        .order_by("periodo", "pk")
    )
    next_period = (
        ConfiguracionFinanciera.objects.filter(periodo_vigencia__gt=period)
        .order_by("periodo_vigencia")
        .values_list("periodo_vigencia", flat=True)
        .first()
    )
    return cuotas.filter(periodo__lt=next_period) if next_period else cuotas


CONFIGURATION_AMOUNTS = (
    (ConceptoItemChoices.CUOTA_SOCIAL, "monto_cuota_social"),
    (ConceptoItemChoices.CUOTA_DEPORTIVA, "monto_cuota_deportiva"),
)


def update_cuota_amounts(cuota, configuration, reason, authorized_by, user):
    changed = False
    for concept, field in CONFIGURATION_AMOUNTS:
        amount = getattr(configuration, field)
        for item in cuota.items.filter(concepto=concept).exclude(monto=amount):
            annul_item(item, reason, authorized_by, user)
            ItemCuota.objects.create(
                cuota=cuota,
                concepto=concept,
                fecha_aplicacion=item.fecha_aplicacion,
                monto=amount,
                motivo=benefit_reason(reason),
                autorizado_por=authorizer_name(authorized_by),
            )
            changed = True
    return changed


def update_cuota_due_dates(cuota, configuration, reason, authorized_by, user):
    first_day = cuota_period_start(cuota)
    dates = (
        due_date(first_day, configuration.dia_vencimiento_1),
        due_date(first_day, configuration.dia_vencimiento_2),
    )
    if (cuota.fecha_venc1, cuota.fecha_venc2) == dates:
        return False
    cuota.fecha_venc1, cuota.fecha_venc2 = dates
    update_fields = ["fecha_venc1", "fecha_venc2"]
    # Surcharges of the old dates no longer apply, unless a payment already covered them
    if not has_active_payments(cuota):
        for item in cuota.items.filter(concepto=ConceptoItemChoices.MORA):
            annul_item(item, reason, authorized_by, user)
        cuota.recargos_aplicados = 0
        update_fields.append("recargos_aplicados")
    cuota.save(update_fields=update_fields)
    return True


def build_cuota_items_detail(cuota, total_label="Total"):
    """
    Construye el bloque de texto con el desglose de conceptos vigentes de la cuota:
    - Cuota social
    - Cuota deportiva / disciplinas
    - Becas y descuentos (con signo negativo)
    - Recargos por mora
    - Total de la cuota
    """
    from .pdf_utils import format_amount

    items = list(ItemCuota.objects.filter(cuota=cuota).order_by("item_cuota_id"))
    lineas_detalle = []
    total = Decimal("0.00")
    for it in items:
        if it.concepto == ConceptoItemChoices.OTRO and it.motivo:
            nombre = it.motivo
        elif it.motivo and it.concepto in (ConceptoItemChoices.BECA, ConceptoItemChoices.DESCUENTO_UNICO):
            nombre = f"{it.get_concepto_display()} ({it.motivo})"
        else:
            nombre = it.get_concepto_display()

        monto_fmt = format_amount(it.monto)
        if it.es_descuento:
            lineas_detalle.append(f"  • {nombre}: -{monto_fmt}")
            total -= it.monto
        else:
            lineas_detalle.append(f"  • {nombre}: {monto_fmt}")
            total += it.monto

    monto_final = cuota.movimiento.monto if (getattr(cuota, "movimiento", None) and cuota.movimiento.monto is not None) else total
    if lineas_detalle:
        return f"Detalle de la cuota:\n" + "\n".join(lineas_detalle) + f"\n  • {total_label}: {format_amount(monto_final)}"
    return f"Importe {total_label.lower()}: {format_amount(monto_final)}"


def notificar_modificacion_cuota_evento(cuota, motivo, nuevo_monto=None):
    try:
        from configuracion.models import ConfiguracionGeneral
        from comunicaciones.services import crear_y_despachar_notificacion

        config = ConfiguracionGeneral.load()
        if not config.notificar_modificacion_cuota:
            return

        cuota.refresh_from_db()
        if getattr(cuota, "movimiento", None):
            cuota.movimiento.refresh_from_db()

        socio = cuota.movimiento.cuenta_corriente.socio
        club = config.club_nombre

        bloque_detalle = build_cuota_items_detail(cuota, total_label="Total actualizado")

        venc1 = cuota.fecha_venc1.strftime("%d/%m/%Y") if cuota.fecha_venc1 else "—"
        venc2 = cuota.fecha_venc2.strftime("%d/%m/%Y") if cuota.fecha_venc2 else "—"

        titulo = f"Modificación en cuota {cuota.periodo}"
        asunto = f"Modificación en tu cuota social {cuota.periodo} - {club}"
        contenido = (
            f"Estimado/a {socio.persona.nombre},\n\n"
            f"Te informamos que se ha registrado una actualización en tu cuota del período {cuota.periodo}.\n"
            f"Motivo: {motivo}.\n\n"
            f"{bloque_detalle}\n\n"
            f"Vencimientos vigentes:\n"
            f"  • Primer vencimiento: {venc1}\n"
            f"  • Segundo vencimiento: {venc2}\n\n"
            f"Podés consultar el detalle desde tu estado de cuenta o en la secretaría del club."
        )
        crear_y_despachar_notificacion(
            titulo=titulo,
            asunto=asunto,
            contenido=contenido,
            socios=[socio],
        )
    except Exception:
        logger.exception("Error al notificar modificación de cuota")


def apply_configuration_to_cuota(cuota_id, configuration, user=None):
    cuota = lock_cuota(cuota_id)
    reason = f"Actualización de la configuración vigente desde {configuration.periodo_vigencia}"
    authorized_by = user
    amounts_changed = update_cuota_amounts(cuota, configuration, reason, authorized_by, user)
    dates_changed = update_cuota_due_dates(cuota, configuration, reason, authorized_by, user)
    if not (amounts_changed or dates_changed):
        return False
    # Percentage scholarships depend on the amounts: they are recalculated even with partial payments
    socio_id = cuota.movimiento.cuenta_corriente.socio_id
    scholarships = list(scholarships_for_period(cuota_period_start(cuota)).filter(socio_id=socio_id))
    rebuild_cuota_scholarships(cuota, scholarships, reason, authorized_by, user)
    sync_cuota_charge(cuota)
    apply_cuota_surcharges(cuota.pk, configuration=configuration, user=user)
    cuota.refresh_from_db()
    if getattr(cuota, "movimiento", None):
        cuota.movimiento.refresh_from_db()
    if cuota.periodo == configuration.periodo_vigencia:
        monto_actualizado = cuota.movimiento.monto if cuota.movimiento else net_amount(ItemCuota.objects.filter(cuota=cuota))
        notificar_modificacion_cuota_evento(cuota, reason, monto_actualizado)
    return True


@transaction.atomic
def create_configuration_version(parameters, user=None, responsable="", reverted=None):
    """Creates the version and updates every unpaid cuota (partially paid included) it applies to."""
    configuration = ConfiguracionFinanciera.objects.create(
        **parameters, usuario_creacion=user, responsable=authorizer_name(responsable),
    )
    configuration.cuotas_actualizadas = sum(
        apply_configuration_to_cuota(cuota_id, configuration, user)
        for cuota_id in affected_cuotas(configuration.periodo_vigencia).values_list("pk", flat=True)
    )
    configuration.save(update_fields=["cuotas_actualizadas"])
    updated = f"{configuration.cuotas_actualizadas} cuotas actualizadas"
    if reverted is None:
        action = Accion.CONFIGURACION_VERSIONADA
        description = f"Configuración vigente desde {configuration.periodo_vigencia}; {updated}"
    else:
        action = Accion.CONFIGURACION_REVERTIDA
        description = f"Configuración desde {configuration.periodo_vigencia} revertida a la versión anterior; {updated}"
    record_transaction(
        action,
        description,
        user,
        responsable,
        entity=configuration_entity(reverted or configuration),
        detail={
            "configuracion_id": configuration.pk,
            **({"configuracion_revertida_id": reverted.pk} if reverted else {}),
            **configuration.parameters(),
        },
    )
    return configuration


@transaction.atomic
def revert_configuration_version(version, user=None, responsable=""):
    """Reverts a scheduled future version back to the parameters of the previous version."""
    previous = version.previous_version()
    if previous is None:
        raise ValueError("No hay una versión anterior a la cual revertir.")
    parameters = {**previous.parameters(), "periodo_vigencia": version.periodo_vigencia}
    return create_configuration_version(
        parameters,
        user=user,
        responsable=responsable or version.responsable or user,
        reverted=version,
    )


def generar_cuotas_mensuales(fecha=None, today=None, meses=CUOTA_WINDOW_MONTHS, created=None, user=None):
    today = today or timezone.localdate()
    fecha = fecha or today
    if not isinstance(fecha, date):
        raise TypeError("La fecha de generación debe ser una fecha.")

    periods = generation_periods(fecha, months=meses)
    first_start = parse_period(periods[0])
    _, last_end = (
        parse_period(periods[-1]),
        parse_period(periods[-1]).replace(day=monthrange(parse_period(periods[-1]).year, parse_period(periods[-1]).month)[1]),
    )
    active_scholarships = (
        Beca.objects.exclude(estado=EstadoBecaChoices.CANCELADA)
        .filter(fecha_aplicacion__lte=last_end)
        .filter(Q(fecha_fin__isnull=True) | Q(fecha_fin__gte=first_start))
        .prefetch_related("exclusiones")
        .order_by("fecha_aplicacion", "pk")
    )
    socios = list(
        Socio.objects.filter(estado_administrativo__nombre__iexact=ESTADO_ADMINISTRATIVO_ACTIVO)
        .select_related("estado_administrativo", "jugador__estado", "jugador__categoria")
        .prefetch_related(Prefetch(
            "becas",
            queryset=active_scholarships,
            to_attr="becas_activas",
        ))
        .order_by("pk")
    )
    result = {
        "periodo": periods[0],
        "periodos": periods,
        "cuotas_creadas": 0,
        "cuotas_existentes": 0,
        "items_sociales": 0,
        "items_deportivos": 0,
        "cuotas_exentas": 0,
    }

    for period in periods:
        configuration = ConfiguracionFinanciera.load(period)
        period_start = parse_period(period)
        for socio in socios:
            socio.becas_del_periodo = [
                scholarship
                for scholarship in getattr(socio, "becas_activas", ())
                if scholarship.covers_period(period_start)
                and not any(exc.periodo == period for exc in scholarship.exclusiones.all())
            ]
            try:
                cuota = create_cuota(socio, period, configuration=configuration, today=today, user=user)
            except CuotaDuplicadaError:
                result["cuotas_existentes"] += 1
                continue
            except CategoriaExentaError:
                result["cuotas_exentas"] += 1
                continue
            except SocioInactivoError:
                continue

            concepts = list(cuota.items.values_list("concepto", flat=True))
            result["cuotas_creadas"] += 1
            result["items_sociales"] += concepts.count(ConceptoItemChoices.CUOTA_SOCIAL)
            result["items_deportivos"] += concepts.count(ConceptoItemChoices.CUOTA_DEPORTIVA)
            if created is not None:
                created.append((period, socio, cuota))

    return result


def pending_amounts(cuotas):
    cuota_ids = [cuota.pk for cuota in cuotas]
    imputed_cuota_ids = set(
        Imputacion.objects.filter(movimiento_destino__cuota__in=cuota_ids).values_list("movimiento_destino__cuota", flat=True)
    )
    active = active_imputations().filter(movimiento_destino__cuota__in=cuota_ids)
    applied = dict(
        active.values("movimiento_destino__cuota")
        .annotate(total=Sum("monto_aplicado"))
        .values_list("movimiento_destino__cuota", "total")
    )

    pending = {}
    for cuota in cuotas:
        if cuota.estado_cuota == EstadoCuotaChoices.PAGA and cuota.pk not in imputed_cuota_ids:
            pending[cuota.pk] = Decimal("0.00")
        else:
            pending[cuota.pk] = max(Decimal("0.00"), cuota.movimiento.monto - applied.get(cuota.pk, Decimal("0.00")))
    return pending


def account_debt_summaries(socio_ids, today=None):
    current_period = (today or timezone.localdate()).strftime(PERIOD_FORMAT)
    cuotas = list(
        Cuota.objects.filter(
            movimiento__cuenta_corriente__socio__in=socio_ids,
            periodo__lte=current_period,
        )
        .exclude(estado_cuota=EstadoCuotaChoices.PAGA)
        .select_related("movimiento__cuenta_corriente")
    )
    pending = pending_amounts(cuotas)
    summaries = {}
    for cuota in cuotas:
        amount = pending[cuota.pk]
        if amount <= 0:
            continue
        summary = summaries.setdefault(
            cuota.movimiento.cuenta_corriente.socio_id, {"deuda": Decimal("0.00"), "cuotas_vencidas": 0}
        )
        summary["deuda"] += amount
        if cuota.estado_cuota in OVERDUE_CUOTA_STATES:
            summary["cuotas_vencidas"] += 1
    return summaries


def cuota_state(cuota, pending, today):
    if pending <= 0:
        return EstadoCuotaChoices.PAGA
    if today > cuota.fecha_venc2:
        return EstadoCuotaChoices.VENCIDA_2
    if today > cuota.fecha_venc1:
        return EstadoCuotaChoices.VENCIDA_1
    return EstadoCuotaChoices.EN_FECHA


def refresh_cuota_state(cuota, pending, today=None):
    state = cuota_state(cuota, pending, today or timezone.localdate())
    if cuota.estado_cuota != state:
        cuota.estado_cuota = state
        cuota.save(update_fields=["estado_cuota"])


def active_allocations(cuota):
    allocated = {}
    details = DetalleImputacion.objects.filter(
        imputacion__movimiento_destino__cuota=cuota,
        imputacion__movimiento_origen__pago__estado_pago=EstadoPagoChoices.ACREDITADO,
    ).values_list("concepto", "monto")
    for concept, amount in details:
        allocated[concept] = allocated.get(concept, Decimal("0.00")) + amount
    return allocated


def imputation_lines(cuota, amount):
    charges, discounts = concept_totals(
        cuota.items.values_list("concepto", "monto", "es_descuento")
    )
    return allocate_payment(charges, discounts, active_allocations(cuota), amount)


def apply_payment(payment_movement, cuotas, amount):
    pending = pending_amounts(cuotas)
    remaining = amount
    today = timezone.localdate()
    imputations = []
    for cuota in sorted(cuotas, key=lambda cuota: (cuota.periodo, cuota.pk)):
        applied = min(remaining, max(pending[cuota.pk], Decimal("0.00")))
        if applied > 0:
            lines = imputation_lines(cuota, applied)
            imputation = Imputacion.objects.create(
                movimiento_origen=payment_movement,
                movimiento_destino=cuota.movimiento,
                periodo=cuota.periodo,
                fecha=timezone.now(),
                monto_aplicado=applied,
                saldo_pendiente=pending[cuota.pk] - applied,
            )
            DetalleImputacion.objects.bulk_create([
                DetalleImputacion(imputacion=imputation, concepto=concept, monto=line_amount)
                for concept, line_amount in lines.items()
            ])
            imputations.append(imputation)
            remaining -= applied
        refresh_cuota_state(cuota, pending[cuota.pk] - applied, today)
    return imputations


RECEIPT_TYPE = "X"
REFUND_RECEIPT_TYPES = {TipoDevolucionChoices.MANUAL: "DEV-X", TipoDevolucionChoices.NOTA_CREDITO: "NC-X"}
REFUND_SEQUENCES = {
    TipoDevolucionChoices.MANUAL: TipoComprobanteChoices.DEVOLUCION_MANUAL,
    TipoDevolucionChoices.NOTA_CREDITO: TipoComprobanteChoices.NOTA_CREDITO,
}
DISCOUNT_CONCEPTS = (ConceptoItemChoices.CONDONACION_MORA, ConceptoItemChoices.BECA, ConceptoItemChoices.DESCUENTO_UNICO)
PARTIAL_PAYMENT_PREFIX = " - Abono parcial"
RECEIPT_LINE_ORDER = (
    ConceptoItemChoices.CUOTA_SOCIAL,
    ConceptoItemChoices.CUOTA_DEPORTIVA,
    ConceptoItemChoices.MORA,
    ConceptoItemChoices.OTRO,
    ConceptoItemChoices.CONDONACION_MORA,
    ConceptoItemChoices.DESCUENTO_UNICO,
    ConceptoItemChoices.BECA,
)


def receipt_line_order(concept):
    return RECEIPT_LINE_ORDER.index(concept) if concept in RECEIPT_LINE_ORDER else len(RECEIPT_LINE_ORDER)


def detail_lines(totals):
    ordered = sorted(totals.items(), key=lambda pair: receipt_line_order(pair[0]))
    return [
        {"concepto": concept, "concepto_nombre": ConceptoItemChoices(concept).label, "monto": amount}
        for concept, amount in ordered
    ]


def mark_partial_line(lines):
    charges = [line for line in lines if line["concepto"] not in DISCOUNT_CONCEPTS]
    if charges:
        line = max(charges, key=lambda line: charge_order(line["concepto"]))
        line["concepto_nombre"] = f"{line['concepto_nombre']}{PARTIAL_PAYMENT_PREFIX}"
    return lines


def resolver_contacto_socio_finanzas(socio):
    if socio is None:
        return None
    persona = getattr(socio, "persona", None)
    if not persona:
        return {
            "socio_id": socio.socio_id,
            "numero_socio": socio.numero_socio,
            "nombre": "",
            "apellido": "",
            "dni": "",
            "telefono": "",
            "telefono_socio": "",
            "es_menor": False,
            "responsable_nombre": None,
            "telefono_responsable": None,
            "contactos": [],
        }

    edad = persona.edad
    es_menor = bool(edad is not None and edad < 18)
    responsable_nombre = None
    telefono_responsable = None
    telefono_contacto = (persona.telefono or "").strip()
    contactos = []

    if es_menor:
        jugador = getattr(socio, "jugador", None)
        if jugador:
            contactos = family_contacts(jugador)
            vinculos = list(jugador.vinculos_familiares.all())
            tutor = next((v for v in vinculos if v.responsable_legal and v.persona and (v.persona.telefono or "").strip()), None)
            if not tutor:
                tutor = next((v for v in vinculos if v.persona and (v.persona.telefono or "").strip()), None)

            if tutor and tutor.persona and tutor.persona.telefono:
                telefono_responsable = tutor.persona.telefono.strip()
                responsable_nombre = f"{tutor.persona.nombre} {tutor.persona.apellido}".strip()
                telefono_contacto = telefono_responsable

    return {
        "socio_id": socio.socio_id,
        "numero_socio": socio.numero_socio,
        "nombre": persona.nombre,
        "apellido": persona.apellido,
        "dni": persona.dni,
        "telefono": telefono_contacto,
        "telefono_socio": (persona.telefono or "").strip(),
        "es_menor": es_menor,
        "responsable_nombre": responsable_nombre,
        "telefono_responsable": telefono_responsable,
        "contactos": contactos,
    }


def socio_detail(socio):
    return resolver_contacto_socio_finanzas(socio)


def receipt_code(receipt):
    return format_receipt_number(RECEIPT_TYPE, receipt.numero)


def refund_code(refund):
    return format_receipt_number(REFUND_RECEIPT_TYPES[refund.tipo], refund.numero)


def is_income(movement):
    return movement is not None and movement.tipo_movimiento == TipoMovimientoChoices.INGRESO


def receipt_detail(receipt):
    payment = receipt.pago
    movement = getattr(payment, "movimiento", None)
    socio = movement.cuenta_corriente.socio if movement else None
    income = is_income(movement)
    imputations = (
        Imputacion.objects.filter(movimiento_origen=movement)
        .select_related("movimiento_destino__cuota")
        .prefetch_related("detalles")
        if movement and not income else []
    )
    imputations = sorted(
        imputations,
        key=lambda item: (
            item.movimiento_destino.cuota.periodo if item.movimiento_destino and item.movimiento_destino.cuota else item.periodo,
            item.pk,
        ),
    )

    periods, breakdown = [], {}
    for imputation in imputations:
        totals = {}
        for detail in imputation.detalles.all():
            totals[detail.concepto] = totals.get(detail.concepto, Decimal("0.00")) + detail.monto
            breakdown[detail.concepto] = breakdown.get(detail.concepto, Decimal("0.00")) + detail.monto
        cuota = imputation.movimiento_destino.cuota if imputation.movimiento_destino else None
        balance = imputation.saldo_pendiente or Decimal("0.00")
        partial = balance > 0
        lines = detail_lines(totals)
        periods.append({
            "cuota_id": cuota.pk if cuota else None,
            "periodo": cuota.periodo if cuota else imputation.periodo,
            "monto_aplicado": imputation.monto_aplicado,
            "es_parcial": partial,
            "saldo_pendiente": balance,
            "detalle": mark_partial_line(lines) if partial else lines,
        })

    return {
        "tipo": RECEIPT_TYPE,
        "numero": receipt.numero,
        "fecha_emision": receipt.fecha_emision,
        "estado": receipt.estado,
        "monto_total": receipt.monto_total,
        "es_ingreso": income,
        "concepto": movement.concepto if income else "",
        "socio": socio_detail(socio),
        "periodos": periods,
        "desglose": detail_lines(breakdown),
        "medios": [
            {"medio_de_pago": item.medio_de_pago, "monto": item.monto}
            for item in payment.items_pago.order_by("pk")
        ] or [{"medio_de_pago": NO_PAYMENT_METHOD, "monto": Decimal("0.00")}],
    }


def validate_receipt(receipt):
    detail = receipt_detail(receipt)
    socio = detail["socio"] or {}
    content = ("concepto", detail["concepto"]) if detail["es_ingreso"] else ("períodos abonados", detail["periodos"])
    missing = [
        label for label, value in (
            ("fecha", detail["fecha_emision"]),
            ("número de comprobante", detail["numero"]),
            ("nombre del socio", socio.get("nombre")),
            ("apellido del socio", socio.get("apellido")),
            ("DNI del socio", socio.get("dni")),
            ("número de socio", socio.get("numero_socio")),
            content,
            ("medios de pago", detail["medios"]),
        )
        if not value
    ]
    if missing:
        raise ComprobanteInvalidoError(f"No se puede emitir el comprobante: falta {', '.join(missing)}.")

    total = detail["monto_total"]
    if not detail["es_ingreso"] and sum((line["monto"] for line in detail["desglose"]), Decimal("0.00")) != total:
        raise ComprobanteInvalidoError("No se puede emitir el comprobante: el desglose no coincide con el total abonado.")
    if sum((method["monto"] for method in detail["medios"]), Decimal("0.00")) != total:
        raise ComprobanteInvalidoError("No se puede emitir el comprobante: los medios de pago no coinciden con el total abonado.")
    return detail


def lock_account_cuotas(account, cuota_ids):
    cuotas = list(
        Cuota.objects.select_for_update(of=("self",))
        .filter(movimiento__cuenta_corriente=account, cuota_id__in=cuota_ids)
        .select_related("movimiento")
    )
    if len(cuotas) != len(set(cuota_ids)):
        raise PagoInvalidoError("Una o más cuotas no pertenecen a este socio.")
    return cuotas


def validate_payment_amount(pending, total, paid_message):
    if any(amount <= 0 for amount in pending.values()):
        raise PagoInvalidoError(paid_message)
    if total > sum(pending.values(), Decimal("0.00")):
        raise PagoInvalidoError("El pago supera el saldo pendiente de las cuotas seleccionadas.")


def create_payment(account, payment_methods, total, note, user, concept, movement_type=TipoMovimientoChoices.ABONO):
    payment = Pago.objects.create(
        usuario=user,
        estado_pago=EstadoPagoChoices.ACREDITADO,
        fecha=timezone.now(),
        observacion=note,
    )
    ItemPago.objects.bulk_create([
        ItemPago(pago=payment, medio_de_pago=method["medio_de_pago"], monto=method["monto"])
        for method in payment_methods
    ])
    receipt = Comprobante.objects.create(
        pago=payment,
        fecha_emision=timezone.localdate(),
        numero=next_receipt_number(),
        monto_total=total,
    )
    movement = MovimientoCuenta.objects.create(
        cuenta_corriente=account,
        pago=payment,
        tipo_movimiento=movement_type,
        fecha=payment.fecha,
        monto=total,
        concepto=concept[:200],
        usuario=user,
    )
    return payment, receipt, movement


def payment_period_limit(socio, today=None):
    if not socio.is_inactive:
        return None
    return (socio.fecha_baja or today or timezone.localdate()).strftime(PERIOD_FORMAT)


def validate_leave_period(socio, cuotas):
    limit = payment_period_limit(socio)
    if limit and any(str(cuota.periodo) > limit for cuota in cuotas):
        raise PagoInvalidoError("El socio está dado de baja: no se pueden pagar cuotas de períodos posteriores a su baja.")


def by_period(cuotas):
    return sorted(cuotas, key=lambda cuota: (cuota.periodo, cuota.pk))


def validate_payment_order(account, cuotas):
    account_cuotas = Cuota.objects.filter(movimiento__cuenta_corriente=account).select_related("movimiento")
    pending = pending_amounts(account_cuotas)
    open_ids = [cuota.pk for cuota in by_period(account_cuotas) if pending[cuota.pk] > 0]
    selected_ids = {cuota.pk for cuota in cuotas}
    if not selected_ids <= set(open_ids):
        raise PagoInvalidoError("No se pueden pagar cuotas ya saldadas.")
    if selected_ids != set(open_ids[:len(selected_ids)]):
        raise PagoInvalidoError("Las cuotas deben pagarse en orden, empezando por la más antigua.")


def validate_every_cuota_receives_payment(cuotas, total):
    pending = pending_amounts(cuotas)
    previous = sum((pending[cuota.pk] for cuota in by_period(cuotas)[:-1]), Decimal("0.00"))
    if total <= previous:
        raise PagoInvalidoError("El monto no alcanza para cubrir todas las cuotas seleccionadas.")


def waive_late_fees(cuotas, reason, authorized_by, socio, user=None):
    pending = pending_amounts(cuotas)
    for cuota in by_period(cuotas):
        amount = unpaid_late_fees(cuota, list(cuota.items.all()), pending[cuota.pk])
        if amount <= 0:
            raise PagoInvalidoError(f"La cuota {cuota.periodo} no tiene recargos por mora pendientes.")
        ItemCuota.objects.create(
            cuota=cuota,
            concepto=ConceptoItemChoices.CONDONACION_MORA,
            es_descuento=True,
            fecha_aplicacion=timezone.localdate(),
            monto=amount,
            motivo=benefit_reason(reason),
            autorizado_por=authorizer_name(authorized_by),
        )
        sync_cuota_charge(cuota)
        record_transaction(
            Accion.CONDONACION_MORA,
            f"Recargo por mora de la cuota {cuota.periodo} condonado",
            user,
            authorized_by,
            socio=socio,
            amount=amount,
            reason=reason,
            entity=cuota_entity(cuota),
        )


def payment_methods_detail(payment_methods):
    return [{"medio_de_pago": method["medio_de_pago"], "monto": method["monto"]} for method in payment_methods]


def discount_payment_items(cuotas, item_ids, socio, user):
    if not item_ids:
        return

    items = list(
        ItemCuota.objects.select_for_update()
        .filter(pk__in=item_ids, cuota__in=cuotas)
        .select_related("cuota")
        .order_by("pk")
    )
    if len(items) != len(item_ids):
        raise PagoInvalidoError("Uno o más detalles para descontar no pertenecen a las cuotas seleccionadas.")

    items_by_cuota = {}
    for item in items:
        if item.es_descuento or item.concepto == ConceptoItemChoices.MORA:
            raise PagoInvalidoError("Solo se pueden descontar cargos pendientes de las cuotas.")
        items_by_cuota.setdefault(item.cuota_id, []).append(item)

    for cuota in cuotas:
        selected_items = items_by_cuota.get(cuota.pk, [])
        if not selected_items:
            continue
        if cuota.estado_cuota == EstadoCuotaChoices.PAGA or has_active_payments(cuota):
            raise PagoInvalidoError("No se pueden descontar detalles de cuotas que ya tienen pagos aplicados.")

        pending = pending_amounts([cuota])[cuota.pk]
        available = discountable_pending(cuota, list(cuota.items.all()), pending)
        amount = sum((item.monto for item in selected_items), Decimal("0.00"))
        if amount > available:
            raise PagoInvalidoError("El descuento de los detalles supera el saldo pendiente de la cuota.")

        for item in selected_items:
            label = item.motivo or item.get_concepto_display()
            reason = benefit_reason(f"Descuento por quitar: {label}")
            ItemCuota.objects.create(
                cuota=cuota,
                concepto=ConceptoItemChoices.DESCUENTO_UNICO,
                es_descuento=True,
                fecha_aplicacion=timezone.localdate(),
                monto=item.monto,
                motivo=reason,
                autorizado_por="",
            )
            record_transaction(
                Accion.DESCUENTO_ASIGNADO,
                f"Detalle de {label.lower()} descontado de la cuota {cuota.periodo}",
                user,
                socio=socio,
                amount=item.monto,
                reason=reason,
                entity=cuota_entity(cuota),
                detail={"cuota_id": cuota.pk, "item_cuota_id": item.pk},
            )
        sync_cuota_charge(cuota)


@transaction.atomic
def register_payment(
    socio_id, cuota_ids, payment_methods, total, note="", user=None, late_fee_waiver=None, credit_note=None,
    item_cuota_ids_descuento=None,
):
    """Registers a payment of cuotas. `credit_note` refunds, in the same operation, the excess of a
    payment reverted to be charged again: {comprobante_id, monto, medio_de_pago, motivo, responsable}.
    The reverted payment may belong to another socio (it was registered on the wrong one)."""
    account = CuentaCorriente.objects.select_for_update().select_related("socio").get(socio_id=socio_id)
    cuotas = lock_account_cuotas(account, cuota_ids)
    validate_leave_period(account.socio, cuotas)
    validate_payment_order(account, cuotas)
    if late_fee_waiver:
        waived = [cuota for cuota in cuotas if cuota.pk in set(late_fee_waiver["cuota_ids"])]
        waive_late_fees(waived, late_fee_waiver["motivo"], late_fee_waiver["autorizado_por"], account.socio, user)
    discount_payment_items(cuotas, item_cuota_ids_descuento or [], account.socio, user)
    cuotas = lock_account_cuotas(account, cuota_ids)
    pending = pending_amounts(cuotas)
    payable_cuotas = [cuota for cuota in cuotas if pending[cuota.pk] > 0]
    if not payable_cuotas:
        raise PagoInvalidoError("No queda saldo pendiente para registrar un pago.")
    validate_payment_order(account, payable_cuotas)
    validate_payment_amount(
        pending_amounts(payable_cuotas),
        total,
        "No se pueden pagar cuotas ya saldadas.",
    )
    validate_every_cuota_receives_payment(payable_cuotas, total)

    payment, receipt, movement = create_payment(account, payment_methods, total, note, user, "Pago de cuotas")
    imputations = apply_payment(movement, payable_cuotas, total)
    validate_receipt(receipt)
    record_transaction(
        Accion.PAGO_REGISTRADO,
        f"Pago de cuotas {', '.join(cuota.periodo for cuota in by_period(cuotas))}",
        user,
        socio=account.socio,
        amount=total,
        entity=payment_entity(payment, receipt_code(receipt)),
        detail={
            "pago_id": payment.pk,
            "medios": payment_methods_detail(payment_methods),
            "imputaciones": [
                {"cuota_id": imputation.movimiento_destino.cuota_id, "monto": imputation.monto_aplicado}
                for imputation in imputations
            ],
        },
    )
    if credit_note:
        create_credit_note(
            credit_note["comprobante_id"],
            credit_note["monto"],
            credit_note["medio_de_pago"],
            credit_note["motivo"],
            credit_note["responsable"],
            user,
            account=account,
        )
    try:
        from configuracion.models import ConfiguracionGeneral
        if ConfiguracionGeneral.load().notificar_comprobante_pago:
            from django_q.tasks import async_task
            transaction.on_commit(
                lambda: async_task("finanzas.tasks.enviar_comprobante_pago_email", receipt.pk)
            )
    except Exception:
        pass
    return payment, receipt


@transaction.atomic
def register_income(socio_id, concept, payment_methods, total, user=None):
    """Money the club receives from a socio for something other than cuotas: it never touches the debt."""
    account = CuentaCorriente.objects.select_for_update().select_related("socio").get(socio_id=socio_id)
    payment, receipt, _ = create_payment(account, payment_methods, total, "", user, concept, TipoMovimientoChoices.INGRESO)
    validate_receipt(receipt)
    record_transaction(
        Accion.INGRESO_REGISTRADO,
        f"Ingreso: {concept}",
        user,
        socio=account.socio,
        amount=total,
        entity=payment_entity(payment, receipt_code(receipt), income=True),
        detail={"pago_id": payment.pk, "medios": payment_methods_detail(payment_methods)},
    )
    try:
        from configuracion.models import ConfiguracionGeneral
        if ConfiguracionGeneral.load().notificar_comprobante_pago:
            from django_q.tasks import async_task
            transaction.on_commit(
                lambda: async_task("finanzas.tasks.enviar_comprobante_pago_email", receipt.pk)
            )
    except Exception:
        pass
    return payment, receipt


def latest_cuota_payment(account):
    return (
        Pago.objects.filter(
            movimiento__cuenta_corriente=account,
            movimiento__tipo_movimiento=TipoMovimientoChoices.ABONO,
            movimiento__monto__gt=0,
            estado_pago=EstadoPagoChoices.ACREDITADO,
        )
        .order_by("-fecha", "-pk")
        .first()
    )


@transaction.atomic
def revert_payment(payment_id, reason, responsable, user=None, today=None, outcome="", refund_method=None):
    """Annuls a payment and its receipt. A payment of cuotas gives the debt back (with the surcharges
    whose due dates already passed) and only the latest one of the socio can be reverted; an income
    can always be annulled. `outcome` (DesenlaceReversionChoices) is what will be done with the money;
    with `refund_method` all of it is given back with a credit note in the same operation."""
    account_id = MovimientoCuenta.objects.values_list("cuenta_corriente_id", flat=True).get(pago_id=payment_id)
    account = CuentaCorriente.objects.select_for_update().select_related("socio").get(pk=account_id)
    payment = Pago.objects.select_for_update().get(pk=payment_id)
    movement = MovimientoCuenta.objects.get(pago=payment)
    if payment.estado_pago != EstadoPagoChoices.ACREDITADO:
        raise PagoInvalidoError("El pago ya fue anulado.")
    income = is_income(movement)
    if not income and latest_cuota_payment(account).pk != payment.pk:
        raise PagoInvalidoError("Solo se puede revertir el último pago de cuotas del socio.")

    cuota_ids = list(
        Imputacion.objects.filter(movimiento_origen=movement)
        .exclude(movimiento_destino__cuota__isnull=True)
        .values_list("movimiento_destino__cuota", flat=True)
    )
    cuotas = by_period(
        Cuota.objects.select_for_update(of=("self",)).filter(pk__in=cuota_ids).select_related("movimiento")
    )
    payment.estado_pago = EstadoPagoChoices.ANULADO
    payment.motivo_anulacion = reason
    payment.fecha_anulacion = timezone.now()
    payment.responsable_anulacion = authorizer_name(responsable)
    payment.usuario_anulacion = user
    payment.save(update_fields=[
        "estado_pago", "motivo_anulacion", "fecha_anulacion", "responsable_anulacion", "usuario_anulacion",
    ])
    receipt = Comprobante.objects.select_for_update().get(pago=payment)
    receipt.estado = EstadoComprobanteChoices.ANULADO
    receipt.save(update_fields=["estado"])

    today = today or timezone.localdate()
    pending = pending_amounts(cuotas)
    for cuota in cuotas:
        refresh_cuota_state(cuota, pending[cuota.pk], today)
        apply_cuota_surcharges(cuota.pk, today, user=user)

    record_transaction(
        Accion.INGRESO_ANULADO if income else Accion.PAGO_REVERTIDO,
        f"{'Ingreso ' + movement.concepto if income else 'Pago de cuotas ' + ', '.join(cuota.periodo for cuota in cuotas)} anulado",
        user,
        responsable,
        socio=account.socio,
        amount=receipt.monto_total,
        reason=reason,
        entity=payment_entity(payment, receipt_code(receipt), income=income),
        detail={"pago_id": payment.pk, "cuotas": [cuota.periodo for cuota in cuotas], "desenlace": outcome or None},
    )
    if refund_method:
        create_credit_note(receipt.pk, receipt.monto_total, refund_method, reason, responsable, user)
    return payment, receipt


def latest_payment_cuota_ids(payment):
    """Cuotas paid by `payment`: the ones whose payment can be reverted when it is the latest."""
    if payment is None:
        return []
    return list(
        Imputacion.objects.filter(movimiento_origen__pago=payment)
        .exclude(movimiento_destino__cuota_id__isnull=True)
        .order_by("movimiento_destino__cuota_id")
        .values_list("movimiento_destino__cuota_id", flat=True)
    )


def refunded_amount(receipt):
    return receipt.notas_credito.vigentes().aggregate(total=Sum("monto"))["total"] or Decimal("0.00")


def create_refund(kind, account, concept, amount, payment_method, responsable, user, cancelled_receipt=None):
    refund = Devolucion.objects.create(
        tipo=kind,
        numero=next_receipt_number(REFUND_SEQUENCES[kind]),
        cuenta_corriente=account,
        comprobante_anulado=cancelled_receipt,
        concepto=concept[:200],
        monto=amount,
        medio_de_pago=payment_method,
        responsable=authorizer_name(responsable),
        usuario=user,
    )
    record_transaction(
        Accion.NOTA_CREDITO_EMITIDA if kind == TipoDevolucionChoices.NOTA_CREDITO else Accion.DEVOLUCION_REGISTRADA,
        f"{refund.get_tipo_display()} sobre el comprobante {receipt_code(cancelled_receipt)}"
        if cancelled_receipt else refund.get_tipo_display(),
        user,
        responsable,
        socio=account.socio,
        amount=amount,
        reason=concept,
        entity=refund_entity(refund, refund_code(refund)),
        detail={
            "devolucion_id": refund.pk,
            "medio_de_pago": payment_method,
            "comprobante_anulado": receipt_code(cancelled_receipt) if cancelled_receipt else None,
        },
    )
    return refund


@transaction.atomic
def create_credit_note(receipt_id, amount, payment_method, reason, responsable, user=None, account=None):
    """Gives back money of an annulled receipt (all of it or the excess left after charging again).
    The note belongs to the account of the receipt, unless `account` names the socio the money is
    given back to (the right one, when the payment had been registered on another socio)."""
    receipt = Comprobante.objects.select_for_update(of=("self",)).select_related(
        "pago__movimiento__cuenta_corriente__socio",
    ).get(pk=receipt_id)
    receipt_account = account or receipt.pago.movimiento.cuenta_corriente
    if receipt.estado != EstadoComprobanteChoices.ANULADO:
        raise DevolucionInvalidaError("Solo se puede emitir una nota de crédito sobre un comprobante anulado.")
    available = receipt.monto_total - refunded_amount(receipt)
    if amount > available:
        raise DevolucionInvalidaError(
            f"El monto supera lo que queda por devolver del comprobante ({format_amount(available)})."
        )
    return create_refund(
        TipoDevolucionChoices.NOTA_CREDITO, receipt_account, reason, amount, payment_method, responsable, user, receipt,
    )


@transaction.atomic
def create_manual_refund(socio_id, concept, amount, payment_method, responsable, user=None):
    """Records money given back that was never registered as income, such as an overpaid transfer."""
    account = CuentaCorriente.objects.select_for_update().select_related("socio").get(socio_id=socio_id)
    return create_refund(TipoDevolucionChoices.MANUAL, account, concept, amount, payment_method, responsable, user)


@transaction.atomic
def cancel_refund(refund_id, reason, responsable, user=None):
    """Cancels a refund registered by mistake. It is kept with its number, stops counting as money given
    back and, for a credit note, frees that amount to be refunded again from the annulled receipt."""
    refund = Devolucion.objects.select_for_update(of=("self",)).select_related(
        "cuenta_corriente__socio", "comprobante_anulado",
    ).get(pk=refund_id)
    if refund.estado == EstadoDevolucionChoices.CANCELADA:
        raise DevolucionInvalidaError("La devolución ya está cancelada.")
    refund.estado = EstadoDevolucionChoices.CANCELADA
    refund.fecha_cancelacion = timezone.now()
    refund.motivo_cancelacion = reason[:200]
    refund.cancelado_por = authorizer_name(responsable)
    refund.usuario_cancelacion = user
    refund.save(update_fields=[
        "estado", "fecha_cancelacion", "motivo_cancelacion", "cancelado_por", "usuario_cancelacion",
    ])
    record_transaction(
        Accion.DEVOLUCION_CANCELADA,
        f"{refund.get_tipo_display()} cancelada",
        user,
        responsable,
        socio=refund.cuenta_corriente.socio,
        amount=refund.monto,
        reason=reason,
        entity=refund_entity(refund, refund_code(refund)),
        detail={
            "devolucion_id": refund.pk,
            "comprobante_anulado": receipt_code(refund.comprobante_anulado) if refund.comprobante_anulado_id else None,
        },
    )
    return refund


BENEFIT_SCHOLARSHIP = "Beca"
BENEFIT_DISCOUNT = "Descuento"


def discount_base(items):
    return net_amount(
        item for item in items
        if not item.es_descuento and item.concepto != ConceptoItemChoices.MORA
    )


def unpaid_late_fees(cuota, items, pending):
    fees = sum(
        (item.monto for item in items if not item.es_descuento and item.concepto == ConceptoItemChoices.MORA),
        Decimal("0.00"),
    ) - sum(
        (item.monto for item in items if item.concepto == ConceptoItemChoices.CONDONACION_MORA),
        Decimal("0.00"),
    )
    if fees <= 0:
        return Decimal("0.00")
    if net_amount(items) - pending <= 0:
        return fees
    paid_fees = active_allocations(cuota).get(ConceptoItemChoices.MORA, Decimal("0.00"))
    return max(fees - paid_fees, Decimal("0.00"))


def discountable_pending(cuota, items, pending):
    """What is left to pay on the cuota without its unpaid late fees: the most a benefit can take off it."""
    return max(pending - unpaid_late_fees(cuota, items, pending), Decimal("0.00"))


def cuota_period_start(cuota):
    try:
        return parse_period(cuota.periodo)
    except ValueError:
        return cuota.fecha_venc1.replace(day=1)


def lock_cuota(cuota_id):
    account_id = MovimientoCuenta.objects.values_list("cuenta_corriente_id", flat=True).get(cuota_id=cuota_id)
    CuentaCorriente.objects.select_for_update().get(pk=account_id)
    return (
        Cuota.objects.select_for_update(of=("self",))
        .select_related("movimiento__cuenta_corriente")
        .get(pk=cuota_id)
    )


def surcharge_reason(number):
    return f"Recargo por {number}° vencimiento"


def apply_cuota_surcharges(cuota_id, today=None, configuration=None, user=None):
    today = today or timezone.localdate()
    with transaction.atomic():
        cuota = lock_cuota(cuota_id)
        configuration = configuration or ConfiguracionFinanciera.load(cuota.periodo)
        pending = pending_amounts([cuota])[cuota.pk]
        if pending <= 0:
            refresh_cuota_state(cuota, pending, today)
            return []

        base_amount = net_amount(cuota.items.exclude(concepto=ConceptoItemChoices.MORA))
        surcharges = []
        for number, due in ((1, cuota.fecha_venc1), (2, cuota.fecha_venc2)):
            if cuota.recargos_aplicados >= number or today <= due:
                continue
            amount = configuration.surcharge(number, base_amount)
            if amount > 0:
                surcharges.append((number, ItemCuota.objects.create(
                    cuota=cuota,
                    concepto=ConceptoItemChoices.MORA,
                    fecha_aplicacion=today,
                    monto=amount,
                    motivo=f"{surcharge_reason(number)} ({due:%d/%m/%Y})",
                    vencimiento=number,
                )))
            cuota.recargos_aplicados = number
        cuota.save(update_fields=["recargos_aplicados"])

        for number, item in surcharges:
            record_transaction(
                Accion.RECARGO_APLICADO,
                f"{surcharge_reason(number)} de la cuota {cuota.periodo}",
                user,
                socio=cuota.movimiento.cuenta_corriente.socio,
                amount=item.monto,
                entity=cuota_entity(cuota),
                detail={"cuota_id": cuota.pk, "vencimiento": number},
            )
        if surcharges:
            sync_cuota_charge(cuota)
            cuota.movimiento.refresh_from_db(fields=["monto"])
        refresh_cuota_state(cuota, pending_amounts([cuota])[cuota.pk], today)
        return surcharges


@transaction.atomic
def reschedule_cuota(cuota_id, first_due_date, second_due_date, today=None, user=None):
    cuota = lock_cuota(cuota_id)
    ensure_cuota_without_payments(cuota)
    if (cuota.fecha_venc1, cuota.fecha_venc2) != (first_due_date, second_due_date):
        record_transaction(
            Accion.CUOTA_REPROGRAMADA,
            f"Vencimientos de la cuota {cuota.periodo}: {cuota.fecha_venc1:%d/%m/%Y} y {cuota.fecha_venc2:%d/%m/%Y} "
            f"pasan a {first_due_date:%d/%m/%Y} y {second_due_date:%d/%m/%Y}",
            user,
            socio=cuota.movimiento.cuenta_corriente.socio,
            entity=cuota_entity(cuota),
            detail={"cuota_id": cuota.pk},
        )
        cuota.fecha_venc1 = first_due_date
        cuota.fecha_venc2 = second_due_date
        cuota.recargos_aplicados = 0
        cuota.save(update_fields=["fecha_venc1", "fecha_venc2", "recargos_aplicados"])
        deleted, _ = cuota.items.filter(concepto=ConceptoItemChoices.MORA).delete()
        if deleted:
            sync_cuota_charge(cuota)
        notificar_modificacion_cuota_evento(cuota, "Reprogramación de fechas de vencimiento")
    apply_cuota_surcharges(cuota.pk, today, user=user)


def stale_state_filter(today):
    return (
        Q(estado_cuota=EstadoCuotaChoices.EN_FECHA, fecha_venc1__lt=today)
        | Q(estado_cuota=EstadoCuotaChoices.VENCIDA_1, fecha_venc2__lt=today)
        | Q(estado_cuota=EstadoCuotaChoices.VENCIDA_1, fecha_venc1__gte=today)
        | Q(estado_cuota=EstadoCuotaChoices.VENCIDA_2, fecha_venc2__gte=today)
    )


def apply_surcharges(today=None, applied=None, user=None):
    today = today or timezone.localdate()
    previous_states = dict(
        Cuota.objects.filter(movimiento__isnull=False)
        .filter(Q(fecha_venc1__lt=today, recargos_aplicados__lt=2) | stale_state_filter(today))
        .exclude(estado_cuota=EstadoCuotaChoices.PAGA)
        .order_by("pk")
        .values_list("pk", "estado_cuota")
    )
    result = {
        "fecha": today.isoformat(),
        "cuotas_revisadas": len(previous_states),
        "recargos_primer_vencimiento": 0,
        "recargos_segundo_vencimiento": 0,
        "monto_total": Decimal("0.00"),
        "estados_actualizados": 0,
    }
    for cuota_id in previous_states:
        for number, item in apply_cuota_surcharges(cuota_id, today, user=user):
            key = "recargos_primer_vencimiento" if number == 1 else "recargos_segundo_vencimiento"
            result[key] += 1
            result["monto_total"] += item.monto
            if applied is not None:
                applied.append((number, item))
    current_states = Cuota.objects.filter(pk__in=previous_states).values_list("pk", "estado_cuota")
    result["estados_actualizados"] = sum(1 for pk, state in current_states if previous_states[pk] != state)
    return result


def benefit_amount(mode, value, base):
    if mode == ModalidadMontoChoices.PORCENTAJE:
        return (base * value / Decimal("100")).quantize(Decimal("0.01"))
    return value


def has_active_payments(cuota):
    return applied_amount(cuota) > 0


def ensure_cuota_not_paid(cuota):
    if cuota.estado_cuota == EstadoCuotaChoices.PAGA:
        raise CuotaConPagosError("La cuota está paga: no se le pueden agregar ni quitar conceptos.")


def annul_item(item, reason, authorized_by="", user=None):
    item.estado = EstadoItemCuotaChoices.ANULADO
    item.fecha_anulacion = timezone.now()
    item.motivo_anulacion = benefit_reason(reason)
    item.anulado_por = authorizer_name(authorized_by)
    item.usuario_anulacion = user
    item.save(update_fields=["estado", "fecha_anulacion", "motivo_anulacion", "anulado_por", "usuario_anulacion"])


@transaction.atomic
def assign_benefit(
    cuota_id, kind, mode, value, start_date, reason, end_date=None, user=None, authorized_by="",
    action=Accion.DESCUENTO_ASIGNADO,
):
    cuota = lock_cuota(cuota_id)
    items = list(cuota.items.all())
    base = discount_base(items)

    if kind == BENEFIT_DISCOUNT:
        if cuota.estado_cuota == EstadoCuotaChoices.PAGA:
            raise CuotaConPagosError("La cuota está paga y no puede recibir un descuento.")
        remaining = pending_amounts([cuota])[cuota.pk]
        if remaining <= 0:
            raise BeneficioInvalidoError("La cuota no tiene saldo pendiente para descontar.")
        if mode == ModalidadMontoChoices.MONTO_FIJO and value > remaining:
            raise BeneficioInvalidoError(
                f"El máximo que podés descontar es {format_amount(remaining)}, lo que le resta pagar a la cuota."
            )
        # A percentage discount is taken from what is left to pay, late fees included
        amount = benefit_amount(mode, value, remaining)
        item = ItemCuota.objects.create(
            cuota=cuota,
            concepto=ConceptoItemChoices.DESCUENTO_UNICO,
            es_descuento=True,
            fecha_aplicacion=start_date,
            monto=amount,
            motivo=benefit_reason(reason),
            autorizado_por=authorizer_name(authorized_by),
        )
        sync_cuota_charge(cuota)
        record_transaction(
            action,
            f"Descuento en la cuota {cuota.periodo}",
            user,
            authorized_by,
            socio=cuota.movimiento.cuenta_corriente.socio,
            amount=amount,
            reason=reason,
            entity=cuota_entity(cuota),
            detail={"cuota_id": cuota.pk, "item_cuota_id": item.pk},
        )
        return None, item

    if mode == ModalidadMontoChoices.MONTO_FIJO and value > base:
        raise BeneficioInvalidoError(f"El monto de la beca no puede superar el valor de la cuota ({format_amount(base)}).")
    account = cuota.movimiento.cuenta_corriente
    scholarship = create_scholarship(account.socio_id, mode, value, start_date, end_date, reason, authorized_by, user)
    items = refresh_scholarship_items(account, SCHOLARSHIP_GRANTED_REASON, authorized_by, user)
    record_scholarship(Accion.BECA_OTORGADA, scholarship, reason, authorized_by, user, account.socio)
    return scholarship, next((item for item in items if item.cuota_id == cuota.pk), None)


def scholarship_terms(scholarship):
    value = f"{scholarship.porcentaje.normalize():f}%" if scholarship.porcentaje is not None else f"$ {scholarship.monto}"
    end = f" hasta {scholarship.fecha_fin:%d/%m/%Y}" if scholarship.fecha_fin else ""
    return f"{value} desde {scholarship.fecha_aplicacion:%d/%m/%Y}{end}"


def record_scholarship(action, scholarship, reason, authorized_by, user, socio):
    record_transaction(
        action,
        f"Beca {scholarship_terms(scholarship)}",
        user,
        authorized_by,
        socio=socio,
        amount=scholarship.monto,
        reason=reason,
        entity=scholarship_entity(scholarship),
        detail={"beca_id": scholarship.pk, "porcentaje": scholarship.porcentaje, "monto": scholarship.monto},
    )


def scholarship_state(end_date, today=None):
    if end_date and end_date < (today or timezone.localdate()):
        return EstadoBecaChoices.FINALIZADA
    return EstadoBecaChoices.APLICADA


def create_scholarship(socio_id, mode, value, start_date, end_date, reason, authorized_by, user):
    return Beca.objects.create(
        socio_id=socio_id,
        monto=value if mode == ModalidadMontoChoices.MONTO_FIJO else None,
        porcentaje=value if mode == ModalidadMontoChoices.PORCENTAJE else None,
        fecha_aplicacion=start_date,
        fecha_fin=end_date,
        motivo=reason,
        autorizado_por=authorizer_name(authorized_by),
        usuario=user,
        estado=scholarship_state(end_date),
    )


def scholarship_item(scholarship, cuota, amount):
    return ItemCuota.objects.create(
        cuota=cuota,
        concepto=ConceptoItemChoices.BECA,
        es_descuento=True,
        fecha_aplicacion=scholarship.fecha_aplicacion,
        monto=amount,
        motivo=benefit_reason(scholarship.motivo),
        autorizado_por=scholarship.autorizado_por,
        beca=scholarship,
    )


def scholarship_discount(scholarship, base, remaining):
    """A 100% scholarship settles all that is left to pay, late fees included; any other one is taken
    from the value of the cuota, up to what is left."""
    remaining = max(remaining, Decimal("0.00"))
    if scholarship.porcentaje is not None and scholarship.porcentaje >= 100:
        return remaining
    return min(scholarship.discount_for(base), remaining)


def apply_scholarship(scholarship, cuota):
    items = list(cuota.items.all())
    pending = pending_amounts([cuota])[cuota.pk]
    if pending <= 0 or not scholarship.covers_period(cuota_period_start(cuota)):
        return None
    amount = scholarship_discount(scholarship, discount_base(items), pending)
    if amount <= 0:
        return None
    item = scholarship_item(scholarship, cuota, amount)
    sync_cuota_charge(cuota)
    return item


SCHOLARSHIP_GRANTED_REASON = "Beca recalculada por el alta de otra beca"
SCHOLARSHIP_UPDATED_REASON = "Beca modificada"


def is_linked_scholarship(item):
    return item.concepto == ConceptoItemChoices.BECA and item.beca_id is not None


def scholarship_amounts(items, scholarships):
    base = discount_base(items)
    available = net_amount(items)
    amounts = {}
    for scholarship in scholarships:
        amount = scholarship_discount(scholarship, base, available)
        if amount > 0:
            amounts[scholarship.pk] = amount
            available -= amount
    return amounts


def item_matches(item, scholarship, amount):
    return (
        item.monto == amount
        and item.motivo == benefit_reason(scholarship.motivo)
        and item.autorizado_por == scholarship.autorizado_por
    )


def rebuild_cuota_scholarships(cuota, scholarships, reason, authorized_by, user):
    items = list(cuota.items.all())
    current = {item.beca_id: item for item in items if is_linked_scholarship(item)}
    desired = scholarship_amounts([item for item in items if not is_linked_scholarship(item)], scholarships)
    by_id = {scholarship.pk: scholarship for scholarship in scholarships}

    outdated = [
        item for scholarship_id, item in current.items()
        if scholarship_id not in desired or not item_matches(item, by_id[scholarship_id], desired[scholarship_id])
    ]
    for item in outdated:
        annul_item(item, reason, authorized_by, user)
    kept = set(current) - {item.beca_id for item in outdated}
    created = [
        scholarship_item(by_id[scholarship_id], cuota, amount)
        for scholarship_id, amount in desired.items()
        if scholarship_id not in kept
    ]
    if outdated or created:
        sync_cuota_charge(cuota)
    return created


def scholarship_lineage(scholarship):
    ids = []
    current = scholarship
    while current is not None:
        ids.append(current.pk)
        current = current.beca_anterior
    return ids


def add_missing_scholarships(cuota, scholarships):
    present = {item.beca_id for item in cuota.items.all() if is_linked_scholarship(item)}
    applied = [
        apply_scholarship(scholarship, cuota)
        for scholarship in scholarships
        if not present & set(scholarship_lineage(scholarship))
    ]
    return [item for item in applied if item]


def is_paid_with_money(cuota):
    return cuota.estado_cuota == EstadoCuotaChoices.PAGA and cuota.movimiento.monto > 0


def is_settled_before(cuota, period):
    return cuota.estado_cuota == EstadoCuotaChoices.PAGA and cuota.periodo < period


def refresh_cuota_scholarships(cuota, socio_id, reason, authorized_by="", user=None, today=None):
    if has_active_payments(cuota):
        return add_missing_scholarships(cuota, list(scholarships_for_period(cuota_period_start(cuota)).filter(socio_id=socio_id)))
    if is_paid_with_money(cuota) or is_settled_before(cuota, (today or timezone.localdate()).strftime(PERIOD_FORMAT)):
        return []
    scholarships = list(scholarships_for_period(cuota_period_start(cuota)).filter(socio_id=socio_id))
    return rebuild_cuota_scholarships(cuota, scholarships, reason, authorized_by, user)


def refresh_scholarship_items(account, reason, authorized_by="", user=None, today=None):
    cuotas = (
        Cuota.objects.select_for_update(of=("self",))
        .filter(movimiento__cuenta_corriente=account)
        .select_related("movimiento")
    )
    created = []
    for cuota in by_period(cuotas):
        created.extend(refresh_cuota_scholarships(cuota, account.socio_id, reason, authorized_by, user, today))
    return created


@transaction.atomic
def grant_scholarship(socio_id, mode, value, start_date, reason, authorized_by, end_date=None, user=None):
    account = CuentaCorriente.objects.select_for_update().select_related("socio__estado_administrativo").get(socio_id=socio_id)
    if account.socio.is_inactive:
        raise BeneficioInvalidoError("El socio está dado de baja: no corresponde otorgarle una beca.")
    scholarship = create_scholarship(socio_id, mode, value, start_date, end_date, reason, authorized_by, user)
    items = refresh_scholarship_items(account, SCHOLARSHIP_GRANTED_REASON, authorized_by, user)
    record_scholarship(Accion.BECA_OTORGADA, scholarship, reason, authorized_by, user, account.socio)
    return scholarship, items


def lock_scholarship(scholarship_id):
    socio_id = Beca.objects.values_list("socio_id", flat=True).get(pk=scholarship_id)
    account = CuentaCorriente.objects.select_for_update().get(socio_id=socio_id)
    scholarship = Beca.objects.select_for_update().get(pk=scholarship_id)
    if scholarship.estado != EstadoBecaChoices.APLICADA:
        raise BeneficioInvalidoError("Solo se pueden modificar o cancelar becas en estado Aplicada.")
    return account, scholarship


@transaction.atomic
def cancel_scholarship(scholarship_id, reason, authorized_by, user=None, today=None):
    account, scholarship = lock_scholarship(scholarship_id)
    scholarship.estado = EstadoBecaChoices.CANCELADA
    scholarship.fecha_cancelacion = timezone.now()
    scholarship.motivo_cancelacion = benefit_reason(reason)
    scholarship.cancelado_por = authorizer_name(authorized_by)
    scholarship.usuario_cancelacion = user
    scholarship.save(update_fields=[
        "estado", "fecha_cancelacion", "motivo_cancelacion", "cancelado_por", "usuario_cancelacion",
    ])
    refresh_scholarship_items(account, f"Beca cancelada: {reason}", authorized_by, user, today)
    record_scholarship(Accion.BECA_CANCELADA, scholarship, reason, authorized_by, user, account.socio)
    return scholarship


@transaction.atomic
def update_scholarship(scholarship_id, mode, value, start_date, end_date, reason, authorized_by, user=None, today=None):
    account, previous = lock_scholarship(scholarship_id)
    monto = value if mode == ModalidadMontoChoices.MONTO_FIJO else None
    porcentaje = value if mode == ModalidadMontoChoices.PORCENTAJE else None
    unchanged = (
        previous.monto == monto and previous.porcentaje == porcentaje
        and previous.fecha_aplicacion == start_date and previous.fecha_fin == end_date
        and previous.motivo == reason and previous.autorizado_por == authorizer_name(authorized_by)
    )
    if unchanged:
        return previous
    previous.estado = EstadoBecaChoices.CANCELADA
    previous.fecha_cancelacion = timezone.now()
    previous.motivo_cancelacion = SCHOLARSHIP_UPDATED_REASON
    previous.cancelado_por = authorizer_name(authorized_by)
    previous.usuario_cancelacion = user
    previous.save(update_fields=[
        "estado", "fecha_cancelacion", "motivo_cancelacion", "cancelado_por", "usuario_cancelacion",
    ])
    scholarship = create_scholarship(account.socio_id, mode, value, start_date, end_date, reason, authorized_by, user)
    scholarship.beca_anterior = previous
    scholarship.save(update_fields=["beca_anterior"])
    ExclusionBeca.objects.bulk_create([
        ExclusionBeca(
            beca=scholarship,
            periodo=exclusion.periodo,
            motivo=exclusion.motivo,
            autorizado_por=exclusion.autorizado_por,
            fecha_creacion=exclusion.fecha_creacion,
            usuario=exclusion.usuario,
        )
        for exclusion in previous.exclusiones.all()
    ])
    refresh_scholarship_items(account, SCHOLARSHIP_UPDATED_REASON, authorized_by, user, today)
    record_scholarship(Accion.BECA_MODIFICADA, scholarship, reason, authorized_by, user, account.socio)
    return scholarship


@transaction.atomic
def finish_expired_scholarships(today=None):
    today = today or timezone.localdate()
    expired = list(
        Beca.objects.select_for_update(of=("self",))
        .filter(estado=EstadoBecaChoices.APLICADA, fecha_fin__lt=today)
        .select_related("socio", "beca_anterior")
        .order_by("pk")
    )
    Beca.objects.filter(pk__in=[scholarship.pk for scholarship in expired]).update(estado=EstadoBecaChoices.FINALIZADA)
    for scholarship in expired:
        record_transaction(
            Accion.BECA_FINALIZADA,
            f"Beca {scholarship_terms(scholarship)} finalizada al cumplirse su fecha de fin",
            socio=scholarship.socio,
            amount=scholarship.monto,
            entity=scholarship_entity(scholarship),
            detail={"beca_id": scholarship.pk, "fecha_fin": scholarship.fecha_fin},
        )
    return {"fecha": today.isoformat(), "becas_finalizadas": len(expired)}


REMOVABLE_BENEFITS = (ConceptoItemChoices.BECA, ConceptoItemChoices.DESCUENTO_UNICO)
MOTIVO_INSCRIPCION = "Inscripción"


def remove_late_fee(cuota, item, reason, authorized_by, user):
    if not has_active_payments(cuota):
        annul_item(item, reason, authorized_by, user)
        return
    unpaid = unpaid_late_fees(cuota, list(cuota.items.all()), pending_amounts([cuota])[cuota.pk])
    amount = min(item.monto, unpaid)
    if amount <= 0:
        raise BeneficioInvalidoError("El recargo ya fue pagado y no puede quitarse.")
    ItemCuota.objects.create(
        cuota=cuota,
        concepto=ConceptoItemChoices.CONDONACION_MORA,
        es_descuento=True,
        fecha_aplicacion=timezone.localdate(),
        monto=amount,
        motivo=benefit_reason(reason),
        autorizado_por=authorizer_name(authorized_by),
        vencimiento=item.vencimiento,
    )


def annul_benefit(cuota, item, reason, authorized_by, user):
    if item.beca_id:
        ExclusionBeca.objects.get_or_create(
            beca_id=item.beca_id,
            periodo=cuota.periodo,
            defaults={"motivo": benefit_reason(reason), "autorizado_por": authorizer_name(authorized_by), "usuario": user},
        )
    annul_item(item, reason, authorized_by, user)


def remove_benefit(cuota, item, reason, authorized_by, user):
    if has_active_payments(cuota):
        raise CuotaConPagosError("La cuota tiene pagos aplicados: no se le pueden quitar becas ni descuentos.")
    annul_benefit(cuota, item, reason, authorized_by, user)


def latest_payment_date(cuota):
    return active_imputations().filter(movimiento_destino__cuota=cuota, monto_aplicado__gt=0).aggregate(
        latest=Max("movimiento_origen__pago__fecha"),
    )["latest"]


def settling_benefit(cuota):
    if cuota.estado_cuota != EstadoCuotaChoices.PAGA:
        return None
    benefits = [item for item in cuota.items.all() if item.concepto in REMOVABLE_BENEFITS]
    if not benefits:
        return None
    latest = max(benefits, key=lambda item: item.pk)
    paid_at = latest_payment_date(cuota)
    if paid_at is None or (latest.fecha_creacion is not None and latest.fecha_creacion > paid_at):
        return latest
    return None


def revertible_settlement(account):
    cuota = (
        Cuota.objects.filter(movimiento__cuenta_corriente=account, estado_cuota=EstadoCuotaChoices.PAGA)
        .order_by("-periodo", "-pk")
        .first()
    )
    item = settling_benefit(cuota) if cuota else None
    return (cuota, item) if item else (None, None)


@transaction.atomic
def revert_benefit_settlement(cuota_id, reason, responsable, user=None, today=None):
    cuota = lock_cuota(cuota_id)
    account = cuota.movimiento.cuenta_corriente
    settled, item = revertible_settlement(account)
    if settled is None or settled.pk != cuota.pk:
        raise BeneficioInvalidoError("Solo se puede revertir la última cuota saldada con una beca o un descuento.")

    annul_benefit(cuota, item, reason, responsable, user)
    sync_cuota_charge(cuota)
    cuota.movimiento.refresh_from_db(fields=["monto"])
    today = today or timezone.localdate()
    refresh_cuota_state(cuota, pending_amounts([cuota])[cuota.pk], today)
    apply_cuota_surcharges(cuota.pk, today, user=user)
    record_transaction(
        Accion.PAGO_REVERTIDO,
        f"Saldo de la cuota {cuota.periodo} con {item.get_concepto_display().lower()} revertido",
        user,
        responsable,
        socio=account.socio,
        amount=item.monto,
        reason=reason,
        entity=cuota_entity(cuota),
        detail={"cuota_id": cuota.pk, "item_cuota_id": item.pk, "desenlace": DesenlaceReversionChoices.NUNCA_INGRESO},
    )
    return cuota


@transaction.atomic
def remove_cuota_item(item_id, reason, authorized_by, user=None):
    cuota = lock_cuota(ItemCuota.objects.values_list("cuota_id", flat=True).get(pk=item_id))
    item = ItemCuota.objects.select_for_update().get(pk=item_id)
    ensure_cuota_not_paid(cuota)
    if item.concepto == ConceptoItemChoices.MORA:
        remove_late_fee(cuota, item, reason, authorized_by, user)
    elif item.concepto in REMOVABLE_BENEFITS:
        remove_benefit(cuota, item, reason, authorized_by, user)
    elif item.concepto == ConceptoItemChoices.OTRO and item.motivo == MOTIVO_INSCRIPCION:
        if has_active_payments(cuota):
            raise CuotaConPagosError("La cuota tiene pagos aplicados: no se puede quitar la inscripción.")
        annul_item(item, reason, authorized_by, user)
    else:
        raise BeneficioInvalidoError("Solo se pueden quitar recargos, becas, descuentos o la inscripción de la cuota.")
    sync_cuota_charge(cuota)
    record_transaction(
        Accion.ITEM_ANULADO,
        f"{item.get_concepto_display()} quitado de la cuota {cuota.periodo}",
        user,
        authorized_by,
        socio=cuota.movimiento.cuenta_corriente.socio,
        amount=item.monto,
        reason=reason,
        entity=cuota_entity(cuota),
        detail={"cuota_id": cuota.pk, "item_cuota_id": item.pk},
    )
    return item


@transaction.atomic
def update_discount(item_id, mode, value, reason, authorized_by, user=None):
    cuota_id = ItemCuota.objects.values_list("cuota_id", flat=True).get(pk=item_id, concepto=ConceptoItemChoices.DESCUENTO_UNICO)
    cuota = lock_cuota(cuota_id)
    item = ItemCuota.objects.select_for_update().get(pk=item_id)
    ensure_cuota_not_paid(cuota)
    if has_active_payments(cuota):
        raise CuotaConPagosError("La cuota tiene pagos aplicados: no se puede modificar el descuento.")
    annul_item(item, "Descuento modificado", authorized_by, user)
    sync_cuota_charge(cuota)
    _, replacement = assign_benefit(
        cuota.pk, BENEFIT_DISCOUNT, mode, value, item.fecha_aplicacion, reason, user=user, authorized_by=authorized_by,
        action=Accion.DESCUENTO_MODIFICADO,
    )
    return replacement
