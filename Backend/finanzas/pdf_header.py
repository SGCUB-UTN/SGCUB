from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, Table, TableStyle

from configuracion.services import club_name

from .receipts import get_club_logo_flowable

LOGO_COLUMN = 30 * mm
LOGO_SIZE = 24 * mm
MUTED = colors.HexColor("#5f6368")


def report_header(title, meta_lines, width):
    styles = getSampleStyleSheet()
    club_style = ParagraphStyle("Club", parent=styles["Normal"], textColor=MUTED)
    title_style = ParagraphStyle("Titulo", parent=styles["Title"], alignment=0, spaceBefore=0, spaceAfter=2)
    meta_style = ParagraphStyle("Meta", parent=styles["Normal"], textColor=MUTED)
    text = [
        Paragraph(escape(club_name()), club_style),
        Paragraph(escape(title), title_style),
        *(Paragraph(escape(line), meta_style) for line in meta_lines if line),
    ]
    logo = get_club_logo_flowable(max_width=LOGO_SIZE, max_height=LOGO_SIZE)
    if logo is None:
        return text
    block = Table([[logo, text]], colWidths=[LOGO_COLUMN, width - LOGO_COLUMN], hAlign="LEFT")
    block.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    return [block]
