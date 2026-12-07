import re
from email.utils import formataddr, parseaddr
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template import Context, Template

from configuracion.models import ConfiguracionGeneral
from finanzas.pdf_utils import format_phone


HTML_EMAIL_TEMPLATE = """<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <style>
    body {
      font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Helvetica, Arial, sans-serif;
      background-color: #f1f5f9;
      margin: 0;
      padding: 28px 16px;
      color: #1e293b;
    }
    .card {
      max-width: 580px;
      margin: 0 auto;
      background: #ffffff;
      border-radius: 10px;
      border: 1px solid #cbd5e1;
      overflow: hidden;
    }
    .header {
      background-color: #0f172a;
      padding: 20px 28px;
      color: #f8fafc;
    }
    .header-table {
      width: 100%;
      border-collapse: collapse;
    }
    .header-logo-cell {
      width: 52px;
      vertical-align: middle;
      padding-right: 14px;
    }
    .header-logo {
      width: 44px;
      height: 44px;
      object-fit: contain;
      display: block;
    }
    .header-text-cell {
      vertical-align: middle;
    }
    .header h1 {
      margin: 0;
      font-size: 17px;
      font-weight: 700;
      color: #ffffff;
      letter-spacing: -0.01em;
    }
    .header p {
      margin: 2px 0 0;
      font-size: 12px;
      color: #94a3b8;
    }
    .content {
      padding: 28px;
      font-size: 14px;
      line-height: 1.65;
      color: #334155;
    }
    .subject-title {
      font-size: 17px;
      font-weight: 700;
      color: #0f172a;
      margin: 0 0 16px 0;
      padding-bottom: 12px;
      border-bottom: 1px solid #e2e8f0;
    }
    .message-body {
      white-space: pre-wrap;
      font-size: 14px;
      line-height: 1.7;
      color: #1e293b;
    }
    .signature {
      margin-top: 24px;
      padding-top: 14px;
      border-top: 1px solid #e2e8f0;
      font-size: 13px;
      color: #475569;
    }
    .signature strong {
      display: block;
      color: #0f172a;
      font-size: 13px;
      margin-top: 2px;
      white-space: pre-wrap;
    }
    .footer {
      background: #f8fafc;
      padding: 14px 28px;
      text-align: center;
      font-size: 11px;
      color: #64748b;
      border-top: 1px solid #e2e8f0;
    }
    .footer p {
      margin: 2px 0;
    }
  </style>
</head>
<body>
  <div class="card">
    <div class="header">
      <h1>{{ club }}</h1>
      <p>Comunicado institucional</p>
    </div>
    <div class="content">
      <h2 class="subject-title">{{ asunto }}</h2>
      <div class="message-body">{{ contenido }}</div>
      <div class="signature">
        <span>Atentamente,</span>
        <strong>{{ firma_linea }}</strong>
      </div>
    </div>
    <div class="footer">
      {% if club_whatsapp_url or club_email %}
      <p>
        {% if club_whatsapp_url %}WhatsApp: <a href="{{ club_whatsapp_url }}" style="color: #006493; text-decoration: underline;">{{ club_whatsapp_display }}</a>{% endif %}
        {% if club_whatsapp_url and club_email %} · {% endif %}
        {% if club_email %}{{ club_email }}{% endif %}
      </p>
      {% endif %}
      <p>Por consultas, comuníquese con secretaría.</p>
    </div>
  </div>
</body>
</html>
"""


