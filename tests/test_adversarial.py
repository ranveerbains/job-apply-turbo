"""Attacks on the submit path, the precheck, shared state and hostile input. Each test was a reproduced bug."""

import json
import os
import threading
import time

import pytest

from jobkit import locking, net, runstate
from jobkit.cli import main
from jobkit.errors import EnvError, SourceError
from jobkit.safety import JobContext, add_review, classify_box, precheck, same_site
from jobkit.tracker import Tracker
from test_safety import add, build_and_review, claim, gate_json, good_dump, ready, rules, save_dump, set_config  # noqa: F401

REAL_REQUEST = net.request          # saved before the autouse fixture blocks the network


# ---------------------------------------------------------------- sending twice

def test_a_flagged_submit_is_never_resubmitted_until_resolved(ready, capsys):
    ws, job_id, folder = ready
    assert main(["record", job_id, "submit-start"]) == 0          # the click may have happened
    assert main(["record", job_id, "flagged", "--reason", "no confirmation page"]) == 0
    assert main(["tracker", "status", job_id, "backlog"]) == 0
    claim(ws, job_id)                                              # run next picks it up again
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("Submit click may already have happened" in b for b in out["blocks"]), out
    assert main(["record", job_id, "flagged", "--reason", "again"]) == 0
    assert main(["record", job_id, "ready", "--not-clicked"]) == 0   # the user checked: it was never sent
    claim(ws, job_id)
    code, out = gate_json(job_id, capsys)
    assert not any("Submit click" in b for b in out["blocks"]), out


def test_tracker_status_cannot_move_a_row_into_or_out_of_submitting(ready, capsys):
    ws, job_id, folder = ready
    assert main(["tracker", "status", job_id, "submitting"]) == 1
    assert main(["record", job_id, "submit-start"]) == 0
    assert main(["tracker", "status", job_id, "ready"]) == 1
    assert main(["tracker", "status", job_id, "ready", "--force"]) == 1
    assert Tracker(ws).get(job_id)["status"] == "submitting"


def test_parallel_submit_starts_respect_the_run_count(persona):
    ws = persona("developer")
    ids = []
    for i, company in enumerate(["Example Widgets", "Other Widgets"]):
        url = f"https://job-boards.greenhouse.io/{company.replace(' ', '').lower()}/jobs/10{i}"
        job_id, folder = add(ws, company=company, url=url)
        build_and_review(ws, job_id, folder)
        letter = f"SamRivera_CoverLetter_{company.replace(' ', '')}.pdf"
        save_dump(ws, job_id, folder, good_dump(job_id, url=url, company=company, letter=letter))
        ids.append(job_id)
    runstate.start(ws, count=1, parallel=2, desk="away", submit_mode="auto")
    for job_id in ids:
        claim(ws, job_id, count=1)
    barrier = threading.Barrier(2)

    def go(job_id):
        barrier.wait()
        main(["record", job_id, "submit-start"])
    threads = [threading.Thread(target=go, args=(i,)) for i in ids]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert [Tracker(ws).get(i)["status"] for i in ids].count("submitting") == 1


def test_user_approved_cannot_be_abbreviated(ready):
    ws, job_id, folder = ready
    with pytest.raises(SystemExit):
        main(["record", job_id, "submit-start", "--user"])


# ---------------------------------------------------------------- locks and state files

def test_a_live_holder_keeps_its_lock_past_the_stale_age(tmp_path):
    target = tmp_path / "t"
    with locking.locked(target, stale=0.2):
        time.sleep(0.4)
        with pytest.raises(EnvError):
            with locking.locked(target, stale=0.2, timeout=0.5):
                pass
        assert (tmp_path / "t.lock").exists()


def test_a_dead_holders_lock_is_taken_over_and_a_holder_never_removes_anothers(tmp_path):
    lock = tmp_path / "t.lock"
    lock.write_text("999999:gone", encoding="utf-8")
    old = time.time() - 600
    os.utime(lock, (old, old))
    with locking.locked(tmp_path / "t", stale=300, timeout=1):
        lock.write_text("123:someone-else", encoding="utf-8")   # the lock changed hands meanwhile
    assert lock.read_text(encoding="utf-8") == "123:someone-else"


def test_a_damaged_run_file_blocks_with_a_message(ready, capsys):
    ws, job_id, folder = ready
    (ws.state / "run.json").write_text('{"id": "x", "count": 5, "sub', encoding="utf-8")
    capsys.readouterr()
    assert main(["gate", job_id]) == 1
    assert "run.json is damaged" in capsys.readouterr().err


