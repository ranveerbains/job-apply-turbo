"""Sign-in-free reroutes, portfolio discovery, usage-limit pauses, inbox follow-through, short-session
portals and the Eightfold sitemap adapter. No network: every request is served from invented data."""

import datetime as dt
import json

import pytest
import yaml

from jobkit import net, paths, runstate
from jobkit.cli import main
from jobkit.config import DEFAULTS, prepare, validate
from jobkit.errors import SourceError
from jobkit.jobfolder import add_job, folder_for
from jobkit.models import BoardCandidate, Job
from jobkit.portals import load_rules, lookup, session_minutes
from jobkit.sources import _util, ats, portfolio
from jobkit.tracker import Tracker

TODAY = dt.date.today()
DAY = lambda n: (TODAY - dt.timedelta(days=n)).isoformat()  # noqa: E731
PORTALS = """portals:
  - {match: accounts.example, status: desk, lanes: serial_by_host, account: required, playbook: generic,
     session_minutes: 20}
  - {match: greenhouse.io, status: ok, lanes: serial_by_host, account: none, playbook: greenhouse}
  - {match: lever.co, status: ok, lanes: parallel, account: none, playbook: lever}
  - {match: guest.example, status: ok, lanes: parallel, account: none, playbook: generic}
"""


@pytest.fixture
def packs(tmp_path, monkeypatch):
    root = tmp_path / "packs"
    (root / "regions").mkdir(parents=True)
    (root / "regions" / "gb.yaml").write_text("country: GB\nname: United Kingdom\nmatch: [united kingdom, uk, leeds]\n")
    (root / "portals.yaml").write_text(PORTALS)
    (root / "ats_boards.csv").write_text("company,ats,slug,industries,countries\n")
    monkeypatch.setattr(paths, "PACKS", root)
    return root


@pytest.fixture
def acct(persona, packs):
    return persona("accountant")


@pytest.fixture(autouse=True)
def fast(monkeypatch):
    """No real waiting between paced requests, and a fresh robots.txt cache."""
    monkeypatch.setattr(_util.time, "sleep", lambda s: None)
    _util.forget_robots()
    yield
    _util.forget_robots()


def serve(monkeypatch, routes: dict, calls=None):
    """Answer net.request from {url substring: body or SourceError}; anything else is a 404."""
    def request(url, **kwargs):
        if calls is not None:
            calls.append(url)
        for part, body in routes.items():
            if part in url:
                if isinstance(body, Exception):
                    raise body
                return body if isinstance(body, bytes) else (
                    body.encode() if isinstance(body, str) else json.dumps(body).encode())
        raise SourceError(f"HTTP 404 for {url}", status=404)
    monkeypatch.setattr(net, "request", request)


def seed(ws, company, role, url, *, location="Leeds", status=None, desc="Prepare the monthly accounts."):
    with Tracker(ws).edit() as ed:
        row = add_job(ws, ed, Job(company=company, title=role, url=url, apply_url=url, location=location,
                                  country="GB", posted=DAY(1), description=desc))
        if status:
            ed.set_status(row["id"], status, force=True)
    return row["id"]


def out_json(capsys):
    return json.loads(capsys.readouterr().out)


# ---------------------------------------------------------------- 1. sign-in-free reroute

def gh_board_job(n, title, place, slug="examplefoods"):
    return Job(company="Example Foods", title=title, url=f"https://job-boards.greenhouse.io/{slug}/jobs/{n}",
               apply_url=f"https://job-boards.greenhouse.io/{slug}/jobs/{n}", location=place, country="GB",
               source="greenhouse", source_id=f"greenhouse:{slug}:{n}")


def fake_boards(monkeypatch, jobs, ats_name="greenhouse", company="Example Foods"):
    import jobkit.sources as sources
    board = BoardCandidate(ats=ats_name, slug="examplefoods", company=company, jobs_count=len(jobs), url="")
    monkeypatch.setattr(sources, "probe_name", lambda name: [board])
    monkeypatch.setattr(sources, "fetch_board", lambda *a, **k: jobs)


