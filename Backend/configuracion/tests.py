import json
import os
import subprocess
import tempfile
from datetime import timedelta
from decimal import Decimal
from io import StringIO
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import mail
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from django_q.models import Schedule
from rest_framework.test import APITestCase

from comunicaciones.services import build_email_message
from documental.models import TipoDocumento
from finanzas.delinquency import delinquency_report
from finanzas.delinquency_pdf import render_delinquency_pdf
from finanzas.models import (
    ConfiguracionFinanciera,
    CuentaCorriente,
    Cuota,
    EstadoCuotaChoices,
    ItemCuota,
    MedioPago,
    MovimientoCuenta,
    OrigenEjecucionChoices,
)
from finanzas.services import CUOTA_WINDOW_MONTHS, create_or_update_player_current_cuota
from usuarios.testing import authorizer_id
from padron.models import Categoria, Jugador, Localidad, Persona, Socio

from django.core.files.uploadedfile import SimpleUploadedFile
from .backup import BACKUP_SUBFOLDER, BACKUP_TASK, BackupError, pg_dump_command, pg_restore_command, psql_command
from .models import ConfiguracionGeneral, EjecucionBackup
from .services import change_fields, configuration_events
from .tasks import run_backup_task


def config_changes():
    return [change_fields(event) for event in configuration_events().order_by("pk")]


