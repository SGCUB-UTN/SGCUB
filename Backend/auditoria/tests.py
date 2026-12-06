from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase
from django.urls import reverse
from django.utils import timezone
from rest_framework.test import APITestCase
from unittest.mock import patch

from finanzas.models import Beca, Comprobante, Pago
from padron.models import Categoria, Docente, Jugador, Persona, Socio

from .catalog import ACTION_MODULES, is_automatic

from .models import (
    AccionAuditoriaChoices as Accion,
    EntidadAuditoriaChoices as Entidad,
    EventoAuditoria,
    ImmutableEventError,
    ModuloAuditoriaChoices as Modulo,
)
from .services import AuditEntity, audit_context, current_cause, current_user, preserve_audit_context, record_event


def record(**kwargs):
    return record_event(Modulo.FINANZAS, Accion.BECA_OTORGADA, "Beca otorgada", **kwargs)


class RecordEventTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.cajera = User.objects.create_user(username="30111222", first_name="Ana", last_name="Pérez")
        self.tesorero = User.objects.create_user(username="28999888", first_name="Carlos", last_name="Gómez")

    def test_stores_every_field(self):
        event = record(
            entity=AuditEntity(Entidad.BECA, 12, "Beca #12"),
            reason="Situación económica",
            authorizer=self.tesorero,
            amount=Decimal("1500.00"),
            changes=[{"campo": "Porcentaje", "antes": Decimal("10"), "despues": Decimal("20")}],
            detail={"fecha": date(2026, 12, 1)},
            user=self.cajera,
        )

        event = EventoAuditoria.objects.get(pk=event.pk)
        self.assertEqual(event.modulo, Modulo.FINANZAS)
        self.assertEqual(event.accion, Accion.BECA_OTORGADA)
        self.assertEqual(event.motivo, "Situación económica")
        self.assertEqual(event.usuario, self.cajera)
        self.assertEqual(event.autorizante, self.tesorero)
        self.assertEqual(event.autorizante_nombre, "Carlos Gómez")
        self.assertEqual((event.entidad_tipo, event.entidad_id, event.entidad_etiqueta), (Entidad.BECA, 12, "Beca #12"))
        self.assertEqual(event.monto, Decimal("1500.00"))
        self.assertEqual(event.cambios, [{"campo": "Porcentaje", "antes": "10.00", "despues": "20.00"}])
        self.assertEqual(event.detalle, {"fecha": "2026-12-01"})
        self.assertIsNone(event.causa)

    def test_without_user_or_entity_is_an_automatic_event(self):
        event = record()

        self.assertIsNone(event.usuario)
        self.assertEqual(event.entidad_tipo, "")
        self.assertIsNone(event.entidad_id)

    def test_anonymous_user_is_not_kept(self):
        self.assertIsNone(record(user=AnonymousUser()).usuario)

    def test_authorizer_name_is_kept_without_a_user(self):
        event = record(authorizer_name="Comisión Directiva")

        self.assertIsNone(event.autorizante)
        self.assertEqual(event.autorizante_nombre, "Comisión Directiva")

    def test_authorizer_user_wins_over_the_name(self):
        self.assertEqual(record(authorizer=self.tesorero, authorizer_name="Otro").autorizante_nombre, "Carlos Gómez")

    def test_authorizer_without_full_name_uses_the_username(self):
        sin_nombre = get_user_model().objects.create_user(username="27000111")

        self.assertEqual(record(authorizer=sin_nombre).autorizante_nombre, "27000111")

    def test_long_texts_are_truncated(self):
        event = record(reason="m" * 400, entity=AuditEntity(Entidad.CUOTA, 1, "e" * 100))

        self.assertEqual(len(event.motivo), 300)
        self.assertEqual(len(event.entidad_etiqueta), 80)


