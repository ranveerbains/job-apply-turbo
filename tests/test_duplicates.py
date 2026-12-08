"""Reworded titles at one employer: a clear duplicate blocks, a plausible one asks, different roles pass.
Checked in the matcher and in add, sweep, screen and the gate. Invented data, no network."""

import json
import sys

import pytest

from jobkit import runstate, writing
from jobkit.cli import main
from jobkit.dedupe import TrackerIndex
from jobkit.jobfolder import add_job
from jobkit.models import Job
from jobkit.text import role_match
from jobkit.tracker import Tracker
from test_search_pipeline import packs  # noqa: F401  (fixture: test region packs and boards)

PLACES = {"london", "toronto", "singapore", "new", "york", "emea", "apac", "uk", "us", "remote"}

# The same role written another way: must be caught as a clear duplicate.
SAME = [
    ("Platform Analyst, Agents", "Agent Platform Analyst"),                 # reordered, plural
    ("Quantitative Trader (Toronto)", "Quantitative Trader"),               # place in brackets
    ("Payroll Officer - London", "Payroll Officer"),                       # place after a dash
    ("Sr. Data Analyst", "Senior Data Analyst"),                            # abbreviation
    ("Data Analyst, Senior", "Senior Data Analyst"),                        # level moved
    ("Ops Coordinator", "Operations Coordinator"),                          # abbreviation
    ("Staff Nurse (m/f/d)", "Staff Nurse"),                                 # gender mark
    ("Management Accountant R-104233", "Management Accountant"),           # requisition code
    ("Site Engineer | Remote | 2026", "Site Engineer"),                     # work mode and year
    ("Backend Developer, New York", "Backend Developer"),                   # two-word place
]
# Plausibly the same opening: must be asked about.
PLAUSIBLE = [
    ("Graduate Quantitative Trader", "Quantitative Trader"),                # one side names a level
    ("Senior Payroll Officer", "Payroll Officer"),
    ("Credit Risk Analyst", "Risk Analyst"),                                # a qualifier before it
    ("Platform Analyst, Payments", "Platform Analyst"),                     # a team after it
    ("Sales Manager (EMEA)", "Sales Manager (APAC)"),                       # one title, two named places
]
# Genuinely different roles at one employer: must pass.
DIFFERENT = [
    ("Platform Analyst, Payments", "Platform Analyst, Lending"),
    ("Product Manager", "Product Marketing Manager"),                       # a word inside changes the job
    ("Senior Payroll Officer", "Junior Payroll Officer"),                   # two different levels
    ("Data Analyst", "Data Engineer"),
    ("Head of Finance", "Finance Lead"),
    ("Staff Nurse", "Charge Nurse"),
    ("Management Accountant", "Financial Accountant"),
    ("Site Engineer", "Site Manager"),
    ("Accountant", "Tax Accountant"),                                       # one word in common is too little
    ("Backend Developer", "Frontend Developer"),
]


@pytest.mark.parametrize("a,b", SAME)
def test_reworded_titles_are_the_same_role(a, b):
    assert role_match(a, b, PLACES) == "same"
    assert role_match(b, a, PLACES) == "same"


@pytest.mark.parametrize("a,b", PLAUSIBLE)
def test_plausible_rewordings_are_similar(a, b):
    assert role_match(a, b, PLACES) == "similar"
    assert role_match(b, a, PLACES) == "similar"


@pytest.mark.parametrize("a,b", DIFFERENT)
def test_different_roles_pass(a, b):
    assert role_match(a, b, PLACES) is None
    assert role_match(b, a, PLACES) is None


