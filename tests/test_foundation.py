import pytest

from jobkit import runstate, text
from jobkit.cli import main
from jobkit.config import load_config, prepare, validate
from jobkit.errors import CheckFailed
from jobkit.jobfolder import add_job, folder_for
from jobkit.models import Job
from jobkit.tracker import Tracker


def test_job_id_parameters_survive_url_normalising():
    a = "https://stripe.com/jobs/search?gh_jid=111&utm_source=x"
    b = "https://stripe.com/jobs/search?gh_jid=222"
    assert not text.urls_match(a, b)
    assert text.urls_match(a, "https://www.stripe.com/jobs/search/?gh_jid=111")


def test_blank_urls_never_match():
    assert not text.urls_match("", "")


def test_companies_are_not_matched_on_first_word():
    assert not text.same_company("Bank of America", "Bank of New York")
    assert text.same_company("Acme Pty Ltd", "ACME")
    assert text.same_company("Stripe", "Stripe Payments Europe Ltd")
    # registered names as MyCareersFuture shows them must still meet company caps and employer groups
    assert text.same_company("SHOPEE IP SINGAPORE PRIVATE LIMITED", "Shopee")
    assert text.same_company("GOOGLE ASIA PACIFIC PTE. LTD.", "Google")
    assert not text.same_company("Shopee", "Shopify")


def test_titles():
    assert text.title_similarity("Product Manager - London", "Product Manager (Remote)", "London") == "same"
    assert text.title_similarity("Product Manager, Payments", "Product Manager, Growth") is None
    assert text.matches_any("Staff Nurse, ICU", ["Senior", "Head"]) is None
    assert text.matches_any("Registered Nurse - Medical", ["Registered Nurse"]) == "Registered Nurse"


@pytest.mark.parametrize("sentence, expected", [
    ("3-5 years of experience in accounting", 3),
    ("Up to 2 years' experience", 0),
    ("At least two years in a ward setting. 5+ years of nursing experience overall", 5),
    ("We have been in business for over 20 years.", None),
    ("8+ years of experience preferred", None),
    ("Great team, great snacks", None),
])
def test_required_years(sentence, expected):
    assert text.required_years(sentence) == expected


def test_personas_have_valid_config(persona):
    for name in ("developer", "nurse", "accountant"):
        config = load_config(persona(name))
        assert config.full_name and config.all_titles()


def test_yaml_traps():
    data = prepare({"targets": {"locations": [{"country": False}]}, "sources": {"linkedin": {"mode": False}}})
    assert data["targets"]["locations"][0]["country"] == "NO"
    assert data["sources"]["linkedin"]["mode"] == "off"
    assert any("run.parallel" in e for e in validate(prepare({"run": {"parallel": 11}})))


def test_tracker_round_trip_status_rules_and_formula_safety(ws):
    tracker = Tracker(ws)
    with tracker.edit() as editor:
        row = add_job(ws, editor, Job(company="=HYPERLINK(1)", title="Nurse", url="https://x.example/1",
                                      description="Care."))
    saved = tracker.get(row["id"])
    assert saved["company"] == "=HYPERLINK(1)"
    meta, body = folder_for(ws, saved).read_jd()
    assert meta["id"] == "J0001" and body == "Care."
    with tracker.edit() as editor:
        editor.set_status("J0001", "claimed")
        editor.set_status("J0001", "submitting")
        with pytest.raises(CheckFailed):
            editor.set_status("J0001", "backlog")
    assert tracker.get("J0001")["status"] == "submitting"


def test_parallel_writers_do_not_lose_rows(ws):
    from concurrent.futures import ThreadPoolExecutor

    def add(i):
        with Tracker(ws).edit() as editor:
            editor.add(company=f"C{i}", role="R")

    with ThreadPoolExecutor(max_workers=10) as pool:
        list(pool.map(add, range(20)))
    rows = Tracker(ws).rows()
    assert len(rows) == 20 and len({r["id"] for r in rows}) == 20


def test_run_state(ws):
    assert runstate.active(ws) is None
    runstate.start(ws, count=3, parallel=2, desk="away", submit_mode="auto")
    with runstate.edit(ws) as run:
        run["submitted"].append("J0001")
    assert runstate.active(ws)["submitted"] == ["J0001"]


def test_init_never_overwrites(ws):
    ws.facts.write_text("mine", encoding="utf-8")
    assert main(["init"]) == 0
    assert ws.facts.read_text(encoding="utf-8") == "mine"


def test_a_job_waiting_for_the_user_frees_its_lane(persona):
    ws = persona("accountant")  # run.submit is never: prepared jobs are finished jobs
    tracker = Tracker(ws)
    with tracker.edit() as editor:
        for name in ("Alpha", "Beta", "Gamma"):
            add_job(ws, editor, Job(company=name, title="Management Accountant",
                                    url=f"https://boards.example/{name}", location="London", country="GB",
                                    description="Month end."))
    assert main(["run", "start", "--count", "3", "--parallel", "1", "--desk", "desk"]) == 0
    seen = []
    for _ in range(3):
        assert main(["run", "next"]) == 0
        job_id = [r["id"] for r in tracker.rows() if r["status"] == "claimed"][0]
        seen.append(job_id)
        assert main(["record", job_id, "ready"]) == 0
    assert len(set(seen)) == 3
    assert main(["run", "next"]) == 1  # count used up


def test_not_clicked_is_required_to_undo_submitting(ws):
    with Tracker(ws).edit() as editor:
        row = add_job(ws, editor, Job(company="A", title="B", url="https://x.example/1", description="d"))
        editor.set_status(row["id"], "claimed")
        editor.set_status(row["id"], "submitting")
    assert main(["record", row["id"], "ready"]) == 1
    assert main(["record", row["id"], "ready", "--not-clicked"]) == 0
