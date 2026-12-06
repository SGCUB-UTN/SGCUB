import re

from django.conf import settings
from django.db import migrations

FINANZAS = "Finanzas"
CONFIGURACION = "Configuracion"
MIGRATED_FROM = "migrado_de"

CUOTA_ACTIONS = {
    "CuotaCreada", "CuotaReprogramada", "CuotaEliminada", "RecargoAplicado", "CondonacionMora",
    "DescuentoAsignado", "DescuentoModificado", "ItemAnulado",
}
SCHOLARSHIP_ACTIONS = {"BecaOtorgada", "BecaModificada", "BecaCancelada"}
INCOME_ACTIONS = {"IngresoRegistrado", "IngresoAnulado"}
REFUND_ACTIONS = {"NotaCreditoEmitida", "DevolucionRegistrada", "DevolucionCancelada"}
LATE_FEE_WAIVER_SEPARATOR = " condonado: "
REMOVED_ITEM_REASON = re.compile(r" de la cuota \d{4}-\d{2}: (.+)$")

GENERAL_SETTING_LABELS = {
    "Nombre del club", "CUIT", "Logo", "Domicilio", "Teléfono", "Email del club",
    "Cuotas vencidas para considerar moroso", "Días de aviso antes del vencimiento",
    "Notificar al generar la cuota", "Recordatorio antes del vencimiento", "Notificar al vencer la cuota",
    "Notificar modificaciones de la cuota", "Enviar comprobantes de pago", "Enviar saludos de cumpleaños",
    "Mensaje de felicitación de cumpleaños", "Días de anticipación del recordatorio", "Nombre del remitente",
    "Firma de los emails",
}
EXEMPTION_PREFIX = "Categoría exenta de pago · "
DELETED_VALUES = {"Eliminado", "Eliminada"}


def authorizer_resolver(User):
    ids_by_name = {}
    for user in User.objects.all():
        full_name = f"{user.first_name} {user.last_name}".strip()
        for name in {full_name, user.username} - {""}:
            ids_by_name.setdefault(name.casefold(), set()).add(user.pk)

    def resolve(name):
        ids = ids_by_name.get((name or "").strip().casefold(), set())
        return next(iter(ids)) if len(ids) == 1 else None

    return resolve


def scholarship_root_resolver(Beca):
    previous = dict(Beca.objects.values_list("pk", "beca_anterior_id"))

    def resolve(pk):
        seen = set()
        while previous.get(pk) and pk not in seen:
            seen.add(pk)
            pk = previous[pk]
        return pk

    return resolve


def cuota_resolver(Cuota):
    def resolve(socio_id, reference):
        if not socio_id or not reference.startswith("Cuota "):
            return None
        return (
            Cuota.objects.filter(movimiento__cuenta_corriente__socio_id=socio_id, periodo=reference.removeprefix("Cuota "))
            .order_by("pk")
            .values_list("pk", flat=True)
            .first()
        )

    return resolve


def referenced_item_ids(entries):
    ids = set()
    for entry in entries:
        if entry.detalle.get("item_cuota_id"):
            ids.add(entry.detalle["item_cuota_id"])
        ids.update(entry.detalle.get("item_cuota_ids") or [])
    return ids


