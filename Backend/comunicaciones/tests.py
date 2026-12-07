import smtplib
from datetime import timedelta
from unittest.mock import patch

from django.core import mail
from django.db.models import Count
from django.test import TestCase, override_settings
from django.utils import timezone

from padron.models import Persona, Socio

from .mail_queue import DISPATCH_TASK, MAX_ATTEMPTS, dispatch_batch, enqueue_notification, quota_status, start_dispatch
from .models import (
    CanalNotificacion,
    EnvioNotificacion,
    EstadoDespachoMail,
    EstadoNotificacion,
    Notificacion,
    OrigenNotificacion,
    PrioridadEnvio,
    TipoNotificacion,
)
from .serializers import EnvioNotificacionSerializer, NotificacionSerializer


class NotificacionEnumTest(TestCase):
    def test_canales_esperados(self):
        self.assertEqual(CanalNotificacion.values, ["WHATSAPP", "MAIL"])

    def test_estados_esperados(self):
        self.assertEqual(
            EstadoNotificacion.values,
            ["ENVIADA", "PROGRAMADA", "FALLIDA", "CANCELADA"],
        )


class EnvioNotificacionSerializerTest(TestCase):
    def setUp(self):
        self.persona = Persona.objects.create(
            nombre="Ana",
            apellido="Pérez",
            dni="12345678",
            telefono="+5491123456789",
            email="ana@example.com",
        )
        self.socio = Socio.objects.create(persona=self.persona)
        self.notificacion = Notificacion.objects.create(
            titulo="Aviso",
            contenido="Contenido",
        )

    def test_serializa_socio_y_contacto_segun_canal(self):
        envio = EnvioNotificacion.objects.create(
            notificacion=self.notificacion,
            socio=self.socio,
            canal=CanalNotificacion.MAIL,
        )

        data = EnvioNotificacionSerializer(envio).data

        self.assertEqual(data["socio"], self.socio.pk)
        self.assertEqual(data["destinatario_contacto"], self.persona.email)

    def test_serializa_contacto_responsable_legal_si_socio_es_menor(self):
        from datetime import date
        from padron.models import Jugador, VinculoFamiliar

        persona_menor = Persona.objects.create(
            nombre="Nene",
            apellido="Pérez",
            dni="99887766",
            email="menor@example.com",
            fecha_nacimiento=date(2018, 1, 1),
        )
        socio_menor = Socio.objects.create(persona=persona_menor)
        jugador = Jugador.objects.create(socio=socio_menor)

        madre = Persona.objects.create(
            nombre="Mamá",
            apellido="Pérez",
            dni="22334455",
            email="mama@example.com",
        )
        VinculoFamiliar.objects.create(
            jugador=jugador,
            persona=madre,
            relacion="Madre",
            responsable_legal=True,
        )

        envio = EnvioNotificacion.objects.create(
            notificacion=self.notificacion,
            socio=socio_menor,
            canal=CanalNotificacion.MAIL,
        )
        data = EnvioNotificacionSerializer(envio).data
        self.assertEqual(data["destinatario_contacto"], "mama@example.com")

    def test_valida_socio_en_el_payload(self):
        serializer = EnvioNotificacionSerializer(
            data={
                "notificacion": self.notificacion.pk,
                "socio": self.socio.pk,
                "canal": CanalNotificacion.WHATSAPP,
            }
        )

        self.assertTrue(serializer.is_valid(), serializer.errors)
        envio = serializer.save()
        self.assertEqual(envio.socio, self.socio)


@override_settings(EMAIL_SEND_INTERVAL=0)
class EnvioManualEncoladoTest(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        self.client = APIClient()
        self.client.force_authenticate(get_user_model().objects.create_user(username="secretaria"))

    def crear(self, socios, canal=CanalNotificacion.MAIL, **extra):
        from django.urls import reverse

        envios = [{"socio": socio.pk, "canal": canal, "estado": EstadoNotificacion.ENVIADA} for socio in socios]
        return self.client.post(
            reverse("notificacion-list-create"),
            {"titulo": "Aviso", "asunto": "Aviso", "contenido": "Contenido", "envios": envios, **extra},
            format="json",
        )

    def test_responde_sin_esperar_al_servidor_de_mail(self):
        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", email="ana@example.com"))

        with self.captureOnCommitCallbacks() as callbacks:
            response = self.crear([socio])

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["estado"], EstadoNotificacion.PROGRAMADA)
        self.assertEqual(response.data["tipo"], TipoNotificacion.MANUAL)
        self.assertEqual(response.data["envios"][0]["estado"], EstadoNotificacion.PROGRAMADA)
        self.assertEqual(len(mail.outbox), 0)
        self.assertIn(start_dispatch, callbacks)

        dispatch_batch()

        self.assertEqual(mail.outbox[0].to, ["ana@example.com"])
        self.assertEqual(Notificacion.objects.get().estado, EstadoNotificacion.ENVIADA)

    def test_sin_contacto_la_notificacion_queda_fallida(self):
        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Juan", apellido="Gómez", dni="11223344", email="", telefono=""))

        response = self.crear([socio])

        self.assertEqual(response.data["estado"], EstadoNotificacion.FALLIDA)

    def test_whatsapp_registra_la_fecha_de_envio(self):
        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", telefono="221 555-1234"))

        response = self.crear([socio], canal=CanalNotificacion.WHATSAPP)

        self.assertEqual(response.data["estado"], EstadoNotificacion.ENVIADA)
        self.assertIsNotNone(response.data["envios"][0]["fecha_envio"])