class AuditContextTests(TestCase):
    def setUp(self):
        User = get_user_model()
        self.cajera = User.objects.create_user(username="30111222", first_name="Ana", last_name="Pérez")
        self.tesorero = User.objects.create_user(username="28999888", first_name="Carlos", last_name="Gómez")

    def test_user_comes_from_the_context(self):
        with audit_context(self.cajera):
            event = record()

        self.assertEqual(event.usuario, self.cajera)

    def test_explicit_user_wins_over_the_context(self):
        with audit_context(self.cajera):
            event = record(user=self.tesorero)

        self.assertEqual(event.usuario, self.tesorero)

    def test_events_inside_point_to_the_cause(self):
        with audit_context(self.cajera):
            baja = record_event(Modulo.PADRON, Accion.SOCIO_BAJA, "Baja del socio")
            with audit_context(cause=baja):
                cancelada = record_event(Modulo.FINANZAS, Accion.BECA_CANCELADA, "Beca cancelada")
                eliminada = record_event(Modulo.FINANZAS, Accion.CUOTA_ELIMINADA, "Cuota eliminada")

        self.assertIsNone(baja.causa)
        self.assertEqual(cancelada.causa, baja)
        self.assertEqual(cancelada.usuario, self.cajera)
        self.assertEqual(set(baja.consecuencias.all()), {cancelada, eliminada})

    def test_consequences_of_a_consequence_point_to_the_action_the_user_took(self):
        with audit_context(self.cajera):
            baja = record_event(Modulo.PADRON, Accion.SOCIO_BAJA, "Baja del socio")
            with audit_context(cause=baja):
                jugador = record_event(Modulo.PADRON, Accion.JUGADOR_BAJA, "Baja del jugador")
                with audit_context(cause=jugador):
                    eliminada = record_event(Modulo.FINANZAS, Accion.CUOTA_ELIMINADA, "Cuota eliminada")

        self.assertEqual((jugador.causa, eliminada.causa), (baja, baja))

    def test_inner_context_keeps_the_outer_values_unless_it_sets_its_own(self):
        cause = record()
        with audit_context(self.cajera, cause):
            with audit_context(AnonymousUser()):
                self.assertEqual(current_user(), self.cajera)
                self.assertEqual(current_cause(), cause)
            with audit_context(self.tesorero):
                self.assertEqual(current_user(), self.tesorero)

    def test_context_is_restored_on_exit_and_on_error(self):
        with self.assertRaises(ValueError):
            with audit_context(self.cajera):
                raise ValueError

        self.assertIsNone(current_user())
        self.assertIsNone(current_cause())
        self.assertIsNone(record().usuario)

    def test_on_commit_callback_keeps_the_context(self):
        recorded = []
        with self.captureOnCommitCallbacks(execute=True):
            with audit_context(self.cajera):
                cause = record()
                with audit_context(cause=cause):
                    transaction.on_commit(preserve_audit_context(lambda: recorded.append(record())))
            self.assertIsNone(current_user())

        self.assertEqual(recorded[0].usuario, self.cajera)
        self.assertEqual(recorded[0].causa, cause)


class AppendOnlyTests(TestCase):
    def setUp(self):
        self.event = record(reason="Original")

    def test_an_event_cannot_be_modified(self):
        self.event.motivo = "Otro"
        with self.assertRaises(ImmutableEventError):
            self.event.save()
        with self.assertRaises(ImmutableEventError):
            EventoAuditoria.objects.filter(pk=self.event.pk).update(motivo="Otro")

        self.assertEqual(EventoAuditoria.objects.get(pk=self.event.pk).motivo, "Original")

    def test_an_event_cannot_be_deleted(self):
        with self.assertRaises(ImmutableEventError):
            self.event.delete()
        with self.assertRaises(ImmutableEventError):
            EventoAuditoria.objects.all().delete()

        self.assertTrue(EventoAuditoria.objects.filter(pk=self.event.pk).exists())


def at(day, hour):
    return datetime(2026, 11, day, hour, tzinfo=dt_timezone.utc)


class MigrationTestCase(TransactionTestCase):
    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        apps = {app for app, _ in targets}
        targets = targets + [node for node in executor.loader.graph.leaf_nodes() if node[0] not in apps]
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())


