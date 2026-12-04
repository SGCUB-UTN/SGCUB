from datetime import date
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.contrib.auth.models import AnonymousUser
from django.db import transaction
from django.test import TestCase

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
