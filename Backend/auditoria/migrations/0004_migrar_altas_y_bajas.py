from datetime import datetime, time

from django.db import migrations
from django.utils import timezone

MIGRATED_FROM = "padron"


def at_start_of(day):
    return timezone.make_aware(datetime.combine(day, time.min))


def person_name(person):
    return f"{person.nombre} {person.apellido}"


def migrate_altas_and_bajas(apps, schema_editor):
    Evento = apps.get_model("auditoria", "EventoAuditoria")
    Socio = apps.get_model("padron", "Socio")
    Jugador = apps.get_model("padron", "Jugador")
    Docente = apps.get_model("padron", "Docente")
    recorded = set(Evento.objects.filter(entidad_id__isnull=False).values_list("accion", "entidad_tipo", "entidad_id"))
    events = []

    def add(action, entity_type, pk, label, day, description, socio_id=None, detail=None):
        if day is None or (action, entity_type, pk) in recorded:
            return
        events.append(Evento(
            fecha=at_start_of(day),
            modulo="Padron",
            accion=action,
            descripcion=description[:300],
            entidad_tipo=entity_type,
            entidad_id=pk,
            entidad_etiqueta=label[:80],
            socio_id=socio_id,
            detalle={**(detail or {}), "migrado_de": MIGRATED_FROM},
        ))

    for socio in Socio.objects.select_related("persona"):
        name = person_name(socio.persona)
        label = f"Socio N° {socio.numero_socio}"
        add("SocioAlta", "Socio", socio.pk, label, socio.fecha_alta, f"Alta del socio {name}", socio.pk)
        add("SocioBaja", "Socio", socio.pk, label, socio.fecha_baja, f"Baja del socio {name}", socio.pk)

    for player in Jugador.objects.filter(fecha_baja__isnull=False).select_related("socio__persona"):
        name = person_name(player.socio.persona)
        complete = player.socio.fecha_baja is not None
        add(
            "JugadorBaja", "Jugador", player.pk, name, player.fecha_baja,
            f"Baja {'completa' if complete else 'deportiva'} del jugador {name}",
            player.socio_id,
            {"tipo_baja": "completa" if complete else "parcial"},
        )

    for teacher in Docente.objects.select_related("persona", "persona__socio"):
        name = person_name(teacher.persona)
        label = f"Legajo {teacher.legajo}"
        socio_id = getattr(getattr(teacher.persona, "socio", None), "pk", None)
        add("DocenteAlta", "Docente", teacher.pk, label, teacher.fecha_ingreso, f"Alta del docente {name}", socio_id)
        add("DocenteBaja", "Docente", teacher.pk, label, teacher.fecha_baja, f"Baja del docente {name}", socio_id)

    events.sort(key=lambda event: event.fecha)
    Evento.objects.bulk_create(events)


def remove_migrated(apps, schema_editor):
    Evento = apps.get_model("auditoria", "EventoAuditoria")
    Evento.objects.filter(detalle__migrado_de=MIGRATED_FROM).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("auditoria", "0003_acciones_de_alta"),
        ("padron", "0047_categoria_tipo_infantil"),
    ]

    operations = [
        migrations.RunPython(migrate_altas_and_bajas, remove_migrated),
    ]
