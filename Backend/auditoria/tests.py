from datetime import date, datetime, timezone as dt_timezone
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.test import TestCase, TransactionTestCase

from padron.models import Persona, Socio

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


class MigrateExistingRecordsTests(TransactionTestCase):
    migrate_from = [("auditoria", "0001_initial")]
    migrate_to = [("auditoria", "0002_migrar_registros_existentes")]

    def migrate(self, targets):
        executor = MigrationExecutor(connection)
        executor.loader.build_graph()
        apps = {app for app, _ in targets}
        targets = targets + [node for node in executor.loader.graph.leaf_nodes() if node[0] not in apps]
        executor.migrate(targets)
        return executor.loader.project_state(targets).apps

    def tearDown(self):
        self.migrate(MigrationExecutor(connection).loader.graph.leaf_nodes())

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
