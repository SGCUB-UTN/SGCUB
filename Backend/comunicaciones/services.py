import base64
import io
import os
import re
from dataclasses import dataclass
from email.mime.image import MIMEImage
from email.utils import formataddr, parseaddr
from functools import lru_cache

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.core.mail.message import SafeMIMEMultipart
from django.db.models import Prefetch
from django.template import Context, Template

from configuracion.models import ConfiguracionGeneral
from finanzas.pdf_utils import format_phone

LOGO_CID = "escudo-club"
LOGO_SIZE = 96
LOGO_FALLBACK = os.path.join(settings.BASE_DIR, "configuracion", "fixtures", "escudo-sin-fondo.png")
FONT_STACK = "Inter, -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif"

HTML_EMAIL_TEMPLATE = """<!DOCTYPE html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{{ asunto }}</title>
</head>
<body style="margin: 0; padding: 0; background-color: #eff4ff;">
  <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="background-color: #eff4ff;">
    <tr>
      <td align="center" style="padding: 24px 12px;">
        <table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width: 600px; background-color: #ffffff; border: 1px solid #bec8d2; border-radius: 8px; border-collapse: separate;">
          <tr>
            <td style="height: 4px; background-color: #006493; border-radius: 8px 8px 0 0; font-size: 0; line-height: 0;">&nbsp;</td>
          </tr>
          <tr>
            <td style="padding: 20px 28px; border-bottom: 1px solid #dde3ea;">
              <table role="presentation" cellpadding="0" cellspacing="0" border="0">
                <tr>
                  {% if logo_src %}
                  <td style="padding-right: 14px; vertical-align: middle;">
                    <img src="{{ logo_src }}" width="48" height="48" alt="Escudo de {{ club }}" style="display: block; width: 48px; height: 48px; border: 0;">
                  </td>
                  {% endif %}
                  <td style="vertical-align: middle; font-family: {{ font }}; font-size: 18px; line-height: 1.3; font-weight: 700; color: #006493;">
                    {{ club }}
                  </td>
                </tr>
              </table>
            </td>
          </tr>
          <tr>
            <td style="padding: 28px; font-family: {{ font }}; color: #0b1c30;">
              <h1 style="margin: 0 0 16px 0; font-size: 20px; line-height: 1.3; font-weight: 700; color: #0b1c30;">{{ asunto }}</h1>
              <div style="font-size: 16px; line-height: 1.6; white-space: pre-wrap;">{{ contenido }}</div>
              <p style="margin: 24px 0 0 0; font-size: 16px; line-height: 1.6;">
                Atentamente,<br>
                <strong style="white-space: pre-wrap;">{{ firma_linea }}</strong>
              </p>
            </td>
          </tr>
          <tr>
            <td style="padding: 16px 28px; background-color: #f8f9ff; border-top: 1px solid #dde3ea; border-radius: 0 0 8px 8px; font-family: {{ font }}; font-size: 14px; line-height: 1.5; color: #3e4850;">
              {% if club_email %}
              <p style="margin: 0;">Por consultas, respondé este email o escribinos a <a href="mailto:{{ club_email }}" style="color: #006493;">{{ club_email }}</a>.</p>
              {% else %}
              <p style="margin: 0;">Por consultas, acercate a la secretaría del club.</p>
              {% endif %}
              {% if club_whatsapp_url %}
              <p style="margin: 4px 0 0 0;">WhatsApp: <a href="{{ club_whatsapp_url }}" style="color: #006493;">{{ club_whatsapp_display }}</a></p>
              {% endif %}
            </td>
          </tr>
        </table>
      </td>
    </tr>
  </table>
</body>
</html>
"""


def club_logo_source():
    configuracion = ConfiguracionGeneral.load()
    path = ""
    if configuracion.club_logo:
        try:
            path = configuracion.club_logo.path
        except (NotImplementedError, ValueError):
            path = ""
    if not path or not os.path.exists(path) or os.path.splitext(path)[1].lower() not in (".png", ".jpg", ".jpeg", ".webp"):
        path = LOGO_FALLBACK
    return path if os.path.exists(path) else ""