def test_reroute_switches_on_a_clear_match(acct, monkeypatch, capsys):
    job_id = seed(acct, "Example Foods", "Management Accountant", "https://accounts.example/apply/77", status="flagged")
    with Tracker(acct).edit() as ed:
        ed.set_status(job_id, "flagged", code="portal", reason="needs an account")
    fake_boards(monkeypatch, [gh_board_job(501, "Management Accountant", "Leeds, United Kingdom"),
                              gh_board_job(502, "Payroll Officer", "Leeds, United Kingdom")])
    assert main(["reroute", job_id, "--json"]) == 0
    result = out_json(capsys)["results"][0]
    assert result["switched"]
    assert result["to"] == "https://job-boards.greenhouse.io/embed/job_app?for=examplefoods&token=501"
    row = Tracker(acct).get(job_id)
    assert row["apply_url"] == result["to"] and row["status"] == "backlog"
    assert "needs an account" in row["notes"] and "accounts.example" in row["notes"]
    meta, _ = folder_for(acct, row).read_jd()
    assert meta["apply_url"] == result["to"]


def test_reroute_leaves_unclear_matches_alone(acct, monkeypatch, capsys):
    url = "https://accounts.example/apply/78"
    job_id = seed(acct, "Example Foods", "Management Accountant", url)
    # same title elsewhere, a similar title here, and a name-only board: nothing is clear enough
    fake_boards(monkeypatch, [gh_board_job(601, "Management Accountant", "Dublin, Ireland"),
                              gh_board_job(602, "Senior Management Accountant", "Leeds, United Kingdom")])
    assert main(["reroute", job_id, "--json"]) == 0
    result = out_json(capsys)["results"][0]
    assert not result["switched"] and any("different place" in p for p in result["possible"])
    assert Tracker(acct).get(job_id)["apply_url"] == url

    lever = Job(company="Example Foods", title="Management Accountant", url="https://jobs.lever.co/examplefoods/"
                "0f0e0d0c-0b0a-4909-8807-060504030201", location="", source="lever",
                source_id="lever:examplefoods:0f0e0d0c-0b0a-4909-8807-060504030201")
    fake_boards(monkeypatch, [lever], ats_name="lever")
    assert main(["reroute", job_id, "--json"]) == 0
    result = out_json(capsys)["results"][0]
    assert not result["switched"] and "no place to confirm" in result["possible"][0]


def test_reroute_two_matches_or_a_started_submit_never_switch(acct, monkeypatch, capsys):
    job_id = seed(acct, "Example Foods", "Management Accountant", "https://accounts.example/apply/79")
    fake_boards(monkeypatch, [gh_board_job(701, "Management Accountant", "Leeds"),
                              gh_board_job(702, "Management Accountant (Leeds)", "Leeds, UK")])
    assert main(["reroute", "--all", "--json"]) == 0
    result = out_json(capsys)["results"][0]
    assert not result["switched"] and "2 postings match" in result["why"]

    folder = folder_for(acct, Tracker(acct).get(job_id))
    folder.submission.write_text("# Submission record\n\n## Submit started 2026-01-01 10:00\n")
    fake_boards(monkeypatch, [gh_board_job(701, "Management Accountant", "Leeds")])
    assert main(["reroute", job_id, "--json"]) == 0
    assert "submit was started" in out_json(capsys)["results"][0]["why"]


def test_reroute_uses_an_ats_link_in_the_description(acct, monkeypatch, capsys):
    desc = "Apply at https://jobs.lever.co/examplefoods/0f0e0d0c-0b0a-4909-8807-060504030201 today."
    job_id = seed(acct, "Example Foods", "Management Accountant", "https://accounts.example/apply/80", desc=desc)
    posting = Job(company="Examplefoods", title="Management Accountant", location="Leeds",
                  url="https://jobs.lever.co/examplefoods/0f0e0d0c-0b0a-4909-8807-060504030201", source="lever",
                  source_id="lever:examplefoods:0f0e0d0c-0b0a-4909-8807-060504030201")
    monkeypatch.setattr(ats, "get_one", lambda *a, **k: posting)
    import jobkit.sources as sources
    monkeypatch.setattr(sources, "probe_name", lambda name: pytest.fail("the linked posting is enough"))
    assert main(["reroute", job_id, "--json"]) == 0
    result = out_json(capsys)["results"][0]
    assert result["switched"] and result["to"].endswith("4909-8807-060504030201/apply")