class MailInstitucionalTest(TestCase):
    def setUp(self):
        from configuracion.models import ConfiguracionGeneral

        configuracion = ConfiguracionGeneral.load()
        configuracion.club_email = "secretaria@cub.org.ar"
        configuracion.save()

    def test_el_mail_lleva_escudo_inline_y_responde_al_club(self):
        from .services import LOGO_CID, build_email_message

        mensaje = build_email_message("socio@example.com", "Aviso", "Hola")
        html = mensaje.alternatives[0][0]
        estructura = [parte.get_content_type() for parte in mensaje.message().walk()]
        imagen = next(parte for parte in mensaje.message().walk() if parte.get_content_type() == "image/png")

        self.assertEqual(mensaje.reply_to, ["secretaria@cub.org.ar"])
        self.assertIn(f'src="cid:{LOGO_CID}"', html)
        self.assertIn("font-size: 16px", html)
        self.assertEqual(estructura, ["multipart/alternative", "text/plain", "multipart/related", "text/html", "image/png"])
        self.assertEqual((imagen["Content-ID"], imagen["Content-Disposition"]), (f"<{LOGO_CID}>", "inline"))
        self.assertEqual(mensaje.attachments, [])

    def test_con_adjunto_el_escudo_queda_junto_al_html_y_el_pdf_aparte(self):
        from .services import build_email_message

        mensaje = build_email_message("socio@example.com", "Comprobante", "Hola", adjuntos=[("comprobante.pdf", b"%PDF-1.4", "application/pdf")])
        estructura = [parte.get_content_type() for parte in mensaje.message().walk()]

        self.assertEqual(
            estructura,
            ["multipart/mixed", "multipart/alternative", "text/plain", "multipart/related", "text/html", "image/png", "application/pdf"],
        )
        self.assertIn("respondé este email", mensaje.body)

    def test_la_vista_previa_devuelve_el_mismo_html_con_el_escudo_embebido(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from rest_framework.test import APIClient

        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="vista"))

        vista = client.post(reverse("comunicaciones-vista-previa"), {"asunto": "Aviso", "contenido": "Hola"}, format="json").data

        self.assertEqual((vista["asunto"], vista["responder_a"]), ("[C.U.B.] Aviso", "secretaria@cub.org.ar"))
        self.assertIn('src="data:image/png;base64,', vista["html"])
        self.assertIn("Hola", vista["html"])


class HistorialPorCanalTest(TestCase):
    def test_filtra_los_comunicados_por_canal(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from rest_framework.test import APIClient

        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", email="ana@example.com", telefono="2214567890"))
        por_mail = enqueue_notification(titulo="Mail", asunto="Mail", contenido="Texto", tipo=TipoNotificacion.MANUAL, socios=[socio])
        por_whatsapp = Notificacion.objects.create(titulo="WhatsApp", contenido="Texto")
        EnvioNotificacion.objects.create(notificacion=por_whatsapp, socio=socio, canal=CanalNotificacion.WHATSAPP, estado=EstadoNotificacion.ENVIADA)
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="historial"))

        ids = [item["id"] for item in client.get(reverse("notificacion-list-create"), {"canal": "MAIL"}).data]

        self.assertEqual(ids, [por_mail.pk])


class ContactosMailTest(TestCase):
    def test_resuelve_solo_los_socios_pedidos(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from rest_framework.test import APIClient

        ana = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", email="ana@example.com"))
        Socio.objects.create(persona=Persona.objects.create(nombre="Beto", apellido="Gómez", dni="87654322"))
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="contactos"))

        contactos = client.get(reverse("comunicaciones-contactos-mail"), {"socios": f"{ana.pk},x"}).data

        self.assertEqual([(contacto["socio_id"], contacto["email"]) for contacto in contactos], [(ana.pk, "ana@example.com")])


