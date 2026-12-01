import unicodedata
from collections import Counter
from datetime import date

from django.utils import timezone

from configuracion.models import ConfiguracionGeneral
from configuracion.services import category_label as category_model_label
from padron.models import (
    ESTADO_ADMINISTRATIVO_ACTIVO,
    ESTADO_DEPORTIVO_ACTIVO,
    Docente,
    Jugador,
)

from padron.contacts import family_contacts

from .models import Documento, TipoDocumento, _local_date

PERFIL_JUGADOR = "jugador"
PERFIL_DOCENTE = "docente"

VIGENTE = "vigente"
POR_VENCER = "por_vencer"
VENCIDO = "vencido"
FALTANTE = "faltante"
DISQUALIFYING_STATES = {VENCIDO, FALTANTE}
INHABILITADA = "inhabilitada"
AL_DIA = "al_dia"
SITUATIONS = (INHABILITADA, POR_VENCER, AL_DIA)
PROFILES = (PERFIL_JUGADOR, PERFIL_DOCENTE)

NO_CATEGORY = "none"
GENDER_PREFIX = "gender:"
GENDER_LABELS = {"M": "Masc.", "F": "Fem."}


class PadronFilterError(ValueError):
    pass


def document_state(document, today, alert_days):
    if document is None:
        return FALTANTE
    if document.fecha_vencimiento is None:
        return VIGENTE
    days_left = (_local_date(document.fecha_vencimiento) - today).days
    if days_left < 0:
        return VENCIDO
    if days_left <= alert_days:
        return POR_VENCER
    return VIGENTE


def serialize_categoria(categoria):
    return {"categoria_id": categoria.categoria_id, "nombre": categoria.nombre, "genero": categoria.genero}


def is_minor(persona):
    return persona.edad is not None and persona.edad < MINOR_AGE


def active_profiles():
    jugadores = Jugador.objects.filter(estado__nombre=ESTADO_DEPORTIVO_ACTIVO).select_related(
        "socio__persona", "categoria"
    ).prefetch_related("vinculos_familiares__persona")
    docentes = Docente.objects.filter(estado__nombre=ESTADO_ADMINISTRATIVO_ACTIVO).select_related("persona").prefetch_related(
        "categorias_docente__categoria"
    )
    profiles = [
        {
            "perfil": PERFIL_JUGADOR,
            "perfil_id": jugador.jugador_id,
            "socio_id": jugador.socio.socio_id,
            "persona": jugador.socio.persona,
            "categorias": [serialize_categoria(jugador.categoria)],
            "url_perfil": f"/padron/jugadores/{jugador.jugador_id}",
            "menor": is_minor(jugador.socio.persona),
            "contactos": family_contacts(jugador),
        }
        for jugador in jugadores
    ]
    profiles += [
        {
            "perfil": PERFIL_DOCENTE,
            "perfil_id": docente.docente_id,
            "socio_id": None,
            "persona": docente.persona,
            "categorias": sorted(
                (serialize_categoria(asignacion.categoria) for asignacion in docente.categorias_docente.all()),
                key=lambda categoria: categoria["nombre"],
            ),
            "url_perfil": f"/padron/docentes/{docente.docente_id}",
            "menor": False,
            "contactos": [],
        }
        for docente in docentes
    ]
    return profiles


def latest_documents(persona_ids, tipos):
    documents = Documento.objects.filter(persona_id__in=persona_ids, tipo_documento__in=tipos).only(
        "id_documento", "persona_id", "tipo_documento_id", "fecha_vencimiento", "archivoUrl"
    ).order_by("id_documento")
    return {(document.persona_id, document.tipo_documento_id): document for document in documents}


def applies_to(tipo, perfil):
    return tipo.aplica_jugador if perfil == PERFIL_JUGADOR else tipo.aplica_docente


def serialize_document(tipo, document, today, alert_days):
    return {
        "tipo_documento": tipo.id_tipo_documento,
        "tipo_documento_nombre": tipo.nombre,
        "obligatorio": tipo.obligatorio,
        "id_documento": document.id_documento if document else None,
        "archivo_url": document.archivoUrl.url if document and document.archivoUrl else None,
        "estado": document_state(document, today, alert_days),
        "fecha_vencimiento": _local_date(document.fecha_vencimiento) if document and document.fecha_vencimiento else None,
    }


STATE_SEVERITY = (VENCIDO, FALTANTE, POR_VENCER, VIGENTE)