UUID = "0f0e0d0c-0b0a-4909-8807-060504030201"


@pytest.mark.parametrize("slug,place,why", [
    ("rivalcorp", "Leeds", "names the employer 'Rivalcorp'"),        # another employer's posting linked in the ad
    ("examplefoods", "", "no place to confirm"),                     # right employer, but no place to match
])
def test_reroute_never_switches_to_a_link_it_cannot_tie_to_the_job(acct, monkeypatch, capsys, slug, place, why):
    desc = f"Similar roles: https://jobs.lever.co/{slug}/{UUID}"
    url = "https://accounts.example/apply/81"
    job_id = seed(acct, "Example Foods", "Management Accountant", url, desc=desc)
    serve(monkeypatch, {f"{slug}/{UUID}": {"id": UUID, "text": "Management Accountant",
                                           "hostedUrl": f"https://jobs.lever.co/{slug}/{UUID}",
                                           "categories": {"location": place}}})
    import jobkit.sources as sources
    monkeypatch.setattr(sources, "probe_name", lambda name: [])
    assert main(["reroute", job_id, "--json"]) == 0
    result = out_json(capsys)["results"][0]
    assert not result["switched"] and any(why in p for p in result["possible"]), result
    assert Tracker(acct).get(job_id)["apply_url"] == url


def test_reroute_ignores_jobs_on_sign_in_free_portals(acct, capsys):
    seed(acct, "Example Foods", "Management Accountant", "https://guest.example/jobs/1")
    assert main(["reroute", "--all", "--json"]) == 0
    assert out_json(capsys)["results"] == []


# ---------------------------------------------------------------- 2. portfolio pages

PORTFOLIO_PAGE = """<html><head><script type="application/ld+json">
{"@type": "JobPosting", "title": "Analyst", "hiringOrganization": {"@type": "Organization", "name": "Quill Ledger"}}
</script></head><body>
<ul class="companies-list">
  <li><span class="company-name">Bright Kettle Ltd</span><span class="company-description">Ovens</span></li>
  <li><div data-testid="company-name">Northwind Analytics</div><img class="company-logo" alt="logo"></li>
  <li><span class="company-name">View all</span></li>
  <li><span class="company-name">Example Ventures</span></li>
</ul>
<a href="https://boards.greenhouse.io/brightkettle">Jobs</a>
<a href="https://brightkettle.example/about">Site</a>
<script id="__NEXT_DATA__">{"jobs":[{"organization":{"id":3,"name":"Tern \\u0026 Field"}},{"companyName":"Quill Ledger"}]}</script>
</body></html>"""


def test_names_from_portfolio_page():
    names = portfolio.names_from_page(PORTFOLIO_PAGE, "example-ventures")
    assert names == ["Quill Ledger", "Tern & Field", "Bright Kettle Ltd", "Northwind Analytics"]
    assert portfolio.names_from_text("Acme Ltd\n# note\nhttps://x.example\nacme\nView all\nBeta Co  # ok\n") == \
        ["Acme Ltd", "Beta Co"]


def test_robots_longest_match_and_agent_groups():
    rules = _util.robots_rules("User-agent: *\nDisallow: /\nAllow: /careers\nAllow: /$\n")
    assert _util.robots_permits(rules, "/careers/sitemap.xml") and _util.robots_permits(rules, "/")
    assert not _util.robots_permits(rules, "/api/jobs")
    rules = _util.robots_rules("User-agent: jobkit\nDisallow: /jobs\n\nUser-agent: *\nAllow: /\n")
    assert not _util.robots_permits(rules, "/jobs/1")
    rules = _util.robots_rules("User-agent: *\nDisallow: /*?q=\n")
    assert not _util.robots_permits(rules, "/search/?q=x") and _util.robots_permits(rules, "/search/")


