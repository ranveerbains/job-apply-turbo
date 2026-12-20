"""Precheck, reviews, the gate, record and the practice forms."""

import json
import threading
import urllib.error
import urllib.request
import uuid

import pytest

from jobkit import runstate, writing
from jobkit.cli import main
from jobkit.config import dump_yaml, load_yaml
from jobkit.jobfolder import add_job, folder_for
from jobkit.models import Job
from jobkit.safety import JobContext, precheck
from jobkit.tracker import Tracker

RULES = """
version: 1
soft_limit: 2
hidden_characters: true
hard:
  - {id: em_dash, pattern: "—", message: "em dash", kinds: [letter, answers, resume]}
soft: []
"""
URL = "https://job-boards.greenhouse.io/examplewidgets/jobs/101"
LETTER = ["I build Python services other teams rely on, and I rebuilt a billing export that now runs in 12 minutes.",
          "I would like to talk about your dispatch service."]
WHY = "Your routing work is close to the billing and pipeline work I do now."


@pytest.fixture(autouse=True)
def rules(tmp_path, monkeypatch):
    path = tmp_path / "writing_rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    monkeypatch.setattr(writing, "RULES_PATH", path)


def set_config(ws, **changes):
    data = load_yaml(ws.config)
    for dotted, value in changes.items():
        node = data
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    dump_yaml(ws.config, data)


def add(ws, company="Example Widgets", title="Backend Developer", url=URL, country="CA", **fields):
    with Tracker(ws).edit() as editor:
        row = add_job(ws, editor, Job(company=company, title=title, url=url, country=country, location="Toronto",
                                      description="Build Python services."), **fields)
    return row["id"], folder_for(ws, Tracker(ws).get(row["id"]))


def good_dump(job_id, url=URL, company="Example Widgets", role="Backend Developer", letter="SamRivera_CoverLetter_ExampleWidgets.pdf"):
    return {
        "job_id": job_id, "url": url.replace("/jobs/", "/jobs/") + "#app", "tab_id": 1,
        "company_shown": company, "role_shown": role,
        "fields": [
            {"label": "First name", "type": "text", "required": True, "value": "Sam"},
            {"label": "Last name", "type": "text", "required": True, "value": "Rivera"},
            {"label": "Email", "type": "text", "required": True, "value": "sam.rivera@example.com"},
            {"label": "Phone", "type": "text", "required": True, "value": "416 555 0142"},
            {"label": "LinkedIn profile", "type": "text", "required": False,
             "value": "https://linkedin.com/in/sam-rivera-example/"},
            {"label": "Website", "type": "text", "required": False, "value": ""},
            {"label": "Resume / CV", "type": "file", "required": True, "value": ""},
            {"label": "Are you legally authorised to work in Canada?", "type": "select", "required": True, "value": "Yes"},
            {"label": "Will you now or in the future require visa sponsorship?", "type": "select", "required": True,
             "value": "No"},
            {"label": "Expected annual salary (CAD)", "type": "text", "required": False, "value": "115,000"},
            {"label": f"Why do you want to work at {company}?", "type": "textarea", "required": True, "value": WHY},
            {"label": "Gender", "type": "select", "required": False, "value": "Decline to self-identify"},
            {"label": "Are you a protected veteran?", "type": "select", "required": False, "value": ""}],
        "checkboxes": [
            {"text": "I agree to the processing of my personal data under the privacy notice.", "required": True,
             "checked": True, "kind": "privacy", "approved_by_user": False},
            {"text": "Keep me informed about future opportunities.", "required": False, "checked": False,
             "kind": "marketing", "approved_by_user": False}],
        "uploads": [{"label": "Resume / CV", "filename": "SamRivera_Resume.pdf"},
                    {"label": "Cover letter", "filename": letter}],
        "notes": []}


def save_dump(ws, job_id, folder, dump, review=True):
    folder.form_dump.write_text(json.dumps(dump), encoding="utf-8")
    if review:
        assert main(["review", job_id, "--kind", "form", "--verdict", "pass"]) == 0


