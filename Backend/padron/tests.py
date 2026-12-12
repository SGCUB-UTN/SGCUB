from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.db import connection
from django.db.models import ProtectedError
from django.test import TestCase, override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from comunicaciones.mail_queue import dispatch_batch
from padron.serializers import (
    DocenteTableSerializer,
    JugadorSocioSerializer,
    JugadorTableSerializer,
    PersonaSummarySerializer,
    SocioListSerializer,
    SocioSerializer,
)

import csv
from datetime import date, timedelta
from decimal import Decimal
from io import StringIO
from unittest.mock import Mock, patch

from auditoria.models import AccionAuditoriaChoices, EventoAuditoria
from configuracion.services import configuration_events
from .models import (
    ActualizacionCategoriasEjecucion,
    Liga,
    Barrio,
    CargoDocente,
    Categoria,
    Docente,
    DocenteCategoria,
    Domicilio,
    EstadoAdministrativo,
    EstadoDeportivo,
    Genero,
    Jugador,
    Localidad,
    ObraSocial,
    Persona,
    RecategorizacionEjecucion,
    RecategorizacionResultado,
    Socio,
    TalleIndumentaria,
    TipoRelacionFamiliar,
    VinculoFamiliar,
    get_anio_actual,
)
from .services import (
    CategoriesOutdated,
    RecategorizationInProgress,
    build_category_ladders,
    can_keep_categories,
    classify_player,
    pasr_de_anio_vigente_a_categoria,
    recategorization_task_hook,
    run_recategorization,
    start_recategorization,
    update_categories_year,
)