def documentation_statuses(persona_ids, perfil):
    today = timezone.localdate()
    alert_days = ConfiguracionGeneral.load().dias_alerta_documentos
    tipos = [tipo for tipo in TipoDocumento.objects.filter(activo=True) if applies_to(tipo, perfil)]
    documents = latest_documents(persona_ids, tipos)

    statuses = {}
    for persona_id in persona_ids:
        counts = Counter(
            document_state(document, today, alert_days)
            for tipo in tipos
            for document in [documents.get((persona_id, tipo.id_tipo_documento))]
            if tipo.obligatorio or document
        )
        estado = next((state for state in STATE_SEVERITY if counts[state]), VIGENTE)
        statuses[persona_id] = {
            "estado": estado,
            "vencidos": counts[VENCIDO],
            "faltantes": counts[FALTANTE],
            "por_vencer": counts[POR_VENCER],
        }
    return statuses


def build_padron_documental():
    today = timezone.localdate()
    alert_days = ConfiguracionGeneral.load().dias_alerta_documentos
    tipos = list(TipoDocumento.objects.filter(activo=True).order_by("-obligatorio", "nombre"))
    profiles = active_profiles()
    documents = latest_documents({profile["persona"].persona_id for profile in profiles}, tipos)

    personas = []
    for profile in profiles:
        persona = profile.pop("persona")
        documentos = []
        for tipo in tipos:
            document = documents.get((persona.persona_id, tipo.id_tipo_documento))
            if applies_to(tipo, profile["perfil"]) and (tipo.obligatorio or document):
                documentos.append(serialize_document(tipo, document, today, alert_days))
        personas.append({
            **profile,
            "clave": f"{profile['perfil']}-{profile['perfil_id']}",
            "persona_id": persona.persona_id,
            "nombre": persona.nombre,
            "apellido": persona.apellido,
            "dni": persona.dni,
            "email": persona.email or "",
            "telefono": persona.telefono or "",
            "habilitado": not any(
                documento["obligatorio"] and documento["estado"] in DISQUALIFYING_STATES for documento in documentos
            ),
            "documentos": documentos,
        })

    personas.sort(key=lambda persona: (persona["apellido"].lower(), persona["nombre"].lower(), persona["clave"]))
    return {"dias_alerta": alert_days, "personas": personas}


def normalize_text(value):
    text = unicodedata.normalize("NFD", str(value or ""))
    return " ".join("".join(char for char in text if not unicodedata.combining(char)).lower().split())


def matches_search(query, fields):
    haystack = normalize_text(" ".join(str(field) for field in fields if field is not None))
    return all(term in haystack for term in normalize_text(query).split())


def person_situation(persona):
    if not persona["habilitado"]:
        return INHABILITADA
    return POR_VENCER if any(documento["estado"] != VIGENTE for documento in persona["documentos"]) else AL_DIA


def pending_documents(persona):
    pending = [documento for documento in persona["documentos"] if documento["estado"] != VIGENTE]
    return sorted(pending, key=lambda documento: (STATE_SEVERITY.index(documento["estado"]), documento["fecha_vencimiento"] or date.min))


def parse_padron_filters(params):
    situacion = params.get("situacion") or None
    perfil = params.get("perfil") or None
    tipo = params.get("tipo") or None
    categoria = params.get("categoria") or None
    if situacion and situacion not in SITUATIONS:
        raise PadronFilterError(f"La situación debe ser una de: {', '.join(SITUATIONS)}.")
    if perfil and perfil not in PROFILES:
        raise PadronFilterError(f"El perfil debe ser uno de: {', '.join(PROFILES)}.")
    if tipo and not tipo.isdigit():
        raise PadronFilterError("El tipo de documento debe ser un número.")
    if categoria and categoria != NO_CATEGORY:
        gender = categoria.removeprefix(GENDER_PREFIX) if categoria.startswith(GENDER_PREFIX) else None
        if gender is not None and gender not in GENDER_LABELS:
            raise PadronFilterError("El género de la categoría debe ser M o F.")
        if gender is None and not categoria.isdigit():
            raise PadronFilterError("La categoría debe ser un número, none o gender:M/F.")
    return {"situacion": situacion, "perfil": perfil, "tipo": int(tipo) if tipo else None, "categoria": categoria, "q": params.get("q", "")}


def category_matches(persona, categoria):
    categorias = persona["categorias"]
    if not categoria:
        return True
    if categoria == NO_CATEGORY:
        return not categorias
    if categoria.startswith(GENDER_PREFIX):
        return any(item["genero"] == categoria.removeprefix(GENDER_PREFIX) for item in categorias)
    return any(item["categoria_id"] == int(categoria) for item in categorias)