class ConfiguracionGeneralTests(APITestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="admin", first_name="Laura", last_name="Gómez")
        self.client.force_authenticate(user=self.usuario)
        self.localidad = Localidad.objects.create(nombre="Berisso Test")
        ConfiguracionGeneral.objects.all().delete()

    def guardar(self, responsable="Marta Ruiz", **datos):
        return self.client.post(reverse("configuracion-guardar"), {"responsable": authorizer_id(responsable) if responsable.strip() else responsable, **datos}, format="json")

    def actualizar(self, **datos):
        return self.guardar(general=datos)

    def subir(self, archivo):
        return self.client.post(
            reverse("configuracion-guardar"),
            {"datos": json.dumps({"responsable": authorizer_id("Marta Ruiz")}), "club_logo": archivo},
            format="multipart",
        )

    def test_valores_iniciales(self):
        response = self.client.get(reverse("configuracion-general"))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.data["club_nombre"], "Club Universitario de Berisso")
        self.assertEqual(response.data["cuotas_vencidas_morosidad"], 1)
        self.assertEqual(response.data["dias_alerta_documentos"], 30)
        self.assertFalse(response.data["notificar_generacion_cuota"])

    def test_la_configuracion_general_es_de_solo_lectura(self):
        response = self.client.patch(reverse("configuracion-general"), {"club_nombre": "Otro"}, format="json")

        self.assertEqual(response.status_code, 405)

    def test_registra_cada_cambio_en_el_historial_con_el_responsable(self):
        response = self.actualizar(cuotas_vencidas_morosidad=3, notificar_comprobante_pago=True, club_nombre="Club Universitario de Berisso")

        self.assertEqual(response.status_code, 200, response.data)
        cambios = {cambio["campo"]: cambio for cambio in config_changes()}
        self.assertEqual(set(cambios), {"Cuotas vencidas para considerar moroso", "Enviar comprobantes de pago"})
        morosidad = cambios["Cuotas vencidas para considerar moroso"]
        self.assertEqual((morosidad["seccion"], morosidad["valor_anterior"], morosidad["valor_nuevo"]), ("Finanzas", "1", "3"))
        self.assertEqual((morosidad["usuario"], morosidad["responsable"]), (self.usuario, "Marta Ruiz"))
        self.assertEqual(cambios["Enviar comprobantes de pago"]["valor_nuevo"], "Sí")
        self.assertEqual(
            set(configuration_events().values_list("autorizante_id", flat=True)), {authorizer_id("Marta Ruiz")},
        )

    def test_exige_responsable_y_algun_cambio(self):
        sin_responsable = self.guardar(responsable=" ", general={"cuotas_vencidas_morosidad": 3})
        sin_cambios = self.guardar()

        self.assertEqual(sin_responsable.status_code, 400)
        self.assertIn("responsable", sin_responsable.data)
        self.assertEqual(ConfiguracionGeneral.load().cuotas_vencidas_morosidad, 1)
        self.assertEqual(sin_cambios.status_code, 400)
        self.assertIn("detail", sin_cambios.data)

    def test_rechaza_un_responsable_dado_de_baja(self):
        baja = get_user_model().objects.create_user(username="ex-tesorera", first_name="Ex", is_active=False)

        response = self.client.post(
            reverse("configuracion-guardar"),
            {"responsable": baja.pk, "general": {"cuotas_vencidas_morosidad": 3}},
            format="json",
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(response.data["responsable"], ["El usuario elegido no existe o está dado de baja."])
        self.assertEqual(ConfiguracionGeneral.load().cuotas_vencidas_morosidad, 1)

    def test_historial_filtrado_por_seccion(self):
        self.actualizar(dias_alerta_documentos=15, email_firma="Comisión Directiva")

        response = self.client.get(reverse("historial-configuracion"), {"seccion": "Documentacion"})

        self.assertEqual(response.status_code, 200)
        self.assertEqual([cambio["campo"] for cambio in response.data], ["Días de aviso antes del vencimiento"])
        self.assertEqual(response.data[0]["usuario_nombre"], "Laura Gómez")
        self.assertEqual(response.data[0]["responsable"], "Marta Ruiz")

    def test_validaciones(self):
        casos = [
            ({"club_nombre": "  "}, "club_nombre"),
            ({"club_cuit": "30-123"}, "club_cuit"),
            ({"club_email": "no-es-email"}, "club_email"),
            ({"cuotas_vencidas_morosidad": 0}, "cuotas_vencidas_morosidad"),
            ({"dias_alerta_documentos": 0}, "dias_alerta_documentos"),
            ({"dias_recordatorio_vencimiento": 31}, "dias_recordatorio_vencimiento"),
            ({"domicilio_calle": "Calle 1"}, "domicilio_numero"),
        ]
        for datos, campo in casos:
            with self.subTest(datos=datos):
                response = self.actualizar(**datos)
                self.assertEqual(response.status_code, 400)
                self.assertIn(campo, response.data["general"])

    def test_normaliza_el_cuit(self):
        response = self.actualizar(club_cuit="30123456789")

        self.assertEqual(response.data["general"]["club_cuit"], "30-12345678-9")

    def test_guarda_el_domicilio_del_club(self):
        response = self.actualizar(domicilio_calle="Calle 8", domicilio_numero="4100", domicilio_localidad=self.localidad.pk)
        self.assertEqual(response.status_code, 200, response.data)
        self.actualizar(domicilio_piso="2")

        configuracion = ConfiguracionGeneral.load()
        self.assertEqual((configuracion.club_domicilio.calle, configuracion.club_domicilio.piso), ("Calle 8", "2"))
        self.assertEqual(
            [(cambio["valor_anterior"], cambio["valor_nuevo"]) for cambio in config_changes() if cambio["campo"] == "Domicilio"],
            [("", "Calle 8 4100, Berisso Test"), ("Calle 8 4100, Berisso Test", "Calle 8 4100, Piso 2, Berisso Test")],
        )

    def test_sube_y_quita_el_logo(self):
        response = self.subir(SimpleUploadedFile("logo.png", b"PNG", content_type="image/png"))
        self.assertEqual(response.status_code, 200, response.data)
        self.assertIn("configuracion/logo/logo", response.data["general"]["club_logo"])

        self.guardar(quitar_logo=True)

        self.assertFalse(ConfiguracionGeneral.load().club_logo)
        self.assertEqual(
            [cambio["valor_nuevo"] for cambio in config_changes() if cambio["campo"] == "Logo"],
            ["Cargado", "Quitado"],
        )

    def test_rechaza_logos_que_no_son_imagenes(self):
        response = self.subir(SimpleUploadedFile("logo.pdf", b"%PDF", content_type="application/pdf"))

        self.assertEqual(response.status_code, 400)
        self.assertIn("club_logo", response.data["general"])

    def test_guarda_general_y_nueva_version_en_una_sola_operacion(self):
        periodo = (timezone.localdate().replace(day=1) + timedelta(days=32)).strftime("%Y-%m")

        response = self.guardar(
            general={"dias_alerta_documentos": 20},
            financiera={"periodo_vigencia": periodo, "monto_inscripcion": "5000.00"},
        )

        self.assertEqual(response.status_code, 200, response.data)
        version = ConfiguracionFinanciera.load(periodo)
        self.assertEqual((version.monto_inscripcion, version.responsable), (Decimal("5000.00"), "Marta Ruiz"))
        self.assertEqual(ConfiguracionFinanciera.load().monto_inscripcion, Decimal("0.00"))
        self.assertEqual(ConfiguracionGeneral.load().dias_alerta_documentos, 20)

    def test_si_una_parte_es_invalida_no_guarda_nada(self):
        response = self.guardar(
            general={"dias_alerta_documentos": 20},
            financiera={"periodo_vigencia": timezone.localdate().strftime("%Y-%m"), "monto_cuota_social": "1200.00"},
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("periodo_vigencia", response.data["financiera"])
        self.assertEqual(ConfiguracionGeneral.load().dias_alerta_documentos, 30)
        self.assertEqual(ConfiguracionFinanciera.objects.count(), 1)

    def test_registra_cambios_de_medios_de_pago_y_tipos_de_documento(self):
        medio = MedioPago.objects.get(codigo="Transferencia")
        tipo = TipoDocumento.objects.get(nombre="DNI")

        self.client.patch(reverse("medio-pago-detail", args=[medio.pk]), {"activo": False}, format="json")
        self.client.patch(reverse("tipo_documento_detail", args=[tipo.pk]), {"vigencia_meses": 60}, format="json")

        cambios = {(cambio["seccion"], cambio["campo"], cambio["valor_anterior"], cambio["valor_nuevo"]) for cambio in config_changes()}
        self.assertEqual(cambios, {
            ("Finanzas", "Medio de pago Transferencia · Habilitado", "Sí", "No"),
            ("Documentacion", "Tipo de documento DNI · Vigencia (meses)", "", "60"),
        })


class CategoriasExentasTests(APITestCase):
    def setUp(self):
        self.usuario = get_user_model().objects.create_user(username="admin")
        self.client.force_authenticate(user=self.usuario)
        self.categoria = Categoria.objects.create(nombre="M15", anio_vigente=2026, edad_maxima=15, genero="M")
        persona = Persona.objects.create(nombre="Juan", apellido="Pérez", dni="81000001")
        self.socio = Socio.objects.create(persona=persona)
        Jugador.objects.create(socio=self.socio, categoria=self.categoria)

    def guardar(self, cambios, responsable="Marta Ruiz"):
        return self.client.post(
            reverse("configuracion-guardar"),
            {"responsable": authorizer_id(responsable) if responsable.strip() else responsable, "categorias_exentas": cambios},
            format="json",
        )

    def periodos(self):
        return list(
            Cuota.objects.filter(movimiento__cuenta_corriente__socio=self.socio)
            .order_by("periodo")
            .values_list("periodo", flat=True)
        )

    def test_marcar_categoria_exenta_anula_cuotas_desde_el_mes_actual_y_registra_historial(self):
        create_or_update_player_current_cuota(self.socio.pk)
        self.assertEqual(len(self.periodos()), CUOTA_WINDOW_MONTHS)

        response = self.guardar({str(self.categoria.pk): True})

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(response.data["cuotas_anuladas"], CUOTA_WINDOW_MONTHS)
        self.categoria.refresh_from_db()
        self.assertTrue(self.categoria.exenta_cuota)
        self.assertEqual(self.periodos(), [])
        cambio = change_fields(configuration_events().get())
        self.assertEqual(cambio["seccion"], "Finanzas")
        self.assertEqual(cambio["campo"], "Categoría exenta de pago · M15 (Masculino)")
        self.assertEqual((cambio["valor_anterior"], cambio["valor_nuevo"], cambio["responsable"]), ("No", "Sí", "Marta Ruiz"))

    def test_desmarcar_categoria_exenta_genera_las_cuotas(self):
        self.categoria.exenta_cuota = True
        self.categoria.save()

        response = self.guardar({str(self.categoria.pk): False})

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(len(self.periodos()), CUOTA_WINDOW_MONTHS)

    def test_sin_cambios_reales_no_guarda(self):
        response = self.guardar({str(self.categoria.pk): False})

        self.assertEqual(response.status_code, 400)
        self.assertIn("detail", response.data)
        self.assertFalse(configuration_events().exists())

    def test_valida_las_categorias(self):
        for cambios in ({"9999": True}, {"abc": True}, {str(self.categoria.pk): "si"}):
            with self.subTest(cambios=cambios):
                response = self.guardar(cambios)
                self.assertEqual(response.status_code, 400)
                self.assertIn("categorias_exentas", response.data)
        self.categoria.refresh_from_db()
        self.assertFalse(self.categoria.exenta_cuota)

    def test_exige_responsable(self):
        response = self.guardar({str(self.categoria.pk): True}, responsable="")

        self.assertEqual(response.status_code, 400)
        self.assertIn("responsable", response.data)


class AplicacionDeLaConfiguracionTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="admin"))
        self.configuracion = ConfiguracionGeneral.load()

    def socio_con_cuotas_vencidas(self, dni, cantidad):
        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Socio", apellido=dni, dni=dni))
        cuenta = CuentaCorriente.objects.get(socio=socio)
        vencida = timezone.localdate() - timedelta(days=40)
        for numero in range(cantidad):
            cuota = Cuota.objects.create(
                estado_cuota=EstadoCuotaChoices.VENCIDA_2,
                fecha_venc1=vencida,
                fecha_venc2=vencida,
                periodo=f"2025-{numero + 1:02d}",
            )
            ItemCuota.objects.create(cuota=cuota, concepto="CuotaSocial", fecha_aplicacion=vencida, monto=Decimal("1000.00"))
            MovimientoCuenta.objects.create(
                cuenta_corriente=cuenta, cuota=cuota, tipo_movimiento="Cargo", fecha=timezone.now(), monto=Decimal("1000.00"),
            )
        return socio

    def test_el_reporte_de_morosidad_respeta_el_minimo_de_cuotas_vencidas(self):
        self.socio_con_cuotas_vencidas("71000001", 1)
        self.socio_con_cuotas_vencidas("71000002", 2)
        self.configuracion.cuotas_vencidas_morosidad = 2
        self.configuracion.save()

        reporte = delinquency_report("activos")

        self.assertEqual([fila["dni"] for fila in reporte["filas"]], ["71000002"])
        self.assertEqual(reporte["cuotas_vencidas_minimas"], 2)

    def test_los_pdf_usan_el_nombre_del_club(self):
        self.configuracion.club_nombre = "Club Atlético & Social"
        self.configuracion.save()

        pdf = render_delinquency_pdf({"filas": [], "fecha": timezone.localtime(), "alcance": "Socios activos", "sin_cuenta": 0})

        self.assertIn(b"Club Atl", pdf)

    def test_las_alertas_de_documentos_usan_los_dias_configurados(self):
        from documental.models import Documento
        from padron.models import EstadoAdministrativo

        socio = Socio.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Paz", dni="72000001"))
        socio.estado_administrativo = EstadoAdministrativo.objects.get_or_create(nombre="Activo")[0]
        socio.save()
        vence = timezone.now() + timedelta(days=20)
        Documento.objects.create(persona=socio.persona, tipo_documento=TipoDocumento.objects.get(nombre="DNI"), fecha_vencimiento=vence)

        con_30_dias = self.client.get(reverse("alertas_count")).data["proximos"]
        self.configuracion.dias_alerta_documentos = 10
        self.configuracion.save()
        con_10_dias = self.client.get(reverse("alertas_count")).data["proximos"]

        self.assertEqual((con_30_dias, con_10_dias), (1, 0))

    def test_los_emails_usan_remitente_y_firma_configurados(self):
        self.configuracion.email_nombre_remitente = "Tesoreria CUB"
        self.configuracion.email_firma = "Club Social y Deportivo - SGCUB"
        self.configuracion.club_telefono = "221 675-5822"
        self.configuracion.club_email = "info@cub.org.ar"
        self.configuracion.save()

        build_email_message("socio@example.com", "Aviso", "Hola").send()

        mensaje = mail.outbox[0]
        self.assertTrue(mensaje.from_email.startswith("Tesoreria CUB <"))
        self.assertIn("Club Social y Deportivo - SGCUB", mensaje.body)
        self.assertIn("WhatsApp: +54 2216 75-5822 (https://wa.me/5492216755822)", mensaje.body)
        self.assertNotIn("Tel.", mensaje.body)
        html_body = mensaje.alternatives[0][0]
        self.assertIn("Tesoreria CUB", html_body)
        self.assertIn("Club Social y Deportivo - SGCUB", html_body)
        self.assertIn('href="https://wa.me/5492216755822"', html_body)
        self.assertIn("WhatsApp:", html_body)
        self.assertNotIn("Tel.", html_body)


class RutaBackupTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="admin"))
        ConfiguracionGeneral.objects.all().delete()
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name)
        self.media = self.root / "documentacion"
        self.media.mkdir()
        self.backup_dir = self.root / "backups"
        self.backup_dir.mkdir()
        media_override = override_settings(MEDIA_ROOT=str(self.media))
        media_override.enable()
        self.addCleanup(media_override.disable)

    def guardar_ruta(self, ruta):
        return self.client.post(
            reverse("configuracion-guardar"),
            {"responsable": authorizer_id("Marta Ruiz"), "general": {"ruta_backup": ruta}},
            format="json",
        )

    def ruta_error(self, ruta):
        response = self.guardar_ruta(ruta)
        self.assertEqual(response.status_code, 400)
        return str(response.data["general"]["ruta_backup"][0])

    def test_guarda_una_carpeta_valida_y_la_registra_en_el_historial(self):
        response = self.guardar_ruta(f"  {self.backup_dir}  ")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(ConfiguracionGeneral.load().ruta_backup, str(self.backup_dir))
        cambio = config_changes()[-1]
        self.assertEqual((cambio["seccion"], cambio["campo"]), ("Backup", "Carpeta de backup"))
        self.assertEqual(cambio["valor_nuevo"], str(self.backup_dir))

    def test_permite_vaciar_la_ruta(self):
        configuracion = ConfiguracionGeneral.load()
        configuracion.ruta_backup = str(self.backup_dir)
        configuracion.save()

        response = self.guardar_ruta("")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(ConfiguracionGeneral.load().ruta_backup, "")

    def test_rechaza_rutas_relativas(self):
        self.assertIn("ruta completa", self.ruta_error("backups"))

    def test_rechaza_carpetas_inexistentes(self):
        self.assertIn("no existe", self.ruta_error(str(self.root / "no-existe")))

    def test_rechaza_carpetas_dentro_o_por_encima_de_la_documentacion(self):
        dentro = self.media / "backups"
        dentro.mkdir()

        self.assertIn("documentación", self.ruta_error(str(dentro)))
        self.assertIn("documentación", self.ruta_error(str(self.root)))

    def test_rechaza_carpetas_dentro_del_sistema(self):
        self.assertIn("sistema", self.ruta_error(str(settings.BASE_DIR)))

    def test_rechaza_carpetas_sin_permiso_de_escritura(self):
        with mock.patch("configuracion.backup.can_write", return_value=False):
            self.assertIn("permiso", self.ruta_error(str(self.backup_dir)))