class ObtenerContactoSocioTest(TestCase):
    def test_socio_menor_prioriza_contacto_responsable(self):
        from datetime import date
        from padron.models import Categoria, Jugador, VinculoFamiliar
        from .services import obtener_contacto_socio

        menor = Persona.objects.create(
            nombre="Lucas",
            apellido="Gómez",
            dni="50123456",
            fecha_nacimiento=date(2016, 5, 10),
            email="lucas_menor@example.com",
        )
        socio_menor = Socio.objects.create(persona=menor)
        cat = Categoria.objects.create(nombre="Infantiles", anio_vigente=2026, genero="M")
        jugador = Jugador.objects.create(socio=socio_menor, categoria=cat)

        madre = Persona.objects.create(
            nombre="Laura",
            apellido="Gómez",
            dni="28123456",
            email="laura_tutor@example.com",
        )
        VinculoFamiliar.objects.create(
            jugador=jugador,
            persona=madre,
            relacion="Madre",
            responsable_legal=True,
        )

        email, destinatario, error = obtener_contacto_socio(socio_menor)
        self.assertEqual(email, "laura_tutor@example.com")
        from .services import mail_contacts
        self.assertEqual(mail_contacts(Socio.objects.filter(pk=socio_menor.pk))[socio_menor.pk]["email"], "laura_tutor@example.com")
        self.assertIn("Laura Gómez", destinatario)
        self.assertIsNone(error)

        enqueue_notification(
            titulo="Aviso Cuota", asunto="Aviso Cuota", contenido="Contenido aviso", tipo=TipoNotificacion.MANUAL, socios=[socio_menor],
        )
        with override_settings(EMAIL_SEND_INTERVAL=0):
            dispatch_batch()

        self.assertEqual(mail.outbox[0].to, ["laura_tutor@example.com"])


class RemitenteNotificacionesTest(TestCase):
    def setUp(self):
        from datetime import date
        from padron.models import Categoria, Jugador

        menor = Persona.objects.create(nombre="Tomás", apellido="Pérez", dni="50999111", fecha_nacimiento=date(2015, 3, 2))
        self.socio = Socio.objects.create(persona=menor)
        categoria = Categoria.objects.create(nombre="Infantiles", anio_vigente=2026, genero="M")
        self.jugador = Jugador.objects.create(socio=self.socio, categoria=categoria)

    def familiar(self, nombre, dni, email, **flags):
        from padron.models import VinculoFamiliar

        persona = Persona.objects.create(nombre=nombre, apellido="Pérez", dni=dni, email=email)
        return VinculoFamiliar.objects.create(jugador=self.jugador, persona=persona, relacion="Familiar", **flags)

    def test_prioriza_al_remitente_sobre_el_responsable_legal(self):
        from .services import mail_contacts, resolve_mail_contact

        self.familiar("Laura", "28000001", "laura@example.com", responsable_legal=True)
        self.familiar("Abuela", "18000002", "abuela@example.com", remitente_notificaciones=True)

        contacto = resolve_mail_contact(self.socio)

        self.assertEqual((contacto.email, contacto.nombre), ("abuela@example.com", "Abuela"))
        self.assertEqual(contacto.destinatario, "Abuela Pérez (Contacto de Tomás Pérez)")
        self.assertEqual(mail_contacts(Socio.objects.filter(pk=self.socio.pk))[self.socio.pk]["email"], "abuela@example.com")

    def test_sin_remitente_usa_al_responsable_legal_y_luego_a_cualquiera(self):
        from .services import resolve_mail_contact

        self.familiar("Tío", "28000003", "tio@example.com")
        self.assertEqual(resolve_mail_contact(self.socio).email, "tio@example.com")

        self.familiar("Laura", "28000004", "laura@example.com", responsable_legal=True)
        self.assertEqual(resolve_mail_contact(self.socio).email, "laura@example.com")

    def test_remitente_sin_email_pasa_al_siguiente(self):
        from .services import resolve_mail_contact

        self.familiar("Abuela", "18000005", "", remitente_notificaciones=True)
        self.familiar("Laura", "28000006", "laura@example.com", responsable_legal=True)

        self.assertEqual(resolve_mail_contact(self.socio).email, "laura@example.com")


class FakeSmtpConnection:
    def __init__(self, errors=None):
        self.errors = list(errors or [])
        self.sent = []

    def open(self):
        return True

    def close(self):
        return None

    def send_messages(self, messages):
        if self.errors:
            raise self.errors.pop(0)
        self.sent.extend(messages)
        return len(messages)