class PadronViewTests(APITestCase):
    def setUp(self):
        # Toda la API requiere un usuario autenticado
        self.user = get_user_model().objects.create_user(username="30123456", password="Clave-segura-123")
        self.client.force_authenticate(self.user)
        self.persona_data = {
            "nombre": "Juan",
            "apellido": "Perez",
            "dni": "12345678",
            "telefono": "123456789",
        }
        self.persona_counter = 1
        self.genero = Genero.objects.create(nombre="Masculino")
        self.localidad = Localidad.objects.create(nombre="La Plata")
        self.socio_data = {}
        self.categoria_data = {
            "nombre": "Inferior",
            "anio_vigente": 2026,
            "edad_maxima": 12,
            "genero": "M",
        }

    # ------------------------------------------------------------------
    # Helpers para crear vía API (usados en los tests que prueban POST)
    # ------------------------------------------------------------------
    def datos_alta_persona(self, **kwargs):
        """Payload de alta con todos los campos obligatorios de una persona."""
        return {
            **self.persona_data,
            "email": "juan.perez@example.com",
            "fecha_nacimiento": "1990-05-10",
            "genero": self.genero.pk,
            "domicilio_calle": "Calle 7",
            "domicilio_numero": "1234",
            "domicilio_localidad": self.localidad.pk,
            **kwargs,
        }

    def create_persona(self, data=None):
        return self.client.post(
            "/api/padron/persona/", data if data is not None else self.datos_alta_persona(), format="json"
        )

    def create_socio(self, data=None):
        payload = data if data is not None else {**self.datos_alta_persona(), **self.socio_data}
        return self.client.post("/api/padron/socio/", payload, format="json")

    def create_categoria(self, data=None):
        return self.client.post(
            "/api/padron/categoria/", data if data is not None else self.categoria_data, format="json"
        )

    def contacto_payload(self, dni="20111222", responsable_legal=True):
        return {
            "persona": {"dni": dni, "nombre": "Ana", "apellido": "Perez", "telefono": "221555"},
            "relacion": "Madre",
            "responsable_legal": responsable_legal,
        }

    def datos_jugador(self, categoria_id, **kwargs):
        """Payload deportivo con los campos obligatorios (sin el socio)."""
        return {
            "categoria": categoria_id,
            "obra_social": "OSDE",
            "tallaIndumentaria": "M",
            "vinculos_familiares": [self.contacto_payload()],
            **kwargs,
        }

    def create_jugador(self, socio_id, categoria_id, **kwargs):
        return self.client.post(
            "/api/padron/jugador/",
            {"socio": socio_id, **self.datos_jugador(categoria_id, **kwargs)},
            format="json",
        )

    def cargo(self, nombre="Director técnico o formador"):
        return CargoDocente.objects.get(nombre=nombre)

    def create_docente(self, persona_id, asignaciones=None, **kwargs):
        if asignaciones is None:
            asignaciones = [{"cargo": self.cargo().pk, "categorias": [self.crear_categoria_orm().pk]}]
        return self.client.post(
            "/api/padron/docente/",
            {"persona": persona_id, "asignaciones": asignaciones, **kwargs},
            format="json",
        )

    # ------------------------------------------------------------------
    # Helpers para crear directo vía ORM (usados para armar el estado
    # previo en tests de GET/PUT/PATCH/DELETE, sin depender del POST)
    # ------------------------------------------------------------------
    def crear_persona_orm(self, **kwargs):
        data = {**self.persona_data, **kwargs}
        if "dni" not in kwargs:
            if Persona.objects.filter(dni=data["dni"]).exists():
                while Persona.objects.filter(dni=data["dni"]).exists():
                    data["dni"] = f"1234567{self.persona_counter}"
                    self.persona_counter += 1
        return Persona.objects.create(**data)

    def crear_socio_orm(self, persona=None, **kwargs):
        persona = persona or self.crear_persona_orm()
        data = {"persona": persona, **self.socio_data, **kwargs}
        return Socio.objects.create(**data)

    def crear_categoria_orm(self, **kwargs):
        data = {**self.categoria_data, **kwargs}
        return Categoria.objects.create(**data)

    def crear_socio_menor_orm(self, **kwargs):
        """Socio de 11 años: entra en la categoría de prueba (hasta 12 en la temporada 2026)."""
        persona = self.crear_persona_orm(fecha_nacimiento=date(2015, 3, 1), **kwargs)
        return self.crear_socio_orm(persona=persona)

    def crear_jugador_orm(self, socio=None, categoria=None):
        socio = socio or self.crear_socio_menor_orm()
        categoria = categoria or self.crear_categoria_orm()
        jugador = Jugador.objects.create(socio=socio, categoria=categoria, obra_social="OSDE", tallaIndumentaria="M")
        VinculoFamiliar.objects.create(
            jugador=jugador, relacion="Madre", responsable_legal=True,
            persona=self.crear_persona_orm(dni=f"2{socio.persona.dni[1:]}"),
        )
        return jugador

    def crear_docente_orm(self, persona=None, legajo=None, con_asignacion=True):
        persona = persona or self.crear_persona_orm()
        docente = Docente.objects.create(persona=persona, legajo=legajo)
        if con_asignacion:
            # Categoría propia para no chocar con la de prueba (nombre/año/género son únicos)
            categoria = self.crear_categoria_orm(nombre=f"Docente {docente.pk}")
            DocenteCategoria.objects.create(docente=docente, categoria=categoria, cargo=self.cargo())
        return docente

    # ==================================================================
    # PERSONA
    # ==================================================================
    def test_persona_post(self):
        response = self.create_persona()
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual(self.persona_data["dni"], response.data["dni"])
        self.assertIn("persona_id", response.data)

    def test_persona_post_dni_duplicado(self):
        self.crear_persona_orm()
        response = self.create_persona()
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("dni", response.data)

    def test_persona_post_campo_faltante(self):
        data = {"nombre": "Juan", "apellido": "Perez"}
        response = self.create_persona(data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("dni", response.data)

    def test_persona_get_list(self):
        self.crear_persona_orm()
        response = self.client.get("/api/padron/persona/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertGreaterEqual(len(response.data), 1)

    def buscar_personas(self, query):
        response = self.client.get("/api/padron/persona/", {"q": query})
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        return [item["dni"] for item in response.data]

    def test_persona_busqueda_ignora_mayusculas_y_tildes(self):
        persona = self.crear_persona_orm(nombre="Facundo", apellido="Pérez", dni="45870058")
        otra = self.crear_persona_orm(nombre="Ana", apellido="Gómez", dni="30111222")
        for query in ["perez", "PEREZ", "Pérez", "PÉREZ", "facundo"]:
            self.assertEqual([persona.dni], self.buscar_personas(query), query)
        self.assertEqual([otra.dni], self.buscar_personas("gomez"))

    def test_persona_busqueda_nombre_completo_en_cualquier_orden(self):
        persona = self.crear_persona_orm(nombre="Facundo", apellido="Pérez", dni="45870058")
        self.crear_persona_orm(nombre="Facundo", apellido="Gómez", dni="30111222")
        for query in ["facundo perez", "Pérez Facundo", "per fac"]:
            self.assertEqual([persona.dni], self.buscar_personas(query), query)

    def test_persona_busqueda_ene_coincide_con_n(self):
        persona = self.crear_persona_orm(nombre="Lucía", apellido="Muñoz", dni="45870058")
        self.assertEqual([persona.dni], self.buscar_personas("munoz lucia"))
        self.assertEqual([persona.dni], self.buscar_personas("Muñoz"))

    def test_persona_get_detail(self):
        persona = self.crear_persona_orm()
        response = self.client.get(f"/api/padron/persona/{persona.persona_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(persona.nombre, response.data["nombre"])

    def test_persona_get_detail_no_existe(self):
        response = self.client.get("/api/padron/persona/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_persona_put(self):
        persona = self.crear_persona_orm()
        payload = {"nombre": "Juan Carlos", "apellido": "Perez", "dni": persona.dni}
        response = self.client.put(f"/api/padron/persona/{persona.persona_id}/", payload, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Juan Carlos", response.data["nombre"])

    def test_persona_patch(self):
        persona = self.crear_persona_orm()
        response = self.client.patch(
            f"/api/padron/persona/{persona.persona_id}/", {"nombre": "Juancito"}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Juancito", response.data["nombre"])
        self.assertEqual(persona.apellido, response.data["apellido"])

    def test_persona_put_no_existe(self):
        payload = {"nombre": "X", "apellido": "Y", "dni": "99999999"}
        response = self.client.put("/api/padron/persona/9999/", payload, format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_persona_delete_no_permitido(self):
        persona = self.crear_persona_orm()
        response = self.client.delete(f"/api/padron/persona/{persona.persona_id}/", format="json")
        self.assertEqual(status.HTTP_405_METHOD_NOT_ALLOWED, response.status_code)
        self.assertTrue(Persona.objects.filter(pk=persona.pk).exists())

    def test_persona_con_perfil_no_se_puede_borrar(self):
        socio = self.crear_socio_orm()
        with self.assertRaises(ProtectedError):
            socio.persona.delete()

    def test_persona_post_campos_obligatorios(self):
        response = self.create_persona({"nombre": "Juan", "apellido": "Perez", "dni": "12345678"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        for campo in ("telefono", "email", "fecha_nacimiento", "genero",
                      "domicilio_calle", "domicilio_numero", "domicilio_localidad"):
            self.assertIn(campo, response.data)

    def test_persona_post_dni_formato_invalido(self):
        for dni in ("123456", "123456789", "12.345.678", "abcdefg"):
            response = self.create_persona(self.datos_alta_persona(dni=dni))
            self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code, dni)
            self.assertIn("dni", response.data)

    def test_persona_post_dni_7_digitos(self):
        response = self.create_persona(self.datos_alta_persona(dni="1234567"))
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_persona_post_email_invalido(self):
        response = self.create_persona(self.datos_alta_persona(email="no-es-un-email"))
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("email", response.data)

    def test_persona_post_email_duplicado(self):
        self.crear_persona_orm(dni="11111111", email="juan.perez@example.com")
        response = self.create_persona()
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_persona_post_dni_duplicado_informa_ficha(self):
        socio = self.crear_socio_orm()
        response = self.create_persona(self.datos_alta_persona(dni=socio.persona.dni))
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(str(socio.persona.pk), response.data["persona_existente"]["persona_id"])
        self.assertNotIn("docente_id", response.data["persona_existente"])
        self.assertEqual(str(socio.pk), response.data["persona_existente"]["socio_id"])

    def test_persona_patch_dni_de_otra_persona(self):
        persona = self.crear_persona_orm()
        otra = self.crear_persona_orm(dni="22222222")
        response = self.client.patch(
            f"/api/padron/persona/{persona.persona_id}/", {"dni": otra.dni}, format="json"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("dni", response.data)

    def test_persona_patch_no_permite_vaciar_obligatorio(self):
        persona = self.crear_persona_orm()
        response = self.client.patch(
            f"/api/padron/persona/{persona.persona_id}/", {"nombre": ""}, format="json"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("nombre", response.data)

    def test_persona_edad(self):
        hoy = date.today()
        persona = self.crear_persona_orm(fecha_nacimiento=date(hoy.year - 20, 1, 1))
        self.assertEqual(20, persona.edad)
        persona.fecha_nacimiento = date(hoy.year - 20, 12, 31)
        self.assertEqual(20 if (hoy.month, hoy.day) == (12, 31) else 19, persona.edad)
        response = self.client.get(f"/api/padron/persona/{persona.persona_id}/", format="json")
        self.assertEqual(20, response.data["edad"])

    def test_persona_edad_sin_fecha_nacimiento(self):
        self.assertIsNone(self.crear_persona_orm().edad)

    def test_persona_busqueda(self):
        self.crear_persona_orm(nombre="Juan", apellido="Perez", dni="30111222")
        self.crear_persona_orm(nombre="Maria", apellido="Gomez", dni="40111222")
        self.crear_persona_orm(nombre="Juana", apellido="Gomez", dni="50111222")

        def buscar(q):
            response = self.client.get("/api/padron/persona/", {"q": q})
            self.assertEqual(status.HTTP_200_OK, response.status_code)
            return sorted(p["dni"] for p in response.data)

        self.assertEqual(["30111222", "50111222"], buscar("juan"))
        self.assertEqual(["40111222", "50111222"], buscar("GOMEZ"))
        self.assertEqual(["40111222"], buscar("4011"))
        self.assertEqual(["50111222"], buscar("juana gomez"))

    def test_persona_busqueda_por_numero_socio(self):
        socio = self.crear_socio_orm(persona=self.crear_persona_orm(dni="30111222"))
        self.crear_persona_orm(dni="40111222")
        response = self.client.get("/api/padron/persona/", {"q": str(socio.numero_socio)})
        self.assertEqual(["30111222"], [p["dni"] for p in response.data])

    def test_persona_busqueda_limita_resultados(self):
        for index in range(12):
            self.crear_persona_orm(apellido="Gomez", dni=f"301112{index:02d}")
        response = self.client.get("/api/padron/persona/", {"q": "gomez"})
        self.assertEqual(10, len(response.data))

    def test_persona_perfiles_incluye_vinculos_familiares(self):
        jugador = self.crear_jugador_orm()
        vinculo = jugador.vinculos_familiares.get()
        response = self.client.get(f"/api/padron/persona/{vinculo.persona_id}/")
        self.assertEqual([{
            "jugador_id": jugador.pk,
            "jugador_nombre": str(jugador.socio.persona),
            "relacion": "Madre",
        }], response.data["perfiles"]["vinculos"])

    def test_vinculo_familiar_no_exige_datos_de_alta(self):
        socio = self.crear_socio_orm()
        jugador = Jugador.objects.create(socio=socio)
        response = self.client.post("/api/padron/vinculo-familiar/", {
            "jugador": jugador.pk,
            "relacion": "Madre",
            "persona": {"dni": "33444555", "nombre": "Ana", "apellido": "Perez", "telefono": "221555"},
        }, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertTrue(VinculoFamiliar.objects.filter(persona__dni="33444555").exists())

    # ==================================================================
    # SOCIO
    # ==================================================================
    def test_socio_post(self):
        response = self.create_socio()
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual(self.persona_data["nombre"], response.data["nombre"])
        self.assertEqual(self.persona_data["apellido"], response.data["apellido"])
        self.assertEqual(self.persona_data["dni"], response.data["dni"])
        self.assertEqual(self.persona_data["telefono"], response.data["telefono"])
        self.assertIn("socio_id", response.data)

    def test_socio_post_campo_faltante(self):
        response = self.create_socio(data={"telefono": "123456789"})  # falta persona
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("nombre", response.data)
        self.assertIn("apellido", response.data)
        self.assertIn("dni", response.data)

    def test_socio_post_dni_de_socio_existente_informa_ficha(self):
        socio = self.crear_socio_orm()
        response = self.create_socio(self.datos_alta_persona(dni=socio.persona.dni))
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(str(socio.pk), response.data["persona_existente"]["socio_id"])

    def test_socio_post_reutiliza_persona_existente(self):
        persona = self.crear_persona_orm(dni="31222333")
        response = self.create_socio(self.datos_alta_persona(dni="31222333"))
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(persona.pk, Socio.objects.get(pk=response.data["socio_id"]).persona_id)

    def test_socio_get_list(self):
        self.crear_socio_orm()
        response = self.client.get("/api/padron/socio/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertGreaterEqual(len(response.data), 1)

    def test_socio_get_list_vista_listado_devuelve_solo_campos_de_la_tabla(self):
        self.crear_socio_orm()
        jugador = self.crear_jugador_orm()
        jugador.deactivate()

        response = self.client.get("/api/padron/socio/?vista=listado&es_jugador=false", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(2, len(response.data))
        self.assertEqual(set(SocioListSerializer.Meta.fields), set(response.data[0].keys()))
        ex_jugador = next(item for item in response.data if item["socio_id"] == jugador.socio.socio_id)
        self.assertTrue(ex_jugador["es_ex_jugador"])
        self.assertEqual(jugador.jugador_id, ex_jugador["jugador_id"])
        self.assertEqual({"deuda": "0.00", "cuotas_vencidas": 0}, ex_jugador["cuenta"])

    def test_socio_get_list_vista_listado_no_hace_consultas_por_socio(self):
        self.crear_socio_orm()
        with CaptureQueriesContext(connection) as uno:
            self.client.get("/api/padron/socio/?vista=listado", format="json")
        for _ in range(3):
            self.crear_socio_orm()
        self.crear_jugador_orm()
        with CaptureQueriesContext(connection) as varios:
            response = self.client.get("/api/padron/socio/?vista=listado", format="json")
        self.assertEqual(5, len(response.data))
        self.assertEqual(len(uno.captured_queries), len(varios.captured_queries))

    def test_socio_get_list_rechaza_vista_desconocida(self):
        response = self.client.get("/api/padron/socio/?vista=completa", format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_socio_get_list_filtra_por_es_jugador(self):
        solo_socio = self.crear_socio_orm()
        jugador = self.crear_jugador_orm()

        response = self.client.get("/api/padron/socio/?es_jugador=false", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([solo_socio.socio_id], [item["socio_id"] for item in response.data])
        self.assertFalse(response.data[0]["es_jugador"])

        response = self.client.get("/api/padron/socio/?es_jugador=true", format="json")
        self.assertEqual([jugador.socio.socio_id], [item["socio_id"] for item in response.data])
        self.assertTrue(response.data[0]["es_jugador"])

    def test_socio_get_list_incluye_ex_jugadores_entre_socios(self):
        jugador = self.crear_jugador_orm()
        jugador.deactivate()

        response = self.client.get("/api/padron/socio/?es_jugador=false", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([jugador.socio.socio_id], [item["socio_id"] for item in response.data])
        self.assertFalse(response.data[0]["es_jugador"])
        self.assertTrue(response.data[0]["es_ex_jugador"])
        self.assertEqual(jugador.jugador_id, response.data[0]["jugador_id"])

        response = self.client.get("/api/padron/socio/?es_jugador=true", format="json")
        self.assertEqual([], response.data)

    def test_socio_get_list_excluye_jugadores_con_baja_completa(self):
        jugador = self.crear_jugador_orm()
        jugador.socio.deactivate()

        response = self.client.get("/api/padron/socio/?es_jugador=false", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual([], response.data)

        response = self.client.get("/api/padron/socio/?es_jugador=true", format="json")
        self.assertEqual([jugador.socio.socio_id], [item["socio_id"] for item in response.data])

    def test_socio_alta_tras_baja_completa_vuelve_como_ex_jugador(self):
        jugador = self.crear_jugador_orm()
        jugador.socio.deactivate()
        activo = EstadoAdministrativo.objects.get(nombre="Activo")

        response = self.client.patch(
            f"/api/padron/socio/{jugador.socio.socio_id}/", {"estado_administrativo": activo.pk}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        jugador.refresh_from_db()
        self.assertEqual("Inactivo", jugador.estado.nombre)

        response = self.client.get("/api/padron/socio/?es_jugador=false", format="json")
        self.assertEqual([jugador.socio.socio_id], [item["socio_id"] for item in response.data])
        self.assertTrue(response.data[0]["es_ex_jugador"])

    def test_socio_get_list_incluye_socio_inactivo_sin_jugador(self):
        socio = self.crear_socio_orm()
        socio.deactivate()

        response = self.client.get("/api/padron/socio/?es_jugador=false", format="json")
        self.assertEqual([socio.socio_id], [item["socio_id"] for item in response.data])

    def test_socio_get_list_es_jugador_invalido(self):
        response = self.client.get("/api/padron/socio/?es_jugador=quizas", format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_socio_get_detail(self):
        socio = self.crear_socio_orm()
        response = self.client.get(f"/api/padron/socio/{socio.socio_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(socio.persona.nombre, response.data["nombre"])
        self.assertEqual(socio.persona.apellido, response.data["apellido"])
        self.assertEqual(socio.persona.dni, response.data["dni"])
        self.assertNotIn("esquema_vacunacion", response.data)
        self.assertNotIn("nivel_educacion", response.data)

    def test_socio_get_detail_no_existe(self):
        response = self.client.get("/api/padron/socio/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_socio_put(self):
        socio = self.crear_socio_orm()
        payload = {
            "nombre": "Maria",
            "apellido": socio.persona.apellido,
            "dni": socio.persona.dni,
            "telefono": "987654321",
        }
        response = self.client.put(f"/api/padron/socio/{socio.socio_id}/", payload, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Maria", response.data["nombre"])
        self.assertEqual("987654321", response.data["telefono"])

    def test_socio_patch(self):
        socio = self.crear_socio_orm()
        response = self.client.patch(
            f"/api/padron/socio/{socio.socio_id}/", {"telefono": "555555"}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("555555", response.data["telefono"])

    def test_socio_delete_es_baja_logica(self):
        socio = self.crear_socio_orm()
        response = self.client.delete(f"/api/padron/socio/{socio.socio_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Inactivo", response.data["estado_administrativo_nombre"])
        socio.refresh_from_db()
        self.assertEqual("Inactivo", socio.estado_administrativo.nombre)
        self.assertEqual(
            status.HTTP_200_OK,
            self.client.get(f"/api/padron/socio/{socio.socio_id}/", format="json").status_code,
        )

    def test_socio_delete_da_de_baja_su_jugador(self):
        jugador = self.crear_jugador_orm()
        response = self.client.delete(f"/api/padron/socio/{jugador.socio.socio_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        jugador.refresh_from_db()
        self.assertEqual("Inactivo", jugador.estado.nombre)

    def test_socio_patch_inactivo_da_de_baja_su_jugador(self):
        jugador = self.crear_jugador_orm()
        inactivo, _ = EstadoAdministrativo.objects.get_or_create(nombre="Inactivo")
        response = self.client.patch(
            f"/api/padron/socio/{jugador.socio.socio_id}/", {"estado_administrativo": inactivo.pk}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        jugador.refresh_from_db()
        self.assertEqual("Inactivo", jugador.estado.nombre)

    def test_jugador_patch_activo_reactiva_su_socio(self):
        jugador = self.crear_jugador_orm()
        jugador.socio.deactivate()
        activo = EstadoDeportivo.objects.get(nombre="Activo")
        response = self.client.patch(
            f"/api/padron/jugador/{jugador.jugador_id}/", {"estado": activo.pk}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        jugador.socio.refresh_from_db()
        self.assertEqual("Activo", jugador.socio.estado_administrativo.nombre)

    def test_jugador_post_con_socio_inactivo_lo_reactiva(self):
        socio = self.crear_socio_menor_orm()
        socio.deactivate()
        response = self.client.post("/api/padron/jugador/", {
            "socio": socio.socio_id, **self.datos_jugador(self.crear_categoria_orm().pk),
        }, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        socio.refresh_from_db()
        self.assertEqual("Activo", socio.estado_administrativo.nombre)

    def test_socio_post_asigna_activo_numero_y_fecha(self):
        inactivo = EstadoAdministrativo.objects.create(nombre="Inactivo")
        self.crear_socio_orm(numero_socio=41)
        response = self.create_socio({
            **self.datos_alta_persona(dni="32111222"),
            "estado_administrativo": inactivo.pk,
            "numero_socio": 1,
            "fecha_alta": "2000-01-01",
        })
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Activo", response.data["estado_administrativo_nombre"])
        self.assertEqual(42, response.data["numero_socio"])
        self.assertEqual(date.today().isoformat(), response.data["fecha_alta"])

    def test_socio_numero_se_reintenta_si_esta_ocupado(self):
        self.crear_socio_orm(numero_socio=5)
        socio = Socio(persona=self.crear_persona_orm())
        real_aggregate = Socio.objects.aggregate
        calls = []

        def stale_aggregate(*args, **kwargs):
            # Simula otra alta concurrente: el primer cálculo ve un máximo desactualizado
            calls.append(1)
            return {"max_number": 4} if len(calls) == 1 else real_aggregate(*args, **kwargs)

        with patch.object(Socio.objects, "aggregate", side_effect=stale_aggregate):
            socio.save()
        self.assertEqual(6, socio.numero_socio)

    def test_jugador_post_nuevo_socio_de_socio_existente_lo_reutiliza(self):
        socio = self.crear_socio_menor_orm(dni="34555666")
        response = self.client.post("/api/padron/jugador/", {
            "nuevo_socio": self.datos_alta_persona(dni="34555666", fecha_nacimiento="2015-03-01"),
            **self.datos_jugador(self.crear_categoria_orm().pk),
        }, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(socio.socio_id, response.data["socio"]["socio_id"])
        self.assertEqual(1, Socio.objects.filter(persona__dni="34555666").count())

    def test_socio_patch_sin_email_no_lo_borra(self):
        socio = self.crear_socio_orm(persona=self.crear_persona_orm(email="socio@example.com"))
        response = self.client.patch(
            f"/api/padron/socio/{socio.socio_id}/", {"telefono": "555555"}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("socio@example.com", response.data["email"])

    def test_socio_patch_reactiva(self):
        socio = self.crear_socio_orm()
        socio.deactivate()
        activo = EstadoAdministrativo.objects.get(nombre="Activo")
        response = self.client.patch(
            f"/api/padron/socio/{socio.socio_id}/", {"estado_administrativo": activo.pk}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Activo", response.data["estado_administrativo_nombre"])

    def test_socio_con_domicilio_existente_no_duplica_domicilio(self):
        persona = self.crear_persona_orm(dni="33222111")
        self.client.patch(f"/api/padron/persona/{persona.pk}/", {
            "domicilio_calle": "Calle 1", "domicilio_numero": "10", "domicilio_localidad": self.localidad.pk,
        }, format="json")
        persona.refresh_from_db()
        domicilio_id = persona.domicilio_id
        response = self.create_socio(self.datos_alta_persona(dni="33222111", domicilio_calle="Calle 2"))
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        persona.refresh_from_db()
        self.assertEqual(domicilio_id, persona.domicilio_id)
        self.assertEqual("Calle 2", persona.domicilio.calle)

    def test_localidad_post_crea_y_reutiliza_existente(self):
        response = self.client.post("/api/padron/localidad/", {"nombre": "  Magdalena "}, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Magdalena", response.data["nombre"])
        repetida = self.client.post("/api/padron/localidad/", {"nombre": "magdalena"}, format="json")
        self.assertEqual(response.data["localidad_id"], repetida.data["localidad_id"])
        self.assertEqual(1, Localidad.objects.filter(nombre__iexact="magdalena").count())

    def test_localidad_post_sin_nombre(self):
        response = self.client.post("/api/padron/localidad/", {"nombre": "   "}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_barrio_get_filtra_por_localidad(self):
        otra_localidad = Localidad.objects.create(nombre="Berisso Test")
        Barrio.objects.create(nombre="Tolosa", localidad=self.localidad)
        Barrio.objects.create(nombre="Villa Zula", localidad=otra_localidad)
        response = self.client.get(f"/api/padron/barrio/?localidad={self.localidad.pk}")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(["Tolosa"], [barrio["nombre"] for barrio in response.data])

    def test_barrio_post_crea_y_reutiliza_existente(self):
        response = self.client.post("/api/padron/barrio/", {"nombre": "  Los   Ombues ", "localidad": self.localidad.pk}, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Los Ombues", response.data["nombre"])
        repetido = self.client.post("/api/padron/barrio/", {"nombre": "los ombues", "localidad": self.localidad.pk}, format="json")
        self.assertEqual(response.data["barrio_id"], repetido.data["barrio_id"])
        self.assertEqual(1, Barrio.objects.filter(localidad=self.localidad).count())

    def test_socio_post_con_barrio(self):
        barrio = Barrio.objects.create(nombre="Tolosa", localidad=self.localidad)
        response = self.create_socio(self.datos_alta_persona(domicilio_barrio=barrio.pk))
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(barrio.pk, response.data["domicilio_barrio"])
        self.assertEqual("Tolosa", response.data["domicilio_barrio_nombre"])

    def test_socio_post_barrio_de_otra_localidad(self):
        barrio = Barrio.objects.create(nombre="Villa Zula", localidad=Localidad.objects.create(nombre="Berisso Test"))
        response = self.create_socio(self.datos_alta_persona(domicilio_barrio=barrio.pk))
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("domicilio_barrio", response.data)

    def test_persona_patch_quita_barrio(self):
        barrio = Barrio.objects.create(nombre="Tolosa", localidad=self.localidad)
        persona_id = self.create_persona(self.datos_alta_persona(domicilio_barrio=barrio.pk)).data["persona_id"]
        response = self.client.patch(f"/api/padron/persona/{persona_id}/", {"domicilio_barrio": ""}, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertIsNone(Persona.objects.get(pk=persona_id).domicilio.barrio)

    def test_socio_delete_no_existe(self):
        response = self.client.delete("/api/padron/socio/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    # ==================================================================
    # CATEGORIA
    # ==================================================================
    def test_categoria_post(self):
        response = self.create_categoria()
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)
        self.assertEqual(self.categoria_data["nombre"], response.data["nombre"])
        self.assertEqual(self.categoria_data["anio_vigente"], response.data["anio_vigente"])
        self.assertEqual(self.categoria_data["edad_maxima"], response.data["edad_maxima"])
        self.assertEqual(self.categoria_data["genero"], response.data["genero"])
        self.assertIn("categoria_id", response.data)

    def test_categoria_post_campo_faltante(self):
        response = self.create_categoria({})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("nombre", response.data)
        self.assertIn("anio_vigente", response.data)
        self.assertIn("edad_maxima", response.data)
        self.assertIn("genero", response.data)

    def test_categoria_post_genero_invalido(self):
        data = {**self.categoria_data, "genero": "X"}
        response = self.create_categoria(data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("genero", response.data)

    def test_categoria_post_edad_negativa(self):
        data = {**self.categoria_data, "edad_maxima": -1}
        response = self.create_categoria(data)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("edad_maxima", response.data)

    def test_categoria_post_duplicada(self):
        self.crear_categoria_orm()
        response = self.create_categoria()
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_categoria_post_mismo_nombre_distinto_genero(self):
        self.crear_categoria_orm()
        data = {**self.categoria_data, "genero": "F"}
        response = self.create_categoria(data)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code)

    def test_categoria_get_list(self):
        self.crear_categoria_orm()
        response = self.client.get("/api/padron/categoria/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertGreaterEqual(len(response.data), 1)

    def test_categoria_get_detail(self):
        categoria = self.crear_categoria_orm()
        response = self.client.get(f"/api/padron/categoria/{categoria.categoria_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(categoria.nombre, response.data["nombre"])

    def test_categoria_get_detail_no_existe(self):
        response = self.client.get("/api/padron/categoria/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_categoria_put(self):
        categoria = self.crear_categoria_orm()
        payload = {"nombre": "Superior"}
        response = self.client.put(f"/api/padron/categoria/{categoria.categoria_id}/", payload, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Superior", response.data["nombre"])

    def test_categoria_delete(self):
        categoria = self.crear_categoria_orm()
        response = self.client.delete(f"/api/padron/categoria/{categoria.categoria_id}/", format="json")
        self.assertEqual(status.HTTP_204_NO_CONTENT, response.status_code)
        self.assertEqual(
            status.HTTP_404_NOT_FOUND,
            self.client.get(f"/api/padron/categoria/{categoria.categoria_id}/", format="json").status_code,
        )

    def test_categoria_delete_no_existe(self):
        response = self.client.delete("/api/padron/categoria/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_categoria_no_se_puede_borrar_si_tiene_jugadores(self):
        jugador = self.crear_jugador_orm()
        response = self.client.delete(f"/api/padron/categoria/{jugador.categoria_id}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("1 jugador asignado", response.data["detail"])
        self.assertIn(str(jugador.socio.persona), response.data["detail"])
        self.assertTrue(Categoria.objects.filter(pk=jugador.categoria_id).exists())

    def test_categoria_no_se_puede_borrar_si_es_secundaria_de_un_jugador(self):
        jugador = self.crear_jugador_orm()
        secundaria = self.crear_categoria_orm(nombre="Secundaria")
        jugador.categoria_secundaria = secundaria
        jugador.save()
        response = self.client.delete(f"/api/padron/categoria/{secundaria.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("1 jugador asignado", response.data["detail"])
        self.assertTrue(Categoria.objects.filter(pk=secundaria.pk).exists())

    # ==================================================================
    # JUGADOR
    # ==================================================================
    def test_jugador_post(self):
        socio = self.crear_socio_menor_orm()
        categoria = self.crear_categoria_orm()
        response = self.create_jugador(socio.socio_id, categoria.categoria_id)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(socio.socio_id, response.data["socio"]["socio_id"])
        self.assertEqual(categoria.categoria_id, response.data["categoria"]["categoria_id"])
        self.assertEqual("Activo", response.data["estado"]["nombre"])
        self.assertIsNone(response.data["categoria_secundaria"])
        self.assertEqual(1, len(response.data["vinculos_familiares"]))

    def test_jugador_post_ignora_estado_enviado(self):
        inactivo = EstadoDeportivo.objects.create(nombre="Inactivo")
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, self.crear_categoria_orm().pk, estado=inactivo.pk
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Activo", response.data["estado"]["nombre"])

    def test_jugador_post_campos_obligatorios(self):
        socio = self.crear_socio_menor_orm()
        response = self.client.post("/api/padron/jugador/", {"socio": socio.socio_id}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        for campo in ("categoria", "obra_social", "tallaIndumentaria"):
            self.assertIn(campo, response.data)

    def test_jugador_post_talle_invalido(self):
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, self.crear_categoria_orm().pk, tallaIndumentaria="XXXL"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("tallaIndumentaria", response.data)

    def test_jugador_post_sin_vinculo_familiar(self):
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, self.crear_categoria_orm().pk, vinculos_familiares=[]
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("vinculos_familiares", response.data)

    def test_jugador_post_menor_sin_responsable_legal(self):
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, self.crear_categoria_orm().pk,
            vinculos_familiares=[self.contacto_payload(responsable_legal=False)],
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("responsable legal", str(response.data["vinculos_familiares"]))

    def test_jugador_post_mayor_sin_responsable_legal(self):
        socio = self.crear_socio_orm(persona=self.crear_persona_orm(fecha_nacimiento=date(1990, 1, 1)))
        categoria = self.crear_categoria_orm(nombre="Primera", edad_maxima=99)
        response = self.create_jugador(
            socio.socio_id, categoria.pk, vinculos_familiares=[self.contacto_payload(responsable_legal=False)]
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)

    def test_jugador_guarda_esquema_vacunacion_y_nivel_educacion(self):
        socio = self.crear_socio_menor_orm()
        categoria = self.crear_categoria_orm()
        response = self.create_jugador(
            socio.socio_id,
            categoria.pk,
            esquema_vacunacion=True,
            nivel_educacion="secundario_incompleto",
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        jugador = Jugador.objects.get(pk=response.data["jugador_id"])
        self.assertTrue(jugador.esquema_vacunacion)
        self.assertEqual("secundario_incompleto", jugador.nivel_educacion)
        self.assertTrue(response.data["esquema_vacunacion"])
        self.assertEqual("secundario_incompleto", response.data["nivel_educacion"])
        self.assertNotIn("esquema_vacunacion", response.data["socio"])
        self.assertNotIn("nivel_educacion", response.data["socio"])

        response = self.client.patch(
            f"/api/padron/jugador/{jugador.jugador_id}/",
            {"esquema_vacunacion": None, "nivel_educacion": None},
            format="json",
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        jugador.refresh_from_db()
        self.assertIsNone(jugador.esquema_vacunacion)
        self.assertIsNone(jugador.nivel_educacion)
        self.assertIsNone(response.data["esquema_vacunacion"])
        self.assertIsNone(response.data["nivel_educacion"])

        response = self.client.patch(
            f"/api/padron/jugador/{jugador.jugador_id}/",
            {"nivel_educacion": "nivel_invalido"},
            format="json",
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_jugador_post_edad_supera_categoria(self):
        socio = self.crear_socio_orm(persona=self.crear_persona_orm(fecha_nacimiento=date(2012, 3, 1)))
        response = self.create_jugador(socio.socio_id, self.crear_categoria_orm().pk)  # 14 años, tope 12
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("categoria", response.data)

    def test_jugador_post_mas_chico_que_la_categoria_es_valido(self):
        socio = self.crear_socio_orm(persona=self.crear_persona_orm(fecha_nacimiento=date(2018, 3, 1)))
        response = self.create_jugador(socio.socio_id, self.crear_categoria_orm().pk)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)

    def test_jugador_post_socio_sin_fecha_nacimiento(self):
        response = self.create_jugador(self.crear_socio_orm().socio_id, self.crear_categoria_orm().pk)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("fecha_nacimiento", response.data)

    def test_jugador_post_categoria_secundaria(self):
        principal = self.crear_categoria_orm()
        secundaria = self.crear_categoria_orm(nombre="Superior", edad_maxima=14)
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, principal.pk, categoria_secundaria=secundaria.pk
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(secundaria.pk, response.data["categoria_secundaria"]["categoria_id"])

    def test_jugador_post_categoria_secundaria_igual_a_principal(self):
        principal = self.crear_categoria_orm()
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, principal.pk, categoria_secundaria=principal.pk
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("categoria_secundaria", response.data)

    def test_jugador_post_nuevo_socio_directo(self):
        categoria = self.crear_categoria_orm()
        nuevo_socio_payload = {
            "nombre": "Mariano",
            "apellido": "Lopez",
            "dni": "99887766",
            "telefono": "221987654",
            "email": "mariano@example.com",
            "fecha_nacimiento": "2015-03-01",
            "genero": self.genero.pk,
            "domicilio_calle": "Calle 50",
            "domicilio_numero": "100",
            "domicilio_localidad": self.localidad.pk,
        }
        payload = {"nuevo_socio": nuevo_socio_payload, **self.datos_jugador(categoria.categoria_id)}
        response = self.client.post("/api/padron/jugador/", payload, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Mariano", response.data["socio"]["nombre"])
        self.assertEqual("99887766", response.data["socio"]["dni"])
        self.assertTrue(Socio.objects.filter(persona__dni="99887766").exists())
        self.assertTrue(Jugador.objects.filter(socio__persona__dni="99887766").exists())

    def test_jugador_post_con_ligas(self):
        categoria = self.crear_categoria_orm()
        socio = self.crear_socio_menor_orm()
        primera, segunda = Liga.objects.create(nombre="Liga Platense", abreviatura="LP"), Liga.objects.create(nombre="Liga Amateur", abreviatura="LA")
        payload = {"socio": socio.socio_id, **self.datos_jugador(categoria.categoria_id), "ligas": [primera.pk, segunda.pk]}
        response = self.client.post("/api/padron/jugador/", payload, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        jugador = Jugador.objects.get(socio=socio)
        self.assertEqual({primera.pk, segunda.pk}, set(jugador.ligas.values_list("pk", flat=True)))

        response = self.client.patch(f"/api/padron/jugador/{jugador.jugador_id}/", {"ligas": [segunda.pk]}, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertEqual([{"liga_id": segunda.pk, "nombre": "Liga Amateur", "abreviatura": "LA"}], response.data["ligas"])

        response = self.client.patch(f"/api/padron/jugador/{jugador.jugador_id}/", {"ligas": []}, format="json")
        self.assertEqual([], response.data["ligas"])

    def test_liga_crud_bloquea_eliminar_en_uso_y_registra_historial(self):
        response = self.client.post("/api/padron/liga/", {"nombre": "  Liga   Platense ", "abreviatura": " lp "})
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(("Liga Platense", "LP"), (response.data["nombre"], response.data["abreviatura"]))
        liga_id = response.data["liga_id"]

        response = self.client.post("/api/padron/liga/", {"nombre": "liga platense", "abreviatura": "lp"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("nombre", response.data)
        self.assertIn("abreviatura", response.data)
        self.assertIn("abreviatura", self.client.post("/api/padron/liga/", {"nombre": "Otra liga"}).data)

        response = self.client.patch(f"/api/padron/liga/{liga_id}/", {"nombre": "Liga Platense de Fútbol"})
        self.assertEqual("Liga Platense de Fútbol", response.data["nombre"])

        jugador = self.crear_jugador_orm()
        jugador.ligas.add(liga_id)
        response = self.client.delete(f"/api/padron/liga/{liga_id}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertTrue(Liga.objects.filter(pk=liga_id).exists())

        jugador.ligas.clear()
        self.assertEqual(status.HTTP_204_NO_CONTENT, self.client.delete(f"/api/padron/liga/{liga_id}/").status_code)
        self.assertEqual(3, configuration_events().filter(detalle__seccion="Personas", cambios__0__campo__startswith="Liga").count())

    def test_liga_cuenta_activos_y_baja_parcial_y_lista_todos(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        activo = self.crear_jugador_orm()
        parcial = self.crear_jugador_orm(categoria=activo.categoria)
        completa = self.crear_jugador_orm(categoria=activo.categoria)
        for jugador in (activo, parcial, completa):
            jugador.ligas.add(liga)
        parcial.deactivate()
        completa.socio.deactivate()

        response = self.client.get("/api/padron/liga/")
        self.assertEqual([(liga.pk, 2, True)], [(row["liga_id"], row["cantidad_jugadores"], row["en_uso"]) for row in response.data])

        response = self.client.get("/api/padron/jugador/", {"liga": liga.pk, "vista": "listado"})
        self.assertEqual(
            {(activo.pk, None), (parcial.pk, "parcial"), (completa.pk, "completa")},
            {(row["jugador_id"], row["tipo_baja"]) for row in response.data},
        )

    def test_jugador_post_socio_inexistente(self):
        categoria = self.crear_categoria_orm()
        response = self.create_jugador(9999, categoria.categoria_id)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_jugador_post_categoria_inexistente(self):
        socio = self.crear_socio_menor_orm()
        response = self.create_jugador(socio.socio_id, 9999)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_jugador_get_list(self):
        self.crear_jugador_orm()
        response = self.client.get("/api/padron/jugador/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertGreaterEqual(len(response.data), 1)

    def test_jugador_get_list_vista_listado_devuelve_solo_campos_de_la_tabla(self):
        jugador = self.crear_jugador_orm()

        response = self.client.get("/api/padron/jugador/?vista=listado", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        item = response.data[0]
        self.assertEqual(set(JugadorTableSerializer.Meta.fields), set(item.keys()))
        self.assertEqual(set(JugadorSocioSerializer.Meta.fields), set(item["socio"].keys()))
        self.assertEqual({"categoria_id", "nombre", "genero"}, set(item["categoria"].keys()))
        self.assertEqual(jugador.socio.socio_id, item["socio"]["socio_id"])
        self.assertIsNone(item["categoria_secundaria"])
        self.assertEqual([], item["ligas"])
        self.assertEqual({"deuda": "0.00", "cuotas_vencidas": 0}, item["socio"]["cuenta"])
        self.assertEqual({"estado", "vencidos", "faltantes", "por_vencer"}, set(item["documentacion"].keys()))

    def test_jugador_get_list_vista_listado_filtra_por_categoria(self):
        jugador = self.crear_jugador_orm()
        otra = self.crear_categoria_orm(nombre="Otra")

        response = self.client.get(f"/api/padron/jugador/?vista=listado&categoria={jugador.categoria_id}", format="json")
        self.assertEqual([jugador.jugador_id], [item["jugador_id"] for item in response.data])
        response = self.client.get(f"/api/padron/jugador/?vista=listado&categoria={otra.categoria_id}", format="json")
        self.assertEqual([], response.data)

    def test_jugador_get_list_vista_listado_devuelve_las_ligas_abreviadas(self):
        jugador = self.crear_jugador_orm()
        jugador.ligas.add(Liga.objects.create(nombre="Liga Platense", abreviatura="LP"))

        response = self.client.get(f"/api/padron/jugador/?vista=listado&categoria={jugador.categoria_id}", format="json")
        self.assertEqual([{"liga_id": jugador.ligas.get().pk, "nombre": "Liga Platense", "abreviatura": "LP"}], response.data[0]["ligas"])

    def test_jugador_get_list_vista_listado_no_hace_consultas_por_jugador(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.crear_jugador_orm().ligas.add(liga)
        with CaptureQueriesContext(connection) as uno:
            self.client.get("/api/padron/jugador/?vista=listado", format="json")
        for index in range(3):
            self.crear_jugador_orm(categoria=self.crear_categoria_orm(nombre=f"Categoría {index}")).ligas.add(liga)
        with CaptureQueriesContext(connection) as varios:
            response = self.client.get("/api/padron/jugador/?vista=listado", format="json")
        self.assertEqual(4, len(response.data))
        self.assertEqual(len(uno.captured_queries), len(varios.captured_queries))

    def test_jugador_get_list_rechaza_vista_desconocida(self):
        response = self.client.get("/api/padron/jugador/?vista=completa", format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_jugador_get_detail(self):
        jugador = self.crear_jugador_orm()
        response = self.client.get(f"/api/padron/jugador/{jugador.jugador_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(SocioSerializer(jugador.socio).data, response.data["socio"])

    def test_jugador_get_detail_no_existe(self):
        response = self.client.get("/api/padron/jugador/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_jugador_put(self):
        jugador = self.crear_jugador_orm()
        otra_categoria = self.crear_categoria_orm(nombre="Superior")
        payload = {"socio": jugador.socio.socio_id, **self.datos_jugador(otra_categoria.categoria_id)}
        response = self.client.put(f"/api/padron/jugador/{jugador.jugador_id}/", payload, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertEqual(otra_categoria.categoria_id, response.data["categoria"]["categoria_id"])

    def test_jugador_patch_sin_contactos_conserva_los_existentes(self):
        jugador = self.crear_jugador_orm()
        response = self.client.patch(
            f"/api/padron/jugador/{jugador.jugador_id}/", {"obra_social": "IOMA"}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertEqual(1, jugador.vinculos_familiares.count())

    def test_jugador_patch_edita_un_vinculo_existente(self):
        jugador = self.crear_jugador_orm()
        contacto = jugador.vinculos_familiares.get()
        payload = self.contacto_payload(dni=contacto.persona.dni)
        payload["persona"]["telefono"] = "2214854719"
        payload["relacion"] = "Tutor"
        response = self.client.patch(f"/api/padron/jugador/{jugador.jugador_id}/", {
            "vinculos_familiares": [{"vinculo_familiar_id": contacto.pk, **payload}],
        }, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        contacto.refresh_from_db()
        self.assertEqual(1, jugador.vinculos_familiares.count())
        self.assertEqual("Tutor", contacto.relacion)
        self.assertEqual("2214854719", contacto.persona.telefono)

    def test_jugador_patch_categoria_que_no_corresponde(self):
        jugador = self.crear_jugador_orm()
        chica = self.crear_categoria_orm(nombre="Chica", edad_maxima=9)
        response = self.client.patch(
            f"/api/padron/jugador/{jugador.jugador_id}/", {"categoria": chica.pk}, format="json"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("categoria", response.data)

    def test_jugador_patch_quitar_responsable_legal_de_menor(self):
        jugador = self.crear_jugador_orm()
        contacto = jugador.vinculos_familiares.get()
        response = self.client.patch(f"/api/padron/jugador/{jugador.jugador_id}/", {
            "vinculos_familiares": [{
                "vinculo_familiar_id": contacto.pk,
                **self.contacto_payload(dni=contacto.persona.dni, responsable_legal=False),
            }],
        }, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("vinculos_familiares", response.data)

    def test_contacto_no_se_puede_borrar_si_es_el_unico(self):
        jugador = self.crear_jugador_orm()
        contacto = jugador.vinculos_familiares.get()
        response = self.client.delete(f"/api/padron/vinculo-familiar/{contacto.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertTrue(VinculoFamiliar.objects.filter(pk=contacto.pk).exists())

    def remitente_payload(self, dni, remitente, vinculo=None):
        payload = {**self.contacto_payload(dni=dni), "remitente_notificaciones": remitente}
        return {"vinculo_familiar_id": vinculo.pk, **payload} if vinculo else payload

    def test_jugador_post_rechaza_dos_remitentes_de_notificaciones(self):
        response = self.create_jugador(
            self.crear_socio_menor_orm().socio_id, self.crear_categoria_orm().pk,
            vinculos_familiares=[self.remitente_payload("20111222", True), self.remitente_payload("20111333", True)],
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("remitente", str(response.data["vinculos_familiares"]))

    def test_jugador_patch_pasa_el_remitente_a_otro_familiar(self):
        jugador = self.crear_jugador_orm()
        actual = jugador.vinculos_familiares.get()
        actual.remitente_notificaciones = True
        actual.save()

        response = self.client.patch(f"/api/padron/jugador/{jugador.jugador_id}/", {
            "vinculos_familiares": [
                self.remitente_payload("20111333", True),
                self.remitente_payload(actual.persona.dni, False, actual),
            ],
        }, format="json")

        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        remitentes = list(jugador.vinculos_familiares.filter(remitente_notificaciones=True).values_list("persona__dni", flat=True))
        self.assertEqual(remitentes, ["20111333"])

    def test_nuevo_contacto_remitente_reemplaza_al_anterior(self):
        jugador = self.crear_jugador_orm()
        actual = jugador.vinculos_familiares.get()
        actual.remitente_notificaciones = True
        actual.save()

        response = self.client.post("/api/padron/vinculo-familiar/", {
            **self.remitente_payload("20111444", True), "jugador": jugador.jugador_id,
        }, format="json")

        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        actual.refresh_from_db()
        self.assertFalse(actual.remitente_notificaciones)
        self.assertTrue(jugador.vinculos_familiares.get(persona__dni="20111444").remitente_notificaciones)

    def test_contacto_no_puede_dejar_menor_sin_responsable_legal(self):
        jugador = self.crear_jugador_orm()
        contacto = jugador.vinculos_familiares.get()
        response = self.client.patch(
            f"/api/padron/vinculo-familiar/{contacto.pk}/", {"responsable_legal": False}, format="json"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("responsable_legal", response.data)

    def test_jugador_patch_with_nuevo_socio(self):
        jugador = self.crear_jugador_orm()
        payload = {
            "socio": jugador.socio.socio_id,
            "nuevo_socio": {
                "nombre": "Juan Actualizado",
                "apellido": jugador.socio.persona.apellido,
                "dni": jugador.socio.persona.dni,
                "telefono": "9999999",
                "email": "juan.actualizado@example.com",
            },
            "obra_social": "SWISS MEDICAL",
        }
        response = self.client.patch(f"/api/padron/jugador/{jugador.jugador_id}/", payload, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Juan Actualizado", response.data["socio"]["nombre"])
        self.assertEqual("SWISS MEDICAL", response.data["obra_social"])

    def test_jugador_delete_es_baja_logica(self):
        jugador = self.crear_jugador_orm()
        response = self.client.delete(f"/api/padron/jugador/{jugador.jugador_id}/?cobro_social_desde=siguiente", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Inactivo", response.data["estado"]["nombre"])
        self.assertEqual("parcial", response.data["tipo_baja"])
        jugador.refresh_from_db()
        self.assertEqual("Inactivo", jugador.estado.nombre)
        self.assertEqual("Activo", jugador.socio.estado_administrativo.nombre)

    def test_jugador_delete_completa_da_de_baja_su_socio(self):
        jugador = self.crear_jugador_orm()
        response = self.client.delete(f"/api/padron/jugador/{jugador.jugador_id}/?completa=true", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Inactivo", response.data["estado"]["nombre"])
        self.assertEqual("completa", response.data["tipo_baja"])
        jugador.refresh_from_db()
        self.assertEqual("Inactivo", jugador.estado.nombre)
        self.assertEqual("Inactivo", jugador.socio.estado_administrativo.nombre)

    def test_jugador_get_list_informa_tipo_baja(self):
        activo = self.crear_jugador_orm()
        response = self.client.get("/api/padron/jugador/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIsNone(response.data[0]["tipo_baja"])

        activo.deactivate()
        response = self.client.get("/api/padron/jugador/", format="json")
        self.assertEqual("parcial", response.data[0]["tipo_baja"])

        activo.socio.deactivate()
        response = self.client.get("/api/padron/jugador/", format="json")
        self.assertEqual("completa", response.data[0]["tipo_baja"])

    def test_jugador_delete_no_existe(self):
        response = self.client.delete("/api/padron/jugador/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    # ==================================================================
    # DOCENTE
    # ==================================================================
    def test_docente_post(self):
        persona = self.crear_persona_orm()
        categoria = self.crear_categoria_orm()
        response = self.create_docente(
            persona.persona_id, [{"cargo": self.cargo().pk, "categorias": [categoria.pk]}]
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(1, response.data["legajo"])
        self.assertEqual(date.today().isoformat(), response.data["fecha_ingreso"])
        self.assertEqual("Activo", response.data["estado_nombre"])
        self.assertEqual(1, len(response.data["asignaciones"]))
        self.assertEqual("Director técnico o formador", response.data["asignaciones"][0]["cargo_nombre"])
        self.assertEqual(categoria.pk, response.data["asignaciones"][0]["categorias"][0]["categoria_id"])

    def test_docente_post_varios_cargos_con_categorias(self):
        primera = self.crear_categoria_orm(nombre="Primera", edad_maxima=99)
        tercera = self.crear_categoria_orm(nombre="Tercera", edad_maxima=20)
        reserva = self.crear_categoria_orm(nombre="Reserva", edad_maxima=23)
        octava = self.crear_categoria_orm(nombre="Octava", edad_maxima=14)
        dt, ayudante = self.cargo(), self.cargo("Ayudante técnico")
        response = self.create_docente(self.crear_persona_orm().pk, [
            {"cargo": dt.pk, "categorias": [primera.pk, tercera.pk]},
            {"cargo": ayudante.pk, "categorias": [reserva.pk, octava.pk]},
        ])
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        asignaciones = {a["cargo_nombre"]: sorted(c["nombre"] for c in a["categorias"]) for a in response.data["asignaciones"]}
        self.assertEqual({
            "Director técnico o formador": ["Primera", "Tercera"],
            "Ayudante técnico": ["Octava", "Reserva"],
        }, asignaciones)
        self.assertEqual(4, DocenteCategoria.objects.filter(docente_id=response.data["docente_id"]).count())

    def test_docente_post_legajo_automatico_ignora_el_enviado(self):
        self.crear_docente_orm(legajo=41)
        response = self.create_docente(self.crear_persona_orm(dni="22333444").pk, legajo=1, fecha_ingreso="2000-01-01")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(42, response.data["legajo"])
        self.assertEqual(date.today().isoformat(), response.data["fecha_ingreso"])

    def test_docente_post_ignora_estado_enviado(self):
        inactivo = EstadoAdministrativo.objects.get(nombre="Inactivo")
        response = self.create_docente(self.crear_persona_orm().pk, estado=inactivo.pk)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Activo", response.data["estado_nombre"])

    def test_docente_post_sin_cargos(self):
        response = self.create_docente(self.crear_persona_orm().pk, asignaciones=[])
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_post_cargo_sin_categorias(self):
        response = self.create_docente(self.crear_persona_orm().pk, [{"cargo": self.cargo().pk, "categorias": []}])
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_post_cargo_repetido(self):
        categoria, otra = self.crear_categoria_orm(), self.crear_categoria_orm(nombre="Otra")
        response = self.create_docente(self.crear_persona_orm().pk, [
            {"cargo": self.cargo().pk, "categorias": [categoria.pk]},
            {"cargo": self.cargo().pk, "categorias": [otra.pk]},
        ])
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_post_categoria_en_dos_cargos(self):
        categoria = self.crear_categoria_orm()
        response = self.create_docente(self.crear_persona_orm().pk, [
            {"cargo": self.cargo().pk, "categorias": [categoria.pk]},
            {"cargo": self.cargo("Ayudante técnico").pk, "categorias": [categoria.pk]},
        ])
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_post_persona_ya_es_docente(self):
        docente = self.crear_docente_orm()
        response = self.create_docente(docente.persona.pk)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertEqual(str(docente.pk), response.data["persona_existente"]["docente_id"])

    def test_docente_estado_independiente_del_socio(self):
        socio = self.crear_socio_orm()
        socio.deactivate()
        response = self.create_docente(socio.persona.pk)
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Activo", response.data["estado_nombre"])
        socio.refresh_from_db()
        self.assertEqual("Inactivo", socio.estado_administrativo.nombre)

    def test_cargo_docente_list(self):
        response = self.client.get("/api/padron/cargo-docente/")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(4, len(response.data))

    def test_docente_post_persona_inexistente(self):
        response = self.create_docente(9999)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_docente_get_list(self):
        self.crear_docente_orm()
        response = self.client.get("/api/padron/docente/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertGreaterEqual(len(response.data), 1)

    def test_docente_get_list_vista_listado_devuelve_campos_y_asignaciones(self):
        docente = self.crear_docente_orm()
        asignacion = docente.categorias_docente.get()

        response = self.client.get("/api/padron/docente/?vista=listado", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        item = response.data[0]
        self.assertEqual({*DocenteTableSerializer.Meta.fields, "asignaciones"}, set(item.keys()))
        self.assertEqual(set(PersonaSummarySerializer.Meta.fields), set(item["persona_detalle"].keys()))
        self.assertEqual({"estado", "vencidos", "faltantes", "por_vencer"}, set(item["documentacion"].keys()))
        self.assertEqual(
            [{
                "cargo": asignacion.cargo_id,
                "cargo_nombre": asignacion.cargo.nombre,
                "categorias": [{
                    "categoria_id": asignacion.categoria_id,
                    "nombre": asignacion.categoria.nombre,
                    "genero": asignacion.categoria.genero,
                }],
            }],
            item["asignaciones"],
        )

    def test_docente_get_list_vista_listado_no_hace_consultas_por_docente(self):
        self.crear_docente_orm()
        with CaptureQueriesContext(connection) as uno:
            self.client.get("/api/padron/docente/?vista=listado", format="json")
        for _ in range(3):
            self.crear_docente_orm()
        with CaptureQueriesContext(connection) as varios:
            response = self.client.get("/api/padron/docente/?vista=listado", format="json")
        self.assertEqual(4, len(response.data))
        self.assertEqual(len(uno.captured_queries), len(varios.captured_queries))

    def test_docente_get_list_rechaza_vista_desconocida(self):
        response = self.client.get("/api/padron/docente/?vista=completa", format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_docente_get_detail(self):
        docente = self.crear_docente_orm()
        response = self.client.get(f"/api/padron/docente/{docente.docente_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(docente.legajo, response.data["legajo"])

    def test_docente_get_detail_no_existe(self):
        response = self.client.get("/api/padron/docente/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_docente_patch_no_cambia_legajo(self):
        docente = self.crear_docente_orm()
        response = self.client.patch(
            f"/api/padron/docente/{docente.docente_id}/", {"legajo": 3003}, format="json"
        )
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual(docente.legajo, response.data["legajo"])

    def test_docente_patch_reemplaza_asignaciones(self):
        response = self.create_docente(self.crear_persona_orm().pk)
        docente_id = response.data["docente_id"]
        nueva = self.crear_categoria_orm(nombre="Nueva")
        response = self.client.patch(f"/api/padron/docente/{docente_id}/", {
            "asignaciones": [{"cargo": self.cargo("Entrenador de arqueros").pk, "categorias": [nueva.pk]}],
        }, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertEqual(1, len(response.data["asignaciones"]))
        self.assertEqual("Entrenador de arqueros", response.data["asignaciones"][0]["cargo_nombre"])
        self.assertEqual(1, DocenteCategoria.objects.filter(docente_id=docente_id).count())

    def test_docente_patch_no_puede_quedar_sin_cargos(self):
        response = self.create_docente(self.crear_persona_orm().pk)
        response = self.client.patch(
            f"/api/padron/docente/{response.data['docente_id']}/", {"asignaciones": []}, format="json"
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_docente_patch_reactiva(self):
        docente = self.crear_docente_orm()
        docente.deactivate()
        activo = EstadoAdministrativo.objects.get(nombre="Activo")
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": activo.pk}, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Activo", response.data["estado_nombre"])

    def test_docente_delete_es_baja_logica(self):
        docente = self.crear_docente_orm()
        response = self.client.delete(f"/api/padron/docente/{docente.docente_id}/", format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("Inactivo", response.data["estado_nombre"])
        self.assertTrue(Docente.objects.filter(pk=docente.pk).exists())

    def test_la_baja_y_la_reactivacion_del_docente_quedan_en_auditoria(self):
        docente = self.crear_docente_orm()
        activo = EstadoAdministrativo.objects.get(nombre="Activo")

        self.client.delete(f"/api/padron/docente/{docente.pk}/", format="json")
        self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": activo.pk}, format="json")
        self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": activo.pk}, format="json")

        eventos = EventoAuditoria.objects.filter(entidad_tipo="Docente", entidad_id=docente.pk).order_by("fecha")
        self.assertEqual(
            [(evento.accion, evento.usuario, evento.entidad_etiqueta) for evento in eventos],
            [
                (AccionAuditoriaChoices.DOCENTE_ALTA, None, f"Legajo {docente.legajo}"),
                (AccionAuditoriaChoices.DOCENTE_BAJA, self.user, f"Legajo {docente.legajo}"),
                (AccionAuditoriaChoices.DOCENTE_REACTIVADO, self.user, f"Legajo {docente.legajo}"),
            ],
        )

    def test_docente_categoria_post_con_cargo(self):
        docente = self.crear_docente_orm()
        categoria = self.crear_categoria_orm()
        response = self.client.post("/api/padron/docente-categoria/", {
            "docente_id": docente.pk, "categoria_id": categoria.pk, "cargo_id": self.cargo().pk,
        }, format="json")
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual("Director técnico o formador", response.data["cargo"]["nombre"])

    def test_docente_categoria_post_sin_cargo(self):
        response = self.client.post("/api/padron/docente-categoria/", {
            "docente_id": self.crear_docente_orm().pk, "categoria_id": self.crear_categoria_orm().pk,
        }, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("cargo_id", response.data)

    def test_docente_patch_sin_asignaciones_conserva_las_existentes(self):
        docente = self.crear_docente_orm()
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": docente.estado_id}, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertEqual(1, len(response.data["asignaciones"]))

    def test_docente_patch_sin_cargos_exige_asignarlos(self):
        docente = self.crear_docente_orm(con_asignacion=False)
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": docente.estado_id}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_con_asignacion_sin_cargo_no_cuenta(self):
        docente = self.crear_docente_orm(con_asignacion=False)
        DocenteCategoria.objects.create(docente=docente, categoria=self.crear_categoria_orm(), cargo=None)
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": docente.estado_id}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_categoria_no_se_puede_borrar_la_ultima(self):
        docente = self.crear_docente_orm()
        asignacion = docente.categorias_docente.get()
        response = self.client.delete(f"/api/padron/docente-categoria/{asignacion.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertTrue(DocenteCategoria.objects.filter(pk=asignacion.pk).exists())

    def test_docente_categoria_se_puede_borrar_si_quedan_otras(self):
        docente = self.crear_docente_orm()
        otra = DocenteCategoria.objects.create(docente=docente, categoria=self.crear_categoria_orm(), cargo=self.cargo())
        response = self.client.delete(f"/api/padron/docente-categoria/{otra.pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, response.status_code)

    def test_categoria_no_se_puede_borrar_si_es_la_unica_de_un_docente(self):
        docente = self.crear_docente_orm()
        categoria = docente.categorias_docente.get().categoria
        response = self.client.delete(f"/api/padron/categoria/{categoria.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertTrue(Categoria.objects.filter(pk=categoria.pk).exists())

    def test_categoria_se_puede_borrar_si_el_docente_tiene_otras(self):
        docente = self.crear_docente_orm()
        categoria = self.crear_categoria_orm()
        DocenteCategoria.objects.create(docente=docente, categoria=categoria, cargo=self.cargo("Ayudante técnico"))
        response = self.client.delete(f"/api/padron/categoria/{categoria.pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, response.status_code)
        self.assertTrue(docente.has_assignments())

    def test_docente_inactivo_puede_quedar_sin_cargos(self):
        docente = self.crear_docente_orm()
        docente.deactivate()
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"asignaciones": []}, format="json")
        self.assertEqual(status.HTTP_200_OK, response.status_code, response.data)
        self.assertEqual([], response.data["asignaciones"])
        self.assertFalse(docente.categorias_docente.exists())

    def test_docente_activo_no_puede_quedar_sin_cargos(self):
        docente = self.crear_docente_orm()
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"asignaciones": []}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("asignaciones", response.data)

    def test_docente_categoria_inactivo_se_puede_borrar_la_ultima(self):
        docente = self.crear_docente_orm()
        docente.deactivate()
        asignacion = docente.categorias_docente.get()
        response = self.client.delete(f"/api/padron/docente-categoria/{asignacion.pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, response.status_code)
        self.assertFalse(docente.categorias_docente.exists())

    def test_categoria_se_puede_borrar_si_es_la_unica_de_un_docente_inactivo(self):
        docente = self.crear_docente_orm()
        docente.deactivate()
        categoria = docente.categorias_docente.get().categoria
        response = self.client.delete(f"/api/padron/categoria/{categoria.pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, response.status_code)
        self.assertFalse(docente.categorias_docente.exists())

    def test_docente_no_se_puede_reactivar_sin_cargos(self):
        docente = self.crear_docente_orm(con_asignacion=False)
        docente.deactivate()
        activo = EstadoAdministrativo.objects.get(nombre="Activo")
        response = self.client.patch(f"/api/padron/docente/{docente.pk}/", {"estado": activo.pk}, format="json")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)
        self.assertIn("dar de alta", str(response.data["asignaciones"]))

    def test_docente_delete_no_existe(self):
        response = self.client.delete("/api/padron/docente/9999/", format="json")
        self.assertEqual(status.HTTP_404_NOT_FOUND, response.status_code)

    def test_vinculo_familiar_guarda_domicilio_contacto(self):
        barrio = Barrio.objects.create(nombre="Tolosa", localidad=self.localidad)
        socio = self.crear_socio_menor_orm()
        categoria = self.crear_categoria_orm()
        response = self.create_jugador(
            socio.socio_id,
            categoria.pk,
            vinculos_familiares=[{
                "persona": {
                    "dni": "20444555",
                    "nombre": "Ana",
                    "apellido": "Perez",
                    "telefono": "221555",
                    "domicilio_calle": "Calle 50",
                    "domicilio_numero": "1240",
                    "domicilio_piso": "3",
                    "domicilio_departamento": "B",
                    "domicilio_entre_calle_1": "19",
                    "domicilio_entre_calle_2": "20",
                    "domicilio_localidad": self.localidad.pk,
                    "domicilio_barrio": barrio.pk,
                },
                "relacion": "Madre",
                "responsable_legal": True,
            }],
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        contacto = response.data["vinculos_familiares"][0]["persona"]
        self.assertEqual("Calle 50", contacto["domicilio_calle"])
        self.assertEqual("1240", contacto["domicilio_numero"])
        self.assertEqual("3", contacto["domicilio_piso"])
        self.assertEqual("B", contacto["domicilio_departamento"])
        self.assertEqual(self.localidad.pk, contacto["domicilio_localidad"])
        self.assertEqual(barrio.pk, contacto["domicilio_barrio"])

    def test_vinculo_familiar_domicilio_incompleto_falla(self):
        socio = self.crear_socio_menor_orm()
        categoria = self.crear_categoria_orm()
        response = self.create_jugador(
            socio.socio_id,
            categoria.pk,
            vinculos_familiares=[{
                "persona": {
                    "dni": "20444555",
                    "nombre": "Ana",
                    "apellido": "Perez",
                    "telefono": "221555",
                    "domicilio_calle": "Calle 50",
                },
                "relacion": "Madre",
                "responsable_legal": True,
            }],
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_docente_post_y_patch_con_vinculos_familiares(self):
        persona = self.crear_persona_orm()
        response = self.create_docente(
            persona.persona_id,
            vinculos_familiares=[{
                "persona": {
                    "dni": "25666777",
                    "nombre": "Laura",
                    "apellido": "Gomez",
                    "telefono": "2214445566",
                    "domicilio_calle": "Calle 12",
                    "domicilio_numero": "850",
                    "domicilio_localidad": self.localidad.pk,
                },
                "relacion": "Pareja",
            }],
        )
        self.assertEqual(status.HTTP_201_CREATED, response.status_code, response.data)
        self.assertEqual(1, len(response.data["vinculos_familiares"]))
        self.assertEqual("Pareja", response.data["vinculos_familiares"][0]["relacion"])
        self.assertEqual("Calle 12", response.data["vinculos_familiares"][0]["persona"]["domicilio_calle"])
        self.assertFalse(response.data["vinculos_familiares"][0]["responsable_legal"])

        docente_id = response.data["docente_id"]
        patch_response = self.client.patch(
            f"/api/padron/docente/{docente_id}/",
            {"vinculos_familiares": []},
            format="json",
        )
        self.assertEqual(status.HTTP_200_OK, patch_response.status_code, patch_response.data)
        self.assertEqual([], patch_response.data["vinculos_familiares"])
        self.assertFalse(VinculoFamiliar.objects.filter(docente_id=docente_id).exists())

    def test_jugador_y_docente_no_pueden_ser_su_propio_contacto(self):
        socio = self.crear_socio_menor_orm()
        categoria = self.crear_categoria_orm()
        jugador_resp = self.create_jugador(
            socio.socio_id,
            categoria.pk,
            vinculos_familiares=[self.contacto_payload(dni=socio.persona.dni)],
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, jugador_resp.status_code)
        self.assertIn("vinculos_familiares", jugador_resp.data)

        persona_docente = self.crear_persona_orm(dni="35666777")
        docente_resp = self.create_docente(
            persona_docente.persona_id,
            asignaciones=[{"cargo": self.cargo().pk, "categorias": [categoria.pk]}],
            vinculos_familiares=[self.contacto_payload(dni=persona_docente.dni, responsable_legal=False)],
        )
        self.assertEqual(status.HTTP_400_BAD_REQUEST, docente_resp.status_code)
        self.assertIn("vinculos_familiares", docente_resp.data)

    def test_cargo_docente_crud(self):
        # Create
        res = self.client.post("/api/padron/cargo-docente/", {"nombre": "Coordinador general"})
        self.assertEqual(status.HTTP_201_CREATED, res.status_code)
        cargo_id = res.data["cargo_id"]
        self.assertEqual("Coordinador general", res.data["nombre"])
        self.assertFalse(res.data["en_uso"])
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Cargo docente Coordinador general", cambios__0__despues="Alta"
            ).exists()
        )

        # Update
        res = self.client.put(f"/api/padron/cargo-docente/{cargo_id}/", {"nombre": "Coordinador de juveniles"})
        self.assertEqual(status.HTTP_200_OK, res.status_code)
        self.assertEqual("Coordinador de juveniles", res.data["nombre"])
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Cargo docente Coordinador general", cambios__0__despues="Coordinador de juveniles"
            ).exists()
        )

        # Delete unused
        res = self.client.delete(f"/api/padron/cargo-docente/{cargo_id}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, res.status_code)
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Cargo docente Coordinador de juveniles", cambios__0__despues="Eliminado"
            ).exists()
        )

        # In-use cannot be deleted
        docente = self.crear_docente_orm()
        cargo_usado = self.cargo()
        DocenteCategoria.objects.create(docente=docente, categoria=self.crear_categoria_orm(), cargo=cargo_usado)
        res = self.client.delete(f"/api/padron/cargo-docente/{cargo_usado.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, res.status_code)

    def test_localidad_and_barrio_crud(self):
        # Localidad update & delete
        loc = Localidad.objects.create(nombre="Quilmes Oeste", codigo_postal="1879")
        res = self.client.put(f"/api/padron/localidad/{loc.pk}/", {"nombre": "Quilmes Centro", "codigo_postal": "1878"})
        self.assertEqual(status.HTTP_200_OK, res.status_code)
        self.assertEqual("Quilmes Centro", res.data["nombre"])
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Localidad Quilmes Oeste"
            ).exists()
        )

        # Barrio create, update, delete
        res = self.client.post("/api/padron/barrio/", {"nombre": "La Colonia", "localidad": loc.pk})
        self.assertEqual(status.HTTP_201_CREATED, res.status_code)
        barrio_id = res.data["barrio_id"]
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Barrio La Colonia", cambios__0__despues__icontains="Alta"
            ).exists()
        )

        # Loc cannot be deleted while having barrio
        res = self.client.delete(f"/api/padron/localidad/{loc.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, res.status_code)

        # Barrio update
        res = self.client.patch(f"/api/padron/barrio/{barrio_id}/", {"nombre": "Barrio La Colonia"})
        self.assertEqual(status.HTTP_200_OK, res.status_code)
        self.assertEqual("Barrio La Colonia", res.data["nombre"])

        # Barrio delete
        res = self.client.delete(f"/api/padron/barrio/{barrio_id}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, res.status_code)

        # Now Loc can be deleted
        res = self.client.delete(f"/api/padron/localidad/{loc.pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, res.status_code)

    def test_tipo_relacion_familiar_crud_and_otro_protection(self):
        # Create
        res = self.client.post("/api/padron/tipo-relacion-familiar/", {"nombre": "Padrino"})
        self.assertEqual(status.HTTP_201_CREATED, res.status_code)
        pk = res.data["tipo_relacion_id"]

        # Update
        res = self.client.patch(f"/api/padron/tipo-relacion-familiar/{pk}/", {"nombre": "Madrina o Padrino"})
        self.assertEqual(status.HTTP_200_OK, res.status_code)
        self.assertEqual("Madrina o Padrino", res.data["nombre"])

        # Delete
        res = self.client.delete(f"/api/padron/tipo-relacion-familiar/{pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, res.status_code)

        # Check audit log
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Vínculo familiar Padrino"
            ).exists()
        )

        # "Otro" protection: cannot edit or delete
        otro, _ = TipoRelacionFamiliar.objects.get_or_create(nombre="Otro")
        res_put = self.client.put(f"/api/padron/tipo-relacion-familiar/{otro.pk}/", {"nombre": "Modificado"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, res_put.status_code)
        self.assertIn("no se puede modificar ni eliminar", res_put.data.get("detail", ""))

        res_del = self.client.delete(f"/api/padron/tipo-relacion-familiar/{otro.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, res_del.status_code)
        self.assertIn("no se puede modificar ni eliminar", res_del.data.get("detail", ""))

        # "Otro" always sorted last in list
        TipoRelacionFamiliar.objects.get_or_create(nombre="Abuelo/a")
        TipoRelacionFamiliar.objects.get_or_create(nombre="Tío/a")
        res_list = self.client.get("/api/padron/tipo-relacion-familiar/")
        self.assertEqual(status.HTTP_200_OK, res_list.status_code)
        self.assertTrue(len(res_list.data) >= 2)
        self.assertEqual("Otro", res_list.data[-1]["nombre"])

    def test_obra_social_crud_and_sin_obra_social_protection(self):
        # Create
        res = self.client.post("/api/padron/obra-social/", {"nombre": "Sancor"})
        self.assertEqual(status.HTTP_201_CREATED, res.status_code)
        pk = res.data["obra_social_id"]

        # Update
        res = self.client.patch(f"/api/padron/obra-social/{pk}/", {"nombre": "Sancor Salud Premium"})
        self.assertEqual(status.HTTP_200_OK, res.status_code)
        self.assertEqual("Sancor Salud Premium", res.data["nombre"])

        # Delete
        res = self.client.delete(f"/api/padron/obra-social/{pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, res.status_code)
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Obra social Sancor"
            ).exists()
        )

        # "Sin obra social" protection: cannot edit or delete
        sin_obra, _ = ObraSocial.objects.get_or_create(nombre="Sin obra social")
        res_put = self.client.put(f"/api/padron/obra-social/{sin_obra.pk}/", {"nombre": "Modificada"})
        self.assertEqual(status.HTTP_400_BAD_REQUEST, res_put.status_code)
        self.assertIn("no se puede modificar ni eliminar", res_put.data.get("detail", ""))

        res_del = self.client.delete(f"/api/padron/obra-social/{sin_obra.pk}/")
        self.assertEqual(status.HTTP_400_BAD_REQUEST, res_del.status_code)
        self.assertIn("no se puede modificar ni eliminar", res_del.data.get("detail", ""))

        # "Sin obra social" always sorted first in list
        ObraSocial.objects.get_or_create(nombre="OSDE")
        ObraSocial.objects.get_or_create(nombre="Galeno")
        res_list = self.client.get("/api/padron/obra-social/")
        self.assertEqual(status.HTTP_200_OK, res_list.status_code)
        self.assertTrue(len(res_list.data) >= 2)
        self.assertEqual("Sin obra social", res_list.data[0]["nombre"])

    def test_talle_indumentaria_crud_and_sorting(self):
        res = self.client.post("/api/padron/talle-indumentaria/", {"nombre": "14", "descripcion": "Infantil talle 14"})
        self.assertEqual(status.HTTP_201_CREATED, res.status_code)
        pk = res.data["talle_id"]
        self.assertEqual("14", res.data["nombre"])

        res = self.client.patch(f"/api/padron/talle-indumentaria/{pk}/", {"descripcion": "Infantil 14 años"})
        self.assertEqual(status.HTTP_200_OK, res.status_code)
        self.assertEqual("Infantil 14 años", res.data["descripcion"])

        res = self.client.delete(f"/api/padron/talle-indumentaria/{pk}/")
        self.assertEqual(status.HTTP_204_NO_CONTENT, res.status_code)
        self.assertTrue(
            configuration_events().filter(
                detalle__seccion="Personas", cambios__0__campo__icontains="Talle 14"
            ).exists()
        )

        # Sorting: numbers ascending, sizes in garment order, others alphabetical
        test_talles = ["12", "10", "14", "8", "M", "XS", "XL", "S", "L", "XXL", "Especial"]
        for nombre in test_talles:
            TalleIndumentaria.objects.get_or_create(nombre=nombre)

        res_list = self.client.get("/api/padron/talle-indumentaria/")
        self.assertEqual(status.HTTP_200_OK, res_list.status_code)
        nombres = [t["nombre"] for t in res_list.data if t["nombre"] in test_talles]
        expected_order = ["8", "10", "12", "14", "XS", "S", "M", "L", "XL", "XXL", "Especial"]
        self.assertEqual(expected_order, nombres)


class RecategorizationServiceTests(TestCase):
    CURRENT_YEAR = 2026

    def setUp(self):
        self.male, _ = Genero.objects.get_or_create(nombre="Masculino")
        self.female, _ = Genero.objects.get_or_create(nombre="Femenino")
        self.other, _ = Genero.objects.get_or_create(nombre="Otro")
        # Replace the seeded categories with a small, known ladder
        Categoria.objects.all().delete()
        Tipo = Categoria.TipoChoices
        self.categories = {
            name: Categoria.objects.create(
                nombre=name, edad_minima=min_age, edad_maxima=max_age, tipo=tipo,
                genero="M", anio_vigente=self.CURRENT_YEAR,
            )
            for name, min_age, max_age, tipo in [
                ("2016", 0, 10, Tipo.INFANTIL), ("2015", 0, 11, Tipo.INFANTIL), ("PRE 9NA", 0, 12, Tipo.JUVENIL),
                ("9NA", 0, 13, Tipo.JUVENIL), ("5TA", 0, 17, Tipo.JUVENIL), ("4TA", 0, 19, Tipo.JUVENIL),
                ("3RA", 0, 99, Tipo.MAYOR), ("1RA", 0, 99, Tipo.MAYOR), ("SENIOR", 35, 99, Tipo.MAYOR),
            ]
        }
        self.unassigned = Categoria.objects.create(nombre="No asignado")
        ActualizacionCategoriasEjecucion.objects.create(ejecutado_por="Admin")
        self.dni_counter = 40000000

    def create_player(self, birth_year, category, secondary=None, gender=None, birth_date=True):
        self.dni_counter += 1
        person = Persona.objects.create(
            nombre="Jugador",
            apellido=str(self.dni_counter),
            dni=str(self.dni_counter),
            fecha_nacimiento=date(birth_year, 6, 1) if birth_date else None,
            genero=gender or self.male,
        )
        member = Socio.objects.create(persona=person)
        return Jugador.objects.create(socio=member, categoria=category, categoria_secundaria=secondary)

    def classify(self, player, last_run_year=None):
        return classify_player(player, build_category_ladders(), self.CURRENT_YEAR, last_run_year)

    def test_same_year_run_keeps_player_in_matching_category(self):
        result = self.classify(self.create_player(2015, self.categories["2015"]), last_run_year=2026)

        self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, result.tipo)
        self.assertEqual(self.categories["2015"], result.categoria_nueva)

    def test_first_run_only_validates_current_assignment(self):
        result = self.classify(self.create_player(2015, self.categories["2016"]))

        self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, result.tipo)
        self.assertEqual(RecategorizacionResultado.MotivoChoices.CATEGORIA_MENOR, result.motivo)
        self.assertEqual(self.categories["2015"], result.categoria_sugerida)

    def test_new_year_run_moves_player_to_next_category(self):
        result = self.classify(self.create_player(2015, self.categories["2016"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, result.tipo)
        self.assertEqual(self.categories["2015"], result.categoria_nueva)

    def test_new_year_run_moves_player_from_last_infantil_to_first_juvenil(self):
        result = self.classify(self.create_player(2014, self.categories["2015"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, result.tipo)
        self.assertEqual(self.categories["PRE 9NA"], result.categoria_nueva)

    def test_new_year_run_keeps_player_in_multi_year_category(self):
        result = self.classify(self.create_player(2010, self.categories["5TA"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, result.tipo)
        self.assertEqual(self.categories["5TA"], result.categoria_nueva)

    def test_youth_player_moves_to_fourth_division_automatically(self):
        result = self.classify(self.create_player(2008, self.categories["5TA"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, result.tipo)
        self.assertEqual(self.categories["4TA"], result.categoria_nueva)

    def test_youth_player_too_old_for_fourth_division_requires_review(self):
        result = self.classify(self.create_player(2005, self.categories["5TA"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, result.tipo)
        self.assertEqual(RecategorizacionResultado.MotivoChoices.EDAD_NO_ADMITIDA, result.motivo)
        self.assertIsNone(result.categoria_sugerida)

    def test_fourth_division_is_always_reviewed_without_suggestion(self):
        for birth_year in (2008, 2006):
            with self.subTest(birth_year=birth_year):
                result = self.classify(self.create_player(birth_year, self.categories["4TA"]), last_run_year=2025)

                self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, result.tipo)
                self.assertEqual(RecategorizacionResultado.MotivoChoices.CUARTA_DIVISION, result.motivo)
                self.assertIsNone(result.categoria_sugerida)
                self.assertIsNone(result.categoria_nueva)

    def test_senior_categories_are_never_recategorized(self):
        for name in ("3RA", "1RA"):
            with self.subTest(category=name):
                result = self.classify(self.create_player(2006, self.categories[name]), last_run_year=2025)

                self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, result.tipo)
                self.assertEqual(self.categories[name], result.categoria_nueva)

    def test_senior_category_requires_its_minimum_age(self):
        veteran = self.classify(self.create_player(1980, self.categories["SENIOR"]), last_run_year=2025)
        too_young = self.classify(self.create_player(1995, self.categories["SENIOR"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.EXITO, veteran.tipo)
        self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, too_young.tipo)
        self.assertEqual(RecategorizacionResultado.MotivoChoices.EDAD_NO_ADMITIDA, too_young.motivo)
        self.assertIn("admite desde 35", too_young.detalle)

    def test_new_year_run_flags_player_already_in_expected_or_higher_category(self):
        for category in (self.categories["2015"], self.categories["PRE 9NA"]):
            with self.subTest(category=category.nombre):
                result = self.classify(self.create_player(2015, category), last_run_year=2025)

                self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, result.tipo)
                self.assertEqual(RecategorizacionResultado.MotivoChoices.CATEGORIA_IGUAL_O_MAYOR, result.motivo)
                self.assertEqual(self.categories["2015"], result.categoria_sugerida)

    def test_new_year_run_flags_player_more_than_one_category_behind(self):
        result = self.classify(self.create_player(2014, self.categories["2016"]), last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.MotivoChoices.CATEGORIA_MENOR, result.motivo)
        self.assertEqual(self.categories["PRE 9NA"], result.categoria_sugerida)

    def test_same_year_run_flags_player_in_higher_category(self):
        result = self.classify(self.create_player(2015, self.categories["9NA"]), last_run_year=2026)

        self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, result.tipo)
        self.assertEqual(RecategorizacionResultado.MotivoChoices.CATEGORIA_MAYOR, result.motivo)
        self.assertEqual(self.categories["2015"], result.categoria_sugerida)

    def test_secondary_category_matching_birth_year_is_suggested_as_main(self):
        player = self.create_player(2015, self.categories["9NA"], secondary=self.categories["2015"])

        result = self.classify(player, last_run_year=2026)

        self.assertEqual(RecategorizacionResultado.MotivoChoices.SECUNDARIA_CORRESPONDE, result.motivo)
        self.assertEqual(self.categories["2015"], result.categoria_sugerida)
        self.assertTrue(result.quitar_secundaria_sugerido)

    def test_player_with_valid_secondary_category_is_promoted_without_suggestion(self):
        player = self.create_player(2015, self.categories["2016"], secondary=self.categories["9NA"])

        result = self.classify(player, last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.TipoChoices.PENDIENTE, result.tipo)
        self.assertEqual(RecategorizacionResultado.MotivoChoices.TIENE_SECUNDARIA, result.motivo)
        self.assertEqual(self.categories["2015"], result.categoria_nueva)
        self.assertIsNone(result.categoria_sugerida)
        self.assertFalse(result.quitar_secundaria_sugerido)

    def test_promoted_player_with_too_young_secondary_only_gets_removal_suggested(self):
        player = self.create_player(2014, self.categories["2015"], secondary=self.categories["2016"])

        result = self.classify(player, last_run_year=2025)

        self.assertEqual(RecategorizacionResultado.MotivoChoices.TIENE_SECUNDARIA, result.motivo)
        self.assertEqual(self.categories["PRE 9NA"], result.categoria_nueva)
        self.assertIsNone(result.categoria_sugerida)
        self.assertTrue(result.quitar_secundaria_sugerido)

    def test_player_can_keep_categories_only_if_his_age_allows_them(self):
        cases = [
            (self.create_player(2014, self.categories["9NA"]), True),
            (self.create_player(2006, self.categories["4TA"]), False),
            (self.create_player(1995, self.categories["SENIOR"]), False),
            (self.create_player(2014, self.categories["9NA"], secondary=self.categories["2016"]), False),
            (self.create_player(2014, self.categories["9NA"], birth_date=False), False),
        ]
        for player, expected in cases:
            with self.subTest(player=player.socio.persona.dni):
                self.assertEqual(expected, can_keep_categories(player, self.CURRENT_YEAR))

    def test_secondary_category_too_young_is_suggested_for_removal(self):
        player = self.create_player(2014, self.categories["9NA"], secondary=self.categories["2016"])

        result = self.classify(player, last_run_year=2026)

        self.assertEqual(RecategorizacionResultado.MotivoChoices.CATEGORIA_MAYOR, result.motivo)
        self.assertTrue(result.quitar_secundaria_sugerido)
        self.assertIn("2016", result.detalle)

    def test_players_without_required_data_are_reported_as_errors(self):
        cases = [
            (self.create_player(2015, self.categories["2015"], birth_date=False), "sin_fecha_nacimiento"),
            (self.create_player(2015, self.categories["2015"], gender=self.other), "sin_genero"),
            (self.create_player(2015, self.categories["2015"], gender=self.female), "sin_categoria_disponible"),
            (self.create_player(2015, self.unassigned), "categoria_incompatible"),
        ]
        for player, reason in cases:
            with self.subTest(reason=reason):
                result = self.classify(player, last_run_year=2026)

                self.assertEqual(RecategorizacionResultado.TipoChoices.ERROR, result.tipo)
                self.assertEqual(reason, result.motivo)
                self.assertIsNone(result.categoria_sugerida)

    def test_run_applies_successes_and_stores_every_result(self):
        RecategorizacionEjecucion.objects.create(
            anio=2025, ejecutado_por="Admin", estado=RecategorizacionEjecucion.EstadoChoices.FINALIZADA
        )
        promoted = self.create_player(2015, self.categories["2016"])
        pending = self.create_player(2015, self.categories["9NA"])
        partial_leave = self.create_player(2014, self.categories["2015"])
        partial_leave.deactivate()
        complete_leave = self.create_player(2014, self.categories["2015"])
        complete_leave.socio.deactivate()
        execution = RecategorizacionEjecucion.objects.create(anio=self.CURRENT_YEAR, ejecutado_por="Admin")

        run_recategorization(execution.pk)

        execution.refresh_from_db()
        promoted.refresh_from_db()
        pending.refresh_from_db()
        partial_leave.refresh_from_db()
        self.assertEqual(self.categories["2015"], promoted.categoria)
        self.assertEqual(self.categories["9NA"], pending.categoria)
        self.assertEqual(self.categories["PRE 9NA"], partial_leave.categoria)
        self.assertEqual((2, 1, 0), (execution.exitosos, execution.pendientes, execution.errores))
        self.assertEqual(RecategorizacionEjecucion.EstadoChoices.REVISION_PENDIENTE, execution.estado)
        self.assertFalse(execution.resultados.filter(jugador=complete_leave).exists())
        self.assertEqual(self.categories["2016"], execution.resultados.get(jugador=promoted).categoria_anterior)
        self.assertIn("Última ejecución previa: 2025", execution.registro)
        self.assertIn("2 exitosos | 1 pendientes | 0 errores", execution.registro)
        cambio = EventoAuditoria.objects.get(accion=AccionAuditoriaChoices.JUGADOR_CATEGORIA, entidad_id=promoted.pk)
        self.assertEqual(cambio.cambios, [{"campo": "Categoría", "antes": "2016", "despues": "2015"}])
        self.assertEqual(cambio.detalle, {"origen": "automatica"})
        self.assertFalse(EventoAuditoria.objects.filter(accion=AccionAuditoriaChoices.JUGADOR_CATEGORIA, entidad_id=pending.pk).exists())

    def test_run_without_pending_reviews_is_finished(self):
        self.create_player(2015, self.categories["2015"])
        execution = RecategorizacionEjecucion.objects.create(anio=self.CURRENT_YEAR, ejecutado_por="Admin")

        run_recategorization(execution.pk)

        execution.refresh_from_db()
        self.assertEqual(RecategorizacionEjecucion.EstadoChoices.FINALIZADA, execution.estado)
        self.assertIsNotNone(execution.fecha_fin)

    def test_failed_run_is_marked_and_rolled_back(self):
        player = self.create_player(2015, self.categories["2016"])
        RecategorizacionEjecucion.objects.create(
            anio=2025, ejecutado_por="Admin", estado=RecategorizacionEjecucion.EstadoChoices.FINALIZADA
        )
        execution = RecategorizacionEjecucion.objects.create(anio=self.CURRENT_YEAR, ejecutado_por="Admin")

        with patch("padron.services.RecategorizacionResultado.objects.bulk_create", side_effect=RuntimeError("boom")):
            with self.assertRaises(RuntimeError):
                run_recategorization(execution.pk)

        execution.refresh_from_db()
        player.refresh_from_db()
        self.assertEqual(RecategorizacionEjecucion.EstadoChoices.FALLIDA, execution.estado)
        self.assertIn("boom", execution.registro)
        self.assertEqual(self.categories["2016"], player.categoria)

    def test_start_enqueues_run_and_blocks_while_another_is_active(self):
        user = get_user_model().objects.create_user(username="admin", password="Clave-segura-123")

        with patch("django_q.tasks.async_task") as enqueue, self.captureOnCommitCallbacks(execute=True):
            execution = start_recategorization(user, "Administrador")

        enqueue.assert_called_once_with(
            "padron.services.run_recategorization", execution.pk, hook="padron.services.recategorization_task_hook"
        )
        self.assertEqual(user, execution.usuario)
        with self.assertRaises(RecategorizationInProgress):
            start_recategorization(user, "Administrador")

    def test_start_requires_the_category_update_to_run_this_year(self):
        ActualizacionCategoriasEjecucion.objects.update(anio=get_anio_actual() - 1)

        with patch("django_q.tasks.async_task") as enqueue, self.assertRaises(CategoriesOutdated):
            start_recategorization(None, "Administrador")

        enqueue.assert_not_called()
        self.assertFalse(RecategorizacionEjecucion.objects.exists())

    def test_task_hook_marks_run_as_failed_when_the_worker_could_not_finish_it(self):
        execution = RecategorizacionEjecucion.objects.create(ejecutado_por="Admin")
        task = Mock(success=False, args=(execution.pk,), result="Function is not defined")

        recategorization_task_hook(task)

        execution.refresh_from_db()
        self.assertEqual(RecategorizacionEjecucion.EstadoChoices.FALLIDA, execution.estado)
        self.assertIsNotNone(execution.fecha_fin)
        self.assertIn("Function is not defined", execution.registro)

    def test_task_hook_leaves_finished_runs_untouched(self):
        execution = RecategorizacionEjecucion.objects.create(
            ejecutado_por="Admin", estado=RecategorizacionEjecucion.EstadoChoices.REVISION_PENDIENTE,
        )

        recategorization_task_hook(Mock(success=False, args=(execution.pk,), result="boom"))
        recategorization_task_hook(Mock(success=True, args=(execution.pk,), result=None))

        execution.refresh_from_db()
        self.assertEqual(RecategorizacionEjecucion.EstadoChoices.REVISION_PENDIENTE, execution.estado)

    def test_start_discards_stale_runs(self):
        stale = RecategorizacionEjecucion.objects.create(
            ejecutado_por="Admin", fecha_inicio=timezone.now() - timedelta(hours=1)
        )

        with patch("django_q.tasks.async_task"):
            start_recategorization(None, "Administrador")

        stale.refresh_from_db()
        self.assertEqual(RecategorizacionEjecucion.EstadoChoices.FALLIDA, stale.estado)

    def test_category_year_rollover_no_longer_moves_players(self):
        Categoria.objects.update(anio_vigente=2000)
        player = self.create_player(2010, self.categories["2016"])

        pasr_de_anio_vigente_a_categoria()

        player.refresh_from_db()
        self.assertEqual(self.categories["2016"].pk, player.categoria_id)

    def test_category_year_rollover_logs_name_and_birth_year_changes(self):
        current_year = get_anio_actual()
        Categoria.objects.update(anio_vigente=current_year - 1)
        Categoria.objects.create(nombre=str(current_year - 9), edad_maxima=8, genero="M", anio_vigente=current_year - 1)

        log = update_categories_year(None, "Ana Admin").registro
        repeated = update_categories_year(None, "Ana Admin").registro

        self.assertIn(f"[NOMBRE] {current_year - 9} -> {current_year - 8} (hasta 8 años)", log)
        self.assertIn(f"[AÑOS] 5TA: nacidos desde {current_year - 18} -> desde {current_year - 17} (hasta 17 años)", log)
        self.assertIn(f"[AÑOS] SENIOR: nacidos hasta {current_year - 36} -> hasta {current_year - 35} (desde 35 años)", log)
        self.assertIn(f"[AÑO] 1RA: {current_year - 1} -> {current_year}, sin límite de edad", log)
        self.assertIn("Resultado: 11 categorías actualizadas", log)
        self.assertIn("no hubo cambios", repeated)


class SaludosCumpleanosTest(TestCase):
    def test_saludos_cumpleanos_despacha_notificacion(self):
        from datetime import date
        from unittest.mock import patch
        from django.utils import timezone
        from comunicaciones.models import EnvioNotificacion, EstadoNotificacion
        from configuracion.models import ConfiguracionGeneral
        from padron.tasks import send_scheduled_birthday_greetings

        config = ConfiguracionGeneral.load()
        config.notificar_cumpleanos = True
        config.save()

        hoy = timezone.localdate()
        p1 = Persona.objects.create(
            nombre="Carlos",
            apellido="Cumpleañero",
            dni="30111222",
            email="carlos@example.com",
            fecha_nacimiento=date(1995, hoy.month, hoy.day),
        )
        s1 = Socio.objects.create(persona=p1)

        p2 = Persona.objects.create(
            nombre="Juan",
            apellido="SinEmail",
            dni="30111333",
            email="",
            fecha_nacimiento=date(1998, hoy.month, hoy.day),
        )
        s2 = Socio.objects.create(persona=p2)

        res = send_scheduled_birthday_greetings(today=hoy)
        self.assertEqual(res["cumpleanieros"], 2)
        self.assertEqual(res["despachados"], 2)
        with override_settings(EMAIL_SEND_INTERVAL=0):
            dispatch_batch()

        envio_s1 = EnvioNotificacion.objects.get(socio=s1)
        self.assertEqual(envio_s1.estado, EstadoNotificacion.ENVIADA)
        self.assertGreater(envio_s1.expira_en, timezone.now())

        envios_s2 = EnvioNotificacion.objects.filter(socio=s2)
        self.assertTrue(envios_s2.exists())
        self.assertEqual(envios_s2.first().estado, EstadoNotificacion.FALLIDA)

    def test_send_scheduled_birthday_greetings_con_mensaje_personalizado(self):
        from unittest.mock import patch
        from django.utils import timezone
        from configuracion.models import ConfiguracionGeneral
        from padron.models import Persona, Socio
        from comunicaciones.models import EnvioNotificacion
        from padron.tasks import send_scheduled_birthday_greetings

        config = ConfiguracionGeneral.load()
        config.notificar_cumpleanos = True
        config.mensaje_cumpleanos = "¡Felicidades {nombre}! Que tengas un gran año en el {club}."
        config.save()

        hoy = timezone.localdate()
        p = Persona.objects.create(
            nombre="Lucas",
            apellido="Gomez",
            dni="45111222",
            email="lucas@example.com",
            fecha_nacimiento=date(2005, hoy.month, hoy.day),
        )
        s = Socio.objects.create(persona=p)

        res = send_scheduled_birthday_greetings(today=hoy)
        self.assertEqual(res["despachados"], 1)
        envio = EnvioNotificacion.objects.filter(socio=s).first()
        self.assertIsNotNone(envio)
        self.assertIn("¡Felicidades Lucas!", envio.notificacion.contenido)
        self.assertIn(config.club_nombre, envio.notificacion.contenido)

        # Segunda ejecución en el mismo día no debe reenviar
        res_repetido = send_scheduled_birthday_greetings(today=hoy)
        self.assertEqual(res_repetido["despachados"], 0)
        self.assertEqual(EnvioNotificacion.objects.filter(socio=s).count(), 1)


class PersonaFotoTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(
            username="admin_foto", password="password123", is_staff=True
        )
        self.client.force_authenticate(user=self.user)
        self.persona = Persona.objects.create(
            nombre="Juan",
            apellido="Pérez",
            dni="30111222",
        )

    def _generar_imagen(self, ancho=100, alto=100, formato="JPEG"):
        from io import BytesIO
        from PIL import Image
        from django.core.files.uploadedfile import SimpleUploadedFile

        buffer = BytesIO()
        image = Image.new("RGB", (ancho, alto), color="red")
        image.save(buffer, format=formato)
        buffer.seek(0)
        ext = "jpg" if formato == "JPEG" else formato.lower()
        return SimpleUploadedFile(f"avatar.{ext}", buffer.read(), content_type=f"image/{ext}")

    def test_subir_foto_exitosamente(self):
        foto = self._generar_imagen(200, 200, "PNG")
        response = self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {"foto": foto},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.persona.refresh_from_db()
        self.assertTrue(self.persona.foto)
        self.assertIn("foto_url", response.data)
        self.assertTrue(response.data["foto_url"].startswith("http"))

    def test_subir_foto_sin_archivo_retorna_400(self):
        response = self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("foto", response.data)

    def test_subir_foto_archivo_invalido_retorna_400(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        archivo_invalido = SimpleUploadedFile("fake.jpg", b"no es una imagen", content_type="image/jpeg")
        response = self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {"foto": archivo_invalido},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)

    def test_redimensionar_foto_grande(self):
        from PIL import Image
        foto_grande = self._generar_imagen(2000, 1500, "JPEG")
        response = self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {"foto": foto_grande},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.persona.refresh_from_db()
        with Image.open(self.persona.foto.path) as img:
            self.assertLessEqual(max(img.size), 1200)

    def test_eliminar_foto(self):
        foto = self._generar_imagen()
        self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {"foto": foto},
            format="multipart",
        )
        self.persona.refresh_from_db()
        self.assertTrue(self.persona.foto)

        response = self.client.delete(f"/api/padron/persona/{self.persona.pk}/foto/")
        self.assertEqual(response.status_code, status.HTTP_204_NO_CONTENT)
        self.persona.refresh_from_db()
        self.assertFalse(self.persona.foto)

    def test_subir_foto_supera_tamano_maximo(self):
        from django.core.files.uploadedfile import SimpleUploadedFile
        payload = b"0" * (5 * 1024 * 1024 + 10)
        archivo_pesado = SimpleUploadedFile("pesada.jpg", payload, content_type="image/jpeg")
        response = self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {"foto": archivo_pesado},
            format="multipart",
        )
        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("5 MB", str(response.data))

    def test_jugador_y_docente_detail_exponen_foto_url(self):
        foto = self._generar_imagen()
        self.client.post(
            f"/api/padron/persona/{self.persona.pk}/foto/",
            {"foto": foto},
            format="multipart",
        )
        socio = Socio.objects.create(persona=self.persona)
        categoria = Categoria.objects.create(nombre="Primera", anio_vigente=get_anio_actual(), genero="M", edad_maxima=99)
        estado_dep = EstadoDeportivo.objects.get_or_create(nombre="Activo")[0]
        jugador = Jugador.objects.create(
            socio=socio,
            categoria=categoria,
            estado=estado_dep,
            obra_social="OSDE",
            tallaIndumentaria="L",
        )
        docente = Docente.objects.create(persona=self.persona, legajo=999)

        res_jugador = self.client.get(f"/api/padron/jugador/{jugador.pk}/")
        self.assertEqual(res_jugador.status_code, status.HTTP_200_OK)
        self.assertIn("foto_url", res_jugador.data["socio"])
        self.assertTrue(res_jugador.data["socio"]["foto_url"].startswith("http"))

        res_docente = self.client.get(f"/api/padron/docente/{docente.pk}/")
        self.assertEqual(res_docente.status_code, status.HTTP_200_OK)
        self.assertIn("foto_url", res_docente.data["persona_detalle"])
        self.assertTrue(res_docente.data["persona_detalle"]["foto_url"].startswith("http"))


class PadronReportTests(APITestCase):
    URL = "/api/padron/reportes/"

    def setUp(self):
        self.user = get_user_model().objects.create_user(username="30999888", password="Clave-segura-123")
        self.client.force_authenticate(self.user)
        self.today = timezone.localdate()
        self.la_plata = Localidad.objects.create(nombre="La Plata")
        self.berisso = Localidad.objects.create(nombre="Berisso")
        self.male, _ = Genero.objects.get_or_create(nombre="Masculino")
        self.category = Categoria.objects.create(nombre="Reporte 5TA", genero="M", edad_maxima=17)
        self.dni = 50000000

    def person(self, age=30, locality=None):
        self.dni += 1
        address = Domicilio.objects.create(calle="7", numero="100", localidad=locality or self.la_plata)
        return Persona.objects.create(
            nombre="Persona",
            apellido=str(self.dni),
            dni=str(self.dni),
            fecha_nacimiento=date(self.today.year - age, 1, 1),
            genero=self.male,
            domicilio=address,
        )

    def member(self, **kwargs):
        return Socio.objects.create(persona=self.person(**kwargs))

    def player(self, vaccination=True, health_insurance="IOMA", **kwargs):
        return Jugador.objects.create(
            socio=self.member(**kwargs),
            categoria=self.category,
            esquema_vacunacion=vaccination,
            obra_social=health_insurance,
        )

    def teacher(self, persona=None):
        return Docente.objects.create(persona=persona or self.person())

    def report(self, **params):
        response = self.client.get(self.URL, params)
        self.assertEqual(status.HTTP_200_OK, response.status_code)
        return response.data

    def counts(self, chart):
        return {item["key"]: item["count"] for item in chart}

    def test_deactivation_records_leave_date_and_reactivation_clears_it(self):
        player = self.player()

        player.socio.deactivate()
        player.refresh_from_db()
        self.assertEqual(self.today, player.fecha_baja)
        self.assertEqual(self.today, player.socio.fecha_baja)

        player.socio.activate()
        player.socio.refresh_from_db()
        self.assertIsNone(player.socio.fecha_baja)

    def test_editing_an_inactive_member_keeps_its_leave_date(self):
        member = self.member()
        member.deactivate()
        Socio.objects.filter(pk=member.pk).update(fecha_baja=date(2020, 5, 1))
        member = Socio.objects.get(pk=member.pk)

        member.fecha_alta = date(2019, 1, 1)
        member.save()

        member.refresh_from_db()
        self.assertEqual(date(2020, 5, 1), member.fecha_baja)

    def test_status_change_through_api_records_leave_date(self):
        teacher = self.teacher()
        inactive, _ = EstadoAdministrativo.objects.get_or_create(nombre="Inactivo")

        response = self.client.patch(f"/api/padron/docente/{teacher.pk}/", {"estado": inactive.pk}, format="json")

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        teacher.refresh_from_db()
        self.assertEqual(self.today, teacher.fecha_baja)

    def test_people_are_grouped_by_role(self):
        self.member()
        self.player()
        self.player().deactivate()
        self.teacher()
        teacher_member = self.person()
        Socio.objects.create(persona=teacher_member)
        self.teacher(teacher_member)

        data = self.report()

        self.assertEqual(
            {"socios": 1, "jugadores": 1, "baja_parcial": 1, "docentes": 1, "docentes_socios": 1},
            self.counts(data["charts"]["roles"]),
        )
        self.assertEqual(5, data["kpis"]["total"])

    def test_inactive_people_are_only_listed_on_request(self):
        self.player()
        former = self.player()
        former.socio.deactivate()

        active_ids = [row["persona_id"] for row in self.report()["people"]]
        inactive = self.report(status="inactivos")["people"]

        self.assertNotIn(former.socio.persona_id, active_ids)
        self.assertEqual([former.socio.persona_id], [row["persona_id"] for row in inactive])
        self.assertEqual("jugadores", inactive[0]["role"])
        self.assertEqual(self.today, inactive[0]["leave_date"])

    def test_entity_filter_selects_people_by_active_profile(self):
        self.member()
        player = self.player()
        self.player().deactivate()
        teacher = self.teacher(player.socio.persona)

        players = self.report(entity="jugadores")["people"]
        teachers = self.report(entity="docentes")["people"]

        self.assertEqual([player.socio.persona_id], [row["persona_id"] for row in players])
        self.assertEqual([teacher.persona_id], [row["persona_id"] for row in teachers])
        self.assertEqual("docentes_socios", teachers[0]["role"])

    def test_kpis_are_computed_over_players(self):
        self.member(age=40)
        self.player(vaccination=True, age=10)
        self.player(vaccination=False, health_insurance="", age=12)
        self.player(vaccination=None, age=14)

        data = self.report()

        self.assertEqual(4, data["kpis"]["total"])
        self.assertEqual(19.0, data["kpis"]["average_age"])
        self.assertEqual(3, data["kpis"]["players"])
        self.assertEqual(33.3, data["kpis"]["vaccination_up_to_date"])
        self.assertEqual(66.7, data["kpis"]["with_health_insurance"])
        self.assertEqual({"al_dia": 1, "pendiente": 1, "sin_datos": 1}, self.counts(data["charts"]["vaccination"]))
        genders = self.counts(data["charts"]["gender"])
        self.assertEqual(4, genders[self.male.genero_id])
        self.assertEqual(0, genders["sin_datos"])
        self.assertEqual(Genero.objects.count() + 1, len(genders))

    def test_kpis_count_people_with_missing_data(self):
        complete = self.player(vaccination=True, age=10)
        complete.nivel_educacion = "primario_completo"
        complete.save()
        self.player(vaccination=None, age=11)
        no_birth_date = self.member(age=40)
        no_birth_date.persona.fecha_nacimiento = None
        no_birth_date.persona.save()

        kpis = self.report()["kpis"]

        self.assertEqual(2, kpis["incomplete"])
        self.assertEqual(1, kpis["missing"]["birth_date"])
        self.assertEqual(1, kpis["missing"]["vaccination"])
        self.assertEqual(1, kpis["missing"]["education"])

    def test_kpis_count_members_up_to_date_with_their_fees(self):
        from finanzas.models import CuentaCorriente, Cuota, EstadoCuotaChoices, ItemCuota, MovimientoCuenta

        debtor = self.member(age=40)
        self.member(age=41)
        self.teacher()
        cuota = Cuota.objects.create(
            estado_cuota=EstadoCuotaChoices.VENCIDA_1,
            fecha_venc1=self.today - timedelta(days=5),
            fecha_venc2=self.today + timedelta(days=5),
            periodo=self.today.strftime("%Y-%m"),
        )
        ItemCuota.objects.create(cuota=cuota, concepto="CuotaSocial", fecha_aplicacion=self.today, monto=Decimal("1000.00"))
        MovimientoCuenta.objects.create(
            cuenta_corriente=CuentaCorriente.objects.get(socio=debtor),
            cuota=cuota,
            tipo_movimiento="Cargo",
            fecha=timezone.now(),
            monto=Decimal("1000.00"),
            concepto="Cuota",
        )

        kpis = self.report()["kpis"]

        self.assertEqual(2, kpis["members"])
        self.assertEqual(1, kpis["fees_up_to_date"])
        self.assertEqual(1, kpis["fees_with_debt"])
        self.assertEqual(50.0, kpis["fees_up_to_date_share"])
        people = {row["dni"]: row for row in self.report()["people"]}
        self.assertEqual(Decimal("1000.00"), Decimal(str(people[debtor.persona.dni]["debt"])))
        self.assertEqual(0, len([row for row in people.values() if row["debt"] is None and "socio" in row["profiles"]]))
        self.assertEqual(self.today.year, kpis["year"])
        self.assertIn("joins_year", kpis)
        self.assertIn("leaves_year", kpis)

    def test_filters_and_distributes_players_by_league(self):
        first = Liga.objects.create(nombre="Liga Amateur Platense", abreviatura="LAP")
        second = Liga.objects.create(nombre="Liga Berissense", abreviatura="LB")
        both = self.player(age=10)
        both.ligas.set([first, second])
        only_first = self.player(age=11)
        only_first.ligas.set([first])
        self.player(age=12)
        self.member(age=40)

        data = self.report(league=str(second.liga_id))

        self.assertEqual(1, data["kpis"]["total"])
        self.assertEqual(both.socio.persona.dni, data["people"][0]["dni"])
        self.assertEqual(["Liga Amateur Platense", "Liga Berissense"], [league["name"] for league in data["people"][0]["leagues"]])
        leagues = {item["label"]: item["count"] for item in self.report()["charts"]["leagues"]}
        self.assertEqual({"Liga Amateur Platense": 2, "Liga Berissense": 1, "Sin liga": 1}, leagues)
        self.assertEqual(status.HTTP_400_BAD_REQUEST, self.client.get(self.URL, {"league": "x"}).status_code)

    def test_share_is_computed_over_the_entity_and_status_without_other_filters(self):
        self.member(age=40)
        self.player(vaccination=False, age=10)
        self.player(vaccination=True, age=12)
        self.player(vaccination=True, age=14)

        data = self.report(entity="jugadores", vaccination="pendiente")

        self.assertEqual(1, data["kpis"]["total"])
        self.assertEqual(3, data["kpis"]["base_total"])
        self.assertEqual(33.3, data["kpis"]["base_share"])
        self.assertEqual(100.0, self.report()["kpis"]["base_share"])

    def test_filters_combine_age_vaccination_and_locality(self):
        expected = self.player(vaccination=False, age=15, locality=self.berisso)
        self.player(vaccination=False, age=15)
        self.player(vaccination=True, age=15, locality=self.berisso)
        self.player(vaccination=False, age=30, locality=self.berisso)

        people = self.report(age_range="13-17", vaccination="pendiente", locality=str(self.berisso.pk))["people"]
        minors = self.report(age_max="17", locality=str(self.berisso.pk))["people"]

        self.assertEqual([expected.socio.persona_id], [row["persona_id"] for row in people])
        self.assertEqual(2, len(minors))

    def test_evolution_counts_joins_and_leaves_of_every_status(self):
        self.member()
        self.member().deactivate()

        evolution = self.report()["evolution"]

        self.assertEqual(f"{self.today:%Y-%m}", evolution["monthly"][-1]["period"])
        self.assertEqual({"joins": 2, "leaves": 1}, {key: evolution["monthly"][-1][key] for key in ("joins", "leaves")})
        self.assertEqual(self.today.year, evolution["yearly"][-1]["year"])
        self.assertEqual(2, evolution["yearly"][-1]["joins"])

    def test_coverage_and_health_insurance_filters_add_up(self):
        uninsured = self.player(health_insurance="")
        ioma = self.player(health_insurance="IOMA")
        self.player(health_insurance="OSDE")
        self.member()

        people = self.report(coverage="sin", health_insurance="ioma")["people"]

        self.assertEqual(
            {uninsured.socio.persona_id, ioma.socio.persona_id},
            {row["persona_id"] for row in people},
        )

    def test_seniority_counts_full_years_as_member_until_leave(self):
        recent = self.member()
        Socio.objects.filter(pk=recent.pk).update(fecha_alta=date(self.today.year - 4, 1, 1))
        former = self.member()
        former.deactivate()
        Socio.objects.filter(pk=former.pk).update(
            fecha_alta=date(self.today.year - 12, 1, 1),
            fecha_baja=date(self.today.year - 2, 1, 1),
        )
        self.teacher()

        everyone = {row["persona_id"]: row for row in self.report(status="todos")["people"]}
        filtered = self.report(status="todos", seniority="3-4")["people"]

        self.assertEqual(4, everyone[recent.persona_id]["seniority"])
        self.assertEqual("10-mas", everyone[former.persona_id]["seniority_range"])
        self.assertEqual([recent.persona_id], [row["persona_id"] for row in filtered])
        self.assertEqual(
            {"menos-1": 0, "1-2": 0, "3-4": 1, "5-9": 0, "10-mas": 1},
            self.counts(self.report(status="todos")["charts"]["seniority"]),
        )

    def test_category_filter_accepts_categories_and_gender_groups(self):
        female_category = Categoria.objects.create(nombre="Reporte SUB17", genero="F", edad_maxima=17)
        male_player = self.player()
        female_player = self.player()
        Jugador.objects.filter(pk=female_player.pk).update(categoria=female_category)
        teacher = self.teacher()
        DocenteCategoria.objects.create(docente=teacher, categoria=female_category)

        by_category = self.report(category=str(self.category.pk))["people"]
        female = self.report(category="gender:F")["people"]
        combined = self.report(category=f"{self.category.pk},{female_category.pk}", entity="jugadores")["people"]

        self.assertEqual([male_player.socio.persona_id], [row["persona_id"] for row in by_category])
        self.assertEqual(
            {female_player.socio.persona_id, teacher.persona_id},
            {row["persona_id"] for row in female},
        )
        self.assertEqual(
            {male_player.socio.persona_id, female_player.socio.persona_id},
            {row["persona_id"] for row in combined},
        )

    def test_invalid_filters_are_rejected(self):
        for params in (
            {"status": "otros"},
            {"vaccination": "vencida"},
            {"locality": "abc"},
            {"category": "gender:X"},
            {"age_min": "20", "age_max": "10"},
        ):
            with self.subTest(params=params):
                response = self.client.get(self.URL, params)
                self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_csv_export_lists_filtered_people_with_readable_values(self):
        player = self.player(vaccination=None, health_insurance="", age=15)
        self.member(age=40)

        response = self.client.get(f"{self.URL}csv/", {"entity": "jugadores"})

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIn("text/csv", response["Content-Type"])
        self.assertIn('filename="reporte-padron-', response["Content-Disposition"])
        rows = list(csv.reader(StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        self.assertEqual(["Apellido", "Nombre", "DNI"], rows[0][:3])
        self.assertEqual(2, len(rows))
        record = dict(zip(rows[0], rows[1]))
        self.assertEqual(player.socio.persona.dni, record["DNI"])
        self.assertEqual("Jugador", record["Rol"])
        self.assertEqual("Sin datos", record["Vacunación"])
        self.assertEqual("Sin obra social", record["Obra social"])
        self.assertEqual(self.today.strftime("%d/%m/%Y"), record["Fecha de alta"])

    def test_csv_export_marks_player_data_as_not_applicable_for_members(self):
        self.member()

        response = self.client.get(f"{self.URL}csv/")

        rows = list(csv.reader(StringIO(response.content.decode("utf-8-sig")), delimiter=";"))
        record = dict(zip(rows[0], rows[1]))
        self.assertEqual("Socio", record["Rol"])
        self.assertEqual("No aplica", record["Vacunación"])
        self.assertEqual("No aplica", record["Obra social"])

    def test_pdf_export_includes_applied_filters_and_listing(self):
        self.player(locality=self.berisso)
        self.member()

        response = self.client.get(f"{self.URL}pdf/", {"locality": str(self.berisso.pk), "vaccination": "al_dia"})

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("application/pdf", response["Content-Type"])
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertIn(b"Localidad: Berisso", response.content)
        self.assertIn(b"Listado \(1\)", response.content)

    def test_pdf_export_without_people_renders_empty_message(self):
        response = self.client.get(f"{self.URL}pdf/", {"status": "inactivos"})

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertIn(b"No hay personas para los filtros seleccionados.", response.content)

    def test_exports_reject_invalid_filters(self):
        for suffix in ("pdf/", "csv/"):
            with self.subTest(suffix=suffix):
                response = self.client.get(f"{self.URL}{suffix}", {"entity": "otros"})
                self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)


class PadronListPdfTests(APITestCase):
    URL = "/api/padron/listado/pdf/"

    def setUp(self):
        self.client.force_authenticate(get_user_model().objects.create_user(username="31999888", password="Clave-segura-123"))

    def payload(self, **overrides):
        return {
            "titulo": "Socios",
            "archivo": "socios",
            "descripcion": "Estado: Activo",
            "columnas": ["N° socio", "Nombre y apellido", "DNI"],
            "filas": [["12", "Ana Pérez", "30.123.456"], ["13", "Luis Gómez", "28.987.654"]],
            **overrides,
        }

    def test_genera_el_pdf_del_listado(self):
        response = self.client.post(self.URL, self.payload(), format="json")

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual("application/pdf", response["Content-Type"])
        self.assertTrue(response.content.startswith(b"%PDF"))
        self.assertIn('filename="socios-', response["Content-Disposition"])

    def test_includes_club_logo(self):
        response = self.client.post(self.URL, self.payload(), format="json")

        self.assertIn(b"/Subtype /Image", response.content)

    def test_genera_el_pdf_sin_filas(self):
        response = self.client.post(self.URL, self.payload(filas=[]), format="json")

        self.assertEqual(status.HTTP_200_OK, response.status_code)

    def test_rechaza_filas_con_distinta_cantidad_de_celdas(self):
        response = self.client.post(self.URL, self.payload(filas=[["12", "Ana Pérez"]]), format="json")

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_rechaza_nombres_de_archivo_inseguros(self):
        response = self.client.post(self.URL, self.payload(archivo="../socios"), format="json")

        self.assertEqual(status.HTTP_400_BAD_REQUEST, response.status_code)

    def test_omite_la_fecha_si_incluir_fecha_es_falso(self):
        response = self.client.post(
            self.URL,
            self.payload(archivo="movimientos-caja-2026-11", incluir_fecha=False),
            format="json",
        )

        self.assertEqual(status.HTTP_200_OK, response.status_code)
        self.assertEqual('attachment; filename="movimientos-caja-2026-11.pdf"', response["Content-Disposition"])


class PlanillasJugadorTests(APITestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="admin_planillas")
        self.client.force_authenticate(user=self.user)

        self.genero_m = Genero.objects.first() or Genero.objects.create(nombre="Masculino")
        self.estado_adm = EstadoAdministrativo.objects.first() or EstadoAdministrativo.objects.create(nombre="Activo")
        self.estado_dep = EstadoDeportivo.objects.first() or EstadoDeportivo.objects.create(nombre="Activo")

        self.categoria = Categoria.objects.create(
            nombre="Primera Division",
            anio_vigente=date.today().year,
            genero="M",
        )

        self.persona1 = Persona.objects.create(
            nombre="Lionel",
            apellido="Messi",
            dni="10101010",
            fecha_nacimiento=date(1987, 6, 24),
            telefono="2214445566",
            email="leo@example.com",
            genero=self.genero_m,
        )
        self.socio1 = Socio.objects.create(
            persona=self.persona1,
            estado_administrativo=self.estado_adm,
            numero_socio=1001,
        )
        self.jugador1 = Jugador.objects.create(
            socio=self.socio1,
            categoria=self.categoria,
            estado=self.estado_dep,
            obra_social="OSDE",
        )

        self.persona_padre = Persona.objects.create(
            nombre="Jorge",
            apellido="Messi",
            dni="10101011",
            telefono="2219998877",
        )
        VinculoFamiliar.objects.create(
            jugador=self.jugador1,
            persona=self.persona_padre,
            relacion="Padre",
            responsable_legal=True,
        )

        from documental.models import Documento, EstadoDocumento, TipoDocumento

        self.tipo_apto = TipoDocumento.objects.filter(nombre="Apto Físico").first() or TipoDocumento.objects.create(
            nombre="Apto Físico", requiere_vencimiento=True
        )
        self.estado_vigente = EstadoDocumento.objects.filter(nombre="Vigente").first() or EstadoDocumento.objects.create(
            nombre="Vigente"
        )
        self.Documento = Documento

    def test_estado_jugador_sin_apto(self):
        url = reverse("jugador-planilla-estado", args=[self.jugador1.pk])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertFalse(res.data["apto_fisico_vigente"])

    def test_exportacion_bloqueada_sin_apto(self):
        url = reverse("jugador-planilla", args=[self.jugador1.pk])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("apto físico vigente", res.data["detail"])

    def test_exportacion_exitosa_con_apto_vigente(self):
        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)

        url_estado = reverse("jugador-planilla-estado", args=[self.jugador1.pk])
        res_estado = self.client.get(url_estado)
        self.assertEqual(res_estado.status_code, status.HTTP_200_OK)
        self.assertTrue(res_estado.data["apto_fisico_vigente"])

        url_planilla = reverse("jugador-planilla", args=[self.jugador1.pk])
        res_pdf = self.client.get(url_planilla)
        self.assertEqual(res_pdf.status_code, status.HTTP_200_OK)
        self.assertEqual(res_pdf["Content-Type"], "application/pdf")
        self.assertIn("planilla_jugador_10101010_Messi.pdf", res_pdf["Content-Disposition"])
        self.assertTrue(res_pdf.content.startswith(b"%PDF"))

    def test_exportacion_bloqueada_baja_completa_aunque_tenga_apto(self):
        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_baja.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_baja.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)
        self.jugador1.socio.deactivate()

        url_estado = reverse("jugador-planilla-estado", args=[self.jugador1.pk])
        res_estado = self.client.get(url_estado)
        self.assertEqual(res_estado.status_code, status.HTTP_200_OK)
        self.assertFalse(res_estado.data["apto_fisico_vigente"])

        url_planilla = reverse("jugador-planilla", args=[self.jugador1.pk])
        res_pdf = self.client.get(url_planilla)
        self.assertEqual(res_pdf.status_code, status.HTTP_400_BAD_REQUEST)

    def test_exportacion_categoria_sin_aptos_falla(self):
        url = reverse("categoria-planillas", args=[self.categoria.pk])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("No hay jugadores", res.data["detail"])

    def test_exportacion_categoria_con_aptos_retorna_pdf_consolidado(self):
        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)

        url = reverse("categoria-planillas", args=[self.categoria.pk])
        res = self.client.get(url)
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual(res["Content-Type"], "application/pdf")
        self.assertIn("planillas_jugadores_", res["Content-Disposition"])
        self.assertEqual(res["X-Total-Aptos"], "1")
        self.assertEqual(res["X-Total-Excluidos"], "0")
        self.assertTrue(res.content.startswith(b"%PDF"))

    def test_planillas_incluye_baja_parcial_con_etiqueta_y_soporta_filtro_en_categoria(self):
        import pypdfium2 as pdfium
        from padron.models import ESTADO_DEPORTIVO_INACTIVO

        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)
        inactivo, _ = EstadoDeportivo.objects.get_or_create(nombre=ESTADO_DEPORTIVO_INACTIVO)
        self.jugador1.estado = inactivo
        self.jugador1.save()

        res = self.client.get(
            reverse("categoria-planillas", args=[self.categoria.pk]),
            {"jugadores": str(self.jugador1.pk)},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("planillas_jugadores_categoria_primera_division_filtrado.pdf", res["Content-Disposition"])
        pdf_doc = pdfium.PdfDocument(res.content)
        text = "".join(pdf_doc[i].get_textpage().get_text_range() for i in range(len(pdf_doc)))
        self.assertIn("FICHA DE JUGADOR (BAJA PARCIAL)", text)

    def test_exportacion_liga_sin_aptos_falla(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador1.ligas.add(liga)
        res = self.client.get(reverse("liga-planillas", args=[liga.pk]))
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("la liga 'Liga Platense'", res.data["detail"])

    def test_exportacion_liga_con_aptos_retorna_pdf_consolidado(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador1.ligas.add(liga)
        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)

        res = self.client.get(reverse("liga-planillas", args=[liga.pk]))
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("planillas_jugadores_liga_lp.pdf", res["Content-Disposition"])
        self.assertEqual(res["X-Total-Aptos"], "1")
        self.assertEqual(res["X-Total-Excluidos"], "0")
        self.assertTrue(res.content.startswith(b"%PDF"))

    def test_planillas_incluye_baja_parcial_con_etiqueta_y_soporta_filtro_en_categoria(self):
        import pypdfium2 as pdfium
        from padron.models import ESTADO_DEPORTIVO_INACTIVO

        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)
        inactivo, _ = EstadoDeportivo.objects.get_or_create(nombre=ESTADO_DEPORTIVO_INACTIVO)
        self.jugador1.estado = inactivo
        self.jugador1.save()

        res = self.client.get(
            reverse("categoria-planillas", args=[self.categoria.pk]),
            {"jugadores": str(self.jugador1.pk)},
        )
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("planillas_jugadores_categoria_primera_division_filtrado.pdf", res["Content-Disposition"])
        pdf_doc = pdfium.PdfDocument(res.content)
        text = "".join(pdf_doc[i].get_textpage().get_text_range() for i in range(len(pdf_doc)))
        self.assertIn("FICHA DE JUGADOR (BAJA PARCIAL)", text)

    def test_exportacion_liga_filtra_por_jugadores(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador1.ligas.add(liga)
        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)
        url = reverse("liga-planillas", args=[liga.pk])

        res = self.client.get(url, {"jugadores": str(self.jugador1.pk)})
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertIn("planillas_jugadores_liga_lp_filtrado.pdf", res["Content-Disposition"])

        res = self.client.get(url, {"jugadores": "999999"})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("los jugadores filtrados de la liga 'Liga Platense'", res.data["detail"])

    def test_exportacion_liga_con_jugadores_invalidos_falla(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        url = reverse("liga-planillas", args=[liga.pk])
        res = self.client.get(url, {"jugadores": "1,abc"})
        self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(res.data["detail"], "Los jugadores seleccionados no son válidos.")

    def test_lista_de_ligas_indica_si_tiene_documentacion(self):
        liga = Liga.objects.create(nombre="Liga Platense", abreviatura="LP")
        self.jugador1.ligas.add(liga)
        res = self.client.get(reverse("liga-list"))
        self.assertFalse(res.data[0]["tiene_documentacion"])

        doc = self.Documento(
            persona=self.persona1,
            tipo_documento=self.tipo_apto,
            estado_documento=self.estado_vigente,
            nombre="apto_2026.pdf",
            fecha_vencimiento=timezone.now() + timedelta(days=90),
        )
        doc.archivoUrl.save("apto_2026.pdf", ContentFile(b"%PDF-1.4 mock content"), save=True)

        res = self.client.get(reverse("liga-detail", args=[liga.pk]))
        self.assertTrue(res.data["tiene_documentacion"])
