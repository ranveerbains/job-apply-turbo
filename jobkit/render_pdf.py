"""PDF rendering with reportlab: single column, selectable text, standard headings.

Built-in Helvetica covers Western European text. When a document needs other
characters, `documents.font_path` or a common system TrueType font is used; if
none covers them the build stops with a clear message.
"""

from __future__ import annotations

import io
from html import escape
from pathlib import Path

from .errors import ConfigError, EnvError
from .resume import display_link

# (regular, bold) candidates tried in order when Helvetica lacks a character.
SYSTEM_FONTS = [
    ("/System/Library/Fonts/Supplemental/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial Bold.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf", "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"),
    ("/usr/share/fonts/noto/NotoSans-Regular.ttf", "/usr/share/fonts/noto/NotoSans-Bold.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf"),
    ("C:/Windows/Fonts/arial.ttf", "C:/Windows/Fonts/arialbd.ttf"),
    ("C:/Windows/Fonts/segoeui.ttf", "C:/Windows/Fonts/segoeuib.ttf"),
    # Wide coverage (CJK and more) but no bold face: last resort.
    ("/System/Library/Fonts/Supplemental/Arial Unicode.ttf", None),
    ("/Library/Fonts/Arial Unicode.ttf", None),
    ("/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc", None),
]
INK = "#1f1f1f"
MUTED = "#555555"
RULE = "#9a9a9a"


def _rl():
    try:
        import reportlab  # noqa: F401
    except ImportError:
        raise EnvError("reportlab is not installed. Run ./jk install")


def needs_unicode_font(text: str) -> list:
    """Characters Helvetica (WinAnsi encoding) cannot show."""
    bad = []
    for ch in set(text or ""):
        if ch in "\n\r\t":
            continue
        try:
            ch.encode("cp1252")
        except UnicodeEncodeError:
            bad.append(ch)
    return sorted(bad)


def _covers(path: str, chars) -> bool:
    from reportlab.pdfbase.ttfonts import TTFont
    try:
        face = TTFont("probe", path).face
    except Exception:
        return False
    return all(ord(c) in face.charToGlyph for c in chars)


def pick_fonts(text: str, font_path=None, base_dir=None) -> dict:
    """{'regular', 'bold', 'italic'} font names, registering a TrueType font if needed."""
    _rl()
    missing = needs_unicode_font(text)
    if not missing:
        return {"regular": "Helvetica", "bold": "Helvetica-Bold", "italic": "Helvetica-Oblique", "file": None}
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    candidates = []
    if font_path:
        path = Path(font_path).expanduser()
        if not path.is_absolute() and base_dir:
            path = Path(base_dir) / path
        if not path.exists():
            raise ConfigError(f"documents.font_path {font_path} does not exist")
        candidates.append((str(path), None))
    candidates += SYSTEM_FONTS
    for regular, bold in candidates:
        if not Path(regular).exists() or not _covers(regular, missing):
            continue
        bold = bold if bold and Path(bold).exists() and _covers(bold, missing) else regular
        pdfmetrics.registerFont(TTFont("JKSans", regular))
        pdfmetrics.registerFont(TTFont("JKSans-Bold", bold))
        pdfmetrics.registerFontFamily("JKSans", normal="JKSans", bold="JKSans-Bold",
                                      italic="JKSans", boldItalic="JKSans-Bold")
        return {"regular": "JKSans", "bold": "JKSans-Bold", "italic": "JKSans", "file": regular}
    sample = "".join(missing[:10])
    raise ConfigError(f"your documents use characters the built-in font cannot show ({sample!r}) and no "
                      "installed font covers them. Set documents.font_path in config.yaml to a .ttf that does")