def fake_pg_dump(returncode=0, stderr=""):
    def run(command, **kwargs):
        if returncode == 0:
            Path(command[-1]).write_bytes(b"dump")
        return subprocess.CompletedProcess(command, returncode, "", stderr)
    return run


class BackupTestCase(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="admin", first_name="Laura", last_name="Gómez")
        self.client.force_authenticate(user=self.user)
        temp_dir = tempfile.TemporaryDirectory()
        self.addCleanup(temp_dir.cleanup)
        self.root = Path(temp_dir.name)
        self.media = self.root / "documentacion"
        self.media.mkdir()
        self.backup_dir = self.root / "backups"
        self.backup_dir.mkdir()
        media_override = override_settings(MEDIA_ROOT=str(self.media))
        media_override.enable()
        self.addCleanup(media_override.disable)
        configuracion = ConfiguracionGeneral.load()
        configuracion.ruta_backup = str(self.backup_dir)
        configuracion.save()
        self.patch("configuracion.backup.pg_dump_command", side_effect=lambda database, target: (["pg_dump", str(target)], {}))
        self.run_mock = self.patch("configuracion.backup.subprocess.run", side_effect=fake_pg_dump())

    def patch(self, target, **kwargs):
        patcher = mock.patch(target, **kwargs)
        self.addCleanup(patcher.stop)
        return patcher.start()

    @property
    def db_folder(self):
        return self.backup_dir / BACKUP_SUBFOLDER / "db"

    @property
    def docs_folder(self):
        return self.backup_dir / BACKUP_SUBFOLDER / "documentacion"