@override_settings(EMAIL_SEND_INTERVAL=0)
class ColaMailsTest(TestCase):
    def setUp(self):
        from configuracion.models import ConfiguracionGeneral

        self.configuracion = ConfiguracionGeneral.load()
        self.configuracion.email_limite_diario = 10
        self.configuracion.email_reserva_critica = 3
        self.configuracion.save()
        self.dni = 40000000

    def socio(self, email="socio@example.com"):
        self.dni += 1
        persona = Persona.objects.create(nombre="Socio", apellido="Cola", dni=str(self.dni), email=email)
        return Socio.objects.create(persona=persona)

    def encolar(self, cantidad, prioridad, tipo=TipoNotificacion.MANUAL, **extra):
        return [
            enqueue_notification(
                titulo=f"Aviso {index}",
                asunto=f"Aviso {index}",
                contenido="Texto",
                tipo=tipo,
                socios=[self.socio()],
                prioridad=prioridad,
                **extra,
            )
            for index in range(cantidad)
        ]

    def despachar(self, connection=None):
        connection = connection or FakeSmtpConnection()
        with patch("comunicaciones.mail_queue.get_connection", return_value=connection):
            return dispatch_batch(), connection

    def estados(self):
        return dict(
            EnvioNotificacion.objects.values_list("estado").annotate(total=Count("pk")).values_list("estado", "total")
        )

    def test_encolar_no_envia_y_deja_la_notificacion_programada(self):
        notificacion = self.encolar(1, PrioridadEnvio.ALTA)[0]

        self.assertEqual(notificacion.estado, EstadoNotificacion.PROGRAMADA)
        self.assertEqual(notificacion.origen, OrigenNotificacion.AUTOMATICA)
        self.assertEqual(self.estados(), {EstadoNotificacion.PROGRAMADA: 1})
        self.assertEqual(len(mail.outbox), 0)

    def test_sin_mail_valido_falla_al_encolar_y_no_ocupa_la_cola(self):
        notificacion = enqueue_notification(
            titulo="Aviso", asunto="Aviso", contenido="Texto", tipo=TipoNotificacion.MANUAL, socios=[self.socio(email="")],
        )

        self.assertEqual(notificacion.estado, EstadoNotificacion.FALLIDA)
        self.assertEqual(self.estados(), {EstadoNotificacion.FALLIDA: 1})

    def test_la_masiva_respeta_la_reserva_y_el_comprobante_la_usa(self):
        self.encolar(12, PrioridadEnvio.MASIVA)

        resultado, _ = self.despachar()
        self.assertEqual(resultado["enviados"], 7)
        self.assertEqual(resultado["motivo"], "Se alcanzó el límite de emails de las últimas 24 horas")

        self.encolar(1, PrioridadEnvio.CRITICA)
        resultado, conexion = self.despachar()
        self.assertEqual(resultado["enviados"], 1)
        self.assertEqual(conexion.sent[0].subject, "[C.U.B.] Aviso 0")
        self.assertEqual(quota_status()["enviados_24h"], 8)
        self.assertEqual(self.estados()[EstadoNotificacion.PROGRAMADA], 5)

    def test_pasadas_24_horas_despacha_lo_pendiente_sin_repetir(self):
        self.encolar(12, PrioridadEnvio.MASIVA)
        _, primera = self.despachar()

        EnvioNotificacion.objects.filter(estado=EstadoNotificacion.ENVIADA).update(
            fecha_envio=timezone.now() - timedelta(hours=25)
        )
        resultado, segunda = self.despachar()

        self.assertEqual((len(primera.sent), len(segunda.sent)), (7, 5))
        asuntos = [message.subject for message in primera.sent + segunda.sent]
        self.assertEqual(len(set(asuntos)), 12)
        self.assertEqual(self.estados(), {EstadoNotificacion.ENVIADA: 12})

    def test_despacha_por_prioridad(self):
        masiva = self.encolar(1, PrioridadEnvio.MASIVA)[0]
        alta = self.encolar(1, PrioridadEnvio.ALTA)[0]
        critica = self.encolar(1, PrioridadEnvio.CRITICA)[0]

        _, conexion = self.despachar()

        orden = [message.subject for message in conexion.sent]
        self.assertEqual(orden, [f"[C.U.B.] {n.asunto}" for n in (critica, alta, masiva)])

    def test_limite_de_gmail_pausa_sin_marcar_fallidos(self):
        self.encolar(2, PrioridadEnvio.ALTA)
        error = smtplib.SMTPDataError(550, b"5.4.5 Daily user sending limit exceeded.")

        resultado, _ = self.despachar(FakeSmtpConnection([error]))

        self.assertEqual(resultado["enviados"], 0)
        self.assertEqual(self.estados(), {EstadoNotificacion.PROGRAMADA: 2})
        self.assertIsNotNone(EstadoDespachoMail.load().pausado_hasta)
        resultado, conexion = self.despachar()
        self.assertTrue(resultado["motivo"].startswith("Despacho pausado"))
        self.assertEqual(conexion.sent, [])

    def test_credenciales_rechazadas_pausan_el_despacho(self):
        self.encolar(1, PrioridadEnvio.ALTA)
        error = smtplib.SMTPAuthenticationError(535, b"5.7.8 Username and Password not accepted")

        resultado, _ = self.despachar(FakeSmtpConnection([error]))

        self.assertEqual(resultado["motivo"], "Gmail rechazó las credenciales")
        self.assertEqual(self.estados(), {EstadoNotificacion.PROGRAMADA: 1})
        self.assertEqual(EnvioNotificacion.objects.get().intentos, 0)

    def test_error_temporal_reprograma_el_envio(self):
        self.encolar(1, PrioridadEnvio.ALTA)
        error = smtplib.SMTPResponseException(421, b"4.7.0 Try again later, closing connection.")

        resultado, _ = self.despachar(FakeSmtpConnection([error]))

        envio = EnvioNotificacion.objects.get()
        self.assertEqual(resultado["reintentos"], 1)
        self.assertEqual((envio.estado, envio.intentos), (EstadoNotificacion.PROGRAMADA, 1))
        self.assertGreater(envio.proximo_intento, timezone.now())
        resultado, conexion = self.despachar()
        self.assertEqual(conexion.sent, [])

    def test_error_temporal_repetido_termina_en_fallido(self):
        self.encolar(1, PrioridadEnvio.ALTA)
        EnvioNotificacion.objects.update(intentos=MAX_ATTEMPTS - 1)
        error = smtplib.SMTPServerDisconnected("Connection unexpectedly closed")

        self.despachar(FakeSmtpConnection([error]))

        envio = EnvioNotificacion.objects.get()
        self.assertEqual(envio.estado, EstadoNotificacion.FALLIDA)
        self.assertIn("Falló después de 5 intentos", envio.detalle_fallo)

    def test_direccion_inexistente_falla_sin_reintentar(self):
        notificacion = self.encolar(1, PrioridadEnvio.ALTA)[0]
        error = smtplib.SMTPRecipientsRefused({"socio@example.com": (550, b"5.1.1 The email account does not exist")})

        self.despachar(FakeSmtpConnection([error]))

        envio = EnvioNotificacion.objects.get()
        self.assertEqual(envio.estado, EstadoNotificacion.FALLIDA)
        self.assertIn("5.1.1", envio.detalle_fallo)
        notificacion.refresh_from_db()
        self.assertEqual(notificacion.estado, EstadoNotificacion.FALLIDA)

    def test_casilla_llena_del_destinatario_no_pausa_el_despacho(self):
        self.encolar(1, PrioridadEnvio.ALTA)
        error = smtplib.SMTPRecipientsRefused({"socio@example.com": (452, b"4.2.2 The recipient's inbox is out of storage space and quota")})

        self.despachar(FakeSmtpConnection([error]))

        self.assertIsNone(EstadoDespachoMail.load().pausado_hasta)
        self.assertEqual(EnvioNotificacion.objects.get().intentos, 1)

    def test_cancela_los_avisos_que_ya_no_corresponden(self):
        from finanzas.models import EstadoCuotaChoices
        from finanzas.tests import account_for, crear_cuota_con_cargo

        socio = self.socio()
        cuota = crear_cuota_con_cargo(account_for(socio), "2026-12", "1000.00", estado=EstadoCuotaChoices.PAGA)
        paga = enqueue_notification(
            titulo="Cuota", asunto="Cuota", contenido="Texto", tipo=TipoNotificacion.GENERACION_CUOTA, socios=[socio], cuota=cuota,
        )
        vencida = enqueue_notification(
            titulo="Cumple", asunto="Cumple", contenido="Texto", tipo=TipoNotificacion.CUMPLEANOS, socios=[self.socio()],
            expira_en=timezone.now() - timedelta(minutes=1),
        )
        sin_cuota = enqueue_notification(
            titulo="Recargo", asunto="Recargo", contenido="Texto", tipo=TipoNotificacion.CUOTA_VENCIDA, socios=[self.socio()],
        )

        resultado, conexion = self.despachar()

        self.assertEqual((resultado["cancelados"], conexion.sent), (3, []))
        motivos = {
            notificacion.pk: (notificacion.estado, notificacion.envios.get().detalle_fallo)
            for notificacion in Notificacion.objects.filter(pk__in=[paga.pk, vencida.pk, sin_cuota.pk])
        }
        self.assertEqual(motivos, {
            paga.pk: (EstadoNotificacion.CANCELADA, "La cuota ya está paga"),
            vencida.pk: (EstadoNotificacion.CANCELADA, "Venció el plazo para enviarlo"),
            sin_cuota.pk: (EstadoNotificacion.CANCELADA, "La cuota ya no existe"),
        })

    def test_destinatario_explicito_sin_socio(self):
        enqueue_notification(
            titulo="Copia", asunto="Copia", contenido="Texto", tipo=TipoNotificacion.MANUAL, destinatarios=["docente@example.com"],
        )

        _, conexion = self.despachar()

        self.assertEqual(conexion.sent[0].to, ["docente@example.com"])
        self.assertEqual(EnvioNotificacionSerializer(EnvioNotificacion.objects.get()).data["socio_nombre"], "docente@example.com")

    def test_un_solo_despacho_por_transaccion(self):
        with self.captureOnCommitCallbacks() as callbacks:
            self.encolar(3, PrioridadEnvio.ALTA)

        self.assertEqual(len([callback for callback in callbacks if callback is start_dispatch]), 1)

    def test_lote_completo_encadena_otro_despacho(self):
        from .mail_queue import BATCH_SIZE, dispatch_mail_queue

        self.configuracion.email_limite_diario = 100
        self.configuracion.save()
        self.encolar(BATCH_SIZE + 1, PrioridadEnvio.ALTA)

        with patch("comunicaciones.mail_queue.get_connection", return_value=FakeSmtpConnection()), \
                patch("comunicaciones.mail_queue.request_mail_dispatch") as pedir:
            resultado = dispatch_mail_queue()

        self.assertEqual((resultado["enviados"], resultado["pendientes"]), (BATCH_SIZE, 1))
        pedir.assert_called_once()

    def test_el_despacho_no_figura_en_automatizaciones(self):
        from django.contrib.auth import get_user_model
        from django_q.models import Schedule
        from rest_framework.test import APIClient

        self.assertTrue(Schedule.objects.filter(func=DISPATCH_TASK).exists())
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="admin-cola"))

        funcs = [schedule["func"] for schedule in client.get("/api/automatizaciones/").data]

        self.assertNotIn(DISPATCH_TASK, funcs)