def _styles(fonts: dict, base: float = 10):
    from reportlab.lib.colors import HexColor
    from reportlab.lib.enums import TA_RIGHT
    from reportlab.lib.styles import ParagraphStyle
    ink, muted = HexColor(INK), HexColor(MUTED)
    reg, bold = fonts["regular"], fonts["bold"]
    return {
        "name": ParagraphStyle("name", fontName=bold, fontSize=base + 9, leading=base + 12, textColor=ink),
        "headline": ParagraphStyle("headline", fontName=reg, fontSize=base + 1, leading=base + 4, textColor=muted),
        "contact": ParagraphStyle("contact", fontName=reg, fontSize=base - 1, leading=base + 2.5, textColor=muted),
        "heading": ParagraphStyle("heading", fontName=bold, fontSize=base + 0.5, leading=base + 3, textColor=ink,
                                  spaceBefore=9, spaceAfter=1),
        "body": ParagraphStyle("body", fontName=reg, fontSize=base, leading=base * 1.32, textColor=ink),
        "entry": ParagraphStyle("entry", fontName=reg, fontSize=base, leading=base * 1.32, textColor=ink),
        "entry_right": ParagraphStyle("entry_right", fontName=reg, fontSize=base, leading=base * 1.32,
                                      textColor=muted, alignment=TA_RIGHT),
        "bullet": ParagraphStyle("bullet", fontName=reg, fontSize=base, leading=base * 1.32, textColor=ink,
                                 leftIndent=12, bulletIndent=2, spaceBefore=1),
        "letter": ParagraphStyle("letter", fontName=reg, fontSize=base + 1, leading=(base + 1) * 1.38,
                                 textColor=ink, spaceAfter=9),
    }


def _esc(value) -> str:
    return escape(str(value or ""), quote=False)


def _entry_header_class():
    from reportlab.platypus import Flowable, Paragraph

    class EntryHeader(Flowable):
        """Title, organisation and place on the left; dates on the right of the first line."""

        def __init__(self, left: str, right: str, style, right_style):
            super().__init__()
            self.left, self.right, self.style, self.right_style = left, right, style, right_style

        def wrap(self, avail_width, avail_height):
            from reportlab.pdfbase.pdfmetrics import stringWidth
            self.width = avail_width
            date_width = stringWidth(self.right, self.right_style.fontName, self.right_style.fontSize) if self.right else 0
            self.para = Paragraph(self.left, self.style)
            _, self.height = self.para.wrap(avail_width - date_width - (14 if date_width else 0), avail_height)
            self.date = Paragraph(_esc(self.right), self.right_style) if self.right else None
            if self.date:
                self.date.wrap(avail_width, avail_height)
            return avail_width, self.height

        def draw(self):
            self.para.drawOn(self.canv, 0, 0)
            if self.date:
                self.date.drawOn(self.canv, 0, self.height - self.date.height)

    return EntryHeader


def _page_size(paper: str):
    from reportlab.lib.pagesizes import A4, LETTER
    return LETTER if str(paper).lower() == "letter" else A4


def _build(story, paper: str, title: str, author: str) -> bytes:
    from reportlab.lib.units import mm
    from reportlab.platypus import SimpleDocTemplate
    buffer = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buffer, pagesize=_page_size(paper), leftMargin=margin, rightMargin=margin,
                            topMargin=14 * mm, bottomMargin=14 * mm, title=title, author=author,
                            subject=title, creator="jobkit", invariant=1)
    doc.build(story)
    return buffer.getvalue()


def _header(model: dict, styles, fonts, story, headline: str = ""):
    from reportlab.platypus import Paragraph, Spacer
    story.append(Paragraph(_esc(model["name"]), styles["name"]))
    if headline:
        story.append(Paragraph(_esc(headline), styles["headline"]))
    parts = []
    for part in model["contact"]:
        if part.startswith("http"):
            parts.append(f'<a href="{escape(part, quote=True)}">{_esc(display_link(part))}</a>')
        else:
            parts.append(_esc(part))
    if parts:
        story.append(Spacer(1, 2))
        story.append(Paragraph("  |  ".join(parts), styles["contact"]))


def _heading(title: str, styles, story):
    from reportlab.lib.colors import HexColor
    from reportlab.platypus import HRFlowable, Paragraph
    story.append(Paragraph(_esc(title.upper()), styles["heading"]))
    story.append(HRFlowable(width="100%", thickness=0.6, color=HexColor(RULE), spaceBefore=1, spaceAfter=4))