def test_index_uses_pack_places_and_tracker_locations():
    rows = [{"id": "J0001", "company": "Orchard Labs", "role": "Quantitative Trader", "status": "applied",
             "location": "Lisbon"},
            {"id": "J0002", "company": "Orchard Labs", "role": "Platform Analyst", "status": "applied",
             "location": "Lisbon"}]
    index = TrackerIndex(rows)
    # "Portugal" is a country name; "Lisbon" is only known from the tracker
    assert index.fuzzy("Orchard Labs", "Quantitative Trader (Portugal)").duplicate.row_id == "J0001"
    assert index.fuzzy("Orchard Labs", "Platform Analyst - Lisbon").duplicate.row_id == "J0002"
    v = index.fuzzy("Orchard Labs", "Platform Analyst, Payments")
    assert v.duplicate is None and [m.row_id for m in v.similar] == ["J0002"]
    # the user said these are different jobs: no longer raised
    assert not index.fuzzy("Orchard Labs", "Platform Analyst, Payments", distinct={"j0002"}).similar
    assert not index.fuzzy("Orchard Labs", "Platform Engineer").similar
    assert not index.fuzzy("Other Co", "Quantitative Trader").duplicate


# ---------------------------------------------------------------- add and screen (accountant persona)

def _seed(ws, company, role, status="applied", location="London"):
    with Tracker(ws).edit() as ed:
        row = add_job(ws, ed, Job(company=company, title=role, url=f"https://open.example/{role.replace(' ', '-')}",
                                  apply_url=f"https://open.example/{role.replace(' ', '-')}", location=location,
                                  country="GB", description="Join our finance team."))
        if status != "backlog":
            ed.set_status(row["id"], status, force=True)
    return row["id"]


def _screen(job_id, capsys):
    capsys.readouterr()
    code = main(["screen", job_id, "--json"])
    return code, json.loads(capsys.readouterr().out)


def test_add_refuses_a_reworded_title_and_flags_a_plausible_one(persona, capsys):
    ws = persona("accountant")
    first = _seed(ws, "Harbour Freight", "Management Accountant", location="Bristol")
    ad = ws.path / "ad.txt"
    ad.write_text("Join our finance team.", encoding="utf-8")
    capsys.readouterr()
    code = main(["add", "--jd-file", str(ad), "--company", "Harbour Freight Ltd",
                 "--role", "Accountant, Management (London)", "--json"])
    out = json.loads(capsys.readouterr().out)
    assert code == 1 and first in out["skipped"][0]["detail"]
    assert main(["add", "--jd-file", str(ad), "--company", "Harbour Freight", "--role",
                 "Senior Management Accountant", "--json"]) == 0
    added = json.loads(capsys.readouterr().out)["added"][0]
    assert any(first in f for f in added["flags"])
    assert main(["add", "--jd-file", str(ad), "--company", "Harbour Freight", "--role",
                 "Financial Accountant", "--json"]) == 0
    assert not any("similar to" in f for f in json.loads(capsys.readouterr().out)["added"][0]["flags"])


def test_screen_blocks_asks_and_passes(persona, capsys):
    ws = persona("accountant")
    applied = _seed(ws, "Harbour Freight", "Management Accountant")
    reworded = _seed(ws, "Harbour Freight", "Accountant, Management - London", status="backlog")
    plausible = _seed(ws, "Harbour Freight", "Senior Management Accountant", status="backlog")
    other = _seed(ws, "Harbour Freight", "Financial Accountant", status="backlog")
    code, out = _screen(reworded, capsys)
    dup = next(c for c in out["checks"] if c["check"] == "duplicate")
    assert code == 1 and dup["level"] == "block" and applied in dup["detail"]
    code, out = _screen(plausible, capsys)
    similar = [c for c in out["checks"] if c["check"] == "similar"]
    assert similar and similar[0]["level"] == "ask" and f"distinct_from={applied}" in similar[0]["detail"]
    assert main(["tracker", "set", plausible, f"distinct_from={applied}"]) == 0
    code, out = _screen(plausible, capsys)
    assert not [c for c in out["checks"] if c["check"] == "similar" and applied in c["detail"]]
    code, out = _screen(other, capsys)
    assert not [c for c in out["checks"] if c["check"] == "similar" and c["level"] == "ask"]
    assert next(c for c in out["checks"] if c["check"] == "duplicate")["level"] == "ok"


