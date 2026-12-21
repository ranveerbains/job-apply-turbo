"""Tailor the user's own Word resume (.docx) for each job without changing its design.

`documents.resume: own_docx`. Setup maps the template once
(`workspace/own_docx_map.yaml`): which paragraph is the headline, the summary,
each section heading, entry, bullet, list item and skills line, under the
same ids as `resume.yaml`. A job's `spec.json` (the same file the built-in
template uses) is then applied to a fresh copy of the template:

- Text edits are run-level: only the characters that change are replaced,
  inside the run that held them, so fonts, colours and bold lead-ins around
  them stay. An edit that would delete a tab, line break, link, field or
  picture is refused.
- A chip grid (short skill tags, often a table in the header) can be mapped
  as `chips`: a job's spec swaps the words in each cell, never the number of
  cells, their order in the file or their formatting.
- Every edit targets exactly one mapped paragraph. Every other paragraph is
  left byte-identical, and every file in the .docx but `word/document.xml`
  is copied unchanged.
- Hiding removes whole mapped parts (a bullet, an entry with its rows or
  paragraphs, a section). Reordering moves whole parts between the slots
  they already occupy.
- After every render, `verify` checks from the map alone that no visible
  part was dropped, nothing hidden remains, nothing was duplicated and no
  unedited paragraph changed.

Layouts that cannot be edited safely are refused with a reason (see
`refusals` and `validate_map`): text boxes, newspaper columns, tracked
changes, embedded documents, sections laid out side by side in table
columns, entries sharing a table row, content controls or nested tables
around mapped text, and section breaks inside a section.
"""

import copy
import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path

from .config import dump_yaml, load_yaml
from .errors import CheckFailed, ConfigError
from . import text as textmod

W_NS = "http://schemas.openxmlformats.org/wordprocessingml/2006/main"
XML_SPACE = "{http://www.w3.org/XML/1998/namespace}space"
MAP_NAME = "own_docx_map.yaml"
STATE_NAME = "own_docx.json"
TEXT_PARTS = re.compile(r"^word/(document|header\d*|footer\d*|footnotes|endnotes)\.xml$")
GLYPH = re.compile(r"^\s*[•·▪●◦○■□➢➤►▸‣⁃∙*\-–—]\s+")
YEAR = re.compile(r"(?<!\d)(19|20)\d{2}(?!\d)")
SECTION_WORDS = {
    "summary": ("summary", "profile", "about", "objective", "personal statement", "overview", "introduction"),
    "entries": ("experience", "employment", "work", "career", "education", "qualifications", "projects",
                "volunteering", "volunteer", "leadership", "positions", "appointments", "placements",
                "internships", "research", "training", "academic", "clinical"),
    "skills": ("skills", "competencies", "expertise", "technical", "technologies", "tools", "strengths"),
    "list": ("certifications", "certificates", "certification", "licences", "licenses", "licence", "license",
             "awards", "honours", "honors", "achievements", "publications", "courses", "memberships",
             "affiliations", "interests", "languages", "references", "activities", "hobbies", "registrations"),
}


def w(tag: str) -> str:
    return f"{{{W_NS}}}{tag}"


def _local(el) -> str:
    return el.tag.split("}", 1)[-1] if isinstance(el.tag, str) else ""


def _etree():
    try:
        from lxml import etree
    except ImportError:
        from .errors import EnvError
        raise EnvError("lxml is not installed (it comes with python-docx). Run ./jk install")
    return etree


class Refused(CheckFailed):
    """The template's layout cannot be tailored safely."""

    def __init__(self, reasons):
        self.reasons = list(reasons)
        super().__init__("your Word file cannot be tailored safely: " + "; ".join(self.reasons))


class EditError(CheckFailed):
    pass


# ---------------------------------------------------------------- reading

def run_text(run) -> str:
    out = []
    for child in run:
        tag = _local(child)
        if tag == "t":
            out.append(child.text or "")
        elif tag == "tab":
            out.append("\t")
        elif tag in ("br", "cr"):
            out.append("\n")
        elif tag == "noBreakHyphen":
            out.append("-")
    return "".join(out)


def runs_of(p) -> list:
    """Runs that carry the paragraph's text, in order (text boxes and deleted text excluded)."""
    return [r for r in p.iter(w("r")) if _owner_paragraph(r) is p]


def _owner_paragraph(el):
    node = el.getparent()
    while node is not None and node.tag != w("p"):
        node = node.getparent()
    return node


def para_text(p) -> str:
    return "".join(run_text(r) for r in runs_of(p))


def logical(text: str) -> str:
    """A bullet's text without a typed bullet character, whitespace collapsed."""
    return " ".join(GLYPH.sub("", text or "", count=1).split())


def glyph_lead(text: str) -> str:
    match = GLYPH.match(text or "")
    return match.group(0) if match else ""


def norm(text: str) -> str:
    return " ".join(str(text or "").split()).casefold()


def _ppr(p, tag):
    ppr = p.find(w("pPr"))
    return None if ppr is None else ppr.find(w(tag))


def bulleted(p) -> bool:
    style = _ppr(p, "pStyle")
    name = (style.get(w("val")) if style is not None else "") or ""
    return _ppr(p, "numPr") is not None or "list" in name.lower() or "bullet" in name.lower() or \
        bool(GLYPH.match(para_text(p)))


class Template:
    """A .docx in memory. `paras` numbers every body paragraph in document order (the map's `p`)."""

    def __init__(self, data: bytes, name: str = "template"):
        etree = _etree()
        self.data, self.name = data, name
        if data[:4] == b"\xd0\xcf\x11\xe0":
            raise Refused(["it is an old .doc file or is password-protected: open it in Word and save it as an "
                           "unprotected .docx"])
        try:
            self.zip = zipfile.ZipFile(io.BytesIO(data))
            names = self.zip.namelist()
        except zipfile.BadZipFile:
            raise Refused(["it is not a .docx file (save it from your word processor as Word .docx)"])
        if "word/document.xml" not in names:
            raise Refused(["it has no word/document.xml, so it is not a Word document"])
        if "word/vbaProject.bin" in names:
            raise Refused(["it contains macros: save it as a plain .docx"])
        self.xml = self.zip.read("word/document.xml")
        parser = etree.XMLParser(resolve_entities=False, no_network=True, huge_tree=True)
        self.root = etree.fromstring(self.xml, parser)
        self.body = self.root.find(w("body"))
        if self.body is None:
            raise Refused(["the document has no body"])
        self.paras = list(self.body.iter(w("p")))
        self.index = {p: i for i, p in enumerate(self.paras)}

    @classmethod
    def open(cls, path) -> "Template":
        path = Path(path)
        if not path.is_file():
            raise ConfigError(f"{path} is not a file")
        if path.suffix.lower() != ".docx":
            raise Refused([f"{path.name} is not a .docx file (Word .doc, .dotx, .docm, Pages and PDF files are "
                           "not supported: save it as .docx)"])
        return cls(path.read_bytes(), path.name)

    def fresh(self) -> "Template":
        return Template(self.data, self.name)

    def text(self, i: int) -> str:
        return para_text(self.paras[i])

    def top(self, el):
        """The body child that holds `el`."""
        node = el
        while node.getparent() is not None and node.getparent() is not self.body:
            node = node.getparent()
        return node

    def row(self, el):
        node = el.getparent()
        while node is not None and node.tag != w("tr"):
            node = node.getparent()
        return node

    def placement(self, p) -> str:
        """'body', 'cell' (a cell of a table directly in the body) or a reason it is not editable."""
        parent = p.getparent()
        if parent is self.body:
            return "body"
        if parent.tag == w("tc"):
            tbl = parent.getparent().getparent() if parent.getparent() is not None else None
            if tbl is not None and tbl.tag == w("tbl") and tbl.getparent() is self.body:
                return "cell"
            return "in a nested table"
        if parent.tag == w("txbxContent"):
            return "in a text box"
        if parent.tag == w("sdtContent"):
            return "inside a content control"
        return f"inside {_local(parent)}"

    def save(self) -> bytes:
        """The .docx with the edited document.xml; every other part is copied unchanged."""
        etree = _etree()
        xml = etree.tostring(self.root, xml_declaration=True, encoding="UTF-8", standalone=True)
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w") as dst:
            for info in self.zip.infolist():
                data = xml if info.filename == "word/document.xml" else self.zip.read(info.filename)
                dst.writestr(info, data, compress_type=info.compress_type)
        return out.getvalue()


def docx_text(data: bytes) -> str:
    """Every word in the document, its headers, footers, footnotes and text boxes, one paragraph a line."""
    etree = _etree()
    lines = []
    with zipfile.ZipFile(io.BytesIO(data)) as z:
        names = sorted(n for n in z.namelist() if TEXT_PARTS.match(n))
        names.sort(key=lambda n: n != "word/document.xml")
        for name in names:
            root = etree.fromstring(z.read(name), etree.XMLParser(resolve_entities=False, huge_tree=True))
            for p in root.iter(w("p")):
                text = para_text(p)
                if text.strip():
                    lines.append(text)
    return "\n".join(lines)


