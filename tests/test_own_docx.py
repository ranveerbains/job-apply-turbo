"""documents.resume: own_docx - the user's own Word design, tailored per job. Every fixture is invented."""

import io
import re
import zipfile

import pytest

from jobkit import docx_pdf, own_docx, writing
from jobkit.cli import main
from jobkit.config import load_yaml
from jobkit.errors import CheckFailed

from test_docs import RULES, add, set_config, write_spec

NAME, EMAIL = "Tom Whitfield", "tom.whitfield@example.com"


# ---------------------------------------------------------------- fixtures

def _doc():
    import docx
    return docx.Document()


def _bold_lead(doc, lead, rest, style=None):
    p = doc.add_paragraph(style=style)
    p.add_run(lead).bold = True
    p.add_run(rest)
    return p


def _heading(doc, text):
    doc.add_paragraph().add_run(text).bold = True


def _bytes(doc) -> bytes:
    out = io.BytesIO()
    doc.save(out)
    return out.getvalue()


def simple_cv(extra=None) -> bytes:
    """Name, headline, contact; PROFILE; EXPERIENCE (two entries); SKILLS (labelled lines); CERTIFICATIONS."""
    from docx.shared import Pt
    doc = _doc()
    run = doc.add_paragraph().add_run(NAME)
    run.bold, run.font.size = True, Pt(20)
    doc.add_paragraph("Management accountant")
    doc.add_paragraph(f"{EMAIL} | Leeds")
    _heading(doc, "PROFILE")
    doc.add_paragraph("Accountant who closes the month on time.")
    _heading(doc, "EXPERIENCE")
    _bold_lead(doc, "Assistant Management Accountant", ", Harbourside Logistics\tMar 2024 - Present")
    for text in ("Prepared the monthly management pack for 6 depots", "Reconciled 14 balance sheet accounts",
                 "Built a variance tracker in Excel"):
        doc.add_paragraph(text, style="List Bullet")
    _bold_lead(doc, "Accounts Assistant", ", Pennyworth and Gale\tSep 2022 - Feb 2024")
    for text in ("Processed supplier invoices", "Kept the fixed asset register"):
        doc.add_paragraph(text, style="List Bullet")
    _heading(doc, "SKILLS")
    _bold_lead(doc, "Systems:", " Sage, Excel, Power BI")
    _bold_lead(doc, "Languages:", " English, Welsh")
    _heading(doc, "CERTIFICATIONS")
    doc.add_paragraph("AAT Level 4", style="List Bullet")
    doc.add_paragraph("CIMA Management Level in progress", style="List Bullet")
    if extra:
        extra(doc)
    doc.sections[0].footer.paragraphs[0].text = "References on request"
    return _bytes(doc)


def rows_cv() -> bytes:
    """Experience as a two-column table: dates in one cell, the job and its bullets in the other, one row each."""
    doc = _doc()
    doc.add_paragraph().add_run(NAME).bold = True
    doc.add_paragraph(EMAIL)
    _heading(doc, "EXPERIENCE")
    table = doc.add_table(rows=2, cols=2)
    for row, (dates, title, bullets) in zip(table.rows, [
            ("2024 - now", "Assistant Management Accountant, Harbourside Logistics",
             ["Prepared the monthly management pack", "Reconciled the balance sheet"]),
            ("2022\n2024", "Accounts Assistant, Pennyworth and Gale", ["Processed supplier invoices"])]):
        row.cells[0].paragraphs[0].text = dates.split("\n")[0]
        for more in dates.split("\n")[1:]:              # a second dated line in the same cell
            row.cells[0].add_paragraph(more)
        cell = row.cells[1]
        cell.paragraphs[0].add_run(title).bold = True
        for text in bullets:
            cell.add_paragraph(text, style="List Bullet")
    doc.add_paragraph()
    _heading(doc, "EDUCATION")
    doc.add_paragraph("BSc Accounting, Example University, 2022")
    return _bytes(doc)


def patched(data: bytes, change) -> bytes:
    """The same .docx with document.xml passed through `change(xml_text) -> xml_text`."""
    src = zipfile.ZipFile(io.BytesIO(data))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as dst:
        for info in src.infolist():
            body = src.read(info.filename)
            if info.filename == "word/document.xml":
                body = change(body.decode("utf-8")).encode("utf-8")
            dst.writestr(info, body)
    return out.getvalue()