class MigrateExistingRecordsTests(MigrationTestCase):
    before_removal = [("finanzas", "0055_beca_anterior"), ("configuracion", "0006_configuraciongeneral_mensaje_cumpleanos")]
    migrate_from = [("auditoria", "0001_initial"), *before_removal]
    migrate_to = [("auditoria", "0002_migrar_registros_existentes"), *before_removal]

    def test_moves_both_logs_resolving_entity_reason_and_authorizer(self):
        old_apps = self.migrate(self.migrate_from)
        RegistroAuditoria = old_apps.get_model("finanzas", "RegistroAuditoria")
        HistorialConfiguracion = old_apps.get_model("configuracion", "HistorialConfiguracion")
        Beca = old_apps.get_model("finanzas", "Beca")
        Pago = old_apps.get_model("finanzas", "Pago")
        User = get_user_model()
        tesorero = User.objects.create_user(username="28999888", first_name="Carlos", last_name="Gómez")
        cajera = User.objects.create_user(username="30111222", first_name="Ana", last_name="Pérez")
        persona = Persona.objects.create(nombre="Juan", apellido="Paz", dni="45111222")
        socio = Socio(persona=persona)
        socio.save_base(raw=True)

        original = Beca.objects.create(
            socio_id=socio.pk, porcentaje=Decimal("50"), fecha_aplicacion=date(2026, 8, 1), motivo="Hermanos",
        )
        editada = Beca.objects.create(
            socio_id=socio.pk, porcentaje=Decimal("30"), fecha_aplicacion=date(2026, 8, 1), motivo="Hermanos con ajuste",
            beca_anterior_id=original.pk,
        )
        pago = Pago.objects.create(motivo_anulacion="Cobrado dos veces")
        RegistroAuditoria.objects.create(
            fecha=at(2, 10), accion="BecaModificada", descripcion=f"Beca #{editada.pk} (30%): Hermanos con ajuste",
            usuario_id=cajera.pk, responsable="Carlos Gómez", socio_id=socio.pk, referencia=f"Beca #{editada.pk}",
            detalle={"beca_id": editada.pk},
        )
        RegistroAuditoria.objects.create(
            fecha=at(4, 10), accion="PagoRevertido", descripcion="Pago de cuotas 2026-08 anulado: Cobrado dos veces",
            usuario_id=cajera.pk, responsable="Comisión Directiva", socio_id=socio.pk, monto=Decimal("1000.00"),
            referencia="X 00000001", detalle={"pago_id": pago.pk},
        )
        RegistroAuditoria.objects.create(
            fecha=at(6, 10), accion="CondonacionMora",
            descripcion="Recargo por mora de la cuota 2026-05 condonado: Socio vitalicio",
            usuario_id=cajera.pk, responsable="carlos gómez", socio_id=socio.pk, referencia="Cuota 2026-05",
        )
        RegistroAuditoria.objects.create(
            fecha=at(8, 10), accion="ItemAnulado", descripcion="Cuota deportiva quitada de la cuota 2026-09: baja deportiva",
            usuario_id=cajera.pk, socio_id=socio.pk, referencia="Cuota 2026-09",
            detalle={"cuota_id": 99999, "item_cuota_ids": [99999]},
        )
        HistorialConfiguracion.objects.create(
            fecha=at(1, 10), seccion="Club", campo="CUIT", valor_anterior="", valor_nuevo="30-12345678-9",
            responsable="30111222", usuario_id=cajera.pk,
        )
        HistorialConfiguracion.objects.create(
            fecha=at(3, 10), seccion="Finanzas", campo="Medio de pago Débito", valor_anterior="", valor_nuevo="Alta",
            usuario_id=cajera.pk,
        )
        HistorialConfiguracion.objects.create(
            fecha=at(5, 10), seccion="Finanzas", campo="Medio de pago Transferencia · Habilitado",
            valor_anterior="Sí", valor_nuevo="No", usuario_id=cajera.pk,
        )
        HistorialConfiguracion.objects.create(
            fecha=at(7, 10), seccion="Finanzas", campo="Categoría exenta de pago · M15 (Masculino)",
            valor_anterior="No", valor_nuevo="Sí", responsable="Carlos Gómez", usuario_id=cajera.pk,
        )

        new_apps = self.migrate(self.migrate_to)
        events = list(new_apps.get_model("auditoria", "EventoAuditoria").objects.order_by("pk"))

        self.assertEqual(
            [(event.modulo, event.accion, event.entidad_tipo) for event in events],
            [
                ("Configuracion", "ConfiguracionModificada", "ConfiguracionGeneral"),
                ("Finanzas", "BecaModificada", "Beca"),
                ("Configuracion", "CatalogoAlta", "Catalogo"),
                ("Finanzas", "PagoRevertido", "Pago"),
                ("Configuracion", "CatalogoModificado", "Catalogo"),
                ("Finanzas", "CondonacionMora", "Cuota"),
                ("Configuracion", "CategoriaExencion", "Categoria"),
                ("Finanzas", "ItemAnulado", "Cuota"),
            ],
        )
        cuit, beca, alta, reversion, habilitado, condonacion, exencion, deportiva = events
        self.assertEqual((cuit.autorizante_id, cuit.autorizante_nombre), (cajera.pk, "30111222"))
        self.assertEqual(cuit.cambios, [{"campo": "CUIT", "antes": "", "despues": "30-12345678-9"}])
        self.assertEqual(cuit.detalle["seccion"], "Club")
        self.assertEqual(cuit.descripcion, "CUIT: 30-12345678-9")
        self.assertEqual((beca.entidad_id, beca.entidad_etiqueta), (original.pk, f"Beca #{original.pk}"))
        self.assertEqual((beca.motivo, beca.autorizante_id, beca.usuario_id), ("Hermanos con ajuste", tesorero.pk, cajera.pk))
        self.assertEqual(beca.detalle["beca_id"], editada.pk)
        self.assertEqual((alta.entidad_etiqueta, alta.autorizante_id), ("Medio de pago Débito", None))
        self.assertEqual((reversion.entidad_id, reversion.entidad_etiqueta), (pago.pk, "X 00000001"))
        self.assertEqual((reversion.motivo, reversion.monto), ("Cobrado dos veces", Decimal("1000.00")))
        self.assertEqual((reversion.autorizante_id, reversion.autorizante_nombre), (None, "Comisión Directiva"))
        self.assertEqual(habilitado.entidad_etiqueta, "Medio de pago Transferencia")
        self.assertEqual(habilitado.descripcion, "Medio de pago Transferencia · Habilitado: Sí → No")
        self.assertEqual((condonacion.motivo, condonacion.entidad_id, condonacion.autorizante_id), ("Socio vitalicio", None, tesorero.pk))
        self.assertEqual((exencion.entidad_etiqueta, exencion.autorizante_id), ("M15 (Masculino)", tesorero.pk))
        self.assertEqual((deportiva.motivo, deportiva.entidad_id), ("Baja deportiva", 99999))

        self.migrate(self.migrate_from)
        self.assertFalse(old_apps.get_model("auditoria", "EventoAuditoria").objects.exists())


