from decimal import Decimal

from django.db import transaction

from auditoria.models import AccionAuditoriaChoices as Accion
from auditoria.models import EntidadAuditoriaChoices as Entidad
from auditoria.models import EventoAuditoria, ModuloAuditoriaChoices
from auditoria.services import AuditEntity, record_event
from finanzas.services import update_category_exemption
from padron.models import Domicilio

from .models import ConfiguracionGeneral, SeccionConfiguracionChoices

Seccion = SeccionConfiguracionChoices

# Section and label of every setting of ConfiguracionGeneral, as the history shows them
FIELD_SECTIONS = {
    "club_nombre": (Seccion.CLUB, "Nombre del club"),
    "club_cuit": (Seccion.CLUB, "CUIT"),
    "club_logo": (Seccion.CLUB, "Logo"),
    "club_domicilio": (Seccion.CLUB, "Domicilio"),
    "club_telefono": (Seccion.CLUB, "Teléfono"),
    "club_email": (Seccion.CLUB, "Email del club"),
    "cuotas_vencidas_morosidad": (Seccion.FINANZAS, "Cuotas vencidas para considerar moroso"),
    "dias_alerta_documentos": (Seccion.DOCUMENTACION, "Días de aviso antes del vencimiento"),
    "notificar_generacion_cuota": (Seccion.COMUNICACIONES, "Notificar al generar la cuota"),
    "notificar_recordatorio_vencimiento": (Seccion.COMUNICACIONES, "Recordatorio antes del vencimiento"),
    "notificar_cuota_vencida": (Seccion.COMUNICACIONES, "Notificar al vencer la cuota"),
    "notificar_modificacion_cuota": (Seccion.COMUNICACIONES, "Notificar modificaciones de la cuota"),
    "notificar_comprobante_pago": (Seccion.COMUNICACIONES, "Enviar comprobantes de pago"),
    "notificar_cumpleanos": (Seccion.COMUNICACIONES, "Enviar saludos de cumpleaños"),
    "mensaje_cumpleanos": (Seccion.COMUNICACIONES, "Mensaje de felicitación de cumpleaños"),
    "dias_recordatorio_vencimiento": (Seccion.COMUNICACIONES, "Días de anticipación del recordatorio"),
    "email_nombre_remitente": (Seccion.COMUNICACIONES, "Nombre del remitente"),
    "email_firma": (Seccion.COMUNICACIONES, "Firma de los emails"),
    "email_limite_diario": (Seccion.COMUNICACIONES, "Límite de mails en 24 horas"),
    "email_reserva_critica": (Seccion.COMUNICACIONES, "Mails reservados para comprobantes"),
    "ruta_backup": (Seccion.BACKUP, "Carpeta de backup"),
}

ADDRESS_FIELDS = ("calle", "numero", "piso", "departamento", "entre_calle_1", "entre_calle_2", "localidad", "barrio")


def display_value(value):
    if isinstance(value, bool):
        return "Sí" if value else "No"
    if value is None:
        return ""
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    return str(value)


def change_description(field, before, after):
    if not before:
        return f"{field}: {after}"
    return f"{field}: {before} → {after}"


def record_change(
    section, field, before, after, user=None, responsable="", action=Accion.CONFIGURACION_MODIFICADA, entity=None,
):
    before, after = display_value(before), display_value(after)
    field = field[:120]
    return record_event(
        ModuloAuditoriaChoices.CONFIGURACION,
        action,
        change_description(field, before, after),
        entity=entity or AuditEntity(Entidad.CONFIGURACION_GENERAL, None, field),
        authorizer=responsable,
        changes=[{"campo": field, "antes": before, "despues": after}],
        detail={"seccion": section},
        user=user,
    )


def catalog_entity(label):
    return AuditEntity(Entidad.CATALOGO, None, label)


def record_catalog_created(section, label, user=None, value="Alta"):
    return record_change(section, label, "", value, user, action=Accion.CATALOGO_ALTA, entity=catalog_entity(label))


def record_catalog_deleted(section, label, user=None, value="Eliminado"):
    return record_change(
        section, label, "Existente", value, user, action=Accion.CATALOGO_ELIMINADO, entity=catalog_entity(label),
    )


def record_catalog_renamed(section, label, before, after, user=None):
    return record_change(section, label, before, after, user, action=Accion.CATALOGO_MODIFICADO, entity=catalog_entity(label))


