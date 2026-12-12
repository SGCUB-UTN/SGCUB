import io
import shutil
import tempfile
import zipfile
from datetime import date, datetime, time, timedelta

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import connection
from django.test import SimpleTestCase, override_settings

from comunicaciones.mail_queue import day_start, dispatch_batch
from comunicaciones.models import EnvioNotificacion
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
import pypdfium2 as pdfium
from rest_framework.test import APITestCase

from configuracion.services import configuration_events
from padron.models import (
    ESTADO_ADMINISTRATIVO_INACTIVO,
    ESTADO_DEPORTIVO_INACTIVO,
    Categoria,
    Docente,
    DocenteCategoria,
    EstadoAdministrativo,
    EstadoDeportivo,
    Jugador,
    Liga,
    Persona,
    Socio,
    VinculoFamiliar,
)

from .markdown import inline_markdown, parse_markdown
from .models import Documento, EstadoDocumento, TipoDocumento
from .services import (
    FALTANTE,
    PERFIL_DOCENTE,
    PERFIL_JUGADOR,
    POR_VENCER,
    VENCIDO,
    VIGENTE,
    documentation_statuses,
)


class TipoDocumentoTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="administrativo"))
        self.persona = Persona.objects.create(nombre="Ana", apellido="Paz", dni="70000001")

    def crear(self, **datos):
        return self.client.post(reverse("tipo_documento_list"), {"nombre": "Ficha médica", **datos}, format="json")

    def subir(self, tipo, **datos):
        return self.client.post(
            reverse("documento_list_create"),
            {"persona": self.persona.pk, "tipo_documento": tipo.pk, **datos},
            format="json",
        )

    def test_los_tipos_iniciales_conservan_los_perfiles_a_los_que_aplicaban(self):
        cv = TipoDocumento.objects.get(nombre="CV")
        dni = TipoDocumento.objects.get(nombre="DNI")
        apto = TipoDocumento.objects.get(nombre="Apto Físico")

        self.assertEqual((cv.aplica_jugador, cv.aplica_docente), (False, True))
        self.assertEqual((dni.aplica_jugador, dni.aplica_docente), (True, True))
        self.assertEqual((apto.aplica_jugador, apto.aplica_docente), (True, False))

    def test_alta_y_edicion(self):
        response = self.crear(requiere_vencimiento=True, vigencia_meses=12, aplica_docente=False)
        self.assertEqual(response.status_code, 201, response.data)

        url = reverse("tipo_documento_detail", args=[response.data["id_tipo_documento"]])
        response = self.client.patch(url, {"nombre": "Ficha médica anual", "obligatorio": True}, format="json")

        self.assertEqual(response.status_code, 200, response.data)
        tipo = TipoDocumento.objects.get(nombre="Ficha médica anual")
        self.assertTrue(tipo.obligatorio)
        self.assertEqual(tipo.vigencia_meses, 12)

    def test_validaciones(self):
        casos = [
            ({"nombre": "dni"}, "nombre"),
            ({"aplica_jugador": False, "aplica_socio": False, "aplica_docente": False}, "perfiles"),
            ({"vigencia_meses": 0}, "vigencia_meses"),
        ]
        for datos, campo in casos:
            with self.subTest(datos=datos):
                response = self.crear(**datos)
                self.assertEqual(response.status_code, 400)
                self.assertIn(campo, response.data)

    def test_no_elimina_un_tipo_con_documentos(self):
        tipo = TipoDocumento.objects.get(nombre="DNI")
        self.subir(tipo)

        response = self.client.delete(reverse("tipo_documento_detail", args=[tipo.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertTrue(TipoDocumento.objects.filter(pk=tipo.pk).exists())

    def test_elimina_un_tipo_sin_documentos(self):
        tipo_id = self.crear().data["id_tipo_documento"]

        response = self.client.delete(reverse("tipo_documento_detail", args=[tipo_id]))

        self.assertEqual(response.status_code, 204)
        self.assertFalse(TipoDocumento.objects.filter(pk=tipo_id).exists())

    def test_pautas_de_convivencia_tiene_plantilla_y_se_pide_a_jugadores(self):
        tipo = TipoDocumento.objects.get(nombre="Pautas de Convivencia")

        self.assertEqual((tipo.aplica_jugador, tipo.aplica_socio, tipo.aplica_docente), (True, False, False))
        self.assertEqual(tipo.plantilla.titulo, "Pautas de Convivencia")
        self.assertTrue(tipo.plantilla.talon_leyenda)
        self.assertFalse(TipoDocumento.objects.filter(nombre="Pauta de Convivencia").exists())

        response = self.client.get(reverse("tipo_documento_list"))
        flags = {item["nombre"]: item["tiene_plantilla"] for item in response.data}
        self.assertTrue(flags["Pautas de Convivencia"])
        self.assertFalse(flags["DNI"])

    def test_no_elimina_un_tipo_con_plantilla(self):
        tipo = TipoDocumento.objects.get(nombre="Pautas de Convivencia")

        response = self.client.delete(reverse("tipo_documento_detail", args=[tipo.pk]))

        self.assertEqual(response.status_code, 400)
        self.assertTrue(TipoDocumento.objects.filter(pk=tipo.pk).exists())

    def test_un_tipo_con_plantilla_se_puede_pedir_a_docentes(self):
        tipo = TipoDocumento.objects.get(nombre="Pautas de Convivencia")

        response = self.client.patch(reverse("tipo_documento_detail", args=[tipo.pk]), {"aplica_docente": True}, format="json")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertTrue(response.data["aplica_docente"])

    def test_un_tipo_deshabilitado_no_admite_documentos_nuevos(self):
        tipo = TipoDocumento.objects.get(nombre="DNI")
        tipo.activo = False
        tipo.save()

        response = self.subir(tipo)

        self.assertEqual(response.status_code, 400)
        self.assertIn("tipo_documento", response.data)
        self.assertNotIn(tipo.pk, [item["id_tipo_documento"] for item in self.client.get(
            reverse("tipo_documento_list"), {"activos": "true"}).data])

    def test_exige_vencimiento_si_el_tipo_lo_requiere(self):
        tipo = TipoDocumento.objects.create(nombre="Seguro", requiere_vencimiento=True)

        sin_vencimiento = self.subir(tipo)
        con_vencimiento = self.subir(tipo, fecha_vencimiento="2030-01-01T00:00:00")

        self.assertEqual(sin_vencimiento.status_code, 400)
        self.assertIn("fecha_vencimiento", sin_vencimiento.data)
        self.assertEqual(con_vencimiento.status_code, 201, con_vencimiento.data)
        self.assertEqual(Documento.objects.filter(tipo_documento=tipo).count(), 1)


class DescargaZipTests(APITestCase):
    def setUp(self):
        self.media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media_root, ignore_errors=True)
        settings_override = override_settings(MEDIA_ROOT=self.media_root)
        settings_override.enable()
        self.addCleanup(settings_override.disable)
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="administrativo"))
        self.persona = Persona.objects.create(nombre="Ana", apellido="Paz", dni="70000002")
        self.estado = EstadoDocumento.objects.first() or EstadoDocumento.objects.create(nombre="Vigente")
        dni = TipoDocumento.objects.get(nombre="DNI")
        apto = TipoDocumento.objects.get(nombre="Apto Físico")
        self.dni_anterior = self.documento(dni, "dni-2025.pdf")
        self.dni_actual = self.documento(dni, "dni-2026.pdf")
        self.apto = self.documento(apto, "apto.pdf")

    def documento(self, tipo, nombre_archivo):
        documento = Documento(tipo_documento=tipo, estado_documento=self.estado, persona=self.persona, nombre=nombre_archivo)
        documento.archivoUrl.save(nombre_archivo, ContentFile(b"%PDF-1.4"), save=True)
        return documento

    def descargar(self, **params):
        return self.client.get(reverse("download_zip", args=[self.persona.pk]), params)

    def archivos(self, response):
        with zipfile.ZipFile(io.BytesIO(response.content)) as archivo:
            return len(archivo.namelist())

    def test_sin_alcance_descarga_todos_los_documentos(self):
        response = self.descargar()

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.archivos(response), 3)

    def test_vigentes_descarga_la_ultima_version_de_cada_tipo(self):
        response = self.descargar(alcance="vigentes")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.archivos(response), 2)
        self.assertIn("_vigentes.zip", response["Content-Disposition"])

    def test_historial_descarga_solo_las_versiones_anteriores(self):
        response = self.descargar(alcance="historial")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.archivos(response), 1)

    def test_historial_vacio_responde_404(self):
        self.dni_anterior.delete()

        self.assertEqual(self.descargar(alcance="historial").status_code, 404)

    def test_rechaza_un_alcance_desconocido(self):
        self.assertEqual(self.descargar(alcance="otros").status_code, 400)

    def test_incluye_foto_carnet_en_zip_vigentes(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.persona.foto = SimpleUploadedFile("avatar.jpg", b"fake image content", content_type="image/jpeg")
        self.persona.save()

        response = self.descargar(alcance="vigentes")
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archivo:
            nombres = archivo.namelist()
            self.assertIn("Foto_Carnet_Paz_Ana.jpg", nombres)
            self.assertEqual(len(nombres), 3)

    def test_descarga_zip_con_solo_foto_carnet(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        Documento.objects.filter(persona=self.persona).delete()
        self.persona.foto = SimpleUploadedFile("avatar.jpg", b"fake image content", content_type="image/jpeg")
        self.persona.save()

        response = self.descargar(alcance="vigentes")
        self.assertEqual(response.status_code, 200)
        with zipfile.ZipFile(io.BytesIO(response.content)) as archivo:
            self.assertEqual(archivo.namelist(), ["Foto_Carnet_Paz_Ana.jpg"])


class PadronDocumentalTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="administrativo"))
        TipoDocumento.objects.update(obligatorio=False)
        self.apto = TipoDocumento.objects.create(nombre="Apto test", obligatorio=True, aplica_docente=False)
        self.seguro = TipoDocumento.objects.create(nombre="Seguro test", obligatorio=True)
        self.cv = TipoDocumento.objects.create(nombre="CV test", obligatorio=True, aplica_jugador=False)
        self.sub12 = Categoria.objects.create(nombre="Sub 12")
        self.sub14 = Categoria.objects.create(nombre="Sub 14")
        self.vigente = EstadoDocumento.objects.get(nombre="Vigente")

    def jugador(self, dni, activo=True):
        jugador = Jugador.objects.create(
            socio=Socio.objects.create(persona=Persona.objects.create(nombre="Jugador", apellido=dni, dni=dni)),
            categoria=self.sub12,
        )
        if not activo:
            jugador.estado = EstadoDeportivo.objects.get_or_create(nombre=ESTADO_DEPORTIVO_INACTIVO)[0]
            jugador.save()
        return jugador

    def docente(self, dni, categorias=(), activo=True):
        docente = Docente.objects.create(persona=Persona.objects.create(nombre="Docente", apellido=dni, dni=dni))
        for categoria in categorias:
            DocenteCategoria.objects.create(docente=docente, categoria=categoria)
        if not activo:
            docente.estado = EstadoAdministrativo.objects.get_or_create(nombre=ESTADO_ADMINISTRATIVO_INACTIVO)[0]
            docente.save()
        return docente

    def documento(self, persona, tipo, dias=None):
        vencimiento = None
        if dias is not None:
            vencimiento = timezone.make_aware(datetime.combine(timezone.localdate() + timedelta(days=dias), time(12)))
        return Documento.objects.create(
            persona=persona, tipo_documento=tipo, estado_documento=self.vigente, fecha_vencimiento=vencimiento
        )

    def padron(self):
        response = self.client.get(reverse("padron_documental"))
        self.assertEqual(response.status_code, 200)
        return response.data

    def persona(self, data, clave):
        return next(persona for persona in data["personas"] if persona["clave"] == clave)

    def estados(self, persona):
        return {documento["tipo_documento"]: documento["estado"] for documento in persona["documentos"]}

    def test_incluye_telefono_menoria_y_familiares_para_avisar(self):
        menor = self.jugador("72000101")
        menor.socio.persona.fecha_nacimiento = timezone.localdate() - timedelta(days=365 * 10)
        menor.socio.persona.telefono = "2215550000"
        menor.socio.persona.save()
        tia = Persona.objects.create(nombre="Ana", apellido="Zeta", dni="72000102", telefono="2215551111")
        madre = Persona.objects.create(nombre="Laura", apellido="Alfa", dni="72000103", telefono="2215552222")
        VinculoFamiliar.objects.create(persona=tia, jugador=menor, relacion="Tía")
        VinculoFamiliar.objects.create(persona=madre, jugador=menor, relacion="Madre", responsable_legal=True)
        docente = self.docente("72000104")

        data = self.padron()

        jugador = self.persona(data, f"jugador-{menor.pk}")
        self.assertTrue(jugador["menor"])
        self.assertEqual(jugador["telefono"], "2215550000")
        self.assertEqual(
            [(contacto["nombre"], contacto["relacion"], contacto["telefono"], contacto["responsable_legal"]) for contacto in jugador["contactos"]],
            [("Laura", "Madre", "2215552222", True), ("Ana", "Tía", "2215551111", False)],
        )
        docente_data = self.persona(data, f"docente-{docente.pk}")
        self.assertFalse(docente_data["menor"])
        self.assertEqual(docente_data["contactos"], [])

    def test_estado_documental_por_persona_toma_el_mas_grave(self):
        sin_documentos = self.jugador("72000001").socio.persona
        con_vencido = self.jugador("72000002").socio.persona
        self.documento(con_vencido, self.apto)
        self.documento(con_vencido, self.seguro, dias=-3)
        por_vencer = self.jugador("72000003").socio.persona
        self.documento(por_vencer, self.apto)
        self.documento(por_vencer, self.seguro, dias=1)
        al_dia = self.jugador("72000004").socio.persona
        self.documento(al_dia, self.apto)
        self.documento(al_dia, self.seguro)

        estados = documentation_statuses(
            [sin_documentos.pk, con_vencido.pk, por_vencer.pk, al_dia.pk], PERFIL_JUGADOR
        )

        self.assertEqual({"estado": FALTANTE, "vencidos": 0, "faltantes": 2, "por_vencer": 0}, estados[sin_documentos.pk])
        self.assertEqual({"estado": VENCIDO, "vencidos": 1, "faltantes": 0, "por_vencer": 0}, estados[con_vencido.pk])
        self.assertEqual({"estado": POR_VENCER, "vencidos": 0, "faltantes": 0, "por_vencer": 1}, estados[por_vencer.pk])
        self.assertEqual({"estado": VIGENTE, "vencidos": 0, "faltantes": 0, "por_vencer": 0}, estados[al_dia.pk])

    def test_estado_documental_por_persona_usa_los_tipos_del_perfil(self):
        persona = self.docente("72000011").persona
        self.documento(persona, self.seguro)
        self.documento(persona, self.cv)

        self.assertEqual(VIGENTE, documentation_statuses([persona.pk], PERFIL_DOCENTE)[persona.pk]["estado"])
        self.assertEqual(FALTANTE, documentation_statuses([persona.pk], PERFIL_JUGADOR)[persona.pk]["estado"])

    def test_estado_documental_por_persona_no_hace_consultas_por_persona(self):
        uno = [self.jugador("72000021").socio.persona_id]
        varios = uno + [self.jugador(f"7200003{index}").socio.persona_id for index in range(3)]

        with CaptureQueriesContext(connection) as consultas_uno:
            documentation_statuses(uno, PERFIL_JUGADOR)
        with CaptureQueriesContext(connection) as consultas_varios:
            documentation_statuses(varios, PERFIL_JUGADOR)

        self.assertEqual(len(consultas_uno.captured_queries), len(consultas_varios.captured_queries))

    def test_incluye_solo_jugadores_y_docentes_activos(self):
        jugador = self.jugador("71000001")
        docente = self.docente("71000002")
        self.jugador("71000003", activo=False)
        self.docente("71000004", activo=False)
        Socio.objects.create(persona=Persona.objects.create(nombre="Socio", apellido="Pleno", dni="71000005"))

        claves = [persona["clave"] for persona in self.padron()["personas"]]

        self.assertCountEqual(claves, [f"jugador-{jugador.jugador_id}", f"docente-{docente.docente_id}"])

    def test_exige_solo_los_tipos_obligatorios_y_habilitados_de_cada_perfil(self):
        TipoDocumento.objects.create(nombre="Opcional test", obligatorio=False)
        TipoDocumento.objects.create(nombre="Deshabilitado test", obligatorio=True, activo=False)
        jugador = self.jugador("71000011")
        docente = self.docente("71000012")

        data = self.padron()

        self.assertCountEqual(self.estados(self.persona(data, f"jugador-{jugador.jugador_id}")), [self.apto.pk, self.seguro.pk])
        self.assertCountEqual(self.estados(self.persona(data, f"docente-{docente.docente_id}")), [self.seguro.pk, self.cv.pk])

    def test_incluye_los_documentos_opcionales_cargados_sin_inhabilitar(self):
        opcional = TipoDocumento.objects.create(nombre="Opcional test", obligatorio=False)
        jugador = self.jugador("71000111")
        persona = jugador.socio.persona
        for tipo in (self.apto, self.seguro):
            self.documento(persona, tipo)
        self.documento(persona, opcional, dias=-5)

        data = self.persona(self.padron(), f"jugador-{jugador.jugador_id}")
        documento = next(item for item in data["documentos"] if item["tipo_documento"] == opcional.pk)

        self.assertEqual((documento["estado"], documento["obligatorio"]), ("vencido", False))
        self.assertTrue(data["habilitado"])

    def test_calcula_el_estado_de_cada_documento_requerido(self):
        jugador = self.jugador("71000021")
        docente = self.docente("71000022")
        persona_jugador = jugador.socio.persona
        self.documento(persona_jugador, self.apto, dias=-1)
        self.documento(persona_jugador, self.seguro, dias=5)
        self.documento(docente.persona, self.seguro)

        data = self.padron()

        self.assertEqual(self.estados(self.persona(data, f"jugador-{jugador.jugador_id}")), {
            self.apto.pk: "vencido",
            self.seguro.pk: "por_vencer",
        })
        self.assertEqual(self.estados(self.persona(data, f"docente-{docente.docente_id}")), {
            self.seguro.pk: "vigente",
            self.cv.pk: "faltante",
        })

    def test_usa_el_ultimo_documento_cargado_de_cada_tipo(self):
        jugador = self.jugador("71000031")
        persona = jugador.socio.persona
        self.documento(persona, self.apto, dias=-10)
        ultimo = self.documento(persona, self.apto, dias=200)

        documento = self.persona(self.padron(), f"jugador-{jugador.jugador_id}")["documentos"][0]

        self.assertEqual(documento["id_documento"], ultimo.pk)
        self.assertEqual(documento["estado"], "vigente")
        self.assertEqual(documento["fecha_vencimiento"], timezone.localdate() + timedelta(days=200))

    def test_un_documento_por_vencer_habilita_y_uno_vencido_o_faltante_no(self):
        habilitado = self.jugador("71000041")
        vencido = self.jugador("71000042")
        faltante = self.jugador("71000043")
        for jugador, dias_apto in ((habilitado, 3), (vencido, -3), (faltante, None)):
            persona = jugador.socio.persona
            self.documento(persona, self.seguro)
            if dias_apto is not None:
                self.documento(persona, self.apto, dias=dias_apto)

        data = self.padron()

        self.assertTrue(self.persona(data, f"jugador-{habilitado.jugador_id}")["habilitado"])
        self.assertFalse(self.persona(data, f"jugador-{vencido.jugador_id}")["habilitado"])
        self.assertFalse(self.persona(data, f"jugador-{faltante.jugador_id}")["habilitado"])

    def test_informa_el_archivo_del_documento_si_tiene(self):
        media_root = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media_root, ignore_errors=True)
        jugador = self.jugador("71000091")
        with override_settings(MEDIA_ROOT=media_root):
            con_archivo = self.documento(jugador.socio.persona, self.apto)
            con_archivo.archivoUrl.save("apto.pdf", ContentFile(b"%PDF-1.4"), save=True)
            self.documento(jugador.socio.persona, self.seguro)

            documentos = self.persona(self.padron(), f"jugador-{jugador.jugador_id}")["documentos"]

        archivos = {documento["tipo_documento"]: documento["archivo_url"] for documento in documentos}
        self.assertTrue(archivos[self.apto.pk].endswith(".pdf"))
        self.assertIsNone(archivos[self.seguro.pk])

    def test_el_docente_lista_todas_sus_categorias(self):
        docente = self.docente("71000051", categorias=(self.sub14, self.sub12))

        persona = self.persona(self.padron(), f"docente-{docente.docente_id}")

        self.assertEqual([categoria["nombre"] for categoria in persona["categorias"]], ["Sub 12", "Sub 14"])
        self.assertIsNone(persona["socio_id"])

    def reporte(self, **params):
        return self.client.get(reverse("padron_documental_pdf"), params)

    def test_el_reporte_lista_personas_filtradas_por_situacion(self):
        inhabilitado = self.jugador("71000061")
        al_dia = self.jugador("71000062")
        self.documento(inhabilitado.socio.persona, self.apto, dias=-2)
        for tipo in (self.apto, self.seguro):
            self.documento(al_dia.socio.persona, tipo)

        response = self.reporte(situacion="inhabilitada", perfil="jugador", tipo=str(self.apto.pk), q="7100006")

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "application/pdf")
        self.assertIn("reporte-documental-inhabilitados-", response["Content-Disposition"])
        self.assertIn(b"Habilitados", response.content)
        self.assertIn(b"71000061", response.content)
        self.assertIn(b"Vencido", response.content)
        self.assertNotIn(b"71000062", response.content)

    def test_report_includes_club_logo(self):
        self.assertIn(b"/Subtype /Image", self.reporte().content)

    def test_pending_documentation_column_is_left_aligned(self):
        import pypdfium2
        from documental.padron_pdf import COLUMN_SHARES, MARGIN, PAGE_SIZE
        self.jugador("71000131")

        pdf = pypdfium2.PdfDocument(self.reporte().content)
        self.addCleanup(pdf.close)
        text = pdf[0].get_textpage()
        index, _ = text.search("Documentación pendiente").get_next()
        column_start = MARGIN + (PAGE_SIZE[0] - 2 * MARGIN) * sum(COLUMN_SHARES[:-1])

        self.assertLess(text.get_charbox(index)[0] - column_start, 20)

    def test_el_nombre_del_reporte_refleja_la_situacion(self):
        self.assertIn("reporte-documental-inhabilitados-", self.reporte(situacion="inhabilitada")["Content-Disposition"])
        self.assertIn("reporte-documental-por-vencer-", self.reporte(situacion="por_vencer")["Content-Disposition"])
        self.assertIn("reporte-documental-al-dia-", self.reporte(situacion="al_dia")["Content-Disposition"])
        self.assertIn("reporte-documental-2", self.reporte()["Content-Disposition"])

    def test_el_reporte_filtra_personas_por_documento_requerido(self):
        self.jugador("71000101")
        self.docente("71000102")

        response = self.reporte(tipo=str(self.apto.pk))

        self.assertIn(b"71000101", response.content)
        self.assertNotIn(b"71000102", response.content)

    def test_el_reporte_filtra_por_categoria_del_docente(self):
        self.docente("71000071", categorias=(self.sub14,))
        self.docente("71000072", categorias=(self.sub12,))

        response = self.reporte(categoria=str(self.sub14.pk))

        self.assertIn(b"71000071", response.content)
        self.assertNotIn(b"71000072", response.content)

    def test_el_reporte_rechaza_filtros_invalidos(self):
        for params in ({"situacion": "vencido"}, {"perfil": "socio"}, {"tipo": "apto"}, {"categoria": "abc"}, {"categoria": "gender:X"}):
            with self.subTest(params=params):
                self.assertEqual(self.reporte(**params).status_code, 400)

    def test_las_categorias_afectadas_cuentan_personas(self):
        TipoDocumento.objects.update(obligatorio=False)
        con_vencido = self.jugador("71000121").socio.persona
        self.documento(con_vencido, self.apto, dias=-3)
        por_vencer = self.jugador("71000122").socio.persona
        self.documento(por_vencer, self.apto, dias=1)
        self.jugador("71000123")

        afectadas = self.padron()["resumen"]["categorias_afectadas"]

        self.assertEqual(
            [(item["categoria"], item["inhabilitados"], item["por_vencer"], item["total"]) for item in afectadas],
            [("Sub 12", 0, 2, 3)],
        )

    def test_resume_el_padron_y_las_categorias_afectadas_por_persona(self):
        habilitado = self.jugador("71000081")
        self.jugador("71000082")
        docente = self.docente("71000083", categorias=(self.sub12, self.sub14))
        for tipo in (self.apto, self.seguro):
            self.documento(habilitado.socio.persona, tipo)
        self.documento(docente.persona, self.seguro, dias=-1)

        resumen = self.padron()["resumen"]

        self.assertEqual((resumen["total"], resumen["habilitados"], resumen["inhabilitados"]), (3, 1, 2))
        self.assertEqual(resumen["inhabilitados_por_perfil"], {"jugador": 1, "docente": 1})
        self.assertEqual((resumen["por_vencer"], resumen["al_dia"]), (0, 1))
        self.assertEqual(resumen["cumplimiento"], 33.3)
        self.assertEqual(
            [(item["categoria"], item["inhabilitados"], item["por_vencer"], item["total"]) for item in resumen["categorias_afectadas"]],
            [("Sub 12", 2, 0, 3), ("Sub 14", 1, 0, 1)],
        )