def refusals(t: Template) -> list:
    """Reasons the whole layout cannot be tailored safely (empty list: fine)."""
    out = []
    boxes = [b for b in t.root.iter(w("txbxContent")) if "".join(b.itertext()).strip()]
    boxes += [b for b in t.root.iter("{urn:schemas-microsoft-com:vml}textbox") if "".join(b.itertext()).strip()]
    if boxes:
        sample = " ".join("".join(boxes[0].itertext()).split())[:40]
        out.append(f"{len(boxes)} text box(es) hold text (for example '{sample}'). Text boxes move unpredictably "
                   "and many applicant tracking systems skip them: put that text in normal paragraphs")
    for cols in t.root.iter(w("cols")):
        try:
            number = int(cols.get(w("num")) or 1)
        except ValueError:
            number = 1
        if number > 1:
            out.append(f"the page is set in {number} newspaper-style columns; reordering or trimming would make "
                       "text jump between columns")
            break
    changes = sum(1 for tag in ("ins", "del", "moveFrom", "moveTo") for _ in t.root.iter(w(tag)))
    if changes:
        out.append(f"it has {changes} tracked change(s): accept or reject them in Word (Review > Accept all), "
                   "then save")
    if any(True for _ in t.root.iter(w("altChunk"))):
        out.append("it embeds another document (altChunk): paste that content in as normal text")
    if not any(para_text(p).strip() for p in t.paras):
        out.append("its body has no text")
    return out


# ---------------------------------------------------------------- the map

def map_path(ws) -> Path:
    return ws.path / MAP_NAME


def state_path(ws) -> Path:
    return ws.state / STATE_NAME


def template_path(ws, config) -> Path:
    value = config.get("documents.own_docx")
    if not value:
        raise ConfigError("documents.resume is own_docx but documents.own_docx (your .docx, e.g. "
                          "uploads/my-cv.docx) is not set")
    path = Path(str(value)).expanduser()
    return path if path.is_absolute() else ws.path / path


def load_map(ws) -> dict:
    data = load_yaml(map_path(ws), default=None)
    if not data:
        raise ConfigError(f"{MAP_NAME} is missing: run ./jk own-template map")
    if not isinstance(data, dict) or not isinstance(data.get("sections"), list):
        raise ConfigError(f"{MAP_NAME} needs a 'sections' list")
    return data


def _int(value):
    return value if isinstance(value, int) and not isinstance(value, bool) else None


class Index:
    """The map resolved against a template: every mapped paragraph, its unit and the unit's parents."""

    def __init__(self, t: Template, mp: dict):
        self.t, self.mp = t, mp
        self.errors = []
        self.owner = {}          # paragraph index -> unit key
        self.parent = {}         # unit key -> parent unit key (or None)
        self.kind = {}           # unit key -> section|entry|bullet|item|line|text|static|heading|headline|summary
        self.sections, self.entries, self.bullets, self.items, self.lines = {}, {}, {}, {}, {}
        self.headline = None
        self.summary = []
        self.summary_heading = None
        self.chips = []          # paragraph indexes of the chip grid, in document order
        self._build()
        if not self.errors:
            self._attach_statics()
            self._attach_chips()

    def _attach_chips(self):
        """A chip grid inside a section's block goes (and hides) with that section."""
        t, stops = self.t, self.boundaries()
        for sid, info in self.sections.items():
            if info["heading"] is None or t.paras[info["heading"]].getparent() is not t.body:
                continue
            members = set(block(t, t.paras[info["heading"]], stops))
            for n, i in enumerate(self.chips):
                if t.top(t.paras[i]) in members:
                    self.parent[f"chips:{n + 1}"] = sid

    def _attach_statics(self):
        """A static paragraph inside an entry's rows or paragraphs belongs to that entry."""
        t = self.t
        for sid, info in self.sections.items():
            if info["type"] != "entries" or info["heading"] is None or not info["static"]:
                continue
            extents = entry_extents(t, self, sid)
            for i in info["static"]:
                p = t.paras[i]
                for eid, (kind, span, _) in extents.items():
                    if (t.row(p) if kind == "rows" else t.top(p)) in span:
                        self.parent[f"{sid}:static:{i}"] = eid
                        break

    def _para(self, value, where):
        i = _int(value)
        if i is None or not 0 <= i < len(self.t.paras):
            self.errors.append(f"{where}: paragraph {value!r} does not exist (0 to {len(self.t.paras) - 1})")
            return None
        if i in self.owner:
            self.errors.append(f"{where}: paragraph {i} is already mapped as {self.owner[i]}")
            return None
        return i

    def _claim(self, i, key, kind, parent):
        self.owner[i] = key
        self.kind.setdefault(key, kind)
        self.parent.setdefault(key, parent)

    def _build(self):
        mp = self.mp
        head = mp.get("headline")
        if head:
            i = self._para((head or {}).get("p"), "headline")
            if i is not None:
                self.headline = i
                self._claim(i, "headline", "headline", None)
        summary = mp.get("summary") or {}
        if summary.get("heading") is not None:
            i = self._para(summary.get("heading"), "summary heading")
            if i is not None:
                self.summary_heading = i
                self._claim(i, "summary:heading", "heading", None)
        for n, value in enumerate(summary.get("paras") or []):
            i = self._para(value, f"summary paragraph {n + 1}")
            if i is not None:
                self.summary.append(i)
                self._claim(i, "summary", "summary", None)
        chips = mp.get("chips")
        if chips is not None and (not isinstance(chips, dict) or not isinstance(chips.get("paras"), list)):
            self.errors.append("chips needs a 'paras' list (the chip paragraphs in document order)")
        for n, value in enumerate((chips or {}).get("paras") or [] if isinstance(chips, dict) else []):
            i = self._para(value, f"chip {n + 1}")
            if i is not None:
                self.chips.append(i)
                self._claim(i, f"chips:{n + 1}", "chip", None)
        ids = set()

        def new_id(value, where):
            if not value or not isinstance(value, str):
                self.errors.append(f"{where} needs an id")
                return None
            if value in ids:
                self.errors.append(f"id '{value}' is used twice")
                return None
            ids.add(value)
            return value

        for n, sec in enumerate(mp.get("sections") or []):
            where = f"sections[{n}]"
            sid = new_id((sec or {}).get("id"), where)
            if not sid:
                continue
            stype = sec.get("type")
            if stype not in ("entries", "list", "skills", "text", "static"):
                self.errors.append(f"section {sid}: type must be entries, list, skills, text or static")
            heading = self._para(sec.get("heading"), f"section {sid} heading")
            info = {"id": sid, "type": stype, "heading": heading, "title": sec.get("title"), "entries": [],
                    "items": [], "lines": [], "paras": [], "static": []}
            self.sections[sid] = info
            self.kind[sid], self.parent[sid] = "section", None
            if heading is not None:
                self._claim(heading, f"{sid}:heading", "heading", sid)
            for e_n, entry in enumerate(sec.get("entries") or [] if stype == "entries" else []):
                eid = new_id((entry or {}).get("id"), f"section {sid} entry {e_n + 1}")
                if not eid:
                    continue
                einfo = {"id": eid, "section": sid, "lines": [], "bullets": []}
                self.entries[eid] = einfo
                info["entries"].append(eid)
                self.kind[eid], self.parent[eid] = "entry", sid
                for value in entry.get("lines") or []:
                    i = self._para(value, f"entry {eid} line")
                    if i is not None:
                        einfo["lines"].append(i)
                        self._claim(i, eid, "entry", sid)
                for b_n, bullet in enumerate(entry.get("bullets") or []):
                    bid = new_id((bullet or {}).get("id"), f"entry {eid} bullet {b_n + 1}")
                    i = self._para((bullet or {}).get("p"), f"bullet {bid}") if bid else None
                    if i is not None:
                        self.bullets[bid] = {"id": bid, "entry": eid, "p": i}
                        einfo["bullets"].append(bid)
                        self._claim(i, bid, "bullet", eid)
                if not einfo["lines"] and not einfo["bullets"]:
                    self.errors.append(f"entry {eid} maps no paragraph")
            for i_n, item in enumerate(sec.get("items") or [] if stype == "list" else []):
                iid = new_id((item or {}).get("id"), f"section {sid} item {i_n + 1}")
                i = self._para((item or {}).get("p"), f"item {iid}") if iid else None
                if i is not None:
                    self.items[iid] = {"id": iid, "section": sid, "p": i}
                    info["items"].append(iid)
                    self._claim(i, iid, "item", sid)
            for l_n, line in enumerate(sec.get("lines") or [] if stype == "skills" else []):
                label = str((line or {}).get("label") or "")
                key = f"{sid}:line:{label}"
                if key in self.lines:
                    self.errors.append(f"section {sid}: skills label '{label}' is mapped twice")
                    continue
                i = self._para((line or {}).get("p"), f"skills line '{label}'")
                if i is not None:
                    self.lines[key] = {"key": key, "label": label, "section": sid, "p": i}
                    info["lines"].append(key)
                    self._claim(i, key, "line", sid)
            for value in sec.get("paras") or [] if stype == "text" else []:
                i = self._para(value, f"section {sid} paragraph")
                if i is not None:
                    info["paras"].append(i)
                    self._claim(i, sid, "text", None)
            for value in sec.get("static") or []:
                i = self._para(value, f"section {sid} static paragraph")
                if i is not None:
                    info["static"].append(i)
                    self._claim(i, f"{sid}:static:{i}", "static", sid)
            for key in ("entries", "items", "lines", "paras"):
                if sec.get(key) and key != {"entries": "entries", "list": "items", "skills": "lines",
                                            "text": "paras"}.get(stype):
                    self.errors.append(f"section {sid} is type {stype} but lists {key}")
        for value in mp.get("stops") or []:
            i = _int(value)
            if i is None or not 0 <= i < len(self.t.paras):
                self.errors.append(f"stops: paragraph {value!r} does not exist")

    # -- ownership

    def chain(self, key) -> list:
        out = []
        while key is not None:
            out.append(key)
            key = self.parent.get(key)
        return out

    def section_of_key(self, key):
        for item in self.chain(key):
            if self.kind.get(item) == "section":
                return item
        return None

    def unit_paras(self, key) -> list:
        return [i for i, owner in self.owner.items() if key in self.chain(owner)]

    def boundaries(self) -> list:
        """Body children where a section's block stops."""
        t, out = self.t, []
        for info in self.sections.values():
            if info["heading"] is not None:
                out.append(t.top(t.paras[info["heading"]]))
        for i in [self.headline, self.summary_heading, *self.summary]:
            if i is not None:
                out.append(t.top(t.paras[i]))
        for value in self.mp.get("stops") or []:
            if _int(value) is not None and 0 <= value < len(t.paras):
                out.append(t.top(t.paras[value]))
        return out