def test_read_page_obeys_robots_and_stays_on_its_host(monkeypatch):
    calls = []
    serve(monkeypatch, {"vc.example/robots.txt": "User-agent: *\nDisallow: /private\n",
                        "vc.example/jobs": PORTFOLIO_PAGE}, calls)
    page = portfolio.read_page("https://vc.example/jobs")
    assert "Bright Kettle Ltd" in page["names"] and page["links"] == ["https://boards.greenhouse.io/brightkettle"]
    assert calls == ["https://vc.example/robots.txt", "https://vc.example/jobs"]
    with pytest.raises(SourceError, match="robots.txt disallows"):
        portfolio.read_page("https://vc.example/private/jobs")
    assert len(calls) == 2                       # robots.txt read once, the refused page never fetched
    with pytest.raises(SourceError, match="https"):
        portfolio.read_page("http://vc.example/jobs")
    serve(monkeypatch, {"locked.example/robots.txt": SourceError("HTTP 403", status=403)})
    with pytest.raises(SourceError, match="403"):
        portfolio.read_page("https://locked.example/jobs")


def test_discover_portfolio_probes_names_once(acct, monkeypatch, capsys):
    import jobkit.pipeline as pipeline
    seen = []

    def fake_discovery(ws, cfg, *, urls=(), leads=(), via="search", **kw):
        seen.append((list(urls), [lead["company"] for lead in leads], via))
        return {"via": via, "links": len(urls), "boards": [], "known": [], "unrecognised": [], "blocked": [],
                "leads": [dict(lead, board="", status="no board on a supported system") for lead in leads],
                "over_cap": 0, "run": None, "sweep": None}
    monkeypatch.setattr(pipeline, "run_discovery", fake_discovery)
    serve(monkeypatch, {"jobs.exampleventures.example/robots.txt": SourceError("HTTP 404", status=404), "jobs.exampleventures.example/jobs": PORTFOLIO_PAGE})
    names = acct.path / "names.txt"
    names.write_text("Copper Lane\n")
    assert main(["discover", "--portfolio", "https://jobs.exampleventures.example/jobs", "--names-file", str(names),
                 "--max-names", "3"]) == 0
    urls, leads, via = seen[0]
    assert via == "portfolio" and urls == ["https://boards.greenhouse.io/brightkettle"]
    assert leads == ["Quill Ledger", "Tern & Field", "Bright Kettle Ltd"]
    assert "left for the next call" in capsys.readouterr().out
    assert main(["discover", "--portfolio", "https://jobs.exampleventures.example/jobs", "--names-file", str(names)]) == 0
    assert seen[1][1] == ["Northwind Analytics", "Copper Lane"]     # names probed last time wait 30 days
    assert "Example Ventures" not in seen[0][1] + seen[1][1]          # the investor itself
    state = json.loads((acct.state / "portfolio.json").read_text())
    assert state["pages"]["https://jobs.exampleventures.example/jobs"]["names"] == 4


def test_discovery_reports_name_only_leads_by_board(acct, monkeypatch):
    import jobkit.pipeline as pipeline
    import jobkit.sources as sources
    board = BoardCandidate(ats="greenhouse", slug="brightkettle", company="Bright Kettle", jobs_count=2, url="")
    monkeypatch.setattr(sources, "probe_name", lambda name: [board])
    monkeypatch.setattr(pipeline, "run_sweep", lambda *a, **k: {"run": "r1", "candidates": [
        {"source_key": "greenhouse:brightkettle", "job": {"title": "Management Accountant", "company": "Bright Kettle"}}],
        "sources": {"greenhouse:brightkettle": {"ok": True, "count": 2}}})
    from jobkit.config import load_config
    report = pipeline.run_discovery(acct, load_config(acct), leads=[{"company": "Bright Kettle", "role": "", "place": ""}],
                                    via="portfolio")
    assert report["leads"][0]["status"] == "board watched, 1 matching jobs"
    assert any(w["via"] == "discover:portfolio" for w in pipeline.read_watchlist(acct))


# ---------------------------------------------------------------- 3. usage-limit pause and resume

