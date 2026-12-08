"""Document rendering, build, writing checks, cv-text, resume-check, questions and dashboard."""

import json

import pytest

from jobkit import net, render_pdf, writing
from jobkit.cli import main
from jobkit.config import dump_yaml, load_yaml
from jobkit.jobfolder import add_job, folder_for
from jobkit.models import Job
from jobkit.tracker import Tracker

RULES = """
version: 1
soft_limit: 1
hidden_characters: true
hard:
  - {id: em_dash, pattern: "—", message: "em dash", kinds: [letter, answers, resume]}
  - {id: passion, pattern: "\\\\bpassionate about\\\\b", message: "cliche", kinds: [letter, answers]}
soft:
  - {id: ai_vocab, pattern: "\\\\b(leverage|robust|seamless)\\\\b", message: "AI word", kinds: [letter, answers, resume]}
"""

LETTER = ["I build Python services other teams rely on. At my current job I rebuilt the billing export, "
          "and the nightly run went from 90 minutes to 12.",
          "I share the on-call rota and wrote the runbooks for the two noisiest alerts.",
          "I would like to talk about what I would test first on your dispatch service."]


@pytest.fixture(autouse=True)
def rules(tmp_path, monkeypatch):
    path = tmp_path / "writing_rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    monkeypatch.setattr(writing, "RULES_PATH", path)
    return path


def add(ws, company="Example Widgets", title="Backend Developer", country="CA", url="https://example.org/jobs/1"):
    with Tracker(ws).edit() as editor:
        row = add_job(ws, editor, Job(company=company, title=title, url=url, country=country, location="Toronto",
                                      description="Build Python services. 2+ years of experience."))
    return row, folder_for(ws, Tracker(ws).get(row["id"]))


def set_config(ws, **changes):
    data = load_yaml(ws.config)
    for dotted, value in changes.items():
        node = data
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    dump_yaml(ws.config, data)


def write_spec(folder, spec):
    folder.spec.write_text(json.dumps(spec), encoding="utf-8")


@pytest.mark.parametrize("name, track", [("developer", "backend"), ("nurse", "acute"), ("accountant", "management")])
def test_each_persona_builds_clean_documents(persona, name, track):
    ws = persona(name)
    row, folder = add(ws, company="Example Widgets Ltd", title="Analyst")
    spec = {"track": track, "letter": {"paragraphs": LETTER}}
    if name == "nurse":
        spec["statement"] = {"title": "Selection criteria", "sections": [
            {"criterion": "Acute care experience", "response": "I care for 5 to 6 patients a shift on a medical ward."},
            {"criterion": "Teaching", "response": "I precept graduate nurses.\n\nI helped trial a falls huddle."}]}
    write_spec(folder, spec)
    assert main(["build", row["id"]]) == 0
    from jobkit.config import load_config
    config = load_config(ws)
    names = folder.doc_names(config, "Example Widgets Ltd")
    for key in ("resume_pdf", "resume_docx", "letter_pdf", "letter_docx"):
        assert (folder.path / names[key]).exists(), key
    resume_text = writing.flat(writing.read_text(folder.path / names["resume_pdf"]))
    assert config.full_name in resume_text and config.get("person.email") in resume_text
    assert writing.pdf_pages(folder.path / names["resume_pdf"]) <= config.get("documents.max_pages")["resume"]
    assert writing.pdf_pages(folder.path / names["letter_pdf"]) == 1
    assert "Experience".upper() in resume_text.upper()
    assert config.full_name in writing.read_text(folder.path / names["resume_docx"])
    if name == "nurse":
        assert (folder.path / names["statement_pdf"]).exists()
        assert "TEACHING" in writing.read_text(folder.path / names["statement_pdf"])
    assert "Result: PASS" in folder.changes.read_text(encoding="utf-8")


def test_letter_paper_follows_config(persona):
    ws = persona("developer")  # Letter paper
    row, folder = add(ws)
    write_spec(folder, {"track": "backend"})
    assert main(["build", row["id"]]) == 0
    from pypdf import PdfReader
    box = PdfReader(str(folder.path / "SamRivera_Resume.pdf")).pages[0].mediabox
    assert round(float(box.width)) == 612 and round(float(box.height)) == 792