def block(t: Template, heading_el, stops) -> list:
    """Body children from a section heading up to the next stop (the final section properties stay)."""
    out, node = [heading_el], heading_el.getnext()
    stop_set = set(stops)
    while node is not None and node not in stop_set and node.tag != w("sectPr"):
        out.append(node)
        node = node.getnext()
    return out


def entry_extents(t: Template, ix: Index, sid: str) -> dict:
    """entry id -> ('top', [body children]) or ('rows', [table rows]) on the tree as it is now."""
    info = ix.sections[sid]
    if info["heading"] is None:
        return {}
    blk = block(t, t.paras[info["heading"]], ix.boundaries())
    position = {el: n for n, el in enumerate(blk)}
    firsts = []
    for eid in info["entries"]:
        paras = [t.paras[i] for i in ix.unit_paras(eid) if t.paras[i].getparent() is not None]
        present = [p for p in paras if t.top(p) in position]
        if not present:
            continue
        first = min(present, key=lambda p: (position[t.top(p)], _row_pos(t, p), t.index.get(p, 0)))
        firsts.append((position[t.top(first)], _row_pos(t, first), eid, first))
    firsts.sort()
    out = {}
    anchors = [(f[0], f[2]) for f in firsts]
    for n, (pos, rowpos, eid, first) in enumerate(firsts):
        sharing = [f for f in firsts if f[0] == pos]
        if len(sharing) > 1:
            table = blk[pos]
            rows = list(table.iter(w("tr")))
            rows = [r for r in rows if r.getparent() is table]
            later = [f[1] for f in sharing if f[1] > rowpos]
            end = min(later) if later else len(rows)
            out[eid] = ("rows", rows[rowpos:end], table)
        else:
            later = [a for a, _ in anchors if a > pos]
            end = min(later) if later else len(blk)
            out[eid] = ("top", blk[pos:end], None)
    return out


def _row_pos(t: Template, p) -> int:
    row = t.row(p)
    if row is None or row.getparent() is None:
        return -1
    table = row.getparent()
    rows = [r for r in table if r.tag == w("tr")]
    return rows.index(row) if row in rows else -1


def validate_map(t: Template, mp: dict) -> list:
    """Problems that make the map unsafe to use. Empty list: the map is safe."""
    ix = Index(t, mp)
    errors = list(ix.errors)
    stops = ix.boundaries()
    for i, key in sorted(ix.owner.items()):
        p = t.paras[i]
        place = t.placement(p)
        if place not in ("body", "cell"):
            errors.append(f"paragraph {i} ({key}) is {place}: only normal paragraphs and cells of a simple table "
                          "can be tailored")
        if _ppr(p, "framePr") is not None:
            errors.append(f"paragraph {i} ({key}) is a positioned frame: make it a normal paragraph")
    for n, i in enumerate(ix.chips):
        if not logical(t.text(i)):
            errors.append(f"chip {n + 1} (paragraph {i}) has no text")
    for sid, info in ix.sections.items():
        if info["heading"] is None:
            errors.append(f"section {sid} has no heading paragraph")
            continue
        heading = t.paras[info["heading"]]
        if heading.getparent() is not t.body:
            errors.append(f"section {sid}: its heading is inside a table. Sections side by side in table columns "
                          "(a sidebar layout) cannot be reordered or trimmed safely")
            continue
        blk = block(t, heading, stops)
        members = set(blk)
        inside = {i for i, p in enumerate(t.paras) if t.top(p) in members}
        for i in ix.unit_paras(sid):
            if i not in inside:
                errors.append(f"section {sid}: paragraph {i} is outside the section (it starts at paragraph "
                              f"{info['heading']} and stops at the next heading)")
        for i in sorted(inside):
            p = t.paras[i]
            if para_text(p).strip() and i not in ix.owner:
                errors.append(f"section {sid}: paragraph {i} ('{para_text(p).strip()[:40]}') is not mapped. Map "
                              "it, or list it under the section's static")
            if _ppr(p, "sectPr") is not None:
                errors.append(f"section {sid}: a section break (paragraph {i}) sits inside it")
        for el in blk:
            for sdt in ([el] if el.tag == w("sdt") else []) + list(el.iter(w("sdt"))):
                if any(t.index.get(p) in ix.owner for p in sdt.iter(w("p"))):
                    errors.append(f"section {sid}: mapped text is inside a content control: remove the control "
                                  "(Developer > Design mode) or map that text as static")
                    break
        singles = [ix.items[k]["p"] for k in info["items"]] + [ix.lines[k]["p"] for k in info["lines"]]
        for i in singles + info["paras"]:
            if _multi_cell(t, t.paras[i]):
                errors.append(f"section {sid}: paragraph {i} is in a table with several columns. Only whole "
                              "entries may use table rows; map other text in such tables as static")
        extents = entry_extents(t, ix, sid)
        row_owner = {}
        for eid in info["entries"]:
            entry = ix.entries[eid]
            if eid not in extents:
                continue
            kind, span, table = extents[eid]
            for i in entry["lines"] + [ix.bullets[b]["p"] for b in entry["bullets"]]:
                p = t.paras[i]
                where = t.row(p) if kind == "rows" else t.top(p)
                if where not in span:
                    errors.append(f"entry {eid}: paragraph {i} is not next to the rest of the entry (an entry's "
                                  "lines and bullets must be together)")
                if kind == "rows":
                    previous = row_owner.setdefault(where, eid)
                    if previous != eid:
                        errors.append(f"entries {previous} and {eid} share a table row (side by side): each entry "
                                      "needs its own rows")
            for el in span:
                for p in el.iter(w("p")):
                    owner = ix.owner.get(t.index.get(p))
                    if owner and eid not in ix.chain(owner) and ix.kind.get(owner) != "static":
                        errors.append(f"entry {eid}: paragraph {t.index[p]} ({owner}) falls inside it")
            parents = {t.paras[ix.bullets[b]["p"]].getparent() for b in entry["bullets"]}
            if len(parents) > 1:
                errors.append(f"entry {eid}: its bullets are in different places (cells or tables), so they "
                              "cannot be reordered")
        parents = {t.paras[ix.lines[k]["p"]].getparent() for k in info["lines"]}
        if len(parents) > 1:
            errors.append(f"section {sid}: its skills lines are in different places, so they cannot be reordered")
    return list(dict.fromkeys(errors))


# ---------------------------------------------------------------- proposing a map

def _bold(p) -> bool:
    runs = [r for r in runs_of(p) if run_text(r).strip()]
    if not runs:
        return False
    for r in runs:
        b = r.find(f"{w('rPr')}/{w('b')}")
        if b is None or (b.get(w("val")) or "true").lower() in ("0", "false", "off"):
            return False
    return True


def _signature(p) -> tuple:
    style = _ppr(p, "pStyle")
    text = para_text(p).strip()
    runs = [r for r in runs_of(p) if run_text(r).strip()]
    size = runs[0].find(f"{w('rPr')}/{w('sz')}") if runs else None
    return (style.get(w("val")) if style is not None else "", _ppr(p, "shd") is not None,
            _ppr(p, "pBdr") is not None, text.isupper(), _bold(p), size.get(w("val")) if size is not None else "")


def _heading_like(p) -> bool:
    text = para_text(p).strip()
    if not text or len(text) > 50 or len(text.split()) > 6 or text[-1] in ".,;" or bulleted(p):
        return False
    sig = _signature(p)
    return bool("heading" in sig[0].lower() or sig[1] or sig[2] or sig[3] or sig[4])