def test_parallel_reviews_are_all_kept(ready):
    ws, job_id, folder = ready
    before = len(json.loads(folder.reviews.read_text(encoding="utf-8")))
    ctx = JobContext(ws, job_id)
    threads = [threading.Thread(target=add_review, args=(ctx, "form", "pass", str(i))) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert len(json.loads(folder.reviews.read_text(encoding="utf-8"))) == before + 8


# ---------------------------------------------------------------- documents and uploads

def test_a_docx_changed_after_the_docs_review_blocks(ready, capsys):
    ws, job_id, folder = ready
    (folder.path / "SamRivera_Resume.docx").write_bytes(b"another file")
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any("SamRivera_Resume.docx" in b for b in out["blocks"]), out


def test_an_upload_from_another_job_folder_fails(ready):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    dump["uploads"][0]["filename"] = "../J0099_OtherCo_Role/SamRivera_Resume.pdf"
    out = precheck(JobContext(ws, job_id), dump)
    assert any("outside this job's folder" in f for f in out.fails), out.as_dict()
    dump["uploads"][0]["filename"] = str(folder.path / "SamRivera_Resume.pdf")
    assert not precheck(JobContext(ws, job_id), dump).fails


# ---------------------------------------------------------------- legal boxes and consent fields

LEGAL = [
    ("arbitration", "Acepto someter cualquier disputa a arbitraje vinculante"),
    ("arbitration", "Ich stimme einem Schiedsverfahren zu"),
    ("arbitration", "J'accepte l'arbitrage individuel"),
    ("arbitration", "I agree to the Dispute Resolution Agreement"),
    ("arbitration", "I give up my right to sue in court"),
    ("arbitration", "Claims may not be brought as a collective or representative action"),
    ("background_check", "I authorize a background verification"),
    ("background_check", "I consent to pre-employment screening including a drug test"),
    ("background_check", "I authorize the company to contact my references and former employers"),
    ("background_check", "Ich willige in die Vorlage eines Führungszeugnisses ein"),
    ("background_check", "Autorizo la verificación de antecedentes penales"),
    ("signature", "By checking this box I am signing this application electronically"),
    ("signature", "Type your full name to sign"),
    ("signature", "Unterschrift"),
    ("fee", "I agree that a deposit of $50 will be deducted from my first paycheck"),
    ("fee", "Ich akzeptiere die Bearbeitungsgebühr"),
    ("nda", "I will keep all interview materials confidential"),
]
BENIGN = ["I have read and agree to the Privacy Policy",
          "I confirm the information is accurate and complete to the best of my knowledge and belief",
          "We will not disclose your personal data to third parties",
          "We assess each application on an individual basis"]


@pytest.mark.parametrize("kind,label", LEGAL)
def test_legal_wordings_are_restricted_whatever_the_filler_called_them(kind, label):
    assert classify_box({"text": label, "kind": "privacy"}) == kind


@pytest.mark.parametrize("label", BENIGN)
def test_ordinary_privacy_wording_stays_privacy(label):
    assert classify_box({"text": label, "kind": "privacy"}) == "privacy"


def test_consent_given_in_a_field_needs_the_user(ready):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    dump["fields"] += [
        {"label": "I agree to resolve disputes through binding arbitration", "type": "select", "value": "I agree"},
        {"label": "Electronic signature (type your full name)", "type": "text", "value": "Sam Rivera"},
        {"label": "Do you consent to a background check?", "type": "select", "value": "Yes"},
        {"label": "Join our talent community?", "type": "select", "value": "Yes"}]
    fails = precheck(JobContext(ws, job_id), dump).fails
    assert len([f for f in fails if "approval" in f or "only the user signs" in f or "marketing" in f]) == 4, fails
    for field in dump["fields"][-4:-1]:
        field["approved_by_user"] = True
    dump["fields"][-1]["value"] = "No"
    dump["fields"].append({"label": "Do you agree to arbitration?", "type": "select", "value": "I do not agree"})
    assert not precheck(JobContext(ws, job_id), dump).fails


# ---------------------------------------------------------------- answers the precheck must catch

def _fails(ws, job_id, fields, drop=()):
    dump = good_dump(job_id)
    dump["fields"] = [f for f in dump["fields"] if not any(d in f["label"] for d in drop)] + fields
    return precheck(JobContext(ws, job_id), dump)


def test_work_rights_phrasings_for_someone_needing_sponsorship(ready):
    ws, job_id, folder = ready
    set_config(ws, **{"work_rights.CA": {"authorised": False, "needs_sponsorship": True}})
    wrong = [{"label": "Can you start work without requiring sponsorship?", "type": "select", "value": "Yes"},
             {"label": "Do you require a work permit to work in Canada?", "type": "select", "value": "No"},
             {"label": "Do you have unrestricted work rights in Canada?", "type": "select", "value": "Yes"},
             {"label": "Will you now or in the future require sponsorship?", "type": "select", "value": "No"}]
    out = _fails(ws, job_id, wrong, drop=("sponsor", "authorised"))
    assert len(out.fails) == 4, out.as_dict()
    right = [dict(f, value={"Yes": "No", "No": "Yes"}[f["value"]]) for f in wrong]
    assert not _fails(ws, job_id, right, drop=("sponsor", "authorised")).fails


def test_work_rights_phrasings_for_a_citizen_raise_no_false_alarm(ready):
    ws, job_id, folder = ready
    fields = [{"label": "Are you able to work in Canada without sponsorship?", "type": "select", "value": "Yes"},
              {"label": "Will you not require sponsorship?", "type": "select", "value": "Yes"},
              {"label": "Do you need a visa to work in Canada?", "type": "select", "value": "No"}]
    assert not _fails(ws, job_id, fields).fails


def test_salary_in_another_period_or_currency_goes_to_the_user(ready):
    ws, job_id, folder = ready
    out = _fails(ws, job_id, [{"label": "Expected salary (USD)", "type": "text", "value": "120,000"},
                              {"label": "Desired monthly pay", "type": "text", "value": "115000"},
                              {"label": "Minimum acceptable wage", "type": "text", "value": "9000"},
                              {"label": "Expected salary", "type": "text", "value": "9,600 per month"}],
                 drop=("salary",))
    asks = " ".join(out.asks)
    assert "USD" in asks and "Desired monthly pay" in asks and "Minimum acceptable wage" in asks, out.as_dict()
    assert "9,600 per month" not in asks          # 115,200 a year: the value's own period counts
    assert not _fails(ws, job_id, [{"label": "Salary expectation (CAD, per year)", "type": "text",
                                    "value": "C$115,000"}], drop=("salary",)).asks


def test_other_name_labels_are_checked(ready):
    ws, job_id, folder = ready
    out = _fails(ws, job_id, [{"label": "Applicant name", "type": "text", "value": "Jordan Lee"},
                              {"label": "Candidate's full legal name", "type": "text", "value": "Jordan Lee"},
                              {"label": "Applicant's referrer name", "type": "text", "value": "Jordan Lee"}])
    assert len([f for f in out.fails if "does not match" in f]) == 2, out.as_dict()


def test_more_demographic_questions_follow_the_decline_policy(ready):
    ws, job_id, folder = ready
    out = _fails(ws, job_id, [{"label": "Do you identify as LGBTQ+?", "type": "select", "value": "Yes"},
                              {"label": "Religion or belief", "type": "select", "value": "Christian"},
                              {"label": "Are you Aboriginal or Torres Strait Islander?", "type": "select", "value": "No"},
                              {"label": "Did either of your parents attend university?", "type": "select", "value": "No"}])
    assert len([f for f in out.fails if "decline" in f]) == 4, out.as_dict()


def test_a_shared_hosting_domain_is_not_the_same_site():
    assert not same_site("https://evil.notion.site/apply", ["https://acme.notion.site/careers"])
    assert same_site("https://acme.notion.site/apply", ["https://acme.notion.site/careers"])


# ---------------------------------------------------------------- hostile links and files

@pytest.mark.parametrize("url", ["file:///etc/hosts", "ftp://example.com/x", "http://localhost:8765/",
                                 "http://127.0.0.1/", "http://169.254.169.254/latest/meta-data/",
                                 "http://[::ffff:127.0.0.1]/", "http://10.0.0.5/", "javascript:alert(1)"])
def test_only_public_web_links_are_fetched(url):
    with pytest.raises(SourceError, match="refused"):
        net.check_url(url)
    with pytest.raises(SourceError, match="refused"):
        REAL_REQUEST(url)


def test_add_refuses_a_local_file_link(ws, monkeypatch):
    monkeypatch.setattr(net, "request", REAL_REQUEST)
    assert main(["add", "file:///etc/hosts"]) == 4
    assert not list(ws.applications.glob("*/jd.md"))


def test_jd_file_never_copies_secrets(ws):
    ws.secrets.write_text("API_KEY=sk-live-123\n", encoding="utf-8")
    assert main(["add", "--jd-file", str(ws.secrets), "--company", "X Corp", "--role", "Analyst"]) == 2
    assert not list(ws.applications.glob("*/jd.md"))