def _after_paragraph(xml: str, text: str, insert: str) -> str:
    index = xml.index(text)
    end = xml.index("</w:p>", index) + len("</w:p>")
    return xml[:end] + insert + xml[end:]


W = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'
TEXT_BOX = ('<w:p><w:r><w:pict><v:shape xmlns:v="urn:schemas-microsoft-com:vml"><v:textbox><w:txbxContent>'
            '<w:p><w:r><w:t>Key achievements</w:t></w:r></w:p></w:txbxContent></v:textbox></v:shape></w:pict>'
            '</w:r></w:p>')
SIDEBAR = ('<w:tbl><w:tr><w:tc><w:p><w:r><w:rPr><w:b/></w:rPr><w:t>SKILLS</w:t></w:r></w:p>'
           '<w:p><w:r><w:t>Excel</w:t></w:r></w:p></w:tc><w:tc><w:p><w:r><w:rPr><w:b/></w:rPr>'
           '<w:t>EXPERIENCE</w:t></w:r></w:p><w:p><w:r><w:t>Analyst at a firm</w:t></w:r></w:p></w:tc></w:tr></w:tbl>')


# ---------------------------------------------------------------- a fake converter

LINES_PER_PAGE = {"n": 60}


@pytest.fixture
def converter(monkeypatch):
    """A stand-in for Word or LibreOffice: one PDF line per paragraph, LINES_PER_PAGE lines a page."""
    from reportlab.pdfgen import canvas

    def convert(src, dst):
        text = own_docx.docx_text(open(src, "rb").read())
        out = canvas.Canvas(str(dst))
        for n, line in enumerate(text.splitlines()):
            if n and n % LINES_PER_PAGE["n"] == 0:
                out.showPage()
            out.drawString(40, 800 - (n % LINES_PER_PAGE["n"]) * 12, line.replace("\t", " "))
        out.save()
        return "Fake"

    monkeypatch.setattr(docx_pdf, "find", lambda: {"name": "fake", "label": "Fake converter", "path": "fake"})
    monkeypatch.setattr(docx_pdf, "convert", convert)
    LINES_PER_PAGE["n"] = 60
    return LINES_PER_PAGE


@pytest.fixture
def no_converter(monkeypatch):
    monkeypatch.setattr(docx_pdf, "find", lambda: None)


@pytest.fixture(autouse=True)
def rules(tmp_path, monkeypatch):
    path = tmp_path / "writing_rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    monkeypatch.setattr(writing, "RULES_PATH", path)


def own_workspace(persona, data: bytes):
    ws = persona("accountant")
    (ws.uploads / "cv.docx").write_bytes(data)
    set_config(ws, **{"documents.resume": "own_docx", "documents.own_docx": "uploads/cv.docx"})
    return ws


def texts(data: bytes) -> list:
    return own_docx.docx_text(data).splitlines()


def runs(data: bytes, starts: str) -> list:
    t = own_docx.Template(data)
    p = next(p for p in t.paras if own_docx.para_text(p).startswith(starts))
    return [(own_docx.run_text(r), r.find(f"{own_docx.w('rPr')}/{own_docx.w('b')}") is not None)
            for r in own_docx.runs_of(p)]


# ---------------------------------------------------------------- the engine

def test_proposed_map_round_trips_byte_for_byte():
    t = own_docx.Template(simple_cv())
    assert own_docx.refusals(t) == []
    mp = own_docx.propose(t)
    assert own_docx.validate_map(t, mp) == []
    assert mp["headline"] == {"p": 1} and mp["summary"]["paras"] == [4]
    assert [s["type"] for s in mp["sections"]] == ["entries", "skills", "list"]
    data = {"sections": own_docx.resume_sections(t, mp)}
    assert own_docx.compare_resume(t, mp, data) == []
    same = own_docx.render(t, mp, data, {"track": None})
    assert same.data == t.data or [own_docx.xml_bytes(p) for p in own_docx.Template(same.data).paras] == \
        [own_docx.xml_bytes(p) for p in t.paras]
    assert "References on request" in same.text       # footers are read too