def section_kind(title: str) -> str | None:
    words = textmod.normalize(title)
    for kind, names in SECTION_WORDS.items():
        if any(f" {name} " in f" {words} " for name in names):
            return kind
    return None


def _slug(text: str, used: set, fallback: str) -> str:
    base = "_".join(textmod.normalize(text).split()[:3])[:30].strip("_") or fallback
    return _unique(base, used)


def _unique(base: str, used: set) -> str:
    out, n = base, 2
    while out in used:
        out, n = f"{base}_{n}", n + 1
    used.add(out)
    return out


def _skills_parts(text: str) -> tuple:
    """(label, separator, items text) of a skills line like 'Systems: SAP, Excel'."""
    match = re.match(r"^(?P<label>[^:\t|]{1,40}?)(?P<sep>\s*:\s*|\t+)(?P<items>\S.*)$", text or "")
    if not match:
        return "", "", text or ""
    return match.group("label"), match.group("sep"), match.group("items")


_OPEN, _CLOSE = "([{", ")]}"


def _top_level(items_text: str) -> str:
    """The text with everything inside brackets blanked: 'Python (pandas, NumPy), SQL' keeps one comma."""
    out, depth = [], 0
    for char in items_text:
        if char in _OPEN:
            depth += 1
        elif char in _CLOSE and depth:
            depth -= 1
            out.append("\0")
            continue
        out.append(char if depth == 0 else "\0")      # not whitespace: a joiner never reaches into brackets
    return "".join(out)


def _item_joiner(items_text: str) -> tuple:
    top = _top_level(items_text)
    for char in (",", ";", "|", "·", "•", "/"):
        if char in top:
            match = re.search(r"\s*" + re.escape(char) + r"\s*", top)
            return char, items_text[match.start():match.end()]
    return ",", ", "


def split_items(items_text: str) -> list:
    """Items of a skills line, split on its separator but never inside brackets."""
    char, _ = _item_joiner(items_text)
    top, out, start = _top_level(items_text), [], 0
    for n, c in enumerate(top):
        if c == char:
            out.append(items_text[start:n])
            start = n + 1
    out.append(items_text[start:])
    return [i.strip() for i in out if i.strip()]


def propose(t: Template, data: dict | None = None) -> dict:
    """A first map from formatting and common section names. Setup reviews it with the user."""
    body_paras = [p for p in t.paras if t.placement(p) in ("body", "cell")]
    tops = [p for p in body_paras if p.getparent() is t.body]
    known = [p for p in tops if _heading_like(p) and section_kind(para_text(p))]
    signatures = {}
    for p in known:
        signatures[_signature(p)] = signatures.get(_signature(p), 0) + 1
    if not signatures:
        return {"version": 1, "sections": []}
    sig = max(signatures, key=signatures.get)
    headings = [p for p in tops if _heading_like(p) and (_signature(p) == sig or p in known)]
    first = t.index[headings[0]]
    used = set()
    old = _old_ids(data)
    mp = {"version": 1}
    head = [p for p in body_paras[:] if t.index[p] < first and para_text(p).strip()]
    grid = _chip_grid(t, head)
    if grid:
        mp["chips"] = {"paras": [t.index[p] for p in grid]}
        head = [p for p in head if p not in grid]
    for p in head[1:]:
        text = para_text(p).strip()
        if re.search(r"@|https?://|www\.|\d{5,}|linkedin", text, re.I) or len(text.split()) > 15:
            continue
        mp["headline"] = {"p": t.index[p]}
        break
    sections = []
    for n, heading in enumerate(headings):
        stop = t.index[headings[n + 1]] if n + 1 < len(headings) else len(t.paras)
        title = para_text(heading).strip()
        kind = section_kind(title)
        members = [p for p in t.paras[t.index[heading] + 1:stop] if para_text(p).strip()]
        if kind == "summary" and "summary" not in mp and members and \
                all(p.getparent() is t.body for p in members):
            mp["summary"] = {"heading": t.index[heading], "paras": [t.index[p] for p in members]}
            continue
        if kind == "summary":
            kind = "text"
        if kind is None:
            kind = "entries" if any(bulleted(p) for p in members) and not all(bulleted(p) for p in members) \
                else "list" if len(members) > 2 else "text"
        sid = old["sections"].get(norm(title)) or _slug(title, used, f"section{n + 1}")
        used.add(sid)
        sec = {"id": sid, "title": title, "heading": t.index[heading], "type": kind}
        static = []
        if kind == "entries":
            sec["entries"] = _propose_entries(t, members, used, old, static)
        elif kind == "list":
            sec["items"] = []
            for p in members:
                if _multi_cell(t, p) or t.placement(p) not in ("body", "cell"):
                    static.append(t.index[p])
                    continue
                iid = old["bullets"].get(norm(logical(para_text(p)))) or _unique(f"{sid}_{len(sec['items']) + 1}",
                                                                                 used)
                used.add(iid)
                sec["items"].append({"id": iid, "p": t.index[p]})
        elif kind == "skills":
            sec["lines"] = []
            labels = set()
            for p in members:
                label = _skills_parts(para_text(p).strip())[0].strip()
                if _multi_cell(t, p) or label in labels or t.placement(p) not in ("body", "cell"):
                    static.append(t.index[p])
                    continue
                labels.add(label)
                sec["lines"].append({"label": label, "p": t.index[p]})
        else:
            sec["type"] = "text"
            sec["paras"] = [t.index[p] for p in members if p.getparent() is t.body]
            static += [t.index[p] for p in members if p.getparent() is not t.body]
        if static:
            sec["static"] = static
        if kind in ("list", "skills") and not (sec.get("items") or sec.get("lines")):
            sec = {"id": sid, "title": title, "heading": t.index[heading], "type": "static", "static": static}
        sections.append(sec)
    if "chips" not in mp:      # a section that is only a chip grid: its chips become editable
        for sec in sections:
            members = [t.paras[i] for i in sec.get("static") or []]
            grid = _chip_grid(t, members) if sec["type"] == "static" else []
            if grid and len(grid) == len(members):
                mp["chips"] = {"paras": [t.index[p] for p in grid]}
                sec["static"] = []
                break
    mp["sections"] = sections
    return mp


CONTACT = re.compile(r"@|https?://|www\.|\d{5,}|linkedin|github", re.I)


def _chip_grid(t: Template, paras) -> list:
    """Paragraphs of the first table among `paras` that looks like a chip grid: two or more columns,
    four or more cells, one short line in each cell (no contact details)."""
    tables = []
    for p in paras:
        if t.placement(p) == "cell" and t.top(p) not in tables:
            tables.append(t.top(p))
    for table in tables:
        cells = [c for row in table if row.tag == w("tr") for c in row if c.tag == w("tc")]
        if len(cells) < 4 or not any(len([c for c in row if c.tag == w("tc")]) > 1 for row in table
                                     if row.tag == w("tr")):
            continue
        out = []
        for cell in cells:
            lines = [p for p in cell.iter(w("p")) if para_text(p).strip()]
            if len(lines) != 1:
                break
            text = logical(para_text(lines[0]))
            if not text or len(text) > 45 or len(text.split()) > 6 or CONTACT.search(text):
                break
            out.append(lines[0])
        else:
            return out
    return []


def _cell_width(t: Template, p):
    """(cell width in twentieths of a point or None, (table, column)) for a paragraph in a table cell."""
    row = t.row(p)
    if row is None:
        return None, None
    cells = [c for c in row if c.tag == w("tc")]
    cell = next((c for c in cells if p in c.iter(w("p"))), None)
    col = cells.index(cell) if cell is not None else -1
    width = cell.find(f"{w('tcPr')}/{w('tcW')}") if cell is not None else None
    if width is not None and (width.get(w("type")) or "dxa") == "dxa" and str(width.get(w("w")) or "").isdigit():
        return int(width.get(w("w"))), (t.top(p), col)
    grid = [g.get(w("w")) for g in t.top(p).iter(w("gridCol"))]
    if 0 <= col < len(grid) and str(grid[col] or "").isdigit():
        return int(grid[col]), (t.top(p), col)
    return None, (t.top(p), col)


def chip_budget(t: Template, ix: "Index") -> list:
    """Per chip, the most characters it may hold, so a new chip does not wrap and move the rest of the page:
    the longest chip now in a cell no wider than its own (same column when widths are unknown; the whole
    grid outside a table)."""
    info = [(len(logical(t.text(i))), *_cell_width(t, t.paras[i])) for i in ix.chips]
    out = []
    for length, width, column in info:
        if width is not None:
            out.append(max(n for n, other, _ in info if other is not None and other <= width))
        elif column is not None:
            out.append(max(n for n, _, col in info if col == column))
        else:
            out.append(max(n for n, _, col in info if col is None))
    return out


def template_chips(t: Template, mp: dict) -> list:
    """The chips the template holds now, without bullet characters."""
    return [logical(t.text(i)) for i in Index(t, mp).chips]


def _multi_cell(t: Template, p) -> bool:
    row = t.row(p)
    return row is not None and len([c for c in row if c.tag == w("tc")]) > 1