class BackupEjecucionTests(BackupTestCase):
    def test_genera_el_dump_y_copia_la_documentacion(self):
        (self.media / "jugadores").mkdir()
        (self.media / "jugadores" / "dni.pdf").write_bytes(b"pdf")

        result = run_backup_task()

        execution = EjecucionBackup.objects.get()
        self.assertTrue(execution.exitosa)
        self.assertEqual(execution.origen, OrigenEjecucionChoices.AUTOMATICA)
        self.assertEqual(Path(execution.archivo).parent, self.db_folder)
        self.assertEqual(Path(execution.archivo).read_bytes(), b"dump")
        self.assertEqual(execution.tamano, 4)
        self.assertEqual((self.docs_folder / "jugadores" / "dni.pdf").read_bytes(), b"pdf")
        self.assertEqual(result["backups_generados"], 1)
        self.assertEqual(result["documentos_copiados"], 1)

    def test_la_copia_de_documentacion_es_espejo_e_incremental(self):
        (self.media / "a.pdf").write_bytes(b"a")
        run_backup_task()
        (self.docs_folder / "viejo").mkdir()
        (self.docs_folder / "viejo" / "borrado.pdf").write_bytes(b"x")

        result = run_backup_task()

        self.assertEqual((result["documentos_copiados"], result["documentos_eliminados"]), (0, 1))
        self.assertFalse((self.docs_folder / "viejo").exists())

    def test_borra_los_dumps_de_mas_de_30_dias(self):
        self.db_folder.mkdir(parents=True)
        viejo = self.db_folder / "sgcub_viejo.dump"
        reciente = self.db_folder / "sgcub_reciente.dump"
        for dump, days in ((viejo, 31), (reciente, 29)):
            dump.write_bytes(b"x")
            timestamp = (timezone.now() - timedelta(days=days)).timestamp()
            os.utime(dump, (timestamp, timestamp))

        run_backup_task()

        self.assertFalse(viejo.exists())
        self.assertTrue(reciente.exists())

    def test_registra_el_error_de_pg_dump_sin_dejar_archivos_parciales(self):
        self.run_mock.side_effect = fake_pg_dump(returncode=1, stderr="password authentication failed")

        with self.assertRaisesMessage(BackupError, "password authentication failed"):
            run_backup_task()

        execution = EjecucionBackup.objects.get()
        self.assertFalse(execution.exitosa)
        self.assertIn("pg_dump falló", execution.error)
        self.assertEqual(list(self.db_folder.iterdir()), [])

    def test_sin_carpeta_configurada_falla_con_un_mensaje_claro(self):
        ConfiguracionGeneral.objects.update(ruta_backup="")

        with self.assertRaisesMessage(BackupError, "No hay una carpeta de backup configurada."):
            run_backup_task()

    def test_no_arranca_si_hay_otro_backup_en_curso(self):
        EjecucionBackup.objects.create()

        result = run_backup_task()

        self.assertEqual(result["backups_generados"], 0)
        self.assertEqual(EjecucionBackup.objects.count(), 1)

    def test_un_backup_colgado_se_marca_como_fallido(self):
        colgado = EjecucionBackup.objects.create(fecha_inicio=timezone.now() - timedelta(hours=3))

        run_backup_task()

        colgado.refresh_from_db()
        self.assertFalse(colgado.exitosa)
        self.assertIn("interrumpió", colgado.error)
        self.assertTrue(EjecucionBackup.objects.filter(exitosa=True).exists())

    def test_el_comando_informa_el_resultado(self):
        out = StringIO()
        call_command("backup", stdout=out)
        self.assertIn("Backup generado", out.getvalue())

        self.run_mock.side_effect = fake_pg_dump(returncode=1, stderr="sin conexión")
        with self.assertRaisesMessage(CommandError, "sin conexión"):
            call_command("backup")

    def test_la_tarea_esta_programada_todos_los_dias(self):
        schedule = Schedule.objects.get(func=BACKUP_TASK)

        self.assertEqual(schedule.schedule_type, Schedule.DAILY)
        self.assertEqual(timezone.localtime(schedule.next_run).hour, 3)