def test_spec_is_applied_at_run_level_and_the_rest_is_untouched():
    t = own_docx.Template(simple_cv())
    mp = own_docx.propose(t)
    data = {"sections": own_docx.resume_sections(t, mp),
            "tracks": {"management": {"headline": "Management accountant for logistics firms",
                                      "summary": ["I close the month on time and explain the numbers."]}}}
    entry = mp["sections"][0]["entries"][0]["id"]
    second = mp["sections"][0]["entries"][1]["id"]
    spec = {"track": "management",
            "rewrite": {f"{entry}_2": "Reconciled 14 balance sheet accounts every month"},
            "bullet_order": {entry: [f"{entry}_3"]},
            "hide": [f"{second}_1", "certifications_2"],
            "skills": {"Tools": ["Power Query"], "Systems": ["Sage", "Excel"]},
            "section_order": ["skills", "experience"]}
    assert own_docx.spec_errors(t, mp, spec) == []
    out = own_docx.render(t, mp, data, spec)
    lines = texts(out.data)
    assert lines[1] == "Management accountant for logistics firms"
    assert "Processed supplier invoices" not in lines and "CIMA Management Level in progress" not in lines
    assert lines.index("SKILLS") < lines.index("EXPERIENCE")
    bullets = lines[lines.index("EXPERIENCE") + 2:lines.index("EXPERIENCE") + 5]
    assert bullets == ["Built a variance tracker in Excel", "Prepared the monthly management pack for 6 depots",
                       "Reconciled 14 balance sheet accounts every month"]
    assert lines[lines.index("SKILLS") + 1:lines.index("SKILLS") + 3] == ["Tools: Power Query", "Systems: Sage, Excel"]
    assert "Languages: English, Welsh" not in lines
    assert runs(out.data, "Tools") == [("Tools:", True), (" Power Query", False)]
    assert runs(out.data, "Assistant Management") == runs(t.data, "Assistant Management")
    # Unedited paragraphs keep their exact XML; every other part of the file is copied unchanged.
    before = {own_docx.xml_bytes(p) for p in t.paras}
    after = own_docx.Template(out.data)
    unchanged = [p for p in after.paras if own_docx.para_text(p) in ("PROFILE", "AAT Level 4", f"{EMAIL} | Leeds")]
    assert len(unchanged) == 3 and all(own_docx.xml_bytes(p) in before for p in unchanged)
    with zipfile.ZipFile(io.BytesIO(out.data)) as z:
        for name in t.zip.namelist():
            if name != "word/document.xml":
                assert z.read(name) == t.zip.read(name), name


def test_a_table_row_per_entry_is_tailored_row_by_row():
    t = own_docx.Template(rows_cv())
    mp = own_docx.propose(t)
    assert own_docx.validate_map(t, mp) == []
    entries = mp["sections"][0]["entries"]
    assert len(entries) == 2 and len(entries[0]["lines"]) == 2       # the date cell and the title
    assert len(entries[1]["lines"]) == 3                             # two dated lines, still one row, one entry
    assert entries[0]["id"].startswith("assistant_management")       # named after the job, not its dates
    data = {"sections": own_docx.resume_sections(t, mp)}
    first, second = entries[0]["id"], entries[1]["id"]
    out = own_docx.render(t, mp, data, {"track": None, "hide": [second],
                                        "bullet_order": {first: [f"{first}_2"]}})
    after = own_docx.Template(out.data)
    assert len(after.body.findall(own_docx.w("tbl"))[0].findall(own_docx.w("tr"))) == 1
    lines = texts(out.data)
    assert lines.index("Reconciled the balance sheet") < lines.index("Prepared the monthly management pack")
    assert "Processed supplier invoices" not in lines
    gone = own_docx.render(t, mp, data, {"track": None, "hide": [first, second]})
    assert own_docx.Template(gone.data).body.find(own_docx.w("tbl")) is None
    assert "EXPERIENCE" not in texts(gone.data) and "EDUCATION" in texts(gone.data)


@pytest.mark.parametrize("change, reason", [
    (lambda x: _after_paragraph(x, "Accountant who closes", TEXT_BOX), "text box"),
    (lambda x: x.replace("<w:cols ", '<w:cols w:num="2" ', 1) if "<w:cols " in x else
     x.replace("</w:sectPr>", '<w:cols w:num="2"/></w:sectPr>'), "newspaper-style columns"),
    (lambda x: _after_paragraph(x, "Accountant who closes",
                                '<w:p><w:ins w:id="1" w:author="x"><w:r><w:t>new</w:t></w:r></w:ins></w:p>'),
     "tracked change"),
])
def test_unsafe_layouts_are_refused_with_the_reason(change, reason):
    with pytest.raises(own_docx.Refused) as caught:
        problems = own_docx.refusals(own_docx.Template(patched(simple_cv(), change)))
        if problems:
            raise own_docx.Refused(problems)
    assert reason in str(caught.value)