def _old_ids(data) -> dict:
    out = {"sections": {}, "bullets": {}, "entries": []}
    for sec in (data or {}).get("sections") or []:
        out["sections"][norm(sec.get("title") or "")] = sec.get("id")
        for entry in sec.get("entries") or []:
            out["entries"].append(entry)
            for bullet in entry.get("bullets") or []:
                out["bullets"][norm(logical(bullet.get("text")))] = bullet.get("id")
        for item in sec.get("items") or []:
            out["bullets"][norm(logical(item.get("text")))] = item.get("id")
    return out


def _propose_entries(t: Template, members, used, old, static) -> list:
    groups, current, current_row = [], None, None
    for p in members:
        if t.placement(p) not in ("body", "cell"):
            static.append(t.index[p])
            continue
        row = t.row(p)
        if bulleted(p):
            if current is None:
                static.append(t.index[p])
            else:
                current["bullets"].append(p)
            continue
        if row is not None:                     # in a table, each row is one entry
            starts = row is not current_row
        else:
            dated = current is not None and YEAR.search(para_text(p)) and \
                any(YEAR.search(para_text(line)) for line in current["lines"])
            starts = current is None or current_row is not None or bool(current["bullets"]) or bool(dated)
        if starts:
            current = {"lines": [], "bullets": []}
            groups.append(current)
            current_row = row
        current["lines"].append(p)
    entries = []
    for group in groups:
        texts = [para_text(line) for line in group["lines"]]
        eid = None
        for entry in old["entries"]:
            if entry.get("id") not in used and any(
                    v and textmod.normalize(str(v)) in textmod.normalize(" ".join(texts))
                    for v in (entry.get("org"), entry.get("title"))):
                eid = entry["id"]
                break
        if not eid:
            words = [_undated(x) for x in texts]
            eid = _slug(next((x for x in words if len(x.split()) >= 1), ""), used, f"entry{len(entries) + 1}")
        used.add(eid)
        bullets = []
        for p in group["bullets"]:
            bid = old["bullets"].get(norm(logical(para_text(p)))) or _unique(f"{eid}_{len(bullets) + 1}", used)
            used.add(bid)
            bullets.append({"id": bid, "p": t.index[p]})
        entries.append({"id": eid, "lines": [t.index[p] for p in group["lines"]], "bullets": bullets})
    return entries


MONTH_WORDS = re.compile(r"\b(jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec)[a-z]*\.?|\b(present|now|"
                         r"current|today)\b", re.I)


def _undated(text: str) -> str:
    """A line without its dates, so an entry is named after its job, not its years."""
    return " ".join(re.sub(r"[\d/\-–—.]+", " ", MONTH_WORDS.sub(" ", text or "")).split())


# ---------------------------------------------------------------- resume.yaml from the template

def resume_sections(t: Template, mp: dict) -> list:
    """resume.yaml `sections` holding exactly the template's mapped text under the map's ids."""
    out = []
    for sec in mp.get("sections") or []:
        title = sec.get("title") or (para_text(t.paras[sec["heading"]]).strip() if _int(sec.get("heading"))
                                     is not None else sec["id"])
        item = {"id": sec["id"], "title": title}
        stype = sec.get("type")
        if stype == "entries":
            item["type"] = "entries"
            item["entries"] = []
            for entry in sec.get("entries") or []:
                lines = [" | ".join(s.strip() for s in t.text(i).split("\t") if s.strip()) for i in entry.get("lines") or []]
                item["entries"].append({"id": entry["id"], "title": " / ".join(l for l in lines if l), "org": "",
                                        "bullets": [{"id": b["id"], "text": logical(t.text(b["p"]))}
                                                    for b in entry.get("bullets") or []]})
        elif stype == "list":
            item["type"] = "list"
            item["items"] = [{"id": i["id"], "text": logical(t.text(i["p"]))} for i in sec.get("items") or []]
        elif stype == "skills":
            item["type"] = "skills"
            item["groups"] = []
            for line in sec.get("lines") or []:
                label, _, items = _skills_parts(t.text(line["p"]).strip())
                item["groups"].append({"label": str(line.get("label") or label).strip(), "items": split_items(items)})
        else:
            item["type"] = "text"
            paras = sec.get("paras") if stype == "text" else sec.get("static")
            item["text"] = "\n\n".join(" ".join(t.text(i).split()) for i in paras or [])
        out.append(item)
    return out


def compare_resume(t: Template, mp: dict, data: dict) -> list:
    """Where resume.yaml and the template disagree. Spec ids and claim checks rely on them matching."""
    errors = []
    expected = resume_sections(t, mp)
    have = {s.get("id"): s for s in (data or {}).get("sections") or []}
    for sec in expected:
        mine = have.pop(sec["id"], None)
        if mine is None:
            errors.append(f"resume.yaml has no section '{sec['id']}' (your template has it)")
            continue
        if mine.get("type") != sec["type"]:
            errors.append(f"resume.yaml section {sec['id']} is type {mine.get('type')}, the template's is {sec['type']}")
            continue
        if sec["type"] == "entries":
            entries = {e.get("id"): e for e in mine.get("entries") or []}
            for entry in sec["entries"]:
                theirs = entries.pop(entry["id"], None)
                if theirs is None:
                    errors.append(f"resume.yaml has no entry '{entry['id']}'")
                    continue
                bullets = {b.get("id"): b for b in theirs.get("bullets") or []}
                for bullet in entry["bullets"]:
                    other = bullets.pop(bullet["id"], None)
                    if other is None:
                        errors.append(f"resume.yaml entry {entry['id']} has no bullet '{bullet['id']}'")
                    elif norm(logical(other.get("text"))) != norm(bullet["text"]):
                        errors.append(f"bullet {bullet['id']}: resume.yaml and the template have different text")
                errors += [f"resume.yaml bullet '{b}' is not in your template" for b in bullets]
            errors += [f"resume.yaml entry '{e}' is not in your template" for e in entries]
        elif sec["type"] == "list":
            items = {i.get("id"): i for i in mine.get("items") or []}
            for item in sec["items"]:
                other = items.pop(item["id"], None)
                if other is None:
                    errors.append(f"resume.yaml section {sec['id']} has no item '{item['id']}'")
                elif norm(logical(other.get("text"))) != norm(item["text"]):
                    errors.append(f"item {item['id']}: resume.yaml and the template have different text")
            errors += [f"resume.yaml item '{i}' is not in your template" for i in items]
        elif sec["type"] == "skills":
            mine_groups = [(norm(g.get("label")), [norm(i) for i in g.get("items") or []])
                           for g in mine.get("groups") or []]
            want = [(norm(g["label"]), [norm(i) for i in g["items"]]) for g in sec["groups"]]
            if mine_groups != want:
                errors.append(f"resume.yaml section {sec['id']}: skills groups differ from the template's lines")
        elif norm(mine.get("text")) != norm(sec["text"]):
            errors.append(f"resume.yaml section {sec['id']}: text differs from the template")
    errors += [f"resume.yaml section '{s}' is not in your template (remove it, or map it)" for s in have]
    if (data or {}).get("template_fixes"):
        ix = Index(t, mp)
        mapped = [t.text(i) for i in ix.owner]
        errors += [f"resume.yaml template_fixes: '{find[:60]}' is not in one mapped paragraph of your template"
                   for find, _ in template_fixes(data) if not any(find in text for text in mapped)]
    chips = Index(t, mp).chips
    if chips:
        pool = {norm(c) for c in (data or {}).get("chips") or []}
        errors += [f"resume.yaml chips does not list your template's chip '{c}'"
                   for c in template_chips(t, mp) if norm(c) not in pool]
        for track_id, block_ in ((data or {}).get("tracks") or {}).items():
            mine = (block_ or {}).get("chips") if isinstance(block_, dict) else None
            if mine and len(mine) != len(chips):
                errors.append(f"resume.yaml track {track_id}: chips has {len(mine)}, your template has {len(chips)}")
    elif any(isinstance(b, dict) and b.get("chips") for b in ((data or {}).get("tracks") or {}).values()):
        errors.append("resume.yaml tracks set chips, but your template has no chip grid mapped")
    return errors


# ---------------------------------------------------------------- editing text

_RUN_PARTS = {"rPr", "t", "tab", "br", "cr", "noBreakHyphen", "softHyphen", "lastRenderedPageBreak"}


def _set_t(t_el, text: str) -> None:
    t_el.text = text
    if text != text.strip() or "  " in text:
        t_el.set(XML_SPACE, "preserve")


def _pieces(p) -> list:
    """(element, run, editable, start, end, kind) for each piece of text: w:t, tab, break."""
    out, pos = [], 0
    for run in runs_of(p):
        plain = run.getparent() is p and all(_local(c) in _RUN_PARTS for c in run)
        for child in run:
            tag = _local(child)
            if tag == "t":
                text, kind = child.text or "", "text"
            elif tag == "tab":
                text, kind = "\t", "tab"
            elif tag in ("br", "cr"):
                text, kind = "\n", "line break"
            elif tag == "noBreakHyphen":
                text, kind = "-", "hyphen"
            else:
                continue
            if not plain and kind == "text":
                kind = "link, field or picture"
            out.append((child, run, kind == "text", pos, pos + len(text), kind))
            pos += len(text)
    return out