class MigrateAltasAndBajasTests(MigrationTestCase):
    before = [("auditoria", "0003_acciones_de_alta")]
    after = [("auditoria", "0004_migrar_altas_y_bajas")]

    def raw(self, instance):
        instance.save_base(raw=True)
        return instance

    def person(self, dni, name):
        return Persona.objects.create(nombre=name, apellido="Paz", dni=dni)

    def test_creates_the_existing_altas_and_bajas_without_repeating_the_recorded_ones(self):
        self.migrate(self.before)
        activo = self.raw(Socio(persona=self.person("45000001", "Juan"), fecha_alta=date(2020, 3, 1), numero_socio=1))
        de_baja = self.raw(Socio(
            persona=self.person("45000002", "Ana"), fecha_alta=date(2019, 1, 1), fecha_baja=date(2025, 6, 30), numero_socio=2,
        ))
        jugador = self.raw(Jugador(
            socio=activo, categoria=Categoria.objects.create(nombre="Primera"), fecha_baja=date(2026, 2, 1),
        ))
        docente = self.raw(Docente(persona=self.person("45000003", "Luz"), legajo=7, fecha_ingreso=date(2021, 4, 1)))
        registrada = record_event(
            Modulo.PADRON, Accion.SOCIO_BAJA, "Baja del socio Ana Paz", entity=AuditEntity(Entidad.SOCIO, de_baja.pk),
        )

        self.migrate(self.after)

        migrated = EventoAuditoria.objects.filter(detalle__migrado_de="padron")
        self.assertEqual(
            sorted((event.accion, event.entidad_id, timezone.localtime(event.fecha).date()) for event in migrated),
            sorted([
                (Accion.SOCIO_ALTA, activo.pk, date(2020, 3, 1)),
                (Accion.SOCIO_ALTA, de_baja.pk, date(2019, 1, 1)),
                (Accion.JUGADOR_BAJA, jugador.pk, date(2026, 2, 1)),
                (Accion.DOCENTE_ALTA, docente.pk, date(2021, 4, 1)),
            ]),
        )
        baja_jugador = migrated.get(accion=Accion.JUGADOR_BAJA)
        self.assertEqual(
            (baja_jugador.descripcion, baja_jugador.detalle["tipo_baja"], baja_jugador.socio_id),
            ("Baja deportiva del jugador Juan Paz", "parcial", activo.pk),
        )
        self.assertFalse(any(is_automatic(event) for event in migrated))

        self.migrate(self.before)

        self.assertFalse(EventoAuditoria.objects.filter(detalle__migrado_de="padron").exists())
        self.assertTrue(EventoAuditoria.objects.filter(pk=registrada.pk).exists())