def test_pause_notes_state_waits_once_and_never_retries_a_submit(acct, capsys):
    a = seed(acct, "Example Foods", "Management Accountant", "https://accounts.example/apply/1")
    b = seed(acct, "Bright Kettle", "Financial Accountant", "https://guest.example/jobs/2")
    assert main(["run", "start", "--count", "3", "--parallel", "2", "--desk", "desk"]) == 0
    with runstate.edit(acct) as run:
        run["claims"] = {a: {"lane_keys": [], "at": ""}, b: {"lane_keys": [], "at": ""}}
    with Tracker(acct).edit() as ed:
        ed.set_status(a, "claimed", force=True)
        ed.set_status(b, "submitting", force=True)
    folder_for(acct, Tracker(acct).get(a)).write_json(folder_for(acct, Tracker(acct).get(a)).form_dump, {"fields": []})
    capsys.readouterr()

    assert main(["run", "pause", "--json"]) == 2                     # the stated reset time is required
    capsys.readouterr()
    until = (dt.datetime.now() + dt.timedelta(minutes=30)).strftime("%Y-%m-%dT%H:%M")
    assert main(["run", "pause", "--until", until, "--json"]) == 0
    data = out_json(capsys)
    assert data["wait"] and 29 * 60 < data["wait_seconds"] <= 31 * 60 + 60
    lanes = {lane["id"]: lane for lane in data["pause"]["lanes"]}
    assert lanes[b]["submit_unknown"] and lanes[a]["form_filled"] and lanes[a]["session_minutes"] == 20
    assert main(["run", "next"]) == 1 and "paused" in capsys.readouterr().out

    with runstate.edit(acct) as run:                                  # pretend the wait outlasted the session
        run["pauses"][-1]["at"] = (dt.datetime.now() - dt.timedelta(minutes=45)).isoformat(timespec="seconds")
    assert main(["run", "resume", "--json"]) == 0
    data = out_json(capsys)
    assert data["flagged"] == [b]
    row = Tracker(acct).get(b)
    assert row["status"] == "flagged" and "submit unconfirmed" in row["reason"]
    assert b not in runstate.load(acct)["claims"]
    assert "fill the form again" in data["checks"][0]["check"]

    assert main(["run", "pause", "--until", until, "--json"]) == 1    # a second limit: no second wait
    assert out_json(capsys)["wait"] is False


def test_pause_refuses_a_reset_too_far_away(acct, capsys):
    assert main(["run", "start", "--count", "1"]) == 0
    far = (dt.datetime.now() + dt.timedelta(hours=20)).strftime("%Y-%m-%dT%H:%M")
    assert main(["run", "pause", "--until", far]) == 1
    assert "do not wait" in capsys.readouterr().out



def test_an_unconfirmed_submit_keeps_counting_against_the_run(acct, capsys):
    a = seed(acct, "Example Foods", "Management Accountant", "https://guest.example/jobs/11")
    b = seed(acct, "Bright Kettle", "Financial Accountant", "https://guest.example/jobs/12")
    c = seed(acct, "Quill Ledger", "Finance Analyst", "https://guest.example/jobs/13")
    assert main(["run", "start", "--count", "2", "--parallel", "2"]) == 0
    with runstate.edit(acct) as run:
        run["claims"] = {a: {"lane_keys": [], "at": ""}, b: {"lane_keys": [], "at": ""}}
    with Tracker(acct).edit() as ed:
        ed.set_status(a, "submitting", force=True)
        ed.set_status(b, "submitting", force=True)
    until = (dt.datetime.now() + dt.timedelta(minutes=5)).strftime("%Y-%m-%dT%H:%M")
    assert main(["run", "pause", "--until", until]) == 0
    assert main(["run", "resume"]) == 0                              # a: flagged, result unknown
    assert main(["record", b, "flagged", "--reason", "submit unconfirmed: tab crashed"]) == 0
    capsys.readouterr()
    run = runstate.load(acct)
    assert sorted(run["unconfirmed"]) == sorted([a, b]) and run["submitted"] == []
    assert main(["run", "status"]) == 0 and "0 left" in capsys.readouterr().out
    with runstate.edit(acct) as run:
        run["claims"][c] = {"lane_keys": [], "at": ""}
    capsys.readouterr()
    main(["gate", c, "--json"])
    assert any("count is reached (2 of 2)" in x for x in out_json(capsys)["blocks"])

    assert main(["inbox", "log", a, "--kind", "received"]) == 0     # a receipt: now submitted, still counted
    assert main(["record", b, "ready", "--not-clicked"]) == 0       # certainly not clicked: stops counting
    run = runstate.load(acct)
    assert run["submitted"] == [a] and run["unconfirmed"] == []
    capsys.readouterr()
    main(["gate", c, "--json"])
    assert not any("count is reached" in x for x in out_json(capsys)["blocks"])