def _drop_piece(el, run) -> None:
    run.remove(el)
    if not any(_local(c) in ("t", "tab", "br", "cr", "noBreakHyphen") for c in run):
        run.getparent().remove(run)


def replace_span(p, start: int, end: int, new: str) -> None:
    """Replace characters [start, end) of a paragraph's text inside its own text elements.

    Tabs, line breaks, links, fields and pictures are never removed: a change that would remove one
    raises EditError. The new text takes the formatting of the longest text it replaces.
    """
    pieces = _pieces(p)
    if start == end:
        host = [x for x in pieces if x[2] and x[3] < start <= x[4]] or \
            [x for x in pieces if x[2] and x[3] == start]
        if not host:
            raise EditError("there is no plain text next to the change (a link, field, tab or picture)")
        el, _, _, a, _, _ = host[0]
        text = el.text or ""
        _set_t(el, text[:start - a] + new + text[start - a:])
        return
    overlap = [x for x in pieces if x[3] < end and x[4] > start]
    for x in overlap:
        if not x[2]:
            raise EditError(f"the change would remove a {x[5]}")
    if not overlap:
        raise EditError("there is no text to replace")
    donor = max(overlap, key=lambda x: (x[4] - x[3], -x[3]))
    for el, run, _, a, b, _ in overlap:
        text = el.text or ""
        left = text[:max(0, start - a)]
        right = text[end - a:] if end < b else ""
        if el is donor[0]:
            _set_t(el, left + new + right)
        elif left or right:
            _set_t(el, left + right)
        else:
            _drop_piece(el, run)


def set_text(p, new: str) -> bool:
    """Change a paragraph's text to `new`, touching only the characters that differ. False if unchanged."""
    old = para_text(p)
    if old == new:
        return False
    if "\n" in new:
        raise EditError("new text must be one paragraph (no line breaks)")
    k = 0
    while k < min(len(old), len(new)) and old[k] == new[k]:
        k += 1
    while 0 < k and (old[k - 1].isalnum() and ((k < len(old) and old[k].isalnum()) or
                                               (k < len(new) and new[k].isalnum()))):
        k -= 1
    s = 0
    while s < min(len(old), len(new)) - k and old[-1 - s] == new[-1 - s]:
        s += 1
    while 0 < s and (old[-s].isalnum() and ((s < len(old) and old[-1 - s].isalnum()) or
                                            (s < len(new) and new[-1 - s].isalnum()))):
        s -= 1
    middle = new[k:len(new) - s]
    if "\t" in middle:
        raise EditError("new text adds a tab")
    replace_span(p, k, len(old) - s, middle)
    if para_text(p) != new:
        raise EditError("the edit did not produce the requested text")
    return True


def _skills_text(original: str, label: str, items: list) -> str:
    old_label, sep, old_items = _skills_parts(original)
    _, joiner = _item_joiner(old_items)
    if not sep:
        return joiner.join(items) if not label else f"{label}: {joiner.join(items)}"
    lead = old_label[:len(old_label) - len(old_label.lstrip())]
    return f"{lead}{label}{sep}{joiner.join(items)}"


def _write_skills_line(p, label: str, items: list) -> str:
    """Give a (cloned) skills line a new label and items, keeping the label's and the items' own formatting."""
    current = para_text(p)
    old_label, sep, old_items = _skills_parts(current)
    target = _skills_text(current, label, items)
    if sep and label:
        _, joiner = _item_joiner(old_items)
        replace_span(p, len(old_label) + len(sep), len(current), joiner.join(items))
        lead = len(old_label) - len(old_label.lstrip())
        if old_label[lead:] != label:
            replace_span(p, lead, len(old_label), label)
    else:
        set_text(p, target)
    if para_text(p) != target:
        raise EditError(f"could not write the skills line '{target[:40]}'")
    return target


class Rendered:
    def __init__(self, data: bytes, text: str, edited: dict, removed: list, hidden: list):
        self.data, self.text, self.edited, self.removed, self.hidden = data, text, edited, removed, hidden


def _ordered(keys: list, order) -> list:
    order = [k for k in dict.fromkeys(order or []) if k in keys]
    return order + [k for k in keys if k not in order]


def _slots(elements: list, ordered: list) -> None:
    """Put `ordered` into the positions `elements` hold now (same elements, new order)."""
    _slot_blocks([[el] for el in elements], [[el] for el in ordered])


def _slot_blocks(blocks: list, ordered: list) -> None:
    etree = _etree()
    holders = []
    for blk in blocks:
        holder = etree.Element("jk-slot")
        blk[0].addprevious(holder)
        holders.append(holder)
    for blk in blocks:
        for el in blk:
            el.getparent().remove(el)
    for holder, blk in zip(holders, ordered):
        for el in blk:
            holder.addprevious(el)
        holder.getparent().remove(holder)


def _remove_para(p) -> None:
    parent = p.getparent()
    parent.remove(p)
    if parent.tag == w("tc") and parent.find(w("p")) is None:
        filler = _etree().SubElement(parent, w("p"))     # Word needs a paragraph in every cell
        ppr = p.find(w("pPr"))
        if ppr is not None:
            filler.append(copy.deepcopy(ppr))


def template_fixes(data: dict | None) -> list:
    """resume.yaml `template_fixes`: (find, replace) pairs for wording in the template that must always change
    (a tense, a word the user's facts rule out). Applied to every build, whatever the job's spec says."""
    out = []
    for fix in (data or {}).get("template_fixes") or []:
        if isinstance(fix, dict) and str(fix.get("find") or "").strip() and isinstance(fix.get("replace"), str):
            out.append((str(fix["find"]), fix["replace"]))
    return out


def apply_fixes(value: str, fixes: list) -> str:
    for find, replace in fixes:
        value = value.replace(find, replace)
    return value


SUMMARY_IDS = ("summary", "summary:heading")   # ids a spec may hide that are not in resume.yaml


def plan(t: Template, mp: dict, data: dict | None, spec: dict, extra_hidden=()) -> dict:
    """What a spec asks of this template: edits by paragraph, hidden ids, added lines and orders."""
    from .resume import track_settings
    problems = validate_map(t, mp)
    if problems:
        raise ConfigError(f"{MAP_NAME}: " + "; ".join(problems[:5]))
    ix = Index(t, mp)
    settings = track_settings(data or {"sections": []}, spec)
    hidden = set(settings["hide"] or []) | set(extra_hidden or [])
    edits, clones, drop, line_order = {}, [], set(), {}
    if settings["headline"] and ix.headline is not None:
        edits[ix.headline] = str(settings["headline"])
    summary = [str(s) for s in settings["summary"] or [] if str(s).strip()]
    if summary and ix.summary:
        if len(ix.summary) == 1:
            edits[ix.summary[0]] = " ".join(summary)
        else:
            edits.update(zip(ix.summary, summary))
            drop |= set(ix.summary[len(summary):])
            clones += [("summary", ix.summary[-1], value) for value in summary[len(ix.summary):]]
    chips = [str(c) for c in settings.get("chips") or []]
    if chips and ix.chips:
        if len(chips) != len(ix.chips):
            raise ConfigError(f"chips: {len(chips)} given, your template has {len(ix.chips)} chip cells")
        for i, chip in zip(ix.chips, chips):
            original = t.text(i)
            edits[i] = glyph_lead(original) + chip + original[len(original.rstrip()):]
    for key, new in (spec.get("rewrite") or {}).items():
        if key in ix.bullets or key in ix.items:
            i = (ix.bullets.get(key) or ix.items.get(key))["p"]
            edits[i] = glyph_lead(t.text(i)) + str(new)
        elif key in ix.sections and ix.sections[key]["type"] == "text" and len(ix.sections[key]["paras"]) == 1:
            edits[ix.sections[key]["paras"][0]] = str(new)
    if spec.get("skills") is not None:
        wanted = [(str(label), [str(i) for i in items or []]) for label, items in spec["skills"].items()]
        wanted = [(label, items) for label, items in wanted if items]
        for sid, info in ix.sections.items():
            if info["type"] != "skills" or not info["lines"]:
                continue
            by_label = {norm(ix.lines[k]["label"]): k for k in info["lines"]}
            order, used = [], set()
            for label, items in wanted:
                key = by_label.get(norm(label))
                if key and key not in used:
                    p = ix.lines[key]["p"]
                    edits[p] = _skills_text(t.text(p), _skills_parts(t.text(p))[0].strip(), items)
                    used.add(key)
                    order.append(("line", key))
                else:
                    clones.append(("skills", ix.lines[info["lines"][-1]]["p"], (label, items)))
                    order.append(("clone", len(clones) - 1))
            drop |= {ix.lines[k]["p"] for k in info["lines"] if k not in used}
            line_order[sid] = order
            if not order:
                hidden.add(sid)
            break                      # one skills section takes spec.skills, as in the built-in template
    for sid, info in ix.sections.items():
        if info["type"] == "entries" and info["entries"] and all(e in hidden for e in info["entries"]):
            hidden.add(sid)
        if info["type"] == "list" and info["items"] and all(i in hidden for i in info["items"]):
            hidden.add(sid)
    gone = {i for i, owner in ix.owner.items() if any(k in hidden for k in ix.chain(owner))}
    fixes = template_fixes(data)
    if fixes:                     # standing corrections to the template's own wording, on every build
        for i in ix.owner:
            if i not in gone and i not in drop:
                fixed = apply_fixes(edits.get(i, t.text(i)), fixes)
                if fixed != edits.get(i, t.text(i)):
                    edits[i] = fixed
        clones = [(kind, source, apply_fixes(value, fixes) if isinstance(value, str) else value)
                  for kind, source, value in clones]
    edits = {i: v for i, v in edits.items() if i not in gone and i not in drop and v != t.text(i)}
    clones = [c for c in clones if c[1] not in gone]
    return {"ix": ix, "settings": settings, "hidden": hidden, "edits": edits, "clones": clones,
            "drop": drop - gone, "gone": gone, "line_order": line_order}