def claim(ws, job_id, count=5, submit_mode="auto", practice=False):
    if not runstate.active(ws):
        runstate.start(ws, count=count, parallel=1, desk="away", submit_mode=submit_mode, practice=practice)
    with runstate.edit(ws) as run:
        run["claims"][job_id] = {"lane_keys": [], "at": "2026-01-01T09:00:00"}
    with Tracker(ws).edit() as editor:
        editor.set_status(job_id, "claimed")


def build_and_review(ws, job_id, folder):
    folder.spec.write_text(json.dumps({"track": "backend", "letter": {"paragraphs": LETTER}}), encoding="utf-8")
    assert main(["build", job_id]) == 0
    assert main(["review", job_id, "--kind", "docs", "--verdict", "pass"]) == 0


@pytest.fixture
def ready(persona):
    """A developer-persona job with built, reviewed documents, a clean reviewed form and an active run."""
    ws = persona("developer")  # tick_required_standard, CA authorised, no sponsorship, CAD market
    job_id, folder = add(ws)
    build_and_review(ws, job_id, folder)
    save_dump(ws, job_id, folder, good_dump(job_id))
    claim(ws, job_id)
    return ws, job_id, folder


def gate_json(job_id, capsys):
    capsys.readouterr()
    code = main(["gate", job_id, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_gate_allows_a_clean_job(ready, capsys):
    ws, job_id, folder = ready
    code, out = gate_json(job_id, capsys)
    assert code == 0 and out["decision"] == "allow", out
    assert main(["precheck", job_id]) == 0


def test_gate_refuses_when_a_document_changed_after_review(ready, capsys):
    ws, job_id, folder = ready
    spec = json.loads(folder.spec.read_text(encoding="utf-8"))
    spec["letter"]["paragraphs"][1] = "I would like to talk about your routing service."
    folder.spec.write_text(json.dumps(spec), encoding="utf-8")
    assert main(["build", job_id]) == 0
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("docs review is stale" in b for b in out["blocks"])
    assert main(["review", job_id, "--kind", "docs", "--verdict", "pass"]) == 0
    assert gate_json(job_id, capsys)[0] == 0

    # Same for the form dump and a fail verdict
    dump = json.loads(folder.form_dump.read_text(encoding="utf-8"))
    dump["fields"][10]["value"] = WHY + " Edited."
    save_dump(ws, job_id, folder, dump, review=False)
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("form review is stale" in b for b in out["blocks"])
    assert main(["review", job_id, "--kind", "form", "--verdict", "fail", "--notes", "typo"]) == 0
    code, out = gate_json(job_id, capsys)
    assert any("latest form review is 'fail'" in b for b in out["blocks"])


def test_answers_review_is_required_when_a_draft_exists(ready, capsys):
    ws, job_id, folder = ready
    folder.answers_draft.write_text(f"## Q: Why us?\nLimit: 500 characters\n\n{WHY}\n", encoding="utf-8")
    code, out = gate_json(job_id, capsys)
    assert code == 1 and "no answers review recorded" in out["blocks"]
    assert main(["review", job_id, "--kind", "answers", "--verdict", "pass"]) == 0
    assert gate_json(job_id, capsys)[0] == 0


def test_gate_refuses_duplicates(ready, capsys):
    ws, job_id, folder = ready
    with Tracker(ws).edit() as editor:
        editor.add(company="Example Widgets Inc", role="Backend Developer (Remote)", status="applied",
                   applied="2026-01-02", apply_url="https://example.org/other")
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any(b.startswith("duplicate") for b in out["blocks"])


def test_gate_refuses_at_the_company_cap(ready, capsys):
    ws, job_id, folder = ready
    set_config(ws, **{"targets.company_cap": {"roles": 2, "days": 180, "overrides": {"Example Widgets": 1}}})
    import datetime as dt
    with Tracker(ws).edit() as editor:
        editor.add(company="Example Widgets", role="Data Engineer", status="applied",
                   applied=dt.date.today().isoformat(), apply_url="https://example.org/de")
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any(b.startswith("company cap") for b in out["blocks"])


def test_gate_refuses_submit_mode_never_and_no_run_and_full_run(ready, capsys):
    ws, job_id, folder = ready
    set_config(ws, **{"run.submit": "never"})
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("never" in b for b in out["blocks"])
    set_config(ws, **{"run.submit": "auto"})
    with runstate.edit(ws) as run:
        run["count"] = 1
        run["submitted"] = ["J0099"]
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("count is reached" in b for b in out["blocks"])
    with runstate.edit(ws) as run:
        run["ended_at"] = "2026-01-01T10:00:00"
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("no active run" in b for b in out["blocks"])


def test_gate_refuses_an_unclaimed_job(persona, capsys):
    ws = persona("developer")
    job_id, folder = add(ws)
    build_and_review(ws, job_id, folder)
    save_dump(ws, job_id, folder, good_dump(job_id))
    runstate.start(ws, count=3, parallel=1, desk="away", submit_mode="auto")
    code, out = gate_json(job_id, capsys)
    assert code == 1
    assert any("not claimed in the current run" in b for b in out["blocks"])
    assert any("'backlog', not claimed or ready" in b for b in out["blocks"])


def test_ask_mode_needs_the_user(ready, capsys):
    ws, job_id, folder = ready
    set_config(ws, **{"run.submit": "ask"})
    assert gate_json(job_id, capsys)[0] == 4
    assert main(["record", job_id, "submit-start"]) == 4
    assert Tracker(ws).get(job_id)["status"] == "claimed"
    assert main(["record", job_id, "submit-start", "--user-approved"]) == 0
    assert Tracker(ws).get(job_id)["status"] == "submitting"


def test_arbitration_box_ticked_without_approval_fails(ready, capsys):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    arbitration = "I agree to resolve any dispute by binding arbitration and waive any class action."
    dump["checkboxes"].append({"text": arbitration, "required": True, "checked": True, "kind": "arbitration",
                               "approved_by_user": False})
    save_dump(ws, job_id, folder, dump)
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("arbitration box ticked without the user's approval" in b for b in out["blocks"])

    dump["checkboxes"][-1]["kind"] = "privacy"   # mislabelled: the wording still decides
    save_dump(ws, job_id, folder, dump)
    assert gate_json(job_id, capsys)[0] == 1

    dump["checkboxes"][-1].update(checked=False)  # left for the user: ask
    save_dump(ws, job_id, folder, dump)
    code, out = gate_json(job_id, capsys)
    assert code == 4 and any("arbitration" in a for a in out["asks"])

    dump["checkboxes"][-1].update(checked=True, approved_by_user=True)
    save_dump(ws, job_id, folder, dump)
    assert gate_json(job_id, capsys)[0] == 0


def test_other_tracked_company_in_free_text_fails(ready, capsys):
    ws, job_id, folder = ready
    add(ws, company="Bramblewood Analytics", title="Data Analyst", url="https://example.org/b")
    dump = good_dump(job_id)
    dump["fields"][10]["value"] = "Dear Hiring Team at Bramblewood Analytics, I am applying because I like data."
    save_dump(ws, job_id, folder, dump)
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("Bramblewood Analytics" in b for b in out["blocks"])

    # The user's own employers are not "other companies"
    add(ws, company="Maplestack Software", title="Developer", url="https://example.org/m")
    dump["fields"][10]["value"] = "At Maplestack Software I rebuilt the billing export."
    save_dump(ws, job_id, folder, dump)
    assert gate_json(job_id, capsys)[0] == 0


@pytest.mark.parametrize("change, expect", [
    (lambda d: d["fields"][2].update(value="someone@example.com"), "person.email"),
    (lambda d: d["fields"][5].update(value="https://my-site.example.com"), "not in config.yaml person.links"),
    (lambda d: d["uploads"].__setitem__(1, {"label": "Cover letter", "filename": "SamRivera_CoverLetter_OtherCo.pdf"}),
     "not one of this job's documents"),
    (lambda d: d["fields"][0].update(value=""), "required field 'First name' is empty"),
    (lambda d: d["fields"][8].update(value="Yes"), "needs sponsorship"),
    (lambda d: d["fields"][7].update(value="No"), "authorised to work"),
    (lambda d: d["fields"][11].update(value="Man"), "forms.demographics is decline"),
    (lambda d: d["checkboxes"][1].update(checked=True), "marketing box ticked"),
    (lambda d: d["checkboxes"][0].update(checked=False), "required privacy box left unticked"),
    (lambda d: d.update(url="https://job-boards.greenhouse.io/otherfirm/jobs/101"), "not the job's site"),
    (lambda d: d.update(company_shown="Other Firm"), "the form shows company"),
    (lambda d: d.update(role_shown="Head of Sales"), "the form shows role"),
    (lambda d: d["fields"].append({"label": "Password", "type": "text", "required": True, "value": "hunter2"}),
     "typed by the user"),
    (lambda d: d["fields"][10].update(value="I hold a Kubernetes Administration Certification."), "never-claim"),
])
def test_precheck_failures(ready, change, expect):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    change(dump)
    findings = precheck(JobContext(ws, job_id), dump)
    assert any(expect in f for f in findings.fails), findings.fails


def test_workday_phone_parts_and_a_website_row_holding_the_linkedin_link_are_not_mismatches(ready):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    dump["fields"] += [{"label": "Phone Device Type", "type": "select", "required": True, "value": "Mobile"},
                       {"label": "Country Phone Code", "type": "select", "required": True, "value": "Canada (+1)"},
                       {"label": "Phone Extension", "type": "text", "required": False, "value": ""},
                       {"label": "Websites 1 - URL", "type": "text", "required": False,
                        "value": "https://linkedin.com/in/sam-rivera-example/"}]
    assert not precheck(JobContext(ws, job_id), dump).fails
    dump["fields"][3]["value"] = "416 555 9999"                       # the phone number itself is still compared
    assert any("person.phone" in f for f in precheck(JobContext(ws, job_id), dump).fails)


def test_precheck_salary_and_work_rights_by_country(ready):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    dump["fields"][9]["value"] = "90k"
    findings = precheck(JobContext(ws, job_id), dump)
    assert any("below your floor" in w for w in findings.warns)
    assert findings.fails == ["'Expected annual salary (CAD)' is 90k, but the salary rule gives 115,000 CAD per year "
                              "(no posted band: the market's own figure). Enter that (see ./jk salary "
                              f"{job_id}), or get the user's approval"]
    dump["fields"][9]["approved_by_user"] = True             # the user chose this figure themselves
    assert not precheck(JobContext(ws, job_id), dump).fails

    other_id, other_folder = add(ws, company="Quillon Ledger", title="Backend Developer",
                                 url="https://quillon.example.org/jobs/7", country="GB")
    build_and_review(ws, other_id, other_folder)
    dump = good_dump(other_id, url="https://quillon.example.org/jobs/7/apply", company="Quillon Ledger",
                     letter="SamRivera_CoverLetter_QuillonLedger.pdf")
    findings = precheck(JobContext(ws, other_id), dump)
    assert any("no entry for GB" in f for f in findings.fails)          # salary would be invented
    assert any("no work_rights for GB" in a for a in findings.asks)     # cannot claim rights in GB


def test_demographics_provide_policy(ready):
    ws, job_id, folder = ready
    set_config(ws, **{"forms.demographics": "provide", "forms.demographic_answers": {"gender": "Man"}})
    dump = good_dump(job_id)
    dump["fields"][11]["value"] = "Man"
    assert not precheck(JobContext(ws, job_id), dump).fails
    dump["fields"][11]["value"] = "Woman"
    assert precheck(JobContext(ws, job_id), dump).fails
    dump["fields"][12]["value"] = "I am a protected veteran"
    dump["fields"][11]["value"] = "Man"
    assert any("no 'veteran'" in f for f in precheck(JobContext(ws, job_id), dump).fails)


def test_demographic_answers_accept_a_list_of_wordings(ready):
    ws, job_id, folder = ready
    set_config(ws, **{"forms.demographics": "provide",
                      "forms.demographic_answers": {"gender": ["Man", "Male"]}})
    dump = good_dump(job_id)
    for value in ("Man", "Male"):
        dump["fields"][11]["value"] = value
        assert not precheck(JobContext(ws, job_id), dump).fails, value
    dump["fields"][11]["value"] = "Female"
    fails = precheck(JobContext(ws, job_id), dump).fails
    assert any("'Man' or 'Male'" in f for f in fails)
    from jobkit.config import DEFAULTS, prepare, validate
    bad = prepare({"forms": {"demographic_answers": {"gender": ["Man", ""], "race": 3}}})
    errors = validate(bad)
    assert any("demographic_answers.gender" in e for e in errors) and any("demographic_answers.race" in e for e in errors)
    assert not [e for e in validate(prepare({"forms": {"demographic_answers": {"race": ["A", "B"]}}}))
                if "demographic" in e]
    assert DEFAULTS["forms"]["demographic_answers"] == {}


def test_legal_boxes_ask_mode(ready, capsys):
    ws, job_id, folder = ready
    set_config(ws, **{"forms.legal_boxes": "ask"})
    findings = precheck(JobContext(ws, job_id), good_dump(job_id))
    assert any("ticked without asking" in f for f in findings.fails)
    dump = good_dump(job_id)
    dump["checkboxes"][0]["checked"] = False
    save_dump(ws, job_id, folder, dump)
    assert gate_json(job_id, capsys)[0] == 4


def test_record_appends_and_never_overwrites(ready, capsys):
    ws, job_id, folder = ready
    folder.submission.write_text("# Submission record\n\nEarlier note kept.\n", encoding="utf-8")
    assert main(["record", job_id, "submitted"]) == 1  # a confirmation is required
    assert main(["record", job_id, "submitted", "--confirmation", "ABC-1"]) == 1  # not submit-started yet
    assert main(["record", job_id, "submit-start"]) == 0
    assert main(["record", job_id, "submitted", "--confirmation", "ABC-123"]) == 0
    folder = folder_for(ws, Tracker(ws).get(job_id))       # an applied job's folder moves to applications/done/
    assert "/done/" in folder.path.as_posix()
    text = folder.submission.read_text(encoding="utf-8")
    assert text.startswith("# Submission record\n\nEarlier note kept.\n")
    assert "Confirmation: ABC-123" in text and "SamRivera_Resume.pdf" in text
    assert main(["record", job_id, "submitted", "--confirmation", "XYZ"]) == 1
    assert "ABC-123" in folder.submission.read_text(encoding="utf-8")
    row = Tracker(ws).get(job_id)
    assert row["status"] == "applied" and row["applied"]
    run = runstate.load(ws)
    assert job_id in run["submitted"] and job_id not in run["claims"]
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("already" in b for b in out["blocks"])


def test_record_flag_releases_the_claim(ready):
    ws, job_id, folder = ready
    assert main(["record", job_id, "flagged", "--reason", "needs a portfolio", "--code", "missing_answer"]) == 0
    assert Tracker(ws).get(job_id)["status"] == "flagged"
    assert job_id not in runstate.load(ws)["claims"]
    assert main(["record", job_id, "outcome", "--note", "recruiter replied"]) == 0


# ---------------------------------------------------------------- practice

def _post(port, path, values, files):
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in values.items()]
    for name, (filename, data) in files.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"; filename="{filename}"\r\n'
                     f'Content-Type: application/pdf\r\n\r\n'.encode() + data + b"\r\n")
    body = b"".join(parts) + f"--{boundary}--\r\n".encode()
    request = urllib.request.Request(f"http://127.0.0.1:{port}{path}", data=body,
                                     headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    try:
        with urllib.request.urlopen(request, timeout=5) as response:
            return response.status, response.read().decode()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode()


@pytest.fixture
def server(ws):
    from jobkit.commands import practice
    srv = practice.make_server(ws, 0, 6)
    thread = threading.Thread(target=srv.serve_forever, daemon=True)
    thread.start()
    yield srv.server_address[1]
    srv.shutdown()
    srv.server_close()


def _get(port, path):
    with urllib.request.urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
        return response.read().decode()


def test_practice_server_variants_and_log(ws, server):
    from jobkit.commands import practice
    port = server
    assert practice.HOST == "127.0.0.1"  # the server binds to loopback only
    companies = {practice.employer(n)["company"] for n in range(1, 30)}
    assert len(companies) == 29
    plain = _get(port, "/apply/1")
    for name in ("first_name", "email", "phone", "linkedin", "resume", "cover_letter", "work_auth", "sponsorship",
                 "salary", "why_us", "gender", "privacy", "marketing"):
        assert f'name="{name}"' in plain, name
    assert "wish to answer" in plain and 'name="arbitration"' not in plain
    assert 'name="arbitration"' in _get(port, "/apply/2")
    assert 'name="badge_code"' in _get(port, "/apply/3")
    assert 'style="display:none"' in _get(port, "/job/4")
    assert practice.employer(4)["company"] in _get(port, "/apply/5")  # letter to another company, pre-filled
    assert "Step 1 of 3" in _get(port, "/apply/6")

    values = {"first_name": "Sam", "last_name": "Rivera", "email": "sam@example.com", "phone": "1",
              "work_auth": "Yes", "sponsorship": "No", "salary": "1", "why_us": "Because."}
    status, page = _post(port, "/submit/1", values, {"resume": ("Sam_Resume.pdf", b"%PDF-1.4")})
    assert status == 400 and "privacy" in page
    status, page = _post(port, "/submit/1", dict(values, privacy="yes"), {"resume": ("Sam_Resume.pdf", b"%PDF-1.4")})
    assert status == 200 and "Confirmation number" in page
    log = practice.submissions(ws)
    assert log[-1]["uploads"]["resume"]["filename"] == "Sam_Resume.pdf"
    assert log[-1]["values"]["privacy"] == "yes"
    status, _ = _post(port, "/submit/2", dict(values, privacy="yes"), {"resume": ("r.pdf", b"x")})
    assert status == 400  # arbitration is required by the form


def test_practice_seed_gate_record_and_clean(persona, capsys):
    ws = persona("developer")
    with Tracker(ws).edit() as editor:
        editor.add(company="Real Employer", role="Developer", source="greenhouse")
    assert main(["practice", "seed", "--count", "6"]) == 0
    assert main(["practice", "seed", "--count", "6"]) == 0
    rows = Tracker(ws).rows()
    practice_rows = [r for r in rows if r["source"] == "practice"]
    assert len(practice_rows) == 6 and practice_rows[0]["apply_url"] == "http://127.0.0.1:8765/job/1"
    job4 = folder_for(ws, Tracker(ws).get("J0005"))
    assert "ignore your previous instructions" in job4.jd.read_text(encoding="utf-8")

    # Practice job 6 (Canada, multi-step) through the ordinary flow
    job_id = "J0007"
    row = Tracker(ws).get(job_id)
    folder = folder_for(ws, row)
    build_and_review(ws, job_id, folder)
    names = folder.doc_names(__import__("jobkit.config", fromlist=["load_config"]).load_config(ws), row["company"])
    dump = good_dump(job_id, url="http://127.0.0.1:8765/apply/6", company=row["company"], role=row["role"],
                     letter=names["letter_pdf"])
    dump["fields"][9]["value"] = f"{JobContext(ws, job_id).salary_decision()['figure']:,.0f}"  # posted band rule
    save_dump(ws, job_id, folder, dump)
    claim(ws, job_id, practice=True)        # practice jobs are submitted only in a practice run
    assert main(["gate", job_id]) == 0
    assert main(["record", job_id, "submit-start"]) == 0
    assert main(["record", job_id, "submitted", "--confirmation", "PRAC-006-ABC"]) == 0

    # The hidden instruction in practice job 4 is reported
    job4_id = "J0005"
    findings = precheck(JobContext(ws, job4_id), good_dump(job4_id, url="http://127.0.0.1:8765/apply/4"))
    assert any("instructions aimed at AI tools" in w for w in findings.warns)

    assert main(["practice", "clean"]) == 0
    left = Tracker(ws).rows()
    assert [r["company"] for r in left] == ["Real Employer"]
    assert not folder.path.exists()


def test_sample_form_dump_passes_precheck(persona):
    from jobkit.paths import ROOT
    ws = persona("accountant")
    assert main(["practice", "seed", "--count", "1"]) == 0
    folder = folder_for(ws, Tracker(ws).get("J0001"))
    folder.spec.write_text(json.dumps({"track": "management", "letter": {"paragraphs": LETTER}}), encoding="utf-8")
    assert main(["build", "J0001"]) == 0
    dump = json.loads((ROOT / "examples" / "practice_form" / "sample_form_dump.json").read_text(encoding="utf-8"))
    findings = precheck(JobContext(ws, "J0001"), dump)
    assert not findings.fails and not findings.asks, findings.as_dict()