def financial_events(apps, resolve_authorizer):
    RegistroAuditoria = apps.get_model("finanzas", "RegistroAuditoria")
    Beca = apps.get_model("finanzas", "Beca")
    Pago = apps.get_model("finanzas", "Pago")
    Devolucion = apps.get_model("finanzas", "Devolucion")
    ItemCuota = apps.get_model("finanzas", "ItemCuota")
    ConfiguracionFinanciera = apps.get_model("finanzas", "ConfiguracionFinanciera")
    EventoAuditoria = apps.get_model("auditoria", "EventoAuditoria")

    entries = list(RegistroAuditoria.objects.order_by("fecha", "pk"))
    if not entries:
        return []
    scholarships = {row["pk"]: row for row in Beca.objects.values("pk", "motivo", "motivo_cancelacion")}
    payments = dict(Pago.objects.values_list("pk", "motivo_anulacion"))
    refunds = {row["pk"]: row for row in Devolucion.objects.values("pk", "concepto", "motivo_cancelacion")}
    items = {
        row["pk"]: row
        for row in ItemCuota.objects.filter(pk__in=referenced_item_ids(entries)).values("pk", "motivo", "motivo_anulacion")
    }
    periods = dict(ConfiguracionFinanciera.objects.values_list("pk", "periodo_vigencia"))
    scholarship_root = scholarship_root_resolver(Beca)
    resolve_cuota = cuota_resolver(Cuota=apps.get_model("finanzas", "Cuota"))

    def item_value(item_id, field):
        return (items.get(item_id) or {}).get(field) or ""

    def entity_of(entry):
        action, detail, reference = entry.accion, entry.detalle, entry.referencia
        if action in CUOTA_ACTIONS:
            return "Cuota", detail.get("cuota_id") or resolve_cuota(entry.socio_id, reference), reference
        if action in SCHOLARSHIP_ACTIONS and detail.get("beca_id"):
            root = scholarship_root(detail["beca_id"])
            return "Beca", root, f"Beca #{root}"
        if action in INCOME_ACTIONS:
            return "Ingreso", detail.get("pago_id"), reference
        if action in REFUND_ACTIONS:
            return "Devolucion", detail.get("devolucion_id"), reference
        if action in ("PagoRegistrado", "PagoRevertido") and detail.get("pago_id"):
            return "Pago", detail["pago_id"], reference
        if action == "PagoRevertido":
            return "Cuota", detail.get("cuota_id") or resolve_cuota(entry.socio_id, reference), reference
        if action == "ConfiguracionVersionada" and detail.get("configuracion_id"):
            pk = detail["configuracion_id"]
            return "ConfiguracionFinanciera", pk, f"Configuración desde {periods[pk]}" if pk in periods else reference
        return "", None, reference

    def reason_of(entry):
        action, detail = entry.accion, entry.detalle
        if action in ("BecaOtorgada", "BecaModificada"):
            return (scholarships.get(detail.get("beca_id")) or {}).get("motivo") or ""
        if action == "BecaCancelada":
            return (scholarships.get(detail.get("beca_id")) or {}).get("motivo_cancelacion") or ""
        if action in ("PagoRevertido", "IngresoAnulado") and detail.get("pago_id"):
            return payments.get(detail["pago_id"]) or ""
        if action == "PagoRevertido":
            return item_value(detail.get("item_cuota_id"), "motivo_anulacion")
        if action in ("NotaCreditoEmitida", "DevolucionRegistrada"):
            return (refunds.get(detail.get("devolucion_id")) or {}).get("concepto") or ""
        if action == "DevolucionCancelada":
            return (refunds.get(detail.get("devolucion_id")) or {}).get("motivo_cancelacion") or ""
        if action == "ItemAnulado":
            item_id = detail.get("item_cuota_id") or next(iter(detail.get("item_cuota_ids") or []), None)
            reason = item_value(item_id, "motivo_anulacion")
            match = REMOVED_ITEM_REASON.search(entry.descripcion)
            if not reason and match:
                reason = match.group(1)[:1].upper() + match.group(1)[1:]
            return reason
        if action in ("DescuentoAsignado", "DescuentoModificado"):
            return detail.get("motivo") or item_value(detail.get("item_cuota_id"), "motivo")
        if action == "CondonacionMora" and LATE_FEE_WAIVER_SEPARATOR in entry.descripcion:
            return entry.descripcion.split(LATE_FEE_WAIVER_SEPARATOR, 1)[1]
        return ""

    events = []
    for entry in entries:
        kind, pk, label = entity_of(entry)
        events.append(EventoAuditoria(
            fecha=entry.fecha,
            modulo=FINANZAS,
            accion=entry.accion,
            descripcion=entry.descripcion[:300],
            motivo=reason_of(entry)[:300],
            usuario_id=entry.usuario_id,
            autorizante_id=resolve_authorizer(entry.responsable),
            autorizante_nombre=entry.responsable[:120],
            entidad_tipo=kind,
            entidad_id=pk,
            entidad_etiqueta=(label or "")[:80],
            socio_id=entry.socio_id,
            monto=entry.monto,
            detalle={**entry.detalle, MIGRATED_FROM: "registro_auditoria", "registro_id": entry.pk},
        ))
    return events


def configuration_action(change):
    field, before, after = change.campo, change.valor_anterior, change.valor_nuevo
    if field.startswith(EXEMPTION_PREFIX):
        return "CategoriaExencion", "Categoria", field.removeprefix(EXEMPTION_PREFIX)
    if field in GENERAL_SETTING_LABELS or (change.responsable and " · " not in field):
        return "ConfiguracionModificada", "ConfiguracionGeneral", field
    if before == "" and after.startswith("Alta"):
        return "CatalogoAlta", "Catalogo", field
    if before == "Existente" and after in DELETED_VALUES:
        return "CatalogoEliminado", "Catalogo", field
    return "CatalogoModificado", "Catalogo", field.split(" · ")[0]


def change_description(field, before, after):
    if not before:
        return f"{field}: {after}"
    return f"{field}: {before} → {after}"


def configuration_events(apps, resolve_authorizer):
    HistorialConfiguracion = apps.get_model("configuracion", "HistorialConfiguracion")
    EventoAuditoria = apps.get_model("auditoria", "EventoAuditoria")
    events = []
    for change in HistorialConfiguracion.objects.order_by("fecha", "pk"):
        action, kind, label = configuration_action(change)
        events.append(EventoAuditoria(
            fecha=change.fecha,
            modulo=CONFIGURACION,
            accion=action,
            descripcion=change_description(change.campo, change.valor_anterior, change.valor_nuevo)[:300],
            usuario_id=change.usuario_id,
            autorizante_id=resolve_authorizer(change.responsable),
            autorizante_nombre=change.responsable[:120],
            entidad_tipo=kind,
            entidad_etiqueta=label[:80],
            cambios=[{"campo": change.campo, "antes": change.valor_anterior, "despues": change.valor_nuevo}],
            detalle={"seccion": change.seccion, MIGRATED_FROM: "historial_configuracion", "registro_id": change.pk},
        ))
    return events


def migrate_records(apps, schema_editor):
    EventoAuditoria = apps.get_model("auditoria", "EventoAuditoria")
    resolve_authorizer = authorizer_resolver(apps.get_model(*settings.AUTH_USER_MODEL.split(".")))
    events = financial_events(apps, resolve_authorizer) + configuration_events(apps, resolve_authorizer)
    events.sort(key=lambda event: event.fecha)
    EventoAuditoria.objects.bulk_create(events, batch_size=1000)


def remove_migrated_records(apps, schema_editor):
    apps.get_model("auditoria", "EventoAuditoria").objects.filter(detalle__has_key=MIGRATED_FROM).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("auditoria", "0001_initial"),
        ("configuracion", "0006_configuraciongeneral_mensaje_cumpleanos"),
        ("finanzas", "0055_beca_anterior"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RunPython(migrate_records, remove_migrated_records),
    ]