def render(template: Template, mp: dict, data: dict | None, spec: dict, extra_hidden=()) -> Rendered:
    """Apply a spec to a fresh copy of the template, then verify the result against the map."""
    t = template.fresh()
    pl = plan(t, mp, data, spec, extra_hidden)
    ix, hidden, settings = pl["ix"], pl["hidden"], pl["settings"]
    for i, new in pl["edits"].items():
        try:
            set_text(t.paras[i], new)
        except EditError as exc:
            raise EditError(f"paragraph {i} ({ix.owner.get(i)}): {exc}")
    added = []                                   # parallel to pl["clones"]
    last_clone = {}
    for kind, source, value in pl["clones"]:
        clone = copy.deepcopy(t.paras[source])
        last_clone.get(source, t.paras[source]).addnext(clone)
        last_clone[source] = clone
        try:
            if kind == "skills":
                _write_skills_line(clone, *value)
            else:
                set_text(clone, value)
        except EditError as exc:
            raise EditError(f"new {kind} line after paragraph {source}: {exc}")
        added.append((clone, para_text(clone)))
    for i in sorted(pl["drop"] | {ix.bullets[b]["p"] for b in ix.bullets if b in hidden} |
                    {ix.items[k]["p"] for k in ix.items if k in hidden}):
        if not any(k in hidden for k in ix.chain(ix.owner.get(i))[1:]):
            _remove_para(t.paras[i])
    for i in [ix.summary_heading, *ix.summary]:   # a hidden summary (or its heading) leaves the page
        if i is not None and ix.owner.get(i) in hidden:
            _remove_para(t.paras[i])
    for eid, entry in ix.entries.items():
        if any(k in hidden for k in ix.chain(eid)):
            continue
        keep = [b for b in entry["bullets"] if b not in hidden]
        order = _ordered(keep, (settings["bullet_order"] or {}).get(eid))
        if order != keep:
            _slots([t.paras[ix.bullets[b]["p"]] for b in keep], [t.paras[ix.bullets[b]["p"]] for b in order])
    for sid, order in pl["line_order"].items():
        if sid in hidden:
            continue
        wanted = [t.paras[ix.lines[key]["p"]] if kind == "line" else added[key][0] for kind, key in order]
        current = sorted(wanted, key=lambda el: _doc_pos(el))
        if len({el.getparent() for el in current}) == 1 and wanted != current:
            _slots(current, wanted)
    for sid in [s for s in ix.sections if s not in hidden]:
        _remove_entries(t, ix, sid, hidden)
    stops = ix.boundaries()
    blocks = {sid: block(t, t.paras[info["heading"]], stops) for sid, info in ix.sections.items()}
    for sid in [s for s in blocks if s in hidden]:
        for el in blocks.pop(sid):
            el.getparent().remove(el)
    present = sorted(blocks, key=lambda s: _doc_pos(blocks[s][0]))
    order = _ordered(present, settings["section_order"])
    if order != present:
        _slot_blocks([blocks[s] for s in present], [blocks[s] for s in order])
    data_out = t.save()
    verify(template, Template(data_out, t.name), pl, [text for _, text in added])
    return Rendered(data_out, docx_text(data_out), pl["edits"], sorted(pl["gone"] | pl["drop"]), sorted(hidden))


def _remove_entries(t: Template, ix: Index, sid: str, hidden: set) -> None:
    extents = entry_extents(t, ix, sid)
    groups = {}
    for eid, (kind, span, table) in extents.items():
        if kind == "rows":
            groups.setdefault(table, []).append(eid)
    removal = []
    for eid, (kind, span, table) in extents.items():
        if eid in hidden and (kind == "top" or not all(e in hidden for e in groups[table])):
            removal += span
    for table, eids in groups.items():
        if all(e in hidden for e in eids):
            removal.append(table)
            node = table.getnext()               # and the empty spacers after it
            while node is not None and node.tag == w("p") and not para_text(node).strip() and \
                    _ppr(node, "sectPr") is None and node not in ix.boundaries():
                removal.append(node)
                node = node.getnext()
    for el in removal:
        if el.getparent() is not None:
            el.getparent().remove(el)


def _doc_pos(el) -> tuple:
    path, node = [], el
    while node.getparent() is not None:
        path.append(node.getparent().index(node))
        node = node.getparent()
    return tuple(reversed(path))


def xml_bytes(el) -> bytes:
    return _etree().tostring(el)


def verify(template: Template, out: Template, pl: dict, added: list) -> None:
    """Check a rendered file from the plan alone, not from how it was edited.

    Every paragraph with text in the template must still be there byte for byte, unless the plan hid,
    dropped or edited it; hidden ones must be gone; each edited or added paragraph must hold exactly
    the planned text; nothing may appear twice.
    """
    from collections import Counter
    ix = pl["ix"]
    original = {i: xml_bytes(p) for i, p in enumerate(template.paras) if para_text(p).strip()}
    expected_kept = Counter(x for i, x in original.items()
                            if i not in pl["edits"] and i not in pl["gone"] and i not in pl["drop"])
    expected_new = Counter(list(pl["edits"].values()) + list(added))
    all_original = set(original.values())
    kept, new = Counter(), Counter()
    for p in out.paras:
        if not para_text(p).strip():
            continue
        xml = xml_bytes(p)
        if xml in all_original and (xml in expected_kept or para_text(p) not in expected_new):
            kept[xml] += 1
        else:
            new[para_text(p)] += 1
    problems = []
    by_xml = {}
    for i, x in original.items():
        by_xml.setdefault(x, i)
    for xml, count in (expected_kept - kept).items():
        i = by_xml[xml]
        problems.append(f"paragraph {i} ({ix.owner.get(i) or 'not mapped'}) is missing or was changed")
    for xml, count in (kept - expected_kept).items():
        i = by_xml[xml]
        what = "should be hidden" if i in pl["gone"] or i in pl["drop"] else "appears twice"
        problems.append(f"paragraph {i} ({ix.owner.get(i) or 'not mapped'}) {what}")
    for text in (expected_new - new):
        problems.append(f"the edited text '{text[:40]}' is missing")
    for text in (new - expected_new):
        problems.append(f"unexpected text '{text[:40]}'")
    if problems:
        raise CheckFailed("the tailored file failed its integrity check, so it was not used: " + "; ".join(problems[:6]))


# ---------------------------------------------------------------- spec checks for this template

def spec_errors(t: Template, mp: dict, spec: dict) -> list:
    """Spec parts this template cannot carry out (on top of resume.validate_spec)."""
    ix = Index(t, mp)
    errors = list(ix.errors)
    if spec.get("headline") and ix.headline is None:
        errors.append("headline: your template has no headline line mapped (leave headline out)")
    if spec.get("summary") and not ix.summary:
        errors.append("summary: your template has no summary mapped (leave summary out)")
    for key, new in (spec.get("rewrite") or {}).items():
        if key in ix.sections:
            info = ix.sections[key]
            if info["type"] != "text" or len(info["paras"]) != 1:
                errors.append(f"rewrite: section '{key}' is kept as it is in your template (only a one-paragraph "
                              "text section can be rewritten)")
        elif key not in ix.bullets and key not in ix.items:
            errors.append(f"rewrite: '{key}' is not a bullet or item in your template")
        if "\n" in str(new or ""):
            errors.append(f"rewrite: '{key}' must be one paragraph")
    if spec.get("skills") is not None:
        if not any(info["type"] == "skills" and info["lines"] for info in ix.sections.values()):
            errors.append("skills: your template has no skills lines mapped (its skills are kept as they are: "
                          "leave skills out)")
        elif not isinstance(spec["skills"], dict):
            errors.append("skills must map a label to a list")
    errors += chip_errors(t, ix, spec.get("chips"))
    for key in list(spec.get("hide") or []) + list(spec.get("trim_order") or []):
        if key not in ix.kind:
            errors.append(f"hide/trim_order: '{key}' is not in your template's map")
    for key in spec.get("section_order") or []:
        if key not in ix.sections:
            errors.append(f"section_order: '{key}' is not a section of your template")
    return errors