class MarkdownTests(SimpleTestCase):
    def test_convierte_negrita_cursiva_y_escapa_html(self):
        self.assertEqual(inline_markdown("**Hola** *mundo* <b>"), "<b>Hola</b> <i>mundo</i> &lt;b&gt;")

    def test_combina_negrita_y_cursiva_sin_cruzar_etiquetas(self):
        self.assertEqual(inline_markdown("***ambas*** y **a *b* c**"), "<b><i>ambas</i></b> y <b>a <i>b</i> c</b>")

    def test_agrupa_parrafos_y_listas(self):
        bloques = parse_markdown("Primera línea\nsegunda\n\n1. Uno\n2. Dos\n- Viñeta\n\nFinal")

        self.assertEqual(bloques, [
            {"type": "paragraph", "text": "Primera línea<br/>segunda"},
            {"type": "ordered", "items": ["Uno", "Dos"], "start": 1},
            {"type": "bullet", "items": ["Viñeta"], "start": 1},
            {"type": "paragraph", "text": "Final"},
        ])


class PlantillaDocumentoTests(APITestCase):
    def setUp(self):
        self.client.force_authenticate(user=get_user_model().objects.create_user(username="administrativo"))
        self.tipo = TipoDocumento.objects.get(nombre="Pautas de Convivencia")
        self.plantilla = self.tipo.plantilla
        self.plantilla.cuerpo = "Texto **del reglamento**\n\n1. Respetar"
        self.plantilla.talon_leyenda = "Recibí y acepto las pautas."
        self.plantilla.save()
        self.categoria = Categoria.objects.create(nombre="Sub 14")

    def jugador(self, dni, edad, telefono="2215550000"):
        nacimiento = timezone.localdate().replace(year=timezone.localdate().year - edad) - timedelta(days=1)
        persona = Persona.objects.create(nombre="Lucas", apellido="Gómez", dni=dni, telefono=telefono, fecha_nacimiento=nacimiento)
        return Jugador.objects.create(socio=Socio.objects.create(persona=persona), categoria=self.categoria)

    def responsable(self, jugador):
        persona = Persona.objects.create(nombre="Marta", apellido="Gómez", dni="20111222", telefono="2214440000")
        return VinculoFamiliar.objects.create(persona=persona, jugador=jugador, responsable_legal=True, relacion="Madre")

    def url(self, nombre, persona):
        return reverse(nombre, args=[self.tipo.pk, persona.pk])

    def texto_pdf(self, persona, **params):
        response = self.client.get(self.url("plantilla_documento_pdf", persona), params)
        self.assertEqual(response.status_code, 200, getattr(response, "data", None))
        self.assertEqual(response["Content-Type"], "application/pdf")
        return " ".join(page.get_textpage().get_text_range() for page in pdfium.PdfDocument(response.content))

    def test_edita_la_plantilla_y_registra_el_cambio(self):
        url = reverse("plantilla_documento_detail", args=[self.tipo.pk])

        response = self.client.patch(url, {"titulo": "Reglamento interno", "firma_jugador_menor": False}, format="json")

        self.assertEqual(response.status_code, 200, response.data)
        self.assertEqual(self.client.get(url).data["titulo"], "Reglamento interno")
        self.assertTrue(configuration_events().filter(cambios__0__campo="Plantilla Pautas de Convivencia · Título").exists())
        self.assertTrue(configuration_events().filter(cambios__0__campo="Plantilla Pautas de Convivencia · Firma del jugador menor").exists())

    def test_exige_titulo_y_leyenda(self):
        response = self.client.patch(
            reverse("plantilla_documento_detail", args=[self.tipo.pk]), {"titulo": " ", "talon_leyenda": ""}, format="json"
        )

        self.assertEqual(response.status_code, 400)
        self.assertEqual(set(response.data), {"titulo", "talon_leyenda"})

    def test_agrega_una_plantilla_a_cualquier_tipo(self):
        tipo = TipoDocumento.objects.get(nombre="Apto Físico")
        url = reverse("plantilla_documento_detail", args=[tipo.pk])

        response = self.client.post(url)

        self.assertEqual(response.status_code, 201, response.data)
        self.assertEqual(response.data["titulo"], "Apto Físico")
        self.assertIn("Apto Físico", response.data["talon_leyenda"])
        self.assertEqual(self.client.post(url).status_code, 400)
        self.assertTrue(configuration_events().filter(cambios__0__campo="Plantilla Apto Físico", cambios__0__despues="Alta").exists())

    def test_quita_la_plantilla_y_el_tipo_vuelve_a_poder_eliminarse(self):
        tipo = TipoDocumento.objects.create(nombre="Autorización de viaje")
        url = reverse("plantilla_documento_detail", args=[tipo.pk])
        self.client.post(url)

        response = self.client.delete(url)

        self.assertEqual(response.status_code, 204)
        self.assertEqual(self.client.get(url).status_code, 404)
        self.assertTrue(configuration_events().filter(cambios__0__campo="Plantilla Autorización de viaje", cambios__0__despues="Eliminada").exists())
        self.assertEqual(self.client.delete(reverse("tipo_documento_detail", args=[tipo.pk])).status_code, 204)

    def test_un_tipo_sin_plantilla_no_tiene_plantilla(self):
        tipo = TipoDocumento.objects.get(nombre="DNI")

        self.assertEqual(self.client.get(reverse("plantilla_documento_detail", args=[tipo.pk])).status_code, 404)

    def test_pdf_completo_de_un_jugador_mayor(self):
        jugador = self.jugador("40111222", edad=20)

        texto = self.texto_pdf(jugador.socio.persona)

        for esperado in ("Pautas de Convivencia", "del reglamento", "Respetar", "Lucas Gómez", "40.111.222", "Sub 14", "Recibí y acepto", "Firma del jugador"):
            self.assertIn(esperado, texto)
        self.assertNotIn("RESPONSABLE LEGAL", texto)

    def test_pdf_de_un_menor_incluye_al_responsable_legal(self):
        jugador = self.jugador("50111222", edad=12)
        self.responsable(jugador)

        texto = self.texto_pdf(jugador.socio.persona)

        for esperado in ("RESPONSABLE LEGAL", "Marta Gómez", "20.111.222", "Madre", "Firma del responsable legal", "Firma del jugador"):
            self.assertIn(esperado, texto)

    def test_el_menor_puede_no_firmar(self):
        self.plantilla.firma_jugador_menor = False
        self.plantilla.save()
        jugador = self.jugador("50111223", edad=12)

        texto = self.texto_pdf(jugador.socio.persona)

        self.assertIn("Firma del responsable legal", texto)
        self.assertNotIn("Firma del jugador", texto)

    def test_la_plantilla_puede_omitir_la_categoria(self):
        self.plantilla.mostrar_categoria = False
        self.plantilla.save()
        jugador = self.jugador("40111227", edad=20)

        texto = self.texto_pdf(jugador.socio.persona)

        self.assertIn("Lucas Gómez", texto)
        self.assertNotIn("Categoría", texto)
        self.assertNotIn("Sub 14", texto)

    def test_el_talon_solo_no_incluye_el_cuerpo(self):
        jugador = self.jugador("40111223", edad=20)

        texto = self.texto_pdf(jugador.socio.persona, alcance="talon")

        self.assertIn("Talón de conformidad", texto)
        self.assertNotIn("Respetar", texto)

    def test_pdf_de_un_docente_no_tiene_categoria(self):
        self.tipo.aplica_docente = True
        self.tipo.save()
        docente = Docente.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Ruiz", dni="30111222"))

        texto = self.texto_pdf(docente.persona)

        self.assertIn("Firma del docente", texto)
        self.assertNotIn("Categoría", texto)

    def test_rechaza_a_quien_no_se_le_pide_el_documento(self):
        docente = Docente.objects.create(persona=Persona.objects.create(nombre="Ana", apellido="Ruiz", dni="30111223"))

        response = self.client.get(self.url("plantilla_documento_pdf", docente.persona))

        self.assertEqual(response.status_code, 400)

    def test_rechaza_un_alcance_desconocido(self):
        jugador = self.jugador("40111224", edad=20)

        response = self.client.get(self.url("plantilla_documento_pdf", jugador.socio.persona), {"alcance": "otro"})

        self.assertEqual(response.status_code, 400)

    def test_imagen_para_whatsapp(self):
        jugador = self.jugador("40111225", edad=20)

        response = self.client.get(self.url("plantilla_documento_imagen", jugador.socio.persona))

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response["Content-Type"], "image/png")
        self.assertTrue(response.content.startswith(b"\x89PNG"))

    def test_destinatario_es_el_responsable_legal_si_es_menor(self):
        menor = self.jugador("50111224", edad=12)
        self.responsable(menor)
        mayor = self.jugador("40111226", edad=20, telefono="2213330000")

        menor_data = self.client.get(self.url("plantilla_documento_destinatario", menor.socio.persona)).data
        mayor_data = self.client.get(self.url("plantilla_documento_destinatario", mayor.socio.persona)).data

        main_keys = ("nombre", "telefono", "es_responsable_legal")
        self.assertEqual({key: menor_data[key] for key in main_keys}, {"nombre": "Marta Gómez", "telefono": "2214440000", "es_responsable_legal": True})
        self.assertEqual({key: mayor_data[key] for key in main_keys}, {"nombre": "Lucas Gómez", "telefono": "2213330000", "es_responsable_legal": False})
        self.assertTrue(menor_data["menor"])
        self.assertEqual(["Marta"], [contacto["nombre"] for contacto in menor_data["contactos"]])
        self.assertEqual([], mayor_data["contactos"])

    def test_menor_con_multiples_responsables_permite_elegir_firmantes(self):
        menor = self.jugador("50111225", edad=12)
        madre = self.responsable(menor)
        padre_persona = Persona.objects.create(nombre="Carlos", apellido="Gómez", dni="20111333", telefono="2214441111")
        padre = VinculoFamiliar.objects.create(persona=padre_persona, jugador=menor, responsable_legal=True, relacion="Padre")

        dest_data = self.client.get(self.url("plantilla_documento_destinatario", menor.socio.persona)).data
        self.assertEqual(
            [item["id"] for item in dest_data["responsables_legales"]],
            [madre.vinculo_familiar_id, padre.vinculo_familiar_id],
        )

        # Por defecto incluye ambos responsables legales
        texto_todos = self.texto_pdf(menor.socio.persona)
        self.assertIn("Marta Gómez", texto_todos)
        self.assertIn("Carlos Gómez", texto_todos)
        self.assertIn("Firma de Marta Gómez", texto_todos)
        self.assertIn("Firma de Carlos Gómez", texto_todos)

        # Si se filtra por uno solo, solo aparece ese firmante
        texto_uno = self.texto_pdf(menor.socio.persona, responsables=str(padre.vinculo_familiar_id))
        self.assertIn("Carlos Gómez", texto_uno)
        self.assertNotIn("Marta Gómez", texto_uno)
        self.assertIn("Firma del responsable legal", texto_uno)

        # Si pasa un ID inválido o ninguno válido, rechaza con 400
        pdf_invalido = self.client.get(
            self.url("plantilla_documento_pdf", menor.socio.persona),
            {"responsables": "999999"},
        )
        self.assertEqual(pdf_invalido.status_code, 400)