@pytest.mark.parametrize("data, reason", [
    (b"\xd0\xcf\x11\xe0" + b"0" * 100, "old .doc"),
    (b"not a zip at all", "not a .docx"),
])
def test_files_that_are_not_docx_are_refused(data, reason):
    with pytest.raises(own_docx.Refused, match=reason):
        own_docx.Template(data)


def chips(doc):
    _heading(doc, "STRENGTHS")
    table = doc.add_table(rows=2, cols=2)
    for cell, text in zip([c for row in table.rows for c in row.cells], ["Month-end close", "Forecasting",
                                                                         "Audit support", "Payroll"]):
        cell.paragraphs[0].text = text


def test_a_grid_of_chips_is_kept_as_static_and_still_moves_and_hides():
    t = own_docx.Template(simple_cv(chips))
    mp = own_docx.propose(t)
    assert own_docx.validate_map(t, mp) == []
    grid = mp["sections"][-1]
    assert grid["type"] == "static" and len(grid["static"]) == 4
    data = {"sections": own_docx.resume_sections(t, mp)}
    assert own_docx.compare_resume(t, mp, data) == []
    assert own_docx.spec_errors(t, mp, {"rewrite": {grid["id"]: "x"}})
    moved = own_docx.render(t, mp, data, {"track": None, "section_order": [grid["id"]]})
    lines = texts(moved.data)
    assert lines.index("STRENGTHS") < lines.index("EXPERIENCE") < lines.index("CERTIFICATIONS")
    assert own_docx.Template(moved.data).body.find(own_docx.w("tbl")) is not None
    hidden = own_docx.render(t, mp, data, {"track": None, "hide": [grid["id"]]})
    assert "Forecasting" not in texts(hidden.data)
    assert own_docx.Template(hidden.data).body.find(own_docx.w("tbl")) is None


def test_sidebar_and_side_by_side_layouts_cannot_be_mapped():
    sidebar = own_docx.Template(patched(rows_cv(), lambda x: x.replace("<w:body>", "<w:body>" + SIDEBAR, 1)))
    mp = own_docx.propose(sidebar)
    headings = [sidebar.text(s["heading"]) for s in mp["sections"]]
    assert "SKILLS" not in headings                       # headings in table cells are never proposed
    bad = {"version": 1, "sections": [{"id": "skills", "type": "list", "heading": 0,
                                       "items": [{"id": "excel", "p": 1}]}]}
    assert any("inside a table" in e for e in own_docx.validate_map(sidebar, bad))
    t = own_docx.Template(rows_cv())
    mp = own_docx.propose(t)
    entries = mp["sections"][0]["entries"]
    # Claim the second row's date cell for the first entry: two entries now share a row.
    moved = entries[1]["lines"].pop(0)
    entries[0]["lines"].append(moved)
    assert any("share a table row" in e or "not next to" in e for e in own_docx.validate_map(t, mp))


def test_every_paragraph_in_a_section_must_be_mapped_once():
    t = own_docx.Template(simple_cv())
    mp = own_docx.propose(t)
    dropped = mp["sections"][1]["lines"].pop()
    assert any("is not mapped" in e for e in own_docx.validate_map(t, mp))
    mp["sections"][1]["lines"] += [dropped, dict(dropped, label="Again")]
    assert any("already mapped" in e for e in own_docx.validate_map(t, mp))


def test_edits_that_would_lose_a_tab_or_link_are_refused():
    t = own_docx.Template(simple_cv())
    p = next(p for p in t.paras if own_docx.para_text(p).startswith("Assistant Management"))
    with pytest.raises(own_docx.EditError, match="tab"):
        own_docx.set_text(p, "Assistant Management Accountant at Harbourside Logistics since 2024")
    own_docx.set_text(p, "Assistant Management Accountant, Harbourside Logistics Ltd\tMar 2024 - Present")
    assert own_docx.para_text(p).endswith("Ltd\tMar 2024 - Present")
    linked = own_docx.Template(patched(simple_cv(), lambda x: x.replace(
        "<w:r><w:t>Accountant who closes the month on time.</w:t></w:r>",
        '<w:hyperlink r:id="rId99"><w:r><w:t>Accountant who closes the month on time.</w:t></w:r></w:hyperlink>')))
    p = next(p for p in linked.paras if own_docx.para_text(p).startswith("Accountant who"))
    with pytest.raises(own_docx.EditError, match="link"):
        own_docx.set_text(p, "Accountant who closes the month early.")