def test_trim_order_hides_items_until_the_page_limit(persona):
    ws = persona("developer")
    data = load_yaml(ws.resume)
    long = "Worked through a long list of detailed tasks with careful notes on each one " * 4
    data["sections"].append({"id": "extra", "title": "Projects", "type": "entries", "entries": [
        {"id": f"p{i}", "title": f"Project {i}", "org": "Northwind Data", "start": "2022-01", "end": "2022-06",
         "bullets": [{"id": f"p{i}_{j}", "text": long} for j in range(4)]} for i in range(8)]})
    dump_yaml(ws.resume, data)
    set_config(ws, **{"documents.max_pages": {"resume": 1, "letter": 1, "statement": 3}})
    row, folder = add(ws)
    write_spec(folder, {"track": "backend", "trim_order": [f"p{i}" for i in range(7, -1, -1)]})
    assert main(["build", row["id"]]) == 0
    assert writing.pdf_pages(folder.path / "SamRivera_Resume.pdf") == 1
    assert "Trimmed to fit: p7" in folder.changes.read_text(encoding="utf-8")

    write_spec(folder, {"track": "backend", "trim_order": []})
    assert main(["build", row["id"]]) == 1   # cannot fit, says so


def test_unknown_spec_ids_are_a_usage_error(persona):
    ws = persona("developer")
    row, folder = add(ws)
    write_spec(folder, {"track": "backend", "hide": ["no_such_id"], "bullet_order": {"maplestack": ["nw_etl"]}})
    assert main(["build", row["id"]]) == 2
    write_spec(folder, {"track": "nope"})
    assert main(["build", row["id"]]) == 2


def test_claim_checks_do_not_pass_on_rerun_by_reading_their_own_output(persona):
    ws = persona("developer")
    row, folder = add(ws)
    write_spec(folder, {"track": "backend", "rewrite": {"ms_api": "Shipped REST endpoints for three internal teams."}})
    folder.changes.write_text("# Changes\n\nReworded the API bullet.\n", encoding="utf-8")
    assert main(["build", row["id"]]) == 1
    first = folder.changes.read_text(encoding="utf-8")
    assert "ms_api" in first and "has no claim source" in first  # the build block now names the id...
    assert main(["build", row["id"]]) == 1                       # ...and the rerun still fails
    assert first.count("<!-- jk build: start") == 1
    assert folder.changes.read_text(encoding="utf-8").count("<!-- jk build: start") == 1
    assert folder.changes.read_text(encoding="utf-8").startswith("# Changes\n\nReworded the API bullet.")

    folder.changes.write_text("# Changes\n\n- ms_api: same facts as resume.yaml ms_api\n", encoding="utf-8")
    assert main(["build", row["id"]]) == 0


def test_skill_chips_need_a_source_and_not_their_own_build_output(persona):
    ws = persona("developer")
    row, folder = add(ws)
    with open(ws.facts, "a", encoding="utf-8") as handle:
        handle.write("- [resume] Kafka, basic, 1 year (2026-01-10)\n")
    write_spec(folder, {"track": "backend", "skills": {"Languages": ["Python", "Kafka"]}})
    assert main(["build", row["id"]]) == 1
    assert main(["build", row["id"]]) == 1
    folder.changes.write_text("Kafka: facts.md skills line\n", encoding="utf-8")
    assert main(["build", row["id"]]) == 0
    write_spec(folder, {"track": "backend", "skills": {"Languages": ["Python", "Rust"]}})
    assert main(["build", row["id"]]) == 1  # not in resume.yaml or facts.md at all


def test_rewrite_cannot_upgrade_a_number(persona):
    ws = persona("developer")
    row, folder = add(ws)
    write_spec(folder, {"track": "backend",
                        "rewrite": {"ms_billing": "Rebuilt the billing export, cutting the nightly run from 90 minutes to 5."}})
    folder.changes.write_text("ms_billing: resume.yaml\n", encoding="utf-8")
    assert main(["build", row["id"]]) == 1
    assert "adds numbers" in folder.changes.read_text(encoding="utf-8")