class MigratePartialLeavesTests(MigrationTestCase):
    before = [("auditoria", "0005_accion_cambio_de_categoria")]
    after = [("auditoria", "0006_accion_baja_parcial_de_jugador")]

    def test_relabels_only_the_partial_player_leaves(self):
        old_apps = self.migrate(self.before)
        Evento = old_apps.get_model("auditoria", "EventoAuditoria")

        def leave(leave_type):
            return Evento.objects.create(
                modulo="Padron", accion="JugadorBaja", descripcion="Baja", detalle={"tipo_baja": leave_type},
            ).pk

        parcial, completa = leave("parcial"), leave("completa")

        self.migrate(self.after)

        self.assertEqual(EventoAuditoria.objects.get(pk=parcial).accion, Accion.JUGADOR_BAJA_PARCIAL)
        self.assertEqual(EventoAuditoria.objects.get(pk=completa).accion, Accion.JUGADOR_BAJA)

        self.migrate(self.before)

        self.assertEqual(Evento.objects.get(pk=parcial).accion, "JugadorBaja")


class AuditApiTests(APITestCase):
    def setUp(self):
        User = get_user_model()
        self.cajera = User.objects.create_user(username="30111222", first_name="Ana", last_name="Pérez")
        self.tesorero = User.objects.create_user(username="28999888", first_name="Carlos", last_name="Gómez")
        self.client.force_authenticate(self.cajera)
        persona = Persona.objects.create(nombre="Lucía", apellido="Núñez", dni="40111222")
        self.socio = Socio.objects.create(persona=persona)

    def at(self, moment):
        return patch.object(EventoAuditoria._meta.get_field("fecha"), "_get_default", lambda: moment)

    def leave_with_consequences(self):
        with audit_context(self.cajera):
            baja = record_event(Modulo.PADRON, Accion.SOCIO_BAJA, "Baja del socio Lucía Núñez", socio=self.socio)
            with audit_context(cause=baja):
                record_event(Modulo.FINANZAS, Accion.BECA_CANCELADA, "Beca cancelada", reason="Baja del socio")
                record_event(Modulo.FINANZAS, Accion.CUOTA_ELIMINADA, "Cuota 2026-12 eliminada")
        return baja

    def listed(self, **params):
        response = self.client.get(reverse("auditoria-eventos"), params)
        self.assertEqual(response.status_code, 200, response.data)
        return [event["evento_id"] for event in response.data["results"]]

    def test_lists_actions_with_their_consequences_folded_and_hides_routine_ones(self):
        baja = self.leave_with_consequences()
        manual = record(user=self.cajera)
        rutina = record_event(Modulo.FINANZAS, Accion.RECARGO_APLICADO, "Recargo", user=self.cajera)
        sistema = record_event(Modulo.FINANZAS, Accion.BECA_OTORGADA, "Beca otorgada")

        response = self.client.get(reverse("auditoria-eventos"))

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["count"], 2)
        listed = {event["evento_id"]: event for event in response.data["results"]}
        self.assertNotIn(rutina.pk, listed)
        self.assertNotIn(sistema.pk, listed)
        self.assertIn(manual.pk, listed)
        self.assertEqual(listed[baja.pk]["consecuencias_count"], 2)
        self.assertEqual(
            {key: listed[baja.pk][key] for key in ("accion_nombre", "tono", "automatica", "usuario", "socio")},
            {
                "accion_nombre": "Baja de socio",
                "tono": "error",
                "automatica": False,
                "usuario": {"id": self.cajera.pk, "nombre": "Ana Pérez", "activo": True},
                "socio": {"id": self.socio.pk, "nombre": "Lucía Núñez", "numero": self.socio.numero_socio, "dni": "40111222"},
            },
        )
        self.assertEqual(len(self.listed(incluir_automaticas="true")), 5)

    def test_a_person_history_shows_everything_but_the_routine(self):
        baja = self.leave_with_consequences()
        sistema = record_event(Modulo.PADRON, Accion.JUGADOR_CATEGORIA, "Categoría", socio=self.socio)
        record_event(Modulo.FINANZAS, Accion.CUOTA_CREADA, "Cuota", socio=self.socio)

        listed = self.listed(socio_id=self.socio.pk, excluir_rutina="true")

        self.assertEqual(listed, [sistema.pk, baja.pk, EventoAuditoria.objects.get(accion=Accion.SOCIO_ALTA).pk])

    def test_a_filter_finds_the_action_through_its_consequences(self):
        baja = self.leave_with_consequences()
        record(user=self.cajera)

        self.assertEqual(self.listed(accion=Accion.CUOTA_ELIMINADA), [baja.pk])
        self.assertEqual(self.listed(q="baja del socio"), [baja.pk])

    def test_text_search_ignores_accents_and_case_and_matches_the_socio(self):
        baja = self.leave_with_consequences()
        otra = record(user=self.cajera, reason="Situación económica")

        self.assertEqual(self.listed(q="NUNEZ"), [baja.pk])
        self.assertEqual(self.listed(q="40111"), [baja.pk])
        self.assertEqual(self.listed(q="situacion economica"), [otra.pk])

    def test_filters_by_who_registered_who_authorized_socio_module_and_dates(self):
        with self.at(datetime(2026, 11, 3, 15, tzinfo=dt_timezone.utc)):
            noviembre = record(user=self.cajera, authorizer=self.tesorero)
        with self.at(datetime(2026, 12, 2, 15, tzinfo=dt_timezone.utc)):
            diciembre = record(user=self.tesorero, socio=self.socio)
            padron = record_event(Modulo.PADRON, Accion.SOCIO_BAJA, "Baja", user=self.cajera)

        self.assertEqual(self.listed(usuario=self.tesorero.pk), [diciembre.pk])
        self.assertEqual(self.listed(autorizante=self.tesorero.pk), [noviembre.pk])
        self.assertEqual(self.listed(socio_id=self.socio.pk), [diciembre.pk])
        self.assertEqual(self.listed(modulo=Modulo.PADRON), [padron.pk])
        self.assertEqual(self.listed(desde="2026-12-01", hasta="2026-12-31"), [padron.pk, diciembre.pk])
        self.assertEqual(self.listed(hasta="2026-11-30"), [noviembre.pk])

    def test_rejects_invalid_filters(self):
        for params, field in (
            ({"desde": "01/12/2026"}, "desde"),
            ({"desde": "2026-12-10", "hasta": "2026-12-01"}, "hasta"),
            ({"accion": "Inventada"}, "accion"),
            ({"modulo": "Otro"}, "modulo"),
            ({"usuario": "ana"}, "usuario"),
            ({"page": "0"}, "page"),
        ):
            with self.subTest(params=params):
                response = self.client.get(reverse("auditoria-eventos"), params)
                self.assertEqual(response.status_code, 400)
                self.assertIn(field, response.data)

    def test_paginates_fifty_actions_per_page(self):
        for _ in range(51):
            record(user=self.cajera)

        response = self.client.get(reverse("auditoria-eventos"), {"page": 2})

        self.assertEqual(
            (response.data["count"], response.data["total_pages"], response.data["page"], len(response.data["results"])),
            (51, 2, 2, 1),
        )

    def test_detail_brings_the_cause_and_the_consequences_in_order(self):
        baja = self.leave_with_consequences()
        consecuencia = baja.consecuencias.order_by("evento_id").first()

        detalle = self.client.get(reverse("auditoria-evento-detail", args=[baja.pk])).data
        de_la_consecuencia = self.client.get(reverse("auditoria-evento-detail", args=[consecuencia.pk])).data

        self.assertEqual([event["accion"] for event in detalle["consecuencias"]], [Accion.BECA_CANCELADA, Accion.CUOTA_ELIMINADA])
        self.assertEqual(detalle["consecuencias"][0]["motivo"], "Baja del socio")
        self.assertIsNone(detalle["causa"])
        self.assertEqual(de_la_consecuencia["causa"]["evento_id"], baja.pk)

    def test_history_of_a_transaction_from_oldest_to_newest(self):
        beca = AuditEntity(Entidad.BECA, 12, "Beca #12")
        with self.at(datetime(2026, 11, 3, 15, tzinfo=dt_timezone.utc)):
            otorgada = record(user=self.cajera, entity=beca, authorizer=self.tesorero, socio=self.socio)
        baja = self.leave_with_consequences()
        with audit_context(self.cajera, baja):
            cancelada = record_event(Modulo.FINANZAS, Accion.BECA_CANCELADA, "Beca cancelada", entity=beca)
        record(user=self.cajera, entity=AuditEntity(Entidad.BECA, 13, "Beca #13"))

        response = self.client.get(reverse("auditoria-historial"), {"entidad_tipo": Entidad.BECA, "entidad_id": 12})

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["entidad"], {"tipo": "Beca", "tipo_nombre": "Beca", "id": 12, "etiqueta": "Beca #12"})
        self.assertEqual(response.data["socio"]["id"], self.socio.pk)
        self.assertEqual([event["evento_id"] for event in response.data["eventos"]], [otorgada.pk, cancelada.pk])
        self.assertEqual(response.data["eventos"][0]["autorizante"]["nombre"], "Carlos Gómez")
        self.assertEqual(response.data["eventos"][1]["causa"]["evento_id"], baja.pk)

    def test_payment_events_bring_their_receipt_and_a_renewed_scholarship_leads_to_its_history(self):
        pago = Pago.objects.create()
        comprobante = Comprobante.objects.create(pago=pago, fecha_emision=date(2026, 12, 1), numero=1, monto_total=Decimal("90.00"))
        cobro = record_event(
            Modulo.FINANZAS, Accion.PAGO_REGISTRADO, "Cobro", user=self.cajera, entity=AuditEntity(Entidad.PAGO, pago.pk, "C-1"),
        )
        original = Beca.objects.create(socio=self.socio, monto=Decimal("100.00"), fecha_aplicacion=date(2026, 10, 1), motivo="Uno")
        renovada = Beca.objects.create(
            socio=self.socio, monto=Decimal("50.00"), fecha_aplicacion=date(2026, 11, 1), motivo="Dos", beca_anterior=original,
        )
        otorgada = record(user=self.cajera, entity=AuditEntity(Entidad.BECA, original.pk, f"Beca #{original.pk}"))

        listado = self.client.get(reverse("auditoria-eventos")).data["results"]
        detalle = self.client.get(reverse("auditoria-evento-detail", args=[cobro.pk])).data
        historial = self.client.get(reverse("auditoria-historial"), {"entidad_tipo": Entidad.BECA, "entidad_id": renovada.pk})

        self.assertEqual({event["evento_id"]: event["comprobante_id"] for event in listado}, {cobro.pk: comprobante.pk, otorgada.pk: None})
        self.assertEqual(detalle["comprobante_id"], comprobante.pk)
        self.assertEqual(historial.status_code, 200, historial.data)
        self.assertEqual(historial.data["entidad"]["id"], original.pk)
        self.assertEqual([event["evento_id"] for event in historial.data["eventos"]], [otorgada.pk])

    def test_exports_the_listed_actions_with_the_same_filters(self):
        baja = self.leave_with_consequences()
        record(user=self.tesorero, authorizer=self.cajera, reason="Situación económica", amount=Decimal("1500.00"))

        csv = self.client.get(reverse("auditoria-eventos-csv"), {"usuario": self.cajera.pk})
        pdf = self.client.get(reverse("auditoria-eventos-pdf"), {"q": "económica"})

        self.assertEqual(csv.status_code, 200)
        self.assertRegex(csv["Content-Disposition"], r'attachment; filename="auditoria-\d{8}-\d{4}\.csv"')
        lines = csv.content.decode("utf-8-sig").strip().splitlines()
        self.assertEqual(len(lines), 2)
        self.assertTrue(lines[0].startswith("Fecha;Hora;Módulo;Acción;Descripción"))
        row = lines[1].split(";")
        self.assertEqual(row[3:9], ["Baja de socio", baja.descripcion, "", "Ana Pérez", "", str(self.socio.numero_socio)])
        self.assertEqual(row[13:], ["2", "No"])
        self.assertEqual(pdf.status_code, 200)
        self.assertEqual(pdf["Content-Type"], "application/pdf")
        self.assertIn(b"Situaci", pdf.content)

    def test_export_rejects_invalid_filters_and_too_many_actions(self):
        response = self.client.get(reverse("auditoria-eventos-csv"), {"desde": "ayer"})
        self.assertEqual(response.status_code, 400)
        self.assertIn("desde", response.data)

        record(user=self.cajera)
        record(user=self.cajera)
        with patch("auditoria.views.EXPORT_LIMIT", 1):
            response = self.client.get(reverse("auditoria-eventos-pdf"))
        self.assertEqual(response.status_code, 400)
        self.assertIn("Acotá el período", response.data["detail"])

    def test_history_of_a_catalog_item_by_its_label_and_its_errors(self):
        alta = record_event(
            Modulo.CONFIGURACION, Accion.CATALOGO_ALTA, "Alta", entity=AuditEntity(Entidad.CATALOGO, None, "Liga Amateur"),
        )
        url = reverse("auditoria-historial")

        por_etiqueta = self.client.get(url, {"entidad_tipo": Entidad.CATALOGO, "etiqueta": "Liga Amateur"})

        self.assertEqual([event["evento_id"] for event in por_etiqueta.data["eventos"]], [alta.pk])
        self.assertEqual(self.client.get(url, {"entidad_tipo": Entidad.BECA}).status_code, 400)
        self.assertEqual(self.client.get(url, {"entidad_tipo": "Otra", "entidad_id": 1}).status_code, 400)
        self.assertEqual(self.client.get(url, {"entidad_tipo": Entidad.BECA, "entidad_id": 99}).status_code, 404)

    def test_options_group_actions_by_module_and_list_the_users_that_appear(self):
        self.tesorero.is_active = False
        self.tesorero.save(update_fields=["is_active"])
        record(user=self.cajera, authorizer=self.tesorero)
        get_user_model().objects.create_user(username="sin-eventos")

        data = self.client.get(reverse("auditoria-opciones")).data

        self.assertEqual([module["valor"] for module in data["modulos"]], [Modulo.FINANZAS, Modulo.PADRON, Modulo.CONFIGURACION])
        baja = next(action for action in data["acciones"] if action["valor"] == Accion.SOCIO_BAJA)
        self.assertEqual(baja, {"valor": "SocioBaja", "nombre": "Baja de socio", "modulo": "Padron", "tono": "error"})
        self.assertEqual(
            data["usuarios"],
            [
                {"id": self.cajera.pk, "nombre": "Ana Pérez", "activo": True},
                {"id": self.tesorero.pk, "nombre": "Carlos Gómez", "activo": False},
            ],
        )

    def test_every_action_belongs_to_one_module(self):
        grouped = [action for actions in ACTION_MODULES.values() for action in actions]

        self.assertEqual(sorted(grouped), sorted(Accion.values))