def filter_personas(personas, situacion=None, perfil=None, tipo=None, categoria=None, q=""):
    return [
        persona
        for persona in personas
        if (not situacion or person_situation(persona) == situacion)
        and (not perfil or persona["perfil"] == perfil)
        and (not tipo or any(documento["tipo_documento"] == tipo for documento in persona["documentos"]))
        and category_matches(persona, categoria)
        and matches_search(q, [persona["apellido"], persona["nombre"], persona["dni"]])
    ]


def category_label(categoria):
    gender = GENDER_LABELS.get(categoria["genero"])
    return f"{categoria['nombre']} ({gender})" if gender else categoria["nombre"]


def most_affected_categories(personas):
    labels = {}
    counts = {}
    for persona in personas:
        situation = person_situation(persona)
        for categoria in persona["categorias"]:
            labels[categoria["categoria_id"]] = category_label(categoria)
            counts.setdefault(categoria["categoria_id"], Counter())[situation] += 1
    affected = [
        {
            "categoria_id": categoria_id,
            "categoria": labels[categoria_id],
            "inhabilitados": situations[INHABILITADA],
            "por_vencer": situations[POR_VENCER],
            "total": sum(situations.values()),
        }
        for categoria_id, situations in counts.items()
        if situations[INHABILITADA] or situations[POR_VENCER]
    ]
    return sorted(affected, key=lambda item: (-item["inhabilitados"], -item["por_vencer"], item["categoria"]))


def padron_summary(personas):
    disabled = [persona for persona in personas if not persona["habilitado"]]
    situations = Counter(person_situation(persona) for persona in personas)
    return {
        "total": len(personas),
        "habilitados": len(personas) - len(disabled),
        "inhabilitados": len(disabled),
        "inhabilitados_por_perfil": {perfil: sum(persona["perfil"] == perfil for persona in disabled) for perfil in PROFILES},
        "cumplimiento": round((len(personas) - len(disabled)) * 100 / len(personas), 1) if personas else 100.0,
        "por_vencer": situations[POR_VENCER],
        "al_dia": situations[AL_DIA],
        "categorias_afectadas": most_affected_categories(personas),
    }


MINOR_AGE = 18


class TemplateSubjectError(Exception):
    pass


def default_template_legend(document_name):
    return f"Declaro haber recibido y leído {document_name}, y presto conformidad con su contenido."


def template_subject(tipo, persona, guardian_ids=None):
    jugador = getattr(getattr(persona, "socio", None), "jugador", None)
    if jugador and tipo.aplica_jugador:
        minor = is_minor(persona)
        guardians = []
        if minor:
            guardians = list(
                jugador.vinculos_familiares.filter(responsable_legal=True)
                .select_related("persona")
                .order_by("vinculo_familiar_id")
            )
            if guardian_ids is not None:
                selected = [guardian for guardian in guardians if guardian.vinculo_familiar_id in guardian_ids]
                if guardians and not selected:
                    raise TemplateSubjectError("Seleccioná al menos un responsable legal para firmar.")
                guardians = selected
        return {
            "persona": persona,
            "perfil": PERFIL_JUGADOR,
            "categoria": category_model_label(jugador.categoria),
            "menor": minor,
            "responsable": guardians[0] if guardians else None,
            "responsables": guardians,
            "contactos": family_contacts(jugador) if minor else [],
        }
    if getattr(persona, "docente", None) and tipo.aplica_docente:
        return {
            "persona": persona,
            "perfil": PERFIL_DOCENTE,
            "categoria": None,
            "menor": False,
            "responsable": None,
            "responsables": [],
            "contactos": [],
        }
    raise TemplateSubjectError(f'El documento "{tipo.nombre}" no se pide a esta persona.')


def template_recipient(subject):
    guardian = subject["responsable"]
    contact = guardian.persona if guardian else subject["persona"]
    return {
        "nombre": f"{contact.nombre} {contact.apellido}",
        "telefono": contact.telefono,
        "es_responsable_legal": guardian is not None,
        "persona_nombre": subject["persona"].nombre,
        "telefono_propio": subject["persona"].telefono or "",
        "menor": subject["menor"],
        "contactos": subject["contactos"],
        "responsables_legales": [
            {
                "id": item.vinculo_familiar_id,
                "nombre": f"{item.persona.nombre} {item.persona.apellido}".strip(),
                "dni": item.persona.dni,
                "relacion": item.relacion or "",
            }
            for item in subject.get("responsables", [])
        ],
    }