def test_letter_for_the_wrong_company_and_ai_tells_fail(persona):
    ws = persona("developer")
    row, folder = add(ws)
    write_spec(folder, {"track": "backend", "letter": {"company": "Other Firm", "paragraphs": LETTER}})
    assert main(["build", row["id"]]) == 1
    write_spec(folder, {"track": "backend", "letter": {"paragraphs": ["I am passionate about APIs — truly."]}})
    assert main(["build", row["id"]]) == 1
    changes = folder.changes.read_text(encoding="utf-8")
    assert "em_dash" in changes and "passion" in changes


def test_fixed_resume_is_copied_unchanged(persona):
    ws = persona("accountant")
    from jobkit.config import Config, load_config
    original = render_pdf.resume_pdf({"name": "Tom Whitfield", "contact": ["tom.whitfield@example.com"],
                                      "headline": "", "summary": [], "sections": []}, "A4",
                                     render_pdf.pick_fonts("Tom"))
    (ws.uploads / "my-cv.pdf").write_bytes(original)
    set_config(ws, **{"documents.resume": "fixed", "documents.fixed_resume": "uploads/my-cv.pdf"})
    assert isinstance(load_config(ws), Config)
    row, folder = add(ws, country="GB")
    assert main(["build", row["id"]]) == 0
    assert (folder.path / "TomWhitfield_Resume.pdf").read_bytes() == original


def test_text_the_base_font_cannot_show_needs_a_font(persona, monkeypatch):
    ws = persona("developer")
    set_config(ws, **{"person.first_name": "Łukasz", "person.last_name": "Żółć"})
    row, folder = add(ws)
    write_spec(folder, {"track": "backend"})
    monkeypatch.setattr(render_pdf, "SYSTEM_FONTS", [])
    assert main(["build", row["id"]]) == 2
    set_config(ws, **{"documents.font_path": "fonts/missing.ttf"})
    assert main(["build", row["id"]]) == 2


def test_check_writing_pack_guard_and_hidden_characters(persona, tmp_path, capsys):
    ws = persona("developer")  # never_claim: Kubernetes administration certification
    clean = tmp_path / "letter.txt"
    clean.write_text("I rebuilt the billing export.", encoding="utf-8")
    assert main(["check-writing", str(clean)]) == 0
    bad = tmp_path / "bad.txt"
    for body in ("I hold a KUBERNETES  administration\ncertification.", "Plain text​ here.",
                 "We leverage robust and seamless tools.", "One line — with a dash."):
        bad.write_text(body, encoding="utf-8")
        assert main(["check-writing", str(bad)]) == 1, body
    bad.write_text("I studied Kubernetes administration certifications.", encoding="utf-8")
    assert main(["check-writing", str(bad)]) == 0   # whole phrase only


def test_answers_check_ignores_the_employers_question_text(persona, tmp_path):
    persona("developer")
    draft = tmp_path / "answers_draft.md"
    draft.write_text("## Q: Are you passionate about logistics?\nLimit: 500 characters\n\nI like routing problems.\n",
                     encoding="utf-8")
    assert main(["check-writing", str(draft)]) == 0


def test_missing_pack_still_checks_guard_terms(persona, tmp_path, monkeypatch):
    persona("developer")
    monkeypatch.setattr(writing, "RULES_PATH", tmp_path / "absent.yaml")
    text = tmp_path / "x.txt"
    text.write_text("Kubernetes administration certification", encoding="utf-8")
    assert main(["check-writing", str(text)]) == 1
    text.write_text("Fine — the pack is missing so dashes pass.", encoding="utf-8")
    assert main(["check-writing", str(text)]) == 0


def test_cv_text(ws, tmp_path):
    md = tmp_path / "cv.md"
    md.write_text("Alex Example\nAnalyst", encoding="utf-8")
    assert main(["cv-text", str(md)]) == 0
    from reportlab.pdfgen import canvas
    scan = tmp_path / "scan.pdf"
    c = canvas.Canvas(str(scan))
    c.rect(10, 10, 100, 100)
    c.save()
    assert main(["cv-text", str(scan)]) == 4
    assert main(["cv-text", str(tmp_path / "nope.pdf")]) == 2