def chip_errors(t: Template, ix: "Index", chips) -> list:
    """Why a chip list cannot go into this template's grid: same number of cells, each fits its column."""
    if chips is None:
        return []
    if not ix.chips:
        return ["chips: your template has no chip grid mapped (leave chips out, or map it in own_docx_map.yaml)"]
    if not isinstance(chips, list) or any(not isinstance(c, str) or not c.strip() for c in chips):
        return ["chips must be a list of short texts"]
    errors = []
    if len(chips) != len(ix.chips):
        errors.append(f"chips: give exactly {len(ix.chips)} (one per cell of your grid), not {len(chips)}")
    for chip, budget in zip(chips, chip_budget(t, ix)):
        if len(chip.strip()) > budget:
            errors.append(f"chips: '{chip}' is {len(chip.strip())} characters; the longest chip now in a cell that "
                          f"wide is {budget}, so it could wrap and move the page")
    return errors


# ---------------------------------------------------------------- approval

def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def approval_problem(ws, config) -> str:
    """'' when the current template and map are the ones the user approved."""
    state = state_path(ws)
    if not state.exists():
        return ("your template has not been approved yet: run ./jk own-template check, show the preview, then "
                "./jk own-template approve once the user agrees")
    try:
        record = json.loads(state.read_text(encoding="utf-8"))
    except ValueError:
        return f"{STATE_NAME} is unreadable: run ./jk own-template check and approve again"
    path = template_path(ws, config)
    if not path.is_file():
        return f"documents.own_docx ({path}) is not a file"
    if record.get("template_sha256") != sha(path.read_bytes()):
        return "your .docx changed since it was approved: run ./jk own-template map (or check), preview, approve"
    if not map_path(ws).exists() or record.get("map_sha256") != sha(map_path(ws).read_bytes()):
        return f"{MAP_NAME} changed since it was approved: run ./jk own-template check, preview, approve"
    return ""


def record_approval(ws, config) -> dict:
    path = template_path(ws, config)
    record = {"template": str(config.get("documents.own_docx")), "template_sha256": sha(path.read_bytes()),
              "map_sha256": sha(map_path(ws).read_bytes()), "approved": dt.datetime.now().isoformat(timespec="seconds")}
    ws.state.mkdir(parents=True, exist_ok=True)
    state_path(ws).write_text(json.dumps(record, indent=2), encoding="utf-8")
    return record


def write_map(ws, mp: dict, source: str) -> Path:
    data = {"version": 1, "template": source, **{k: v for k, v in mp.items() if k != "version"}}
    dump_yaml(map_path(ws), data)
    return map_path(ws)


# ---------------------------------------------------------------- outline

def outline(t: Template, mp: dict | None = None) -> list:
    """One line per non-empty paragraph: number, place, role in the map, text."""
    ix = Index(t, mp) if mp else None
    lines = []
    tables = {}
    for i, p in enumerate(t.paras):
        text = " ".join(para_text(p).split())
        if not text:
            continue
        place = t.placement(p)
        if place == "cell":
            table = t.top(p)
            tables.setdefault(table, len(tables) + 1)
            row = t.row(p)
            cells = [c for c in row if c.tag == w("tc")]
            where = f"table{tables[table]} r{_row_pos(t, p)}c{cells.index(p.getparent())}"
        elif place == "body":
            where = "body"
        else:
            where = place.replace("inside ", "").replace("in a ", "")[:14]
        role = ""
        if ix is not None:
            role = ix.owner.get(i, "")
        flags = "*" if bulleted(p) else " "
        lines.append(f"{i:4d}  {where:<14} {flags} {role[:28]:<28} {text[:80]}")
    return lines


# ---------------------------------------------------------------- a cover letter in the same design

def _dominant_rpr(p):
    """The run formatting that carries most of a paragraph's text (its body style, not a bold lead-in)."""
    best, size = None, -1
    for run in runs_of(p):
        n = len(run_text(run))
        if n > size and run.getparent() is p:
            best, size = run, n
    rpr = best.find(w("rPr")) if best is not None else None
    return copy.deepcopy(rpr) if rpr is not None else None


def _letter_para(model, lines, bold=False):
    """A copy of `model` (paragraph formatting kept) holding `lines`, joined by line breaks, in one run."""
    etree = _etree()
    p = copy.deepcopy(model)
    rpr = _dominant_rpr(model)
    for child in list(p):
        if child.tag != w("pPr"):
            p.remove(child)
    ppr = p.find(w("pPr"))
    if ppr is not None:
        for tag in ("numPr", "sectPr", "pageBreakBefore", "rPr"):
            for el in ppr.findall(w(tag)):
                ppr.remove(el)
    run = etree.SubElement(p, w("r"))
    if rpr is not None:
        for tag in ("vanish", "specVanish"):
            for el in rpr.findall(w(tag)):
                rpr.remove(el)
        run.append(rpr)
    if bold:
        if rpr is None:
            rpr = etree.SubElement(run, w("rPr"))
        if rpr.find(w("b")) is None:
            rpr.insert(0, etree.Element(w("b")))
    for n, line in enumerate(lines):
        if n:
            etree.SubElement(run, w("br"))
        _set_t(etree.SubElement(run, w("t")), str(line))
    return p


def _heading_text(original: str, label: str) -> str:
    """`label` in the template heading's case and spacing (' EXECUTIVE SUMMARY' gives ' COVER LETTER')."""
    core = original.strip()
    letters = [c for c in core if c.isalpha()]
    if letters and all(c.isupper() for c in letters):
        label = label.upper()
    lead = original[:len(original) - len(original.lstrip())]
    tail = original[len(original.rstrip()):]
    return lead + label + tail


def letter_lines(letter: dict, name: str, date_text: str) -> list:
    """(lines, bold) for each paragraph of a letter, in the order the built-in letter uses."""
    recipient = [r for r in (letter.get("recipient") or "Hiring Team", letter.get("company"), letter.get("city")) if r]
    out = [([date_text], False), (recipient, False)]
    if letter.get("role"):
        out.append(([f"Application for {letter['role']}"], True))
    out.append(([letter.get("greeting") or "Dear Hiring Team,"], False))
    out += [([text], False) for text in letter.get("paragraphs") or []]
    out += [([letter.get("closing") or "Kind regards,"], False), ([name], False)]
    return out


def letter_docx(template: Template, mp: dict, data: dict | None, spec: dict, letter: dict, name: str,
                date_text: str, heading: str = "Cover Letter") -> bytes:
    """A cover letter in the user's own design: their header block, page setup, fonts, styles, headers and
    footers, a section heading in their heading style and the letter in their summary paragraph style.

    The header block is everything above the first mapped part that is not the headline (the chip grid,
    the summary or a section). The headline takes the job's tailored wording. Raises CheckFailed when the
    template has no header with the user's name or no body paragraph to copy: the caller then uses the
    built-in letter layout.
    """
    t = template.fresh()
    ix = Index(t, mp)
    if ix.errors:
        raise CheckFailed("the template map does not match the template: " + "; ".join(ix.errors[:2]))
    if ix.headline is not None:
        new = plan(t, mp, data, spec)["edits"].get(ix.headline)
        if new:
            set_text(t.paras[ix.headline], new)
    children = list(t.body)
    position = {el: n for n, el in enumerate(children)}
    mapped = [i for i, key in ix.owner.items() if key != "headline"]
    if not mapped:
        raise CheckFailed("the map has no section, summary or chip grid to mark where the header ends")
    end = min(position[t.top(t.paras[i])] for i in mapped)
    header = [el for el in children[:end] if el.tag != w("sectPr")]
    if not norm(name) or norm(name) not in norm(" ".join(para_text(p) for el in header for p in el.iter(w("p")))):
        raise CheckFailed("no header with your name above the first section of the template")
    body_source = next((t.paras[i] for i in ix.summary if t.placement(t.paras[i]) == "body"), None)
    if body_source is None:
        body_source = next((t.paras[i] for info in ix.sections.values() if info["type"] == "text"
                            for i in info["paras"] if t.placement(t.paras[i]) == "body"), None)
    if body_source is None:
        raise CheckFailed("the template has no summary or text paragraph to take the letter's style from")
    heading_source = next((t.paras[i] for i in [ix.summary_heading] + [s["heading"] for s in ix.sections.values()]
                           if i is not None and t.placement(t.paras[i]) == "body"), None)
    bar = None
    if heading_source is not None:
        bar = copy.deepcopy(heading_source)
        label = _heading_text(para_text(heading_source), heading)
        try:
            set_text(bar, label)
        except EditError:
            bar = _letter_para(heading_source, [label.strip()])
    final = children[-1] if children and children[-1].tag == w("sectPr") else None
    for el in children:
        if el not in header and el is not final:
            t.body.remove(el)
    new = ([bar] if bar is not None else []) + [_letter_para(body_source, lines, bold)
                                                 for lines, bold in letter_lines(letter, name, date_text)]
    for el in new:
        if final is not None:
            final.addprevious(el)
        else:
            t.body.append(el)
    return t.save()