def record_catalog_update(section, label, before, after, field_labels, user=None):
    """One history entry per changed field of a catalog item (payment method, document type)."""
    for field, field_label in field_labels.items():
        if before.get(field) != after.get(field):
            record_change(
                section,
                f"{label} · {field_label}",
                before.get(field),
                after.get(field),
                user,
                action=Accion.CATALOGO_MODIFICADO,
                entity=catalog_entity(label),
            )


def configuration_events(section=None):
    events = EventoAuditoria.objects.filter(modulo=ModuloAuditoriaChoices.CONFIGURACION).select_related("usuario")
    return events.filter(detalle__seccion=section) if section else events


def change_fields(event):
    change = event.cambios[0] if event.cambios else {}
    return {
        "seccion": event.detalle.get("seccion", ""),
        "campo": change.get("campo", ""),
        "valor_anterior": change.get("antes", ""),
        "valor_nuevo": change.get("despues", ""),
        "responsable": event.autorizante_nombre,
        "usuario": event.usuario,
        "fecha": event.fecha,
    }


def category_label(category):
    if not category.genero:
        return category.nombre
    return f"{category.nombre} ({category.get_genero_display()})"


def update_exempt_categories(changes, user=None, responsable=""):
    annulled = 0
    for category, exempt in changes:
        record_change(
            Seccion.FINANZAS,
            f"Categoría exenta de pago · {category_label(category)}",
            category.exenta_cuota,
            exempt,
            user,
            responsable,
            action=Accion.CATEGORIA_EXENCION,
            entity=AuditEntity(Entidad.CATEGORIA, category.pk, category_label(category)),
        )
        annulled += update_category_exemption(category, exempt, user)
    return annulled


def address_text(address):
    if address is None:
        return ""
    floor = " ".join(part for part in (f"Piso {address.piso}" if address.piso else "", address.departamento or "") if part)
    parts = [f"{address.calle} {address.numero}".strip(), floor, address.barrio.nombre if address.barrio else "", address.localidad.nombre]
    return ", ".join(part for part in parts if part)


def merged_address(address, values):
    """Every address field: the current value overridden by `values`, with blanks as None."""
    current = {field: getattr(address, field) if address else None for field in ADDRESS_FIELDS}
    return {field: (value if value != "" else None) for field, value in {**current, **values}.items()}


def save_club_address(configuration, values):
    """Creates or updates the club address. Returns whether it changed."""
    address = configuration.club_domicilio
    before = merged_address(address, {})
    merged = merged_address(address, values)
    if merged == before:
        return False
    if address is None:
        configuration.club_domicilio = Domicilio.objects.create(**merged)
    else:
        for field, value in merged.items():
            setattr(address, field, value)
        address.save()
    return True


@transaction.atomic
def update_general_configuration(values, user=None, responsable="", remove_logo=False):
    """Applies the changed settings and records each one in the history with its responsable."""
    configuration = ConfiguracionGeneral.load()
    values = dict(values)
    address_values = values.pop("club_domicilio", None)
    logo = values.pop("club_logo", None)
    changed = []

    def record(field, before, after):
        section, label = FIELD_SECTIONS[field]
        record_change(section, label, before, after, user, responsable)

    for field, value in values.items():
        if getattr(configuration, field) != value:
            record(field, getattr(configuration, field), value)
            setattr(configuration, field, value)
            changed.append(field)

    if address_values:
        before = address_text(configuration.club_domicilio)
        if save_club_address(configuration, address_values):
            record("club_domicilio", before, address_text(configuration.club_domicilio))
            changed.append("club_domicilio")

    if logo is not None or (remove_logo and configuration.club_logo):
        had_logo = bool(configuration.club_logo)
        if had_logo:
            configuration.club_logo.delete(save=False)
        if logo is not None:
            configuration.club_logo = logo
        record("club_logo", "Cargado" if had_logo else "", "Cargado" if logo is not None else "Quitado")
        changed.append("club_logo")

    if changed:
        configuration.save(update_fields=changed)
    return configuration


def club_name():
    return ConfiguracionGeneral.load().club_nombre


def club_details():
    """'CUIT 30-12345678-9 · Calle 1 123, Berisso · Tel. 221...' with the data that was filled in."""
    configuration = ConfiguracionGeneral.load()
    parts = [
        f"CUIT {configuration.club_cuit}" if configuration.club_cuit else "",
        address_text(configuration.club_domicilio),
        f"Tel. {configuration.club_telefono}" if configuration.club_telefono else "",
        configuration.club_email,
    ]
    return " · ".join(part for part in parts if part)