def test_resume_check_flags_numbers_and_employers_not_in_sources(persona):
    ws = persona("developer")
    assert main(["resume-check"]) == 0
    data = load_yaml(ws.resume)
    data["sections"][0]["entries"][0]["bullets"][0]["text"] = "Cut the nightly run by 75%."
    data["sections"][0]["entries"][1]["org"] = "Invented Corp"
    dump_yaml(ws.resume, data)
    assert main(["resume-check"]) == 1


def _fake(responses):
    def request(url, **kwargs):
        for key, body in responses.items():
            if key in url:
                return body.encode() if isinstance(body, str) else json.dumps(body).encode()
        from jobkit.errors import SourceError
        raise SourceError(f"HTTP 404 for {url}", status=404)
    return request


def test_questions_greenhouse_writes_form_questions(persona, monkeypatch):
    ws = persona("developer")
    row, folder = add(ws, url="https://job-boards.greenhouse.io/examplewidgets/jobs/4012345")
    monkeypatch.setattr(net, "request", _fake({"boards-api.greenhouse.io/v1/boards/examplewidgets/jobs/4012345": {
        "title": "Backend Developer",
        "questions": [
            {"label": "First Name", "required": True, "fields": [{"name": "first_name", "type": "input_text"}]},
            {"label": "Resume/CV", "required": True, "fields": [{"type": "input_file"}, {"type": "textarea"}]},
            {"label": "Do you need sponsorship?", "required": True,
             "fields": [{"type": "multi_value_single_select", "values": [{"label": "Yes"}, {"label": "No"}]}]}],
        "demographic_questions": {"questions": [{"label": "Gender", "required": False,
                                                 "fields": [{"type": "multi_value_single_select",
                                                             "values": [{"label": "Decline to self-identify"}]}]}]}}}))
    assert main(["questions", row["id"]]) == 0
    saved = json.loads(folder.form_questions.read_text(encoding="utf-8"))
    assert saved["ats"] == "greenhouse"
    types = {q["label"]: q["type"] for q in saved["questions"]}
    assert types == {"First Name": "text", "Resume/CV": "file", "Do you need sponsorship?": "select", "Gender": "select"}


def test_questions_ashby_and_lever(ws, monkeypatch, capsys):
    monkeypatch.setattr(net, "request", _fake({
        "jobs.ashbyhq.com/api/non-user-graphql": {"data": {"jobPosting": {"title": "Analyst", "applicationForm": {
            "sections": [{"fieldEntries": [
                {"isRequired": True, "field": {"title": "Name", "type": "String"}},
                {"isRequired": False, "field": {"title": "Why us?", "type": "LongText"}},
                {"isRequired": True, "field": {"title": "Authorised?", "type": "Boolean"}}]}]}}}},
        "jobs.lever.co/acme/": '<ul><li class="application-question"><div class="application-label">'
                               '<div class="text">Why this team?<span class="required">✱</span></div></div>'
                               '<textarea name="cards[0]"></textarea></li></ul>'}))
    uid = "0a1b2c3d-1111-2222-3333-444455556666"
    assert main(["questions", f"https://jobs.ashbyhq.com/acme/{uid}", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert [q["type"] for q in out["questions"]] == ["text", "textarea", "boolean"]
    assert main(["questions", f"https://jobs.lever.co/acme/{uid}", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["questions"] == [{"label": "Why this team?", "type": "textarea", "required": True, "options": [],
                                 "max_length": None}]
    assert main(["questions", "https://careers.example.org/apply/1"]) == 4


def test_dashboard_escapes_job_strings(ws):
    with Tracker(ws).edit() as editor:
        editor.add(company="<script>alert(1)</script>", role="Dev <img src=x onerror=alert(2)>", status="applied",
                   applied="2026-01-05", apply_url="javascript:alert(3)", source="link")
        editor.add(company="Fine Co", role="Analyst", apply_url="https://example.org/j/1")
    assert main(["dashboard"]) == 0
    page = (ws.reports / "dashboard.html").read_text(encoding="utf-8")
    assert "<script" not in page and "<img" not in page and "javascript:" not in page
    assert "&lt;script&gt;" in page and 'href="https://example.org/j/1"' in page


def test_doctor(persona, capsys):
    persona("nurse")
    assert main(["doctor"]) == 0
    assert "claude --chrome" in capsys.readouterr().out