# ---------------------------------------------------------------- sweep

def test_sweep_drops_a_reworded_applied_role(persona, packs, monkeypatch, capsys):  # noqa: F811
    import test_search_pipeline as tsp

    ws = persona("developer")
    with Tracker(ws).edit() as ed:
        ed.add(company="Acme Cloud", role="Backend Developer", status="applied", location="Toronto, ON")
    mod = tsp.fake_sources({"greenhouse:acmecloud": [
        tsp.job("Acme Cloud", "Developer, Backend (Toronto)", 1, location="Toronto, ON"),
        tsp.job("Acme Cloud", "Backend Developer, Payments", 2, location="Toronto, ON"),
        tsp.job("Acme Cloud", "Software Engineer", 3, location="Toronto, ON"),
    ], "lever:betapay": []})
    monkeypatch.setitem(sys.modules, "jobkit.sources", mod)
    assert main(["sweep"]) == 0
    latest = (ws.sweeps / "latest.txt").read_text().strip()
    data = json.loads((ws.sweeps / latest / "candidates.json").read_text())
    by_title = {c["job"]["title"]: c for c in data["candidates"]}
    assert "Developer, Backend (Toronto)" not in by_title and data["dropped"].get("duplicate") == 1
    assert any("similar to" in f for f in by_title["Backend Developer, Payments"]["flags"])
    assert not any("similar to" in f for f in by_title["Software Engineer"]["flags"])


# ---------------------------------------------------------------- the gate

@pytest.fixture
def gate_ready(persona, tmp_path, monkeypatch):
    import test_safety as ts

    path = tmp_path / "writing_rules.yaml"
    path.write_text(ts.RULES, encoding="utf-8")
    monkeypatch.setattr(writing, "RULES_PATH", path)
    ws = persona("developer")
    job_id, folder = ts.add(ws)        # Example Widgets | Backend Developer, Toronto
    ts.build_and_review(ws, job_id, folder)
    ts.save_dump(ws, job_id, folder, ts.good_dump(job_id))
    ts.claim(ws, job_id)
    return ws, job_id


def _gate(job_id, capsys):
    capsys.readouterr()
    code = main(["gate", job_id, "--json"])
    return code, json.loads(capsys.readouterr().out)


def _applied(ws, role, url):
    with Tracker(ws).edit() as editor:
        return editor.add(company="Example Widgets", role=role, status="applied", applied="2026-01-02",
                          apply_url=url, location="Ottawa")["id"]


@pytest.mark.parametrize("role", ["Developer, Backend", "Backend Developer (Ottawa)", "Sr Backend Developer"])
def test_gate_blocks_or_asks_on_a_reworded_application(gate_ready, capsys, role):
    ws, job_id = gate_ready
    other = _applied(ws, role, "https://example.org/other")
    code, out = _gate(job_id, capsys)
    if role.startswith("Sr"):
        assert code == 4 and any(a.startswith(f"similar role already applied: {other}") for a in out["asks"]), out
        assert main(["tracker", "set", job_id, f"distinct_from={other}"]) == 0
        assert _gate(job_id, capsys)[0] == 0
    else:
        assert code == 1 and any(b.startswith(f"duplicate: already applied as {other}") for b in out["blocks"]), out
        # a clear duplicate is not released by distinct_from
        assert main(["tracker", "set", job_id, f"distinct_from={other}"]) == 0
        assert _gate(job_id, capsys)[0] == 1


def test_gate_passes_a_different_role_at_the_same_employer(gate_ready, capsys):
    ws, job_id = gate_ready
    _applied(ws, "Frontend Developer", "https://example.org/fe")
    code, out = _gate(job_id, capsys)
    assert code == 0 and not out["asks"], out