def resume_pdf(model: dict, paper: str, fonts: dict) -> bytes:
    _rl()
    from reportlab.platypus import KeepTogether, Paragraph, Spacer
    styles = _styles(fonts)
    EntryHeader = _entry_header_class()
    story = []
    _header(model, styles, fonts, story, model.get("headline", ""))
    if model.get("summary"):
        _heading("Summary", styles, story)
        for para in model["summary"]:
            story.append(Paragraph(_esc(para), styles["body"]))
    for section in model["sections"]:
        _heading(section["title"], styles, story)
        if section["type"] == "entries":
            for number, entry in enumerate(section["entries"]):
                left = f"<b>{_esc(entry['title'])}</b>" if entry["title"] else ""
                rest = ", ".join(_esc(p) for p in (entry["org"], entry["location"]) if p)
                left = f"{left}, {rest}" if left and rest else (left or rest)
                block = [EntryHeader(left, entry["dates"], styles["entry"], styles["entry_right"])]
                bullets = [Paragraph(_esc(b), styles["bullet"], bulletText="\u2022") for b in entry["bullets"]]
                block += bullets[:1]
                if number:
                    story.append(Spacer(1, 4))
                story.append(KeepTogether(block))
                story += bullets[1:]
        elif section["type"] == "list":
            for item in section["items"]:
                story.append(Paragraph(_esc(item), styles["bullet"], bulletText="\u2022"))
        elif section["type"] == "skills":
            for label, items in section["groups"]:
                lead = f"<b>{_esc(label)}:</b> " if label else ""
                story.append(Paragraph(lead + _esc(", ".join(items)), styles["body"]))
        else:
            for para in str(section["text"]).split("\n\n"):
                story.append(Paragraph(_esc(para.strip()), styles["body"]))
    return _build(story, paper, f"{model['name']} resume", model["name"])


def letter_pdf(model: dict, letter: dict, paper: str, fonts: dict, date_text: str) -> bytes:
    _rl()
    from reportlab.platypus import Paragraph, Spacer
    styles = _styles(fonts)
    story = []
    _header(model, styles, fonts, story)
    story.append(Spacer(1, 18))
    story.append(Paragraph(_esc(date_text), styles["letter"]))
    recipient = [letter.get("recipient") or "Hiring Team", letter.get("company"), letter.get("city")]
    story.append(Paragraph("<br/>".join(_esc(r) for r in recipient if r), styles["letter"]))
    if letter.get("role"):
        story.append(Paragraph(f"<b>Application for {_esc(letter['role'])}</b>", styles["letter"]))
    story.append(Paragraph(_esc(letter.get("greeting") or "Dear Hiring Team,"), styles["letter"]))
    for para in letter.get("paragraphs") or []:
        story.append(Paragraph(_esc(para), styles["letter"]))
    story.append(Paragraph(_esc(letter.get("closing") or "Kind regards,"), styles["letter"]))
    story.append(Paragraph(_esc(model["name"]), styles["letter"]))
    return _build(story, paper, f"{model['name']} cover letter", model["name"])


def statement_pdf(model: dict, statement: dict, company: str, role: str, paper: str, fonts: dict) -> bytes:
    _rl()
    from reportlab.platypus import Paragraph, Spacer
    styles = _styles(fonts)
    story = []
    _header(model, styles, fonts, story)
    story.append(Spacer(1, 10))
    story.append(Paragraph(_esc(statement.get("title") or "Selection criteria"), styles["name"]))
    subtitle = " - ".join(p for p in (role, company) if p)
    if subtitle:
        story.append(Paragraph(_esc(subtitle), styles["headline"]))
    for section in statement.get("sections") or []:
        _heading(section.get("criterion", ""), styles, story)
        for para in str(section.get("response", "")).split("\n\n"):
            if para.strip():
                story.append(Paragraph(_esc(para.strip()), styles["letter"]))
    return _build(story, paper, f"{model['name']} selection criteria", model["name"])


def page_count(data: bytes) -> int:
    from pypdf import PdfReader
    return len(PdfReader(io.BytesIO(data)).pages)