def test_verify_catches_dropped_and_duplicated_paragraphs():
    t = own_docx.Template(simple_cv())
    mp = own_docx.propose(t)
    data = {"sections": own_docx.resume_sections(t, mp)}
    pl = own_docx.plan(t.fresh(), mp, data, {"track": None})
    broken = t.fresh()
    victim = next(p for p in broken.paras if own_docx.para_text(p) == "AAT Level 4")
    victim.getparent().remove(victim)
    with pytest.raises(CheckFailed, match="missing"):
        own_docx.verify(t, own_docx.Template(broken.save()), pl, [])
    doubled = t.fresh()
    import copy
    extra = next(p for p in doubled.paras if own_docx.para_text(p) == "PROFILE")
    extra.addnext(copy.deepcopy(extra))
    with pytest.raises(CheckFailed, match="twice"):
        own_docx.verify(t, own_docx.Template(doubled.save()), pl, [])


def test_spec_parts_the_template_cannot_carry_are_named():
    t = own_docx.Template(rows_cv())
    mp = own_docx.propose(t)
    errors = own_docx.spec_errors(t, mp, {"headline": "x", "skills": {"A": ["b"]}, "rewrite": {"nope": "x"},
                                          "section_order": ["nope"]})
    assert len(errors) == 4


def test_converter_choice_can_be_forced(monkeypatch, tmp_path):
    monkeypatch.setenv("JOBKIT_DOCX_CONVERTER", str(tmp_path / "missing-soffice"))
    assert docx_pdf.find() is None
    fake = tmp_path / "soffice"
    fake.write_text("", encoding="utf-8")
    monkeypatch.setenv("JOBKIT_DOCX_CONVERTER", str(fake))
    assert docx_pdf.find()["name"] == "libreoffice"


# ---------------------------------------------------------------- commands and the build

def _setup(ws, capsys):
    assert main(["own-template", "map", "--write-resume"]) == 0
    data = load_yaml(ws.resume)
    assert data["tracks"]["management"]["headline"]          # the persona's own; seeded only when empty
    assert main(["resume-check"]) in (0, 1)
    capsys.readouterr()
    return data


def test_setup_check_approve_and_build(persona, converter, capsys):
    ws = own_workspace(persona, simple_cv())
    assert main(["own-template", "status"]) == 0
    _setup(ws, capsys)
    assert main(["own-template", "outline"]) == 0
    assert "certifications_1" in capsys.readouterr().out
    assert main(["own-template", "check"]) == 0
    assert "PASS" in capsys.readouterr().out
    assert (ws.reports / "own_docx_preview" / "TomWhitfield_Resume.pdf").exists()
    row, folder = add(ws, country="GB")
    mp = load_yaml(ws.path / "own_docx_map.yaml")
    entry = mp["sections"][0]["entries"][0]["id"]
    write_spec(folder, {"track": "management", "rewrite": {f"{entry}_3": "Built a variance tracker in Excel for "
                                                                           "the depot managers"},
                        "hide": ["certifications_2"]})
    folder.changes.write_text(f"- {entry}_3: same fact, from resume.yaml\n", encoding="utf-8")
    assert main(["build", row["id"]]) == 2                  # not approved yet
    assert "approve" in capsys.readouterr().err
    assert main(["own-template", "approve"]) == 0
    assert main(["build", row["id"]]) == 0, capsys.readouterr()
    docx_out = folder.path / "TomWhitfield_Resume.docx"
    assert "Built a variance tracker in Excel for the depot managers" in texts(docx_out.read_bytes())
    assert "PASS" in folder.changes.read_text(encoding="utf-8")
    assert main(["setup-check", "--stage", "tracks"]) in (0, 1)
    assert "own template" not in capsys.readouterr().out

    # A changed template needs a new check and approval.
    (ws.uploads / "cv.docx").write_bytes(simple_cv(lambda d: d.add_paragraph("Driving licence", style="List Bullet")))
    assert main(["build", row["id"]]) == 2
    assert "changed since it was approved" in capsys.readouterr().err