def test_an_email_older_than_the_submit_proves_nothing_and_a_rejection_records_rejected(acct, capsys):
    job_id = seed(acct, "Example Foods", "Management Accountant", "https://guest.example/jobs/14")
    folder = folder_for(acct, Tracker(acct).get(job_id))
    folder.submission.write_text("# Submission record\n\n## Submit started 2026-01-05 10:00\n- Gate: allow\n")
    with Tracker(acct).edit() as ed:
        ed.set_status(job_id, "flagged", force=True, code="other", reason="submit unconfirmed")
    assert main(["inbox", "log", job_id, "--kind", "received", "--date", "2025-12-01"]) == 0
    assert "proves nothing" in capsys.readouterr().out
    assert Tracker(acct).get(job_id)["status"] == "flagged"         # an earlier application's email
    assert main(["inbox", "log", job_id, "--kind", "rejection", "--date", "2026-01-09"]) == 0
    row = Tracker(acct).get(job_id)
    assert row["status"] == "rejected" and row["applied"] == "2026-01-05"


# ---------------------------------------------------------------- 4. inbox follow-through

def test_inbox_receipt_clears_unconfirmed_submit(acct, capsys):
    job_id = seed(acct, "Example Foods", "Management Accountant", "https://guest.example/jobs/3")
    folder = folder_for(acct, Tracker(acct).get(job_id))
    folder.submission.write_text("# Submission record\n\n## Submit started 2026-01-05 10:00\n- Gate: allow\n")
    with Tracker(acct).edit() as ed:
        ed.set_status(job_id, "flagged", force=True, code="other", reason="submit unconfirmed")
    assert main(["inbox", "log", job_id, "--kind", "other"]) == 0
    assert Tracker(acct).get(job_id)["status"] == "flagged"         # an unrelated email proves nothing
    assert main(["inbox", "log", job_id, "--kind", "received", "--date", "2026-01-06", "--json"]) == 0
    capsys.readouterr()
    row = Tracker(acct).get(job_id)
    assert row["status"] == "applied" and row["applied"] == "2026-01-05"
    folder = folder_for(acct, row)                          # moved to applications/done/ when it became applied
    assert "Submitted (confirmed by email)" in folder.submission.read_text()
    state = json.loads((acct.state / "inbox.json").read_text())
    assert state["jobs"][job_id]["receipt"] == "2026-01-06"


def test_inbox_check_lists_silent_jobs_and_sets_follow_ups(acct, capsys):
    cfg = yaml.safe_load(acct.config.read_text())
    cfg["inbox"] = {"enabled": True, "silent_days": 3, "follow_up_days": 10}
    acct.config.write_text(yaml.safe_dump(cfg))
    quiet = seed(acct, "Example Foods", "Management Accountant", "https://guest.example/jobs/4", status="applied")
    heard = seed(acct, "Bright Kettle", "Financial Accountant", "https://guest.example/jobs/5", status="applied")
    old = seed(acct, "Copper Lane", "Assistant Accountant", "https://guest.example/jobs/6", status="applied")
    with Tracker(acct).edit() as ed:
        ed.update(quiet, applied=DAY(12))
        ed.update(heard, applied=DAY(5))
        ed.update(old, applied=DAY(40))
    assert main(["inbox", "scanned", "--date", DAY(30)]) == 0
    assert main(["inbox", "log", heard, "--kind", "received", "--date", DAY(4)]) == 0
    capsys.readouterr()
    assert main(["inbox", "check", "--json"]) == 0
    data = out_json(capsys)
    assert [s["id"] for s in data["possible_silent_failures"]] == [quiet]       # old predates tracking
    assert sorted(f["id"] for f in data["follow_ups"]) == sorted([quiet, old])
    assert Tracker(acct).get(quiet)["next_action"].startswith("Follow up")
    assert Tracker(acct).get(quiet)["action_due"] == TODAY.isoformat()
    assert not Tracker(acct).get(heard)["next_action"]
    assert main(["inbox", "check", "--json"]) == 0
    assert out_json(capsys)["follow_ups"] == []                                  # never set twice