class AlertasDocumentalesTaskTest(APITestCase):
    def test_refresh_document_states_emite_alertas_preventivas_y_da_de_baja_con_renovacion(self):
        from datetime import timedelta
        from unittest.mock import patch
        from configuracion.models import ConfiguracionGeneral
        from comunicaciones.models import EnvioNotificacion, EstadoNotificacion
        from padron.models import (
            Categoria,
            EstadoAdministrativo,
            EstadoDeportivo,
            Jugador,
            Persona,
            Socio,
        )
        from .models import Documento, EstadoDocumento, TipoDocumento
        from .tasks import refresh_document_states

        EstadoDocumento.objects.get_or_create(nombre="Vigente")
        EstadoDocumento.objects.get_or_create(nombre="Vencido")
        est_adm, _ = EstadoAdministrativo.objects.get_or_create(nombre="Activo")
        est_dep, _ = EstadoDeportivo.objects.get_or_create(nombre="Activo")
        cat = Categoria.objects.create(nombre="Juveniles", anio_vigente=2026, genero="M")

        persona = Persona.objects.create(
            nombre="Marcos",
            apellido="Docu",
            dni="44111222",
            email="marcos@example.com",
        )
        socio = Socio.objects.create(persona=persona, estado_administrativo=est_adm)
        jugador = Jugador.objects.create(socio=socio, categoria=cat)
        jugador.estado = est_dep
        jugador.save()

        tipo = TipoDocumento.objects.create(nombre="Apto Físico", requiere_vencimiento=True)

        config = ConfiguracionGeneral.load()
        config.dias_alerta_documentos = 30
        config.save()

        # Documento que vence exactamente en 30 días
        venc_30 = timezone.now() + timedelta(days=30)
        doc = Documento.objects.create(
            persona=persona,
            tipo_documento=tipo,
            fecha_vencimiento=venc_30,
        )

        res = refresh_document_states()
        self.assertGreaterEqual(res["alertas_enviadas"], 1)
        with override_settings(EMAIL_SEND_INTERVAL=0):
            dispatch_batch()

        envios = EnvioNotificacion.objects.filter(socio=socio)
        self.assertTrue(envios.exists())
        self.assertEqual(envios.first().estado, EstadoNotificacion.ENVIADA)
        self.assertEqual(envios.first().expira_en, day_start(timezone.localtime(venc_30).date()))

        # Renovación documental: se carga nuevo documento con vencimiento a 180 días
        doc_nuevo = Documento.objects.create(
            persona=persona,
            tipo_documento=tipo,
            fecha_vencimiento=timezone.now() + timedelta(days=180),
        )
        self.assertEqual(doc_nuevo.estado_documento.nombre, "Vigente")

    def test_alertas_no_duplican_y_notifican_docentes_y_socios_simultaneos(self):
        from datetime import timedelta
        from unittest.mock import patch
        from configuracion.models import ConfiguracionGeneral
        from padron.models import Docente, EstadoAdministrativo, Persona, Socio
        from .models import Documento, EstadoDocumento, TipoDocumento
        from .tasks import refresh_document_states

        EstadoDocumento.objects.get_or_create(nombre="Vigente")
        EstadoDocumento.objects.get_or_create(nombre="Vencido")
        est_adm, _ = EstadoAdministrativo.objects.get_or_create(nombre="Activo")
        tipo = TipoDocumento.objects.create(nombre="Certificado Médico", requiere_vencimiento=True)

        config = ConfiguracionGeneral.load()
        config.dias_alerta_documentos = 30
        config.save()

        # Socio y Docente con el MISMO tipo de documento y MISMA fecha de vencimiento
        p_socio = Persona.objects.create(nombre="Socio1", apellido="Test", dni="11111111", email="socio1@example.com")
        socio = Socio.objects.create(persona=p_socio, estado_administrativo=est_adm)

        p_docente = Persona.objects.create(nombre="Docente1", apellido="Test", dni="22222222", email="docente1@example.com")
        docente = Docente.objects.create(persona=p_docente, estado=est_adm)

        venc_30 = timezone.now() + timedelta(days=30)
        doc_socio = Documento.objects.create(persona=p_socio, tipo_documento=tipo, fecha_vencimiento=venc_30)
        doc_docente = Documento.objects.create(persona=p_docente, tipo_documento=tipo, fecha_vencimiento=venc_30)

        res1 = refresh_document_states()
        # Ambos deben recibir su alerta
        self.assertEqual(res1["alertas_enviadas"], 2)
        self.assertTrue(EnvioNotificacion.objects.filter(socio__isnull=True, destinatario="docente1@example.com").exists())

        # Segunda ejecución: no debe duplicar para nadie
        res2 = refresh_document_states()
        self.assertEqual(res2["alertas_enviadas"], 0)


class CategoriaZipDownloadTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="doc_admin")
        self.client.force_authenticate(user=self.user)

        self.categoria = Categoria.objects.create(nombre="Sub 15", anio_vigente=date.today().year)
        self.persona = Persona.objects.create(nombre="Pedro", apellido="Gomez", dni="55667788")
        est_adm = EstadoAdministrativo.objects.first() or EstadoAdministrativo.objects.create(nombre="Activo")
        est_dep = EstadoDeportivo.objects.first() or EstadoDeportivo.objects.create(nombre="Activo")
        socio = Socio.objects.create(persona=self.persona, estado_administrativo=est_adm)
        self.jugador = Jugador.objects.create(socio=socio, categoria=self.categoria, estado=est_dep)

        self.tipo_doc = TipoDocumento.objects.first()
        self.estado_doc = EstadoDocumento.objects.first()

    def test_descargar_zip_categoria_vacia_retorna_404(self):
        url = reverse("download_categoria_zip", args=[self.categoria.pk])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 404)

    def test_descargar_zip_categoria_con_documentos(self):
        doc = Documento(
            persona=self.persona,
            tipo_documento=self.tipo_doc,
            estado_documento=self.estado_doc,
            nombre="ficha.pdf",
        )
        doc.archivoUrl.save("ficha.pdf", ContentFile(b"%PDF mock"), save=True)

        url = reverse("download_categoria_zip", args=[self.categoria.pk])
        res = self.client.get(url)
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["Content-Type"], "application/zip")
        self.assertIn("documentacion_categoria_sub_15.zip", res["Content-Disposition"])

        with zipfile.ZipFile(io.BytesIO(res.content)) as z:
            nombres = z.namelist()
            self.assertTrue(any("Gomez_Pedro_55667788" in n for n in nombres))

    def test_descargar_zip_liga_vacia_retorna_404(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador.ligas.add(liga)
        res = self.client.get(reverse("download_liga_zip", args=[liga.pk]))
        self.assertEqual(res.status_code, 404)
        self.assertIn("la liga 'Liga Platense'", res.data["detail"])

    def test_descargar_zip_liga_con_documentos(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador.ligas.add(liga)
        doc = Documento(
            persona=self.persona,
            tipo_documento=self.tipo_doc,
            estado_documento=self.estado_doc,
            nombre="ficha.pdf",
        )
        doc.archivoUrl.save("ficha.pdf", ContentFile(b"%PDF mock"), save=True)

        res = self.client.get(reverse("download_liga_zip", args=[liga.pk]))
        self.assertEqual(res.status_code, 200)
        self.assertIn("documentacion_liga_lp.zip", res["Content-Disposition"])

        with zipfile.ZipFile(io.BytesIO(res.content)) as z:
            self.assertTrue(any("Gomez_Pedro_55667788" in n for n in z.namelist()))

    def test_descargar_zip_liga_filtra_por_jugadores(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador.ligas.add(liga)
        doc = Documento(
            persona=self.persona,
            tipo_documento=self.tipo_doc,
            estado_documento=self.estado_doc,
            nombre="ficha.pdf",
        )
        doc.archivoUrl.save("ficha.pdf", ContentFile(b"%PDF mock"), save=True)
        url = reverse("download_liga_zip", args=[liga.pk])

        res = self.client.get(url, {"jugadores": str(self.jugador.pk)})
        self.assertEqual(res.status_code, 200)
        self.assertIn("documentacion_liga_lp_filtrado.zip", res["Content-Disposition"])

        res = self.client.get(url, {"jugadores": "999999"})
        self.assertEqual(res.status_code, 404)
        self.assertIn("los jugadores filtrados", res.data["detail"])

    def test_descargar_zip_liga_con_jugadores_invalidos_retorna_400(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        url = reverse("download_liga_zip", args=[liga.pk])
        self.assertEqual(self.client.get(url, {"jugadores": "abc"}).status_code, 400)
        self.assertEqual(self.client.get(url, {"jugadores": ","}).status_code, 400)

    def test_zip_omite_documentos_vencidos_e_incluye_baja_completa(self):
        estado_vencido, _ = EstadoDocumento.objects.get_or_create(nombre="Vencido")
        tipo_segundo = TipoDocumento.objects.exclude(pk=self.tipo_doc.pk).first() or TipoDocumento.objects.create(nombre="Seguro")

        doc_vigente = Documento(persona=self.persona, tipo_documento=self.tipo_doc, estado_documento=self.estado_doc, nombre="ficha.pdf")
        doc_vigente.archivoUrl.save("ficha.pdf", ContentFile(b"%PDF mock"), save=True)
        doc_vencido = Documento(
            persona=self.persona,
            tipo_documento=tipo_segundo,
            estado_documento=estado_vencido,
            nombre="seguro.pdf",
            fecha_vencimiento=timezone.now() - timedelta(days=5),
        )
        doc_vencido.archivoUrl.save("seguro.pdf", ContentFile(b"%PDF vencido"), save=True)

        # Baja completa del socio
        self.jugador.socio.deactivate()

        res = self.client.get(reverse("download_categoria_zip", args=[self.categoria.pk]))
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res["X-Documentos-Vencidos"], "1")
        with zipfile.ZipFile(io.BytesIO(res.content)) as z:
            nombres = z.namelist()
            self.assertEqual(len(nombres), 1)
            self.assertIn("Gomez_Pedro", nombres[0])