def test_checks_cover_untouched_text_numbers_and_page_limit(persona, converter, capsys):
    ws = own_workspace(persona, simple_cv(lambda d: d.add_paragraph("SAP implementation lead", style="List Bullet")))
    _setup(ws, capsys)
    assert main(["own-template", "check"]) == 1             # a never-claim term in the untouched text
    assert "never-claim" in capsys.readouterr().out
    (ws.path / "own_docx_map.yaml").unlink()
    ws = own_workspace(persona, simple_cv())
    _setup(ws, capsys)
    assert main(["own-template", "approve"]) == 0
    row, folder = add(ws, country="GB")
    mp = load_yaml(ws.path / "own_docx_map.yaml")
    entry = mp["sections"][0]["entries"][0]["id"]
    write_spec(folder, {"track": "management", "rewrite": {f"{entry}_3": "Built a variance tracker used by 40 people"}})
    folder.changes.write_text(f"- {entry}_3: from resume.yaml\n", encoding="utf-8")
    assert main(["build", row["id"]]) == 1
    assert "40" in folder.changes.read_text(encoding="utf-8")
    converter["n"] = 8                                      # 21 lines: three pages until two trims
    write_spec(folder, {"track": "management", "trim_order": ["certifications", "skills", entry]})
    folder.changes.write_text("", encoding="utf-8")
    assert main(["build", row["id"]]) == 0
    changes = folder.changes.read_text(encoding="utf-8")
    assert re.search(r"Trimmed to fit: certifications, skills", changes)
    assert "CERTIFICATIONS" not in texts((folder.path / "TomWhitfield_Resume.docx").read_bytes())


def test_refused_template_points_to_the_other_two_options(persona, converter, capsys):
    ws = own_workspace(persona, patched(simple_cv(), lambda x: _after_paragraph(x, "Accountant who closes",
                                                                                 TEXT_BOX)))
    assert main(["own-template", "map"]) == 1
    out = capsys.readouterr().out
    assert "text box" in out and "tailored" in out and "fixed" in out
    assert not (ws.path / "own_docx_map.yaml").exists()


def test_without_a_converter_doctor_setup_and_build_say_what_to_do(persona, no_converter, capsys):
    ws = own_workspace(persona, simple_cv())
    assert main(["doctor"]) == 3
    assert "LibreOffice" in capsys.readouterr().out
    assert main(["own-template", "status"]) == 1
    _setup(ws, capsys)
    assert main(["own-template", "check"]) == 1
    assert "LibreOffice" in capsys.readouterr().out
    assert main(["own-template", "approve"]) == 3
    main(["setup-check", "--stage", "tracks"])
    assert "no PDF converter" in capsys.readouterr().out


def test_bad_spec_for_the_template_is_a_usage_error(persona, converter, capsys):
    ws = own_workspace(persona, rows_cv())
    _setup(ws, capsys)
    assert main(["own-template", "approve"]) == 0
    row, folder = add(ws, country="GB")
    write_spec(folder, {"track": "management", "skills": {"Systems": ["Excel"]}})
    assert main(["build", row["id"]]) == 2
    assert "no skills lines" in capsys.readouterr().out


def test_setup_offers_three_resume_options():
    from jobkit.commands import setup_cmds
    bank = setup_cmds.load_bank()
    question = next(q for stage in bank for q in stage["questions"] if q["id"] == "tracks.mode")
    assert question["options"] == ["tailored", "own_docx", "fixed"]
    own = next(q for stage in bank for q in stage["questions"] if q["id"] == "tracks.own_file")
    assert own["save"] == "config:documents.own_docx"


def test_the_users_own_style_is_not_blocked_but_new_style_hits_and_banned_terms_are():
    theirs = "Analyst – Acme. Built reports."
    rules = writing.load_rules()
    rules = {**rules, "hard": [{"id": "dash", "regex": re.compile("–"), "message": "", "kinds": ["resume"]}], "soft": []}
    assert writing.check_text(theirs, "resume", rules=rules, own_text=theirs)["ok"]
    assert not writing.check_text(theirs + " More – dashes.", "resume", rules=rules, own_text=theirs)["ok"]
    banned = writing.check_text(theirs, "resume", rules=rules, own_text=theirs, guard={"never_claim": ["Acme"]})
    assert not banned["ok"]