class ResumenCuotaDiariaTest(TestCase):
    def test_informa_el_uso_del_cupo_y_la_cola(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from rest_framework.test import APIClient

        from configuracion.models import ConfiguracionGeneral

        configuracion = ConfiguracionGeneral.load()
        configuracion.email_limite_diario = 450
        configuracion.email_reserva_critica = 100
        configuracion.save()
        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", email="ana@example.com"))
        for prioridad in (PrioridadEnvio.CRITICA, PrioridadEnvio.MASIVA, PrioridadEnvio.MASIVA):
            enqueue_notification(titulo="Aviso", asunto="Aviso", contenido="Texto", tipo=TipoNotificacion.MANUAL, socios=[socio], prioridad=prioridad)
        enviado = enqueue_notification(titulo="Aviso", asunto="Aviso", contenido="Texto", tipo=TipoNotificacion.MANUAL, socios=[socio])
        enviado.envios.update(estado=EstadoNotificacion.ENVIADA, fecha_envio=timezone.now())
        EstadoDespachoMail.objects.update_or_create(pk=EstadoDespachoMail.load().pk, defaults={
            "pausado_hasta": timezone.now() + timedelta(minutes=30), "motivo_pausa": "Gmail informó que se alcanzó el límite de envíos",
        })
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="resumen"))

        cuota = client.get(reverse("comunicaciones-resumen")).data["cuota_diaria"]

        self.assertEqual(
            {key: value for key, value in cuota.items() if key != "pausado_hasta"},
            {
                "limite_total": 450,
                "reserva_critica": 100,
                "enviados_24h": 1,
                "cupo_general_disponible": 349,
                "cupo_critico_disponible": 449,
                "pendientes_en_cola": 3,
                "pendientes_por_prioridad": {"critica": 1, "alta": 0, "masiva": 2},
                "motivo_pausa": "Gmail informó que se alcanzó el límite de envíos",
            },
        )
        self.assertIsNotNone(cuota["pausado_hasta"])

    def test_el_cupo_se_consulta_por_separado(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from rest_framework.test import APIClient

        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", email="ana@example.com"))
        enqueue_notification(titulo="Aviso", asunto="Aviso", contenido="Texto", tipo=TipoNotificacion.MANUAL, socios=[socio])
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="cupo"))

        cupo = client.get(reverse("comunicaciones-cupo")).data

        self.assertEqual((cupo["pendientes_en_cola"], cupo["pendientes_por_prioridad"]["alta"], cupo["pausado_hasta"]), (1, 1, None))

    def test_la_tasa_de_entrega_no_cuenta_cola_ni_cancelados(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from rest_framework.test import APIClient

        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Pérez", dni="87654321", email="ana@example.com"))
        estados = [EstadoNotificacion.ENVIADA] * 3 + [EstadoNotificacion.FALLIDA, EstadoNotificacion.PROGRAMADA, EstadoNotificacion.CANCELADA]
        for estado in estados:
            notificacion = enqueue_notification(titulo="Aviso", asunto="Aviso", contenido="Texto", tipo=TipoNotificacion.MANUAL, socios=[socio])
            notificacion.envios.update(estado=estado)
        client = APIClient()
        client.force_authenticate(get_user_model().objects.create_user(username="tasa"))

        resumen = client.get(reverse("comunicaciones-resumen")).data

        self.assertEqual((resumen["tasa_entrega"], resumen["mensajes_totales"]), (75.0, 6))


class CancelOnFirstSendConnection(FakeSmtpConnection):
    def __init__(self, envio_id):
        super().__init__()
        self.envio_id = envio_id

    def send_messages(self, messages):
        from .mail_queue import cancel_queued

        if self.envio_id is not None:
            envio = EnvioNotificacion.objects.get(pk=self.envio_id)
            cancel_queued(envio.notificacion_id, envio_ids=[envio.pk])
            self.envio_id = None
        return super().send_messages(messages)


@override_settings(EMAIL_SEND_INTERVAL=0)
class CancelarColaTest(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        self.usuario = get_user_model().objects.create_user(username="secretaria", first_name="Ana", last_name="Paz")
        self.client = APIClient()
        self.client.force_authenticate(self.usuario)
        self.dni = 41000000

    def socio(self):
        self.dni += 1
        persona = Persona.objects.create(nombre="Socio", apellido="Cancela", dni=str(self.dni), email="socio@example.com")
        return Socio.objects.create(persona=persona)

    def comunicado(self, cantidad):
        return enqueue_notification(
            titulo="Aviso", asunto="Aviso", contenido="Texto", tipo=TipoNotificacion.MANUAL,
            socios=[self.socio() for _ in range(cantidad)], prioridad=PrioridadEnvio.MASIVA,
        )

    def cancelar(self, notificacion, data=None):
        from django.urls import reverse

        return self.client.post(
            reverse("notificacion-cancelar-cola", args=[notificacion.pk]), data or {}, format="json"
        )

    def test_cancela_todo_lo_pendiente_y_registra_quien(self):
        notificacion = self.comunicado(3)

        respuesta = self.cancelar(notificacion)

        self.assertEqual(respuesta.status_code, 200)
        self.assertEqual(respuesta.data["cancelados"], 3)
        self.assertEqual(respuesta.data["notificacion"]["estado"], EstadoNotificacion.CANCELADA)
        detalles = set(notificacion.envios.values_list("estado", "detalle_fallo"))
        self.assertEqual(detalles, {(EstadoNotificacion.CANCELADA, "Cancelado por Ana Paz")})

    def test_cancela_solo_los_destinatarios_indicados(self):
        notificacion = self.comunicado(3)
        primero = notificacion.envios.order_by("pk").first()

        respuesta = self.cancelar(notificacion, {"envios": [primero.pk]})

        self.assertEqual(respuesta.data["cancelados"], 1)
        estados = list(notificacion.envios.order_by("pk").values_list("estado", flat=True))
        self.assertEqual(estados, [EstadoNotificacion.CANCELADA, EstadoNotificacion.PROGRAMADA, EstadoNotificacion.PROGRAMADA])
        notificacion.refresh_from_db()
        self.assertEqual(notificacion.estado, EstadoNotificacion.PROGRAMADA)

    def test_no_toca_los_enviados_ni_los_fallidos(self):
        notificacion = self.comunicado(3)
        enviado, fallido, _ = notificacion.envios.order_by("pk")
        EnvioNotificacion.objects.filter(pk=enviado.pk).update(estado=EstadoNotificacion.ENVIADA, fecha_envio=timezone.now())
        EnvioNotificacion.objects.filter(pk=fallido.pk).update(estado=EstadoNotificacion.FALLIDA, detalle_fallo="Rebotó")

        respuesta = self.cancelar(notificacion)

        self.assertEqual(respuesta.data["cancelados"], 1)
        estados = list(notificacion.envios.order_by("pk").values_list("estado", "detalle_fallo"))
        self.assertEqual(estados[:2], [(EstadoNotificacion.ENVIADA, None), (EstadoNotificacion.FALLIDA, "Rebotó")])
        self.assertEqual(respuesta.data["notificacion"]["estado"], EstadoNotificacion.ENVIADA)

    def test_sin_pendientes_responde_conflicto(self):
        notificacion = self.comunicado(1)
        self.cancelar(notificacion)

        respuesta = self.cancelar(notificacion)

        self.assertEqual(respuesta.status_code, 409)

    def test_rechaza_una_lista_invalida(self):
        notificacion = self.comunicado(1)

        respuesta = self.cancelar(notificacion, {"envios": "todos"})

        self.assertEqual(respuesta.status_code, 400)
        self.assertEqual(notificacion.envios.get().estado, EstadoNotificacion.PROGRAMADA)

    def test_el_despacho_no_envia_lo_cancelado_durante_la_tanda(self):
        notificacion = self.comunicado(2)
        primero, segundo = notificacion.envios.order_by("pk")
        conexion = CancelOnFirstSendConnection(segundo.pk)

        with patch("comunicaciones.mail_queue.get_connection", return_value=conexion):
            resultado = dispatch_batch()

        self.assertEqual((resultado["enviados"], len(conexion.sent)), (1, 1))
        estados = list(notificacion.envios.order_by("pk").values_list("estado", flat=True))
        self.assertEqual(estados, [EstadoNotificacion.ENVIADA, EstadoNotificacion.CANCELADA])


@override_settings(EMAIL_SEND_INTERVAL=0)
class VariablesMailTest(TestCase):
    def setUp(self):
        from datetime import date
        from django.contrib.auth import get_user_model
        from rest_framework.test import APIClient

        from configuracion.models import ConfiguracionGeneral
        from padron.models import Categoria, Jugador, VinculoFamiliar

        configuracion = ConfiguracionGeneral.load()
        configuracion.club_nombre = "Club Universitario de Berisso"
        configuracion.save()
        self.client = APIClient()
        self.client.force_authenticate(get_user_model().objects.create_user(username="variables"))
        self.mayor = Socio.objects.create(
            persona=Persona.objects.create(nombre="Marta", apellido="Ruiz", dni="30111222", email="marta@example.com")
        )
        menor = Persona.objects.create(nombre="Tomás", apellido="Pérez", dni="50111333", fecha_nacimiento=date(2015, 3, 2))
        self.menor = Socio.objects.create(persona=menor)
        categoria = Categoria.objects.create(nombre="Infantiles", anio_vigente=2026, genero="M")
        jugador = Jugador.objects.create(socio=self.menor, categoria=categoria)
        madre = Persona.objects.create(nombre="Laura", apellido="Pérez", dni="28111444", email="laura@example.com")
        VinculoFamiliar.objects.create(jugador=jugador, persona=madre, relacion="Madre", responsable_legal=True)

    def crear(self, asunto, contenido):
        from django.urls import reverse

        return self.client.post(reverse("notificacion-list-create"), {
            "titulo": asunto, "asunto": asunto, "contenido": contenido,
            "envios": [{"socio": socio.pk, "canal": "MAIL", "estado": "PROGRAMADA"} for socio in (self.mayor, self.menor)],
        }, format="json")

    def test_el_envio_masivo_personaliza_cada_email(self):
        respuesta = self.crear("Cuota de {socio}", "Hola {nombre}, te escribe el {club} por {socio}.")
        self.assertEqual(respuesta.status_code, 201, respuesta.data)

        with patch("comunicaciones.mail_queue.get_connection", return_value=FakeSmtpConnection()) as conexion:
            dispatch_batch()
        enviados = {message.to[0]: message for message in conexion.return_value.sent}

        self.assertEqual(enviados["marta@example.com"].subject, "[C.U.B.] Cuota de Marta Ruiz")
        self.assertIn("Hola Marta, te escribe el Club Universitario de Berisso por Marta Ruiz.", enviados["marta@example.com"].body)
        self.assertEqual(enviados["laura@example.com"].subject, "[C.U.B.] Cuota de Tomás Pérez")
        self.assertIn("Hola Laura, te escribe el Club Universitario de Berisso por Tomás Pérez.", enviados["laura@example.com"].body)
        self.assertEqual(Notificacion.objects.get().contenido, "Hola {nombre}, te escribe el {club} por {socio}.")

    def test_rechaza_una_variable_desconocida(self):
        respuesta = self.crear("Aviso", "Hola {nombres}")

        self.assertEqual(respuesta.status_code, 400)
        self.assertIn("{nombres}", str(respuesta.data["contenido"]))
        self.assertFalse(Notificacion.objects.exists())

    def test_las_llaves_que_no_son_variables_quedan_igual(self):
        from .services import personalize

        self.assertEqual(personalize("Hola {nombre} { nombre } {}", {"nombre": "Ana"}), "Hola Ana { nombre } {}")

    def test_la_vista_previa_usa_el_socio_indicado_o_un_ejemplo(self):
        from django.urls import reverse

        url = reverse("comunicaciones-vista-previa")
        con_socio = self.client.post(url, {"asunto": "Hola {nombre}", "contenido": "Aviso de {socio}", "socio": self.menor.pk}, format="json").data
        ejemplo = self.client.post(url, {"asunto": "Hola {nombre}", "contenido": "Aviso de {socio}"}, format="json").data

        self.assertEqual(con_socio["asunto"], "[C.U.B.] Hola Laura")
        self.assertIn("Aviso de Tomás Pérez", con_socio["html"])
        self.assertEqual(ejemplo["asunto"], "[C.U.B.] Hola Laura")
        self.assertIn("Aviso de Tomás Pérez", ejemplo["html"])