@lru_cache(maxsize=4)
def scaled_logo(path, modified):
    from PIL import Image

    with Image.open(path) as image:
        image = image.convert("RGBA")
        image.thumbnail((LOGO_SIZE, LOGO_SIZE))
        canvas = Image.new("RGBA", (LOGO_SIZE, LOGO_SIZE), (255, 255, 255, 0))
        canvas.paste(image, ((LOGO_SIZE - image.width) // 2, (LOGO_SIZE - image.height) // 2), image)
        output = io.BytesIO()
        canvas.save(output, format="PNG", optimize=True)
    return output.getvalue()


def email_logo():
    path = club_logo_source()
    if not path:
        return None
    try:
        return scaled_logo(path, os.path.getmtime(path))
    except (OSError, ValueError):
        return None


def valid_email(value):
    value = (value or "").strip()
    return value if "@" in value else ""


FAMILY_CONTACT_ORDER = ("-remitente_notificaciones", "-responsable_legal", "pk")


@dataclass(frozen=True)
class MailContact:
    email: str | None
    nombre: str
    destinatario: str
    motivo: str | None = None


def full_name(persona):
    return f"{persona.nombre} {persona.apellido}".strip()


def family_mail_contact(jugador):
    if "vinculos_familiares" in getattr(jugador, "_prefetched_objects_cache", {}):
        vinculos = sorted(
            jugador.vinculos_familiares.all(),
            key=lambda vinculo: (not vinculo.remitente_notificaciones, not vinculo.responsable_legal, vinculo.pk),
        )
    else:
        vinculos = (
            jugador.vinculos_familiares.select_related("persona")
            .exclude(persona__email__isnull=True)
            .exclude(persona__email="")
            .order_by(*FAMILY_CONTACT_ORDER)
        )
    return next((vinculo for vinculo in vinculos if valid_email(vinculo.persona.email)), None)


def resolve_mail_contact(socio):
    persona = getattr(socio, "persona", None)
    if not persona:
        return MailContact(None, "", "", "El socio no posee persona asociada")

    nombre_socio = full_name(persona)
    propio = valid_email(persona.email)
    edad = persona.edad

    if edad is not None and edad < 18:
        jugador = getattr(socio, "jugador", None)
        familiar = family_mail_contact(jugador) if jugador else None
        if familiar:
            rol = "Responsable" if familiar.responsable_legal else "Contacto"
            return MailContact(
                valid_email(familiar.persona.email),
                familiar.persona.nombre.strip(),
                f"{full_name(familiar.persona)} ({rol} de {nombre_socio})",
            )
        if propio:
            return MailContact(propio, persona.nombre.strip(), nombre_socio)
        return MailContact(None, persona.nombre.strip(), nombre_socio, "Socio menor de edad sin correo de contacto responsable registrado")

    if propio:
        return MailContact(propio, persona.nombre.strip(), nombre_socio)
    return MailContact(None, persona.nombre.strip(), nombre_socio, "El socio no tiene una dirección de correo electrónico válida")


MAIL_VARIABLES = ("nombre", "socio", "club")
VARIABLE_PATTERN = re.compile(r"\{(\w+)\}")
SAMPLE_VARIABLES = {"nombre": "Laura", "socio": "Tomás Pérez"}
DEFAULT_CLUB_NAME = "Club Universitario de Berisso"


def club_display_name():
    return ConfiguracionGeneral.load().club_nombre or DEFAULT_CLUB_NAME


def unknown_variables(text):
    return sorted({name for name in VARIABLE_PATTERN.findall(text or "") if name not in MAIL_VARIABLES})


def personalize(text, values):
    return VARIABLE_PATTERN.sub(lambda match: values.get(match.group(1), match.group(0)), text or "")


def socio_variables(socio):
    values = {"club": club_display_name()}
    if socio is not None and getattr(socio, "persona", None):
        contact = resolve_mail_contact(socio)
        values.update(nombre=contact.nombre or socio.persona.nombre.strip(), socio=full_name(socio.persona))
    return values


def obtener_contacto_socio(socio):
    contact = resolve_mail_contact(socio)
    return contact.email, contact.destinatario, contact.motivo


def mail_contacts(socios):
    from padron.models import VinculoFamiliar

    queryset = socios.select_related("persona", "jugador").prefetch_related(
        Prefetch("jugador__vinculos_familiares", queryset=VinculoFamiliar.objects.select_related("persona"))
    )
    contacts = {}
    for socio in queryset:
        email, destinatario, error = obtener_contacto_socio(socio)
        contacts[socio.pk] = {"email": email or "", "destinatario": destinatario, "motivo": error or ""}
    return contacts


def _clean_local_15(num):
    if len(num) == 12:
        if num.startswith("1115"):
            return f"11{num[4:]}"
        if num[3:5] == "15":
            return f"{num[:3]}{num[5:]}"
        if num[4:6] == "15":
            return f"{num[:4]}{num[6:]}"
    if len(num) == 10 and num.startswith("15"):
        return num[2:]
    return num


def whatsapp_phone_digits(phone):
    digits = re.sub(r"\D", "", str(phone or ""))
    if not digits:
        return None
    if digits.startswith("00"):
        digits = digits[2:]
    if digits.startswith("54"):
        rest = digits[2:]
        if rest.startswith("9"):
            rest = rest[1:]
        if rest.startswith("0"):
            rest = rest[1:]
        return f"549{_clean_local_15(rest)}"
    if digits.startswith("0"):
        digits = digits[1:]
    digits = _clean_local_15(digits)
    if len(digits) == 10:
        return f"549{digits}"
    if len(digits) == 7:
        return f"549221{digits}"
    if len(digits) == 8:
        return f"54911{digits}"
    if len(digits) == 11 and digits.startswith("9"):
        return f"54{digits}"
    return digits


def whatsapp_url(phone):
    digits = whatsapp_phone_digits(phone)
    return f"https://wa.me/{digits}" if digits else ""


def email_parts(asunto, contenido, logo_src=""):
    configuracion = ConfiguracionGeneral.load()
    club_nombre = configuracion.club_nombre or DEFAULT_CLUB_NAME
    default_from = getattr(settings, "DEFAULT_FROM_EMAIL", "sgcub.notificaciones@gmail.com")
    _, email_address = parseaddr(default_from)
    email_address = email_address or default_from
    nombre_remitente = (configuracion.email_nombre_remitente or "").strip() or club_nombre
    firma_linea = (configuracion.email_firma or "").strip() or nombre_remitente
    club_whatsapp_url = whatsapp_url(configuracion.club_telefono)
    club_whatsapp_display = format_phone(configuracion.club_telefono) if club_whatsapp_url else ""
    club_email = valid_email(configuracion.club_email)

    html = Template(HTML_EMAIL_TEMPLATE).render(Context({
        "asunto": asunto,
        "club": nombre_remitente,
        "contenido": contenido,
        "firma_linea": firma_linea,
        "club_whatsapp_url": club_whatsapp_url,
        "club_whatsapp_display": club_whatsapp_display,
        "club_email": club_email,
        "logo_src": logo_src,
        "font": FONT_STACK,
    }))
    consultas = (
        f"Por consultas, respondé este email o escribinos a {club_email}."
        if club_email
        else "Por consultas, acercate a la secretaría del club."
    )
    whatsapp = f"\nWhatsApp: {club_whatsapp_display} ({club_whatsapp_url})" if club_whatsapp_url else ""
    text = f"{asunto}\n\n{contenido}\n\nAtentamente,\n{firma_linea}\n\n--\n{consultas}{whatsapp}"
    return {
        "asunto": f"[C.U.B.] {asunto}" if asunto else "[C.U.B.] Comunicado institucional",
        "remitente": formataddr((nombre_remitente, email_address)),
        "responder_a": club_email,
        "html": html,
        "texto": text,
    }


def email_preview(asunto, contenido, socio=None):
    values = socio_variables(socio) if socio is not None else {**SAMPLE_VARIABLES, "club": club_display_name()}
    logo = email_logo()
    logo_src = f"data:image/png;base64,{base64.b64encode(logo).decode()}" if logo else ""
    parts = email_parts(personalize(asunto, values), personalize(contenido, values), logo_src)
    return {key: parts[key] for key in ("asunto", "remitente", "responder_a", "html")}


class InstitutionalEmail(EmailMultiAlternatives):
    def __init__(self, *args, logo=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.logo = logo

    def _create_alternatives(self, msg):
        msg = super()._create_alternatives(msg)
        if not self.logo or not self.alternatives:
            return msg
        parts = msg.get_payload()
        related = SafeMIMEMultipart(_subtype="related", encoding=self.encoding or settings.DEFAULT_CHARSET)
        related.attach(parts[-1])
        image = MIMEImage(self.logo, _subtype="png")
        image.add_header("Content-ID", f"<{LOGO_CID}>")
        image.add_header("Content-Disposition", "inline")
        related.attach(image)
        parts[-1] = related
        return msg


def build_email_message(destinatario, asunto, contenido, adjuntos=None, connection=None):
    logo = email_logo()
    parts = email_parts(asunto, contenido, f"cid:{LOGO_CID}" if logo else "")
    message = InstitutionalEmail(
        subject=parts["asunto"],
        body=parts["texto"],
        from_email=parts["remitente"],
        to=[destinatario],
        reply_to=[parts["responder_a"]] if parts["responder_a"] else None,
        connection=connection,
        logo=logo,
    )
    message.attach_alternative(parts["html"], "text/html")
    for item in adjuntos or []:
        message.attach(*item)
    return message