# ---------------------------------------------------------------- 5. short-session portals

def test_portal_session_minutes(acct):
    rules = load_rules(acct)
    assert lookup("https://accounts.example/x", rules)["session_minutes"] == 20
    assert lookup("https://guest.example/x", rules)["session_minutes"] is None
    assert session_minutes("30") == 30 and session_minutes(0) is None and session_minutes(True) is None
    pack = yaml.safe_load((paths.ROOT / "packs" / "portals.yaml").read_text())["portals"]
    assert {p["match"]: p.get("session_minutes") for p in pack}["myworkdayjobs.com"] == 25


def test_questions_missing_before_the_form_opens(acct, capsys):
    job_id = seed(acct, "Example Foods", "Management Accountant", "https://accounts.example/apply/9")
    folder = folder_for(acct, Tracker(acct).get(job_id))
    folder.write_json(folder.form_questions, {"url": "https://accounts.example/apply/9", "ats": "", "questions": [
        {"label": "First name", "type": "text", "required": True},
        {"label": "Are you legally authorised to work in the UK?", "type": "boolean", "required": True},
        {"label": "Do you hold a current practising certificate from a professional body?", "type": "select",
         "required": True, "options": ["Yes", "No"]},
        {"label": "Are you subject to a non-compete?", "type": "boolean", "required": True},
        {"label": "Why do you want to join us?", "type": "textarea", "required": True},
        {"label": "State your reason for leaving your last role", "type": "text", "required": False},
        {"label": "Resume", "type": "file", "required": True}]})
    (acct.path / "answers.yaml").write_text(yaml.safe_dump({"questions": [
        {"id": "non_compete", "patterns": ["non-compete"], "answer": "No", "approved": "2026-01-01"}], "essays": []}))
    assert main(["questions", job_id, "--missing", "--json"]) == 4
    data = out_json(capsys)
    assert [m["label"] for m in data["missing"]] == [
        "Do you hold a current practising certificate from a professional body?"]
    assert data["session_minutes"] == 20 and data["source"] == "form_questions.json"
    assert [d["label"] for d in data["drafted"]] == ["Why do you want to join us?"]
    assert [o["label"] for o in data["optional_unknown"]] == ["State your reason for leaving your last role"]


def test_questions_missing_uses_earlier_forms_on_the_same_host(acct, capsys):
    first = seed(acct, "Example Foods", "Management Accountant", "https://accounts.example/apply/10")
    folder = folder_for(acct, Tracker(acct).get(first))
    folder.write_json(folder.form_dump, {"fields": [{"label": "Email", "type": "text", "required": True},
                                                    {"label": "Do you have a valid driving licence?",
                                                     "type": "boolean", "required": True}]})
    second = seed(acct, "Bright Kettle", "Financial Accountant", "https://accounts.example/apply/11")
    assert main(["questions", second, "--missing", "--json"]) == 4
    data = out_json(capsys)
    assert first in data["source"] and data["missing"][0]["label"] == "Do you have a valid driving licence?"


# ---------------------------------------------------------------- 6. Eightfold sitemap adapter

