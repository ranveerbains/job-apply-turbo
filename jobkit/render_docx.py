"""DOCX versions of the documents, matching the PDF layout (python-docx)."""

from __future__ import annotations

from .errors import EnvError
from .resume import display_link

FONT = "Arial"


def _docx():
    try:
        import docx
    except ImportError:
        raise EnvError("python-docx is not installed. Run ./jk install")
    return docx


def _new(paper: str, title: str, author: str):
    docx = _docx()
    from docx.shared import Mm, Pt
    document = docx.Document()
    section = document.sections[0]
    if str(paper).lower() == "letter":
        section.page_width, section.page_height = Mm(215.9), Mm(279.4)
    else:
        section.page_width, section.page_height = Mm(210), Mm(297)
    section.left_margin = section.right_margin = Mm(16)
    section.top_margin = section.bottom_margin = Mm(14)
    normal = document.styles["Normal"]
    normal.font.name = FONT
    normal.font.size = Pt(10)
    normal.paragraph_format.space_after = Pt(0)
    normal.paragraph_format.space_before = Pt(0)
    props = document.core_properties
    props.title, props.author = title, author
    return document


def _width(document):
    section = document.sections[0]
    return section.page_width - section.left_margin - section.right_margin


def _run(paragraph, text, *, bold=False, italic=False, size=None, color=None):
    from docx.shared import Pt, RGBColor
    run = paragraph.add_run(text)
    run.bold, run.italic = bold, italic
    run.font.name = FONT
    if size:
        run.font.size = Pt(size)
    if color:
        run.font.color.rgb = RGBColor.from_string(color)
    return run


def _rule_below(paragraph):
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    ppr = paragraph._p.get_or_add_pPr()
    border = OxmlElement("w:pBdr")
    bottom = OxmlElement("w:bottom")
    for key, value in (("w:val", "single"), ("w:sz", "4"), ("w:space", "1"), ("w:color", "9A9A9A")):
        bottom.set(qn(key), value)
    border.append(bottom)
    ppr.append(border)


def _header(document, model, headline=""):
    from docx.shared import Pt
    _run(document.add_paragraph(), model["name"], bold=True, size=19)
    if headline:
        _run(document.add_paragraph(), headline, size=11, color="555555")
    parts = [display_link(p) if p.startswith("http") else p for p in model["contact"]]
    if parts:
        para = document.add_paragraph()
        para.paragraph_format.space_before = Pt(2)
        _run(para, "  |  ".join(parts), size=9, color="555555")


def _heading(document, title):
    from docx.shared import Pt
    para = document.add_paragraph()
    para.paragraph_format.space_before = Pt(9)
    para.paragraph_format.space_after = Pt(3)
    para.paragraph_format.keep_with_next = True
    _run(para, title.upper(), bold=True, size=10.5)
    _rule_below(para)


def _bullet(document, text):
    from docx.shared import Mm, Pt
    para = document.add_paragraph(style="List Bullet")
    para.paragraph_format.left_indent = Mm(5)
    para.paragraph_format.space_before = Pt(1)
    _run(para, text)
    return para


def resume_docx(model: dict, paper: str, path) -> None:
    from docx.enum.text import WD_TAB_ALIGNMENT
    from docx.shared import Pt
    document = _new(paper, f"{model['name']} resume", model["name"])
    width = _width(document)
    _header(document, model, model.get("headline", ""))
    if model.get("summary"):
        _heading(document, "Summary")
        for text in model["summary"]:
            _run(document.add_paragraph(), text)
    for section in model["sections"]:
        _heading(document, section["title"])
        if section["type"] == "entries":
            for number, entry in enumerate(section["entries"]):
                para = document.add_paragraph()
                para.paragraph_format.keep_with_next = True
                if number:
                    para.paragraph_format.space_before = Pt(4)
                para.paragraph_format.tab_stops.add_tab_stop(width, WD_TAB_ALIGNMENT.RIGHT)
                if entry["title"]:
                    _run(para, entry["title"], bold=True)
                rest = ", ".join(p for p in (entry["org"], entry["location"]) if p)
                if rest:
                    _run(para, (", " if entry["title"] else "") + rest)
                if entry["dates"]:
                    _run(para, "\t" + entry["dates"], color="555555")
                for text in entry["bullets"]:
                    _bullet(document, text)
        elif section["type"] == "list":
            for text in section["items"]:
                _bullet(document, text)
        elif section["type"] == "skills":
            for label, items in section["groups"]:
                para = document.add_paragraph()
                if label:
                    _run(para, f"{label}: ", bold=True)
                _run(para, ", ".join(items))
        else:
            for text in str(section["text"]).split("\n\n"):
                _run(document.add_paragraph(), text.strip())
    document.save(str(path))


def _letter_para(document, text, bold=False):
    from docx.shared import Pt
    para = document.add_paragraph()
    para.paragraph_format.space_after = Pt(9)
    _run(para, text, bold=bold, size=11)
    return para


def letter_docx(model: dict, letter: dict, paper: str, date_text: str, path) -> None:
    from docx.shared import Pt
    document = _new(paper, f"{model['name']} cover letter", model["name"])
    _header(document, model)
    spacer = document.add_paragraph()
    spacer.paragraph_format.space_after = Pt(12)
    _letter_para(document, date_text)
    recipient = [r for r in (letter.get("recipient") or "Hiring Team", letter.get("company"), letter.get("city")) if r]
    para = _letter_para(document, recipient[0])
    for line in recipient[1:]:
        para.add_run().add_break()
        _run(para, line, size=11)
    if letter.get("role"):
        _letter_para(document, f"Application for {letter['role']}", bold=True)
    _letter_para(document, letter.get("greeting") or "Dear Hiring Team,")
    for text in letter.get("paragraphs") or []:
        _letter_para(document, text)
    _letter_para(document, letter.get("closing") or "Kind regards,")
    _letter_para(document, model["name"])
    document.save(str(path))


def statement_docx(model: dict, statement: dict, company: str, role: str, paper: str, path) -> None:
    document = _new(paper, f"{model['name']} selection criteria", model["name"])
    _header(document, model)
    _run(document.add_paragraph(), statement.get("title") or "Selection criteria", bold=True, size=16)
    subtitle = " - ".join(p for p in (role, company) if p)
    if subtitle:
        _run(document.add_paragraph(), subtitle, size=11, color="555555")
    for section in statement.get("sections") or []:
        _heading(document, section.get("criterion", ""))
        for text in str(section.get("response", "")).split("\n\n"):
            if text.strip():
                _letter_para(document, text.strip())
    document.save(str(path))