def obtener_contacto_socio(socio):
    """
    Retorna una tupla: (email, nombre_destinatario, detalle_error)
    Si el socio es menor de 18 años, prioriza el contacto del responsable legal
    registrado en sus vínculos familiares.
    """
    persona = getattr(socio, "persona", None)
    if not persona:
        return None, "", "El socio no posee persona asociada"

    nombre_socio = f"{persona.nombre} {persona.apellido}".strip()
    edad = persona.edad

    # Si es menor de 18 años
    if edad is not None and edad < 18:
        jugador = getattr(socio, "jugador", None)
        if jugador:
            # Buscar responsable legal con email válido
            tutor = (
                jugador.vinculos_familiares.filter(
                    responsable_legal=True,
                    persona__email__isnull=False,
                )
                .exclude(persona__email="")
                .select_related("persona")
                .first()
            )
            if tutor and tutor.persona.email and "@" in tutor.persona.email:
                nombre_tutor = f"{tutor.persona.nombre} {tutor.persona.apellido}".strip()
                return tutor.persona.email.strip(), f"{nombre_tutor} (Responsable de {nombre_socio})", None

            # Si no hay responsable legal con email, buscar cualquier vínculo familiar con email
            otro_familiar = (
                jugador.vinculos_familiares.filter(
                    persona__email__isnull=False,
                )
                .exclude(persona__email="")
                .select_related("persona")
                .first()
            )
            if otro_familiar and otro_familiar.persona.email and "@" in otro_familiar.persona.email:
                nombre_fam = f"{otro_familiar.persona.nombre} {otro_familiar.persona.apellido}".strip()
                return otro_familiar.persona.email.strip(), f"{nombre_fam} (Contacto de {nombre_socio})", None

        # Si el menor tiene email propio registrado
        if persona.email and "@" in persona.email:
            return persona.email.strip(), nombre_socio, None

        return None, nombre_socio, "Socio menor de edad sin correo de contacto responsable registrado"

    # Mayor de edad (o sin fecha de nacimiento informada)
    if persona.email and "@" in persona.email:
        return persona.email.strip(), nombre_socio, None

    return None, nombre_socio, "El socio no tiene una dirección de correo electrónico válida"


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


def build_email_message(destinatario, asunto, contenido, adjuntos=None, connection=None):
    configuracion = ConfiguracionGeneral.load()
    club_nombre = configuracion.club_nombre or "Club Universitario de Berisso"
    asunto_completo = f"[C.U.B.] {asunto}" if asunto else "[C.U.B.] Comunicado institucional"
    default_from = getattr(settings, "DEFAULT_FROM_EMAIL", "sgcub.notificaciones@gmail.com")
    _, email_address = parseaddr(default_from)
    email_address = email_address or default_from
    nombre_remitente = (configuracion.email_nombre_remitente or "").strip() or club_nombre
    remitente = formataddr((nombre_remitente, email_address))

    firma_linea = (configuracion.email_firma or "").strip() or nombre_remitente

    club_whatsapp_url = whatsapp_url(configuracion.club_telefono)
    club_whatsapp_display = format_phone(configuracion.club_telefono) if club_whatsapp_url else ""
    club_email = (configuracion.club_email or "").strip()
    contacto_texto = " · ".join(
        item for item in (
            f"WhatsApp: {club_whatsapp_display} ({club_whatsapp_url})" if club_whatsapp_url else "",
            club_email,
        ) if item
    )

    html_content = Template(HTML_EMAIL_TEMPLATE).render(Context({
        "asunto": asunto,
        "club": nombre_remitente,
        "contenido": contenido,
        "firma_linea": firma_linea,
        "club_whatsapp_url": club_whatsapp_url,
        "club_whatsapp_display": club_whatsapp_display,
        "club_email": club_email,
    }))
    text_content = (
        f"{asunto}\n\n"
        f"{contenido}\n\n"
        f"--\n"
        f"Atentamente,\n"
        f"{firma_linea}"
        + (f"\n\n{contacto_texto}" if contacto_texto else "")
    )

    message = EmailMultiAlternatives(
        subject=asunto_completo,
        body=text_content,
        from_email=remitente,
        to=[destinatario],
        connection=connection,
    )
    message.attach_alternative(html_content, "text/html")
    for item in adjuntos or []:
        message.attach(*item)
    return message