EF_SITE = "https://acme.eightfold.ai/careers?domain=acme.example"
EF_SITEMAP = """<?xml version='1.0' encoding='UTF-8'?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
  <url><loc>https://acme.eightfold.ai/careers?domain=acme.example</loc></url>
  <url><loc>https://acme.eightfold.ai/careers/job/1100000001-management-accountant-leeds?domain=acme.example</loc>
       <lastmod>2026-01-04T08:00:00Z</lastmod></url>
  <url><loc>https://acme.eightfold.ai/careers/job/1100000002-warehouse-operative-leeds?domain=acme.example</loc>
       <lastmod>2026-01-03T08:00:00Z</lastmod></url>
</urlset>"""
EF_JOB = """<html><script type="application/ld+json">{"@type": "JobPosting", "title": "Management Accountant",
"datePosted": "2026-01-04T08:00:00", "validThrough": "2099-01-01T00:00:00",
"hiringOrganization": {"@type": "Organization", "name": "Acme"}, "description": "Close the books each month.",
"jobLocation": {"@type": "Place", "address": {"addressLocality": "Leeds", "addressCountry": "GB"}}}</script></html>"""
EF_ROBOTS = "User-agent: *\nDisallow: /\nAllow: /careers\n"


def test_eightfold_lists_the_sitemap_and_reads_matching_pages(monkeypatch):
    calls = []
    serve(monkeypatch, {"/robots.txt": EF_ROBOTS, "/careers/sitemap.xml": EF_SITEMAP,
                        "/careers/job/1100000001": EF_JOB}, calls)
    assert ats.parse_url("https://acme.eightfold.ai/careers/job/1100000001-x?domain=acme.example") == \
        ("eightfold", EF_SITE, "1100000001")
    jobs = ats.list_board("eightfold", EF_SITE)
    assert [j.title for j in jobs] == ["Management Accountant Leeds", "Warehouse Operative Leeds"]
    assert jobs[0].posted == "2026-01-04" and jobs[0].source_id == "eightfold:acme.eightfold.ai:1100000001"
    matched = ats.list_board("eightfold", EF_SITE, keywords=["Management Accountant"])
    assert len(matched) == 1 and matched[0].title == "Management Accountant" and matched[0].country == "GB"
    assert matched[0].description == "Close the books each month."
    assert calls.count("https://acme.eightfold.ai/robots.txt") == 1
    assert not any("/api/" in c for c in calls)


def test_eightfold_refuses_what_robots_or_host_rule_out(monkeypatch):
    serve(monkeypatch, {"/robots.txt": "User-agent: *\nDisallow: /careers\n", "/careers/sitemap.xml": EF_SITEMAP})
    with pytest.raises(SourceError, match="robots.txt disallows"):
        ats.list_board("eightfold", EF_SITE)
    with pytest.raises(SourceError, match="eightfold.ai"):
        ats.list_board("eightfold", "https://careers.acme.example/careers")


# ---------------------------------------------------------------- config

def test_new_settings_have_defaults_and_validation():
    data = prepare({})
    assert data["inbox"]["silent_days"] == 3 and data["inbox"]["follow_up_days"] == 14
    assert data["sources"]["portfolio_pages"] == [] and not validate(data)
    bad = prepare({"inbox": {"silent_days": 0, "follow_up_days": "x"},
                   "sources": {"portfolio_pages": [{"url": "http://vc.example/jobs"}]}})
    errors = " ".join(validate(bad))
    assert "inbox.silent_days" in errors and "inbox.follow_up_days" in errors and "portfolio_pages" in errors
    skeleton = yaml.safe_load((paths.ROOT / "jobkit" / "templates" / "config.skeleton.yaml").read_text())
    assert skeleton["inbox"] == DEFAULTS["inbox"] and skeleton["sources"]["portfolio_pages"] == []


def test_inbox_log_feeds_the_dashboard_and_suspicious_mail_proves_nothing(ws, capsys):
    from jobkit import cli
    from jobkit.commands.dashboard import load_inbox
    args = ["inbox", "log", "--company", "Acme", "--kind", "received", "--date", "2026-03-01",
            "--summary", "Receipt", "--suspicious", "--workspace", str(ws.path)]
    assert cli.main(args) == 0 and cli.main(args) == 0
    shown = load_inbox(ws, [])
    assert len(shown["items"]) == 1 and shown["items"][0]["suspicious"]
    assert not json.loads((ws.state / "inbox.json").read_text()).get("jobs")