class BackupPgDumpTests(APITestCase):
    DATABASE = {
        "ENGINE": "django.db.backends.postgresql",
        "HOST": "127.0.0.1",
        "PORT": "5432",
        "USER": "sgcub_user",
        "PASSWORD": "clave",
        "NAME": "sgcub_db",
    }

    def test_arma_el_comando_con_pg_bin_y_la_clave_en_el_entorno(self):
        with override_settings(PG_BIN="C:/PostgreSQL/18/bin"):
            command, env = pg_dump_command(self.DATABASE, Path("salida.dump"))

        self.assertEqual(command[0], str(Path("C:/PostgreSQL/18/bin") / "pg_dump"))
        self.assertIn("salida.dump", command)
        self.assertEqual(command[-1], "sgcub_db")
        self.assertEqual(env["PGPASSWORD"], "clave")

    def test_rechaza_bases_que_no_son_postgresql(self):
        with self.assertRaisesMessage(BackupError, "PostgreSQL"):
            pg_dump_command({"ENGINE": "django.db.backends.sqlite3"}, Path("salida.dump"))


class BackupEndpointTests(BackupTestCase):
    def test_hacer_backup_ahora_encola_una_ejecucion_manual(self):
        with mock.patch("configuracion.views.async_task") as async_task:
            with self.captureOnCommitCallbacks(execute=True):
                response = self.client.post(reverse("configuracion-backup-ejecutar"))

        self.assertEqual(response.status_code, 202, response.data)
        self.assertTrue(response.data["in_progress"])
        execution = EjecucionBackup.objects.get()
        self.assertEqual((execution.origen, execution.usuario), (OrigenEjecucionChoices.MANUAL, self.user))
        async_task.assert_called_once_with(BACKUP_TASK, execution.pk)

        run_backup_task(execution.pk)

        status_data = self.client.get(reverse("configuracion-backup")).data
        self.assertFalse(status_data["in_progress"])
        self.assertEqual(status_data["folder"], str(self.backup_dir))
        self.assertTrue(status_data["last_execution"]["successful"])
        self.assertEqual(status_data["last_success"]["user"], "Laura Gómez")

    def test_no_permite_dos_backups_a_la_vez(self):
        EjecucionBackup.objects.create()

        response = self.client.post(reverse("configuracion-backup-ejecutar"))

        self.assertEqual(response.status_code, 409)

    def test_exige_una_carpeta_configurada(self):
        ConfiguracionGeneral.objects.update(ruta_backup="")

        response = self.client.post(reverse("configuracion-backup-ejecutar"))

        self.assertEqual(response.status_code, 400)
        self.assertFalse(EjecucionBackup.objects.exists())


class RestoreBackupTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="30111222", password="secret", is_staff=True)
        self.client.force_authenticate(self.user)

    def test_arma_el_comando_pg_restore_con_pg_bin(self):
        with override_settings(PG_BIN="C:/PostgreSQL/15/bin"):
            restore_cmd = pg_restore_command(BackupPgDumpTests.DATABASE, Path("respaldo.dump"))
            psql_cmd, env = psql_command(BackupPgDumpTests.DATABASE)

        self.assertEqual(restore_cmd[0], str(Path("C:/PostgreSQL/15/bin") / "pg_restore"))
        for flag in ("--clean", "--if-exists", "--no-owner", "--no-acl", "-f", "-"):
            self.assertIn(flag, restore_cmd)
        self.assertIn("respaldo.dump", restore_cmd)
        self.assertEqual(psql_cmd[0], str(Path("C:/PostgreSQL/15/bin") / "psql"))
        self.assertIn("ON_ERROR_STOP=1", psql_cmd)
        self.assertEqual(env["PGPASSWORD"], "clave")

    def test_rechaza_archivo_subido_sin_cabecera_pgdmp(self):
        bad_file = SimpleUploadedFile("trucho.dump", b"not-a-dump")
        response = self.client.post(reverse("configuracion-backup-restaurar"), {"archivo": bad_file}, format="multipart")
        self.assertEqual(response.status_code, 400)
        self.assertIn("válido", response.data["detail"])

    def test_restaura_archivo_subido_valido(self):
        good_file = SimpleUploadedFile("club.dump", b"PGDMP\x01\x0e")
        with mock.patch("configuracion.backup.restore_database") as restore_mock, mock.patch(
            "configuracion.backup.call_command"
        ) as migrate_mock:
            response = self.client.post(
                reverse("configuracion-backup-restaurar"),
                {"archivo": good_file},
                format="multipart",
            )

        self.assertEqual(response.status_code, 200, response.data)
        restore_mock.assert_called_once()
        migrate_mock.assert_called_once_with("migrate", interactive=False, verbosity=0)

    def test_restaura_desde_carpeta_con_documentacion(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            root = Path(tmpdir)
            db_dir = root / BACKUP_SUBFOLDER / "db"
            docs_dir = root / BACKUP_SUBFOLDER / "documentacion"
            media_dir = root / "media_target"
            db_dir.mkdir(parents=True)
            docs_dir.mkdir(parents=True)
            media_dir.mkdir(parents=True)
            (db_dir / "sgcub_2026-12-10_01-00-00.dump").write_bytes(b"PGDMPdata")
            (docs_dir / "apto.pdf").write_bytes(b"%PDF")

            ConfiguracionGeneral.objects.update(ruta_backup=str(root))
            with override_settings(MEDIA_ROOT=str(media_dir)), mock.patch(
                "configuracion.backup.restore_database"
            ) as restore_mock, mock.patch("configuracion.backup.call_command"):
                overview = self.client.get(reverse("configuracion-backup")).data
                self.assertEqual(len(overview["available_dumps"]), 1)
                self.assertTrue(overview["has_documentation_backup"])

                response = self.client.post(
                    reverse("configuracion-backup-restaurar"),
                    {"archivo_nombre": "sgcub_2026-12-10_01-00-00.dump", "restaurar_documentacion": True},
                    format="json",
                )

            self.assertEqual(response.status_code, 200, response.data)
            restore_mock.assert_called_once()
            self.assertEqual(response.data["documents_copied"], 1)
            self.assertTrue((media_dir / "apto.pdf").is_file())

    def test_rechaza_path_traversal_y_conflicto_si_hay_backup_en_curso(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            ConfiguracionGeneral.objects.update(ruta_backup=tmpdir)
            res_bad = self.client.post(
                reverse("configuracion-backup-restaurar"),
                {"archivo_nombre": "../secreto.dump"},
                format="json",
            )
            self.assertEqual(res_bad.status_code, 400)

        EjecucionBackup.objects.create()
        res_busy = self.client.post(
            reverse("configuracion-backup-restaurar"),
            {"archivo_nombre": "sgcub_1.dump"},
            format="json",
        )
        self.assertEqual(res_busy.status_code, 409)
