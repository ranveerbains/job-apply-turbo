"""Discovery from search links and alert leads, the host guard, probe summaries and the screen title check.
No network: jobkit.net.request is replaced and DNS is never used."""

from __future__ import annotations

import csv
import datetime as dt
import json
import re
import socket
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from jobkit import net, paths, sources
from jobkit.cli import main
from jobkit.errors import SourceError
from jobkit.sources import _util, ats
from jobkit.sources.discover import ats_host, board_from_url, parse_leads, urls_in

ROOT = Path(__file__).resolve().parent.parent
FIX = Path(__file__).parent / "fixtures" / "sources"
TODAY = dt.date.today().isoformat()

CONFIG = """
version: 1
person: {first_name: Test, last_name: User, email: t@example.com}
tracks:
  - {id: marketing, name: Marketing, titles: [Marketing Executive, Marketing Coordinator]}
targets:
  fields: [marketing]
  employment_types: [full_time]
  locations: [{country: "IE", places: [Dublin]}]
sources:
  industries: []
"""


class GuardedRouter:
    """Serves canned bodies and, like the real net.request, checks every URL first (so the host guard applies)."""

    def __init__(self):
        self.routes, self.calls, self.refused = [], [], []

    def add(self, pattern, body):
        self.routes.append((re.compile(pattern), body))

    def __call__(self, url, **kwargs):
        try:
            net.check_url(url)
        except SourceError:
            self.refused.append(url)
            raise
        self.calls.append(url)
        for pattern, body in self.routes:
            if pattern.search(url):
                return (body if isinstance(body, bytes) else json.dumps(body).encode())
        raise SourceError(f"HTTP 404 for {url}", status=404)


def gh_job(n, title, place):
    return {"id": n, "title": title, "location": {"name": place}, "first_published": TODAY + "T09:00:00Z",
            "absolute_url": f"https://job-boards.greenhouse.io/x/jobs/{n}", "metadata": None,
            "content": "&lt;p&gt;Plan campaigns. 2 years of experience.&lt;/p&gt;"}


@pytest.fixture
def router(monkeypatch, tmp_path):
    r = GuardedRouter()
    monkeypatch.setattr(net, "request", r)
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror("no dns in tests")))
    monkeypatch.setattr(ats, "SLOW_HOST_INTERVAL", 0)
    packs = tmp_path / "packs"
    (packs / "regions").mkdir(parents=True)
    (packs / "regions" / "ie.yaml").write_text("country: IE\nname: Ireland\nmatch: [ireland, dublin, cork]\n")
    (packs / "ats_boards.csv").write_text("company,ats,slug,industries,countries\n")
    monkeypatch.setattr(paths, "PACKS", packs)
    monkeypatch.setattr(sources, "PACKS", packs)
    return r

# ---------------------------------------------------------------- hosts and links


@pytest.mark.parametrize("host,ok", [
    ("boards-api.greenhouse.io", True), ("api.lever.co", True), ("api.eu.lever.co", True),
    ("api.ashbyhq.com", True), ("api.smartrecruiters.com", True), ("apply.workable.com", True),
    ("acme.recruitee.com", True), ("acme.teamtailor.com", True), ("acme.wd3.myworkdayjobs.com", True),
    ("wd3.myworkdaysite.com", True),
    ("evil.example", False), ("recruitee.com.evil.example", False), ("acme.recruitee.com.evil.example", False),
    ("www.teamtailor.com", False), ("api.recruitee.com", False), ("a.b.recruitee.com", False),
    ("myworkdayjobs.com", False), ("job-boards.greenhouse.io", False), ("localhost", False), ("169.254.169.254", False),
])
def test_ats_host(host, ok):
    assert ats_host(host) is ok


@pytest.mark.parametrize("url,expected", [
    ("https://job-boards.greenhouse.io/irishco/jobs/123", ("greenhouse", "irishco")),
    ("https://job-boards.eu.greenhouse.io/charleshurst/jobs/9", ("greenhouse", "charleshurst")),
    ("https://jobs.lever.co/leadco/0b6f7c1e-1111-2222-3333-444455556666", ("lever", "leadco")),
    ("https://jobs.smartrecruiters.com/Primark/7439-retail", ("smartrecruiters", "Primark")),
    ("https://www.smartrecruiters.com/Skechers1/1038-assistant", ("smartrecruiters", "Skechers1")),
    ("https://acme.wd3.myworkdayjobs.com/en-US/External/job/Dublin/Marketing_R1", ("workday", "https://acme.wd3.myworkdayjobs.com/External")),
    ("https://shop-123.teamtailor.com/jobs/61-marketing", ("teamtailor", "https://shop-123.teamtailor.com")),
    ("https://apply.workable.com/j/AB12CD34", ("workable", "", "AB12CD34")),
    ("https://evil.example/careers?next=https://job-boards.greenhouse.io/x", None),
    ("https://user@acme.wd3.myworkdayjobs.com/External", None),
    ("https://acme.wd3.myworkdayjobs.com:8443/External", None),
    ("https://acme.wd3.myworkdayjobs.com\\@evil.example/External", None),
    ("https://acme.recruitee.com.evil.example/o/x", None),
    ("https://job-boards.greenhouse.io/embed/job_app", None),
    ("http://localhost:8080/", None),
    ("file:///etc/passwd", None),
])
def test_board_from_url(url, expected):
    assert board_from_url(url) == expected


def test_urls_and_leads_from_text():
    text = "1. https://jobs.lever.co/a/x, then (https://b.example/c).\nhttps://jobs.lever.co/a/x"
    assert urls_in(text) == ["https://jobs.lever.co/a/x", "https://b.example/c"]
    leads = parse_leads("# alerts\nAcme Foods | Marketing Executive | Dublin\nNo role here\n"
                        "https://evil.example | Marketing Executive\nBeta | Brand Executive\n")
    assert [(l["company"], l["role"], l["place"]) for l in leads] == [
        ("Acme Foods", "Marketing Executive", "Dublin"), ("Beta", "Brand Executive", "")]


def test_host_guard_refuses_other_hosts_and_redirects(monkeypatch):
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **k: (_ for _ in ()).throw(socket.gaierror("no dns")))
    net.check_url("https://evil.example/")                 # no guard: any public host
    with net.only_hosts(ats_host, "ATS hosts"):
        net.check_url("https://boards-api.greenhouse.io/v1/boards/x/jobs")
        for url in ("https://evil.example/", "https://boards-api.greenhouse.io:8443/x",
                    "https://user@boards-api.greenhouse.io/x", "https://boards-api.greenhouse.io.evil.example/"):
            with pytest.raises(SourceError, match="refused"):
                net.check_url(url)
        handler = net._CheckedRedirect()
        with pytest.raises(SourceError, match="refused"):
            handler.redirect_request(None, None, 302, "Found", {}, "https://evil.example/steal")
    net.check_url("https://evil.example/")                 # the guard ends with the block

# ---------------------------------------------------------------- the command


def test_discover_fetches_only_ats_hosts_and_watches_matching_boards(ws, router, tmp_path, capsys):
    ws.config.write_text(CONFIG)
    router.add(r"boards-api\.greenhouse\.io/v1/boards/irishco/jobs\?content=true",
               {"jobs": [gh_job(1, "Marketing Executive", "Dublin, Ireland"), gh_job(2, "Software Engineer", "Dublin, Ireland")]})
    router.add(r"boards-api\.greenhouse\.io/v1/boards/farco/jobs\?content=true",
               {"jobs": [gh_job(3, "Marketing Executive", "New York, United States")]})
    router.add(r"api\.lever\.co/v0/postings/leadmark\?mode=json", [{
        "id": "0b6f7c1e-1111-2222-3333-444455556666", "text": "Marketing Coordinator",
        "categories": {"location": "Dublin, Ireland", "commitment": "Full time"},
        "hostedUrl": "https://jobs.lever.co/leadmark/0b6f7c1e-1111-2222-3333-444455556666",
        "createdAt": int(dt.datetime.now().timestamp() * 1000), "descriptionPlain": "Run social channels."}])
    urls = tmp_path / "urls.txt"
    urls.write_text("\n".join([
        "https://job-boards.greenhouse.io/irishco/jobs/1",
        "https://boards.greenhouse.io/farco",
        "https://evil.example/careers?next=https://job-boards.greenhouse.io/x",
        "https://user@evil.example/@job-boards.greenhouse.io/x",
        "https://acme.wd3.myworkdayjobs.com\\@evil.example/External",
        "https://irishco.recruitee.com.evil.example/o/x",
        "http://127.0.0.1:8080/admin",
        "https://www.linkedin.com/jobs/view/1",
    ]))
    leads = tmp_path / "leads.txt"
    leads.write_text("Leadmark | Marketing Coordinator | Dublin\nhttps://evil.example | Marketing Executive\n")

    assert main(["discover", "--urls-file", str(urls), "--leads-file", str(leads), "--json"]) == 0
    out = json.loads(capsys.readouterr().out)

    # every address called, and every address tried, is an applicant tracking system host
    assert router.calls and all(ats_host(urlsplit(u).hostname) for u in router.calls), router.calls
    assert not router.refused, router.refused
    assert not any("evil" in u or "127.0.0.1" in u or "linkedin" in u for u in router.calls)
    assert len(out["unrecognised"]) == 5 and out["blocked"] == ["https://www.linkedin.com/jobs/view/1"]
    boards = {b["key"]: b for b in out["boards"]}
    assert boards["greenhouse:irishco"]["matching"] == 1 and boards["greenhouse:irishco"]["watched"]
    assert boards["greenhouse:farco"]["matching"] == 0 and not boards["greenhouse:farco"]["watched"]
    assert [(l["company"], l["status"]) for l in out["leads"]] == [("Leadmark", "role found")]
    with (ws.state / "watchlist.csv").open() as fh:
        watched = {(r["ats"], r["slug"], r["via"]) for r in csv.DictReader(fh)}
    assert watched == {("greenhouse", "irishco", "discover:search"), ("lever", "leadmark", "discover:search")}
    run = out["sweep"]["run"]
    cands = json.loads((ws.sweeps / run / "candidates.json").read_text())["candidates"]
    assert sorted(c["job"]["title"] for c in cands) == ["Marketing Coordinator", "Marketing Executive"]

    # a second pass skips boards already covered and records when discovery last ran
    assert main(["discover", "--urls-file", str(urls), "--json"]) == 0
    again = json.loads(capsys.readouterr().out)
    assert "greenhouse:irishco" in again["known"] and "greenhouse:irishco" not in {b["key"] for b in again["boards"]}
    assert main(["discover", "--status"]) == 0
    assert "search: last" in capsys.readouterr().out


def test_discover_usage(ws, capsys):
    assert main(["discover"]) == 2
    assert main(["discover", "--urls-file", "/no/such/file.txt"]) == 2


def test_settings_allow_discover_only_with_the_guard():
    """discover runs without a prompt because it can only call ATS hosts (tests above)."""
    settings = json.loads((ROOT / ".claude" / "settings.json").read_text(encoding="utf-8"))
    assert "Bash(./jk discover:*)" in settings["permissions"]["allow"]
    source = (ROOT / "jobkit" / "pipeline.py").read_text(encoding="utf-8")
    assert "net.only_hosts(disc.ats_host" in source
    deny = set(settings["permissions"]["deny"])
    for tool in ("label_message", "label_thread", "unlabel_message", "unlabel_thread", "update_message_labels",
                 "create_label", "update_label", "apply_sensitive_message_label", "apply_sensitive_thread_label"):
        assert f"mcp__claude_ai_Gmail__{tool}" in deny, tool

# ---------------------------------------------------------------- probe summary


def test_probe_shows_locations_and_sample_titles(router, capsys):
    router.add(r"boards-api\.greenhouse\.io/v1/boards/northwind$", (FIX / "greenhouse_board.json").read_bytes())
    router.add(r"boards-api\.greenhouse\.io/v1/boards/northwind/jobs$", (FIX / "greenhouse_jobs.json").read_bytes())
    found = sources.probe("https://job-boards.greenhouse.io/northwind")
    assert found[0].locations == ["Leeds, United Kingdom", "Remote, Canada", "Remote, United States"]
    assert found[0].samples == ["Product Analyst", "Data Engineer"]
    assert main(["probe", "https://job-boards.greenhouse.io/northwind"]) == 0
    text = capsys.readouterr().out
    assert "where: Leeds, United Kingdom; Remote, Canada; Remote, United States" in text
    assert "e.g.:  Product Analyst | Data Engineer" in text
    assert "a different firm with the same name" in text


def test_probe_by_name_ignores_empty_guessed_boards(router):
    router.add(r"apply\.workable\.com/api/v1/widget/accounts/emptyco$", {"name": "Emptyco", "jobs": []})
    assert sources.probe_name("Emptyco") == []


def test_probe_summary_cleans_blank_parts():
    locations, samples = sources._summary([("A", "Dublin, , Ireland"), ("B", "Dublin, Ireland; Cork"), ("A", "")])
    assert locations == ["Dublin, Ireland", "Cork"] and samples == ["A", "B"]

# ---------------------------------------------------------------- screen title check


def test_screen_asks_when_the_title_matches_no_track(persona, capsys):
    from jobkit.jobfolder import add_job, folder_for
    from jobkit.models import Job
    from jobkit.tracker import Tracker
    ws = persona("accountant")
    with Tracker(ws).edit() as ed:
        on = add_job(ws, ed, Job(company="Fernhill", title="Management Accountant", url="https://open.example/1",
                                 apply_url="https://open.example/1", location="London", country="GB",
                                 description="Month-end close. 2 years of experience."))
        off = add_job(ws, ed, Job(company="Quillon", title="Warehouse Operative", url="https://open.example/2",
                                  apply_url="https://open.example/2", location="London", country="GB",
                                  description="Pick and pack. 1 year of experience."))
        placed = add_job(ws, ed, Job(company="Harbour", title="Commercial Analyst", url="https://open.example/3",
                                     apply_url="https://open.example/3", location="London", country="GB",
                                     description="Pricing models. 2 years of experience."))
    folder = folder_for(ws, placed)
    folder.write_json(folder.score, {"score": 75, "verdict": "apply", "track": "management", "years_required": 2})

    def title_check(job_id):
        main(["screen", job_id, "--json"])
        result = json.loads(capsys.readouterr().out)
        return next(c for c in result["checks"] if c["check"] == "title")

    assert title_check(on["id"])["level"] == "ok"
    check = title_check(off["id"])
    assert check["level"] == "ask" and "matches none of your track titles" in check["detail"]
    assert check["code"] == "function"
    assert title_check(placed["id"])["level"] == "note"

# ---------------------------------------------------------------- Pinpoint, Workday search, remote elsewhere


def pp_job(uid, title, city, deadline=None):
    return {"id": uid[:4], "title": title, "url": f"https://acme.pinpointhq.com/en/postings/{uid}",
            "deadline_at": deadline, "employment_type": "full_time", "workplace_type": "hybrid",
            "description": "<p>Plan campaigns. 2 years of experience.</p>", "compensation_visible": False,
            "location": {"city": city, "name": city, "province": city}}


def test_pinpoint_board_parses_and_drops_past_deadlines(router):
    live, old = "0" * 8 + "-1111-2222-3333-" + "4" * 12, "9" * 8 + "-1111-2222-3333-" + "4" * 12
    router.add(r"acme\.pinpointhq\.com/postings\.json", {"data": [
        pp_job(live, "Marketing Executive", "Dublin"),
        pp_job(old, "Marketing Coordinator", "Dublin", deadline="2020-01-01T23:59:59+00:00")]})
    assert ats.parse_url(f"https://acme.pinpointhq.com/en/postings/{live}") == ("pinpoint", "acme", live)
    assert board_from_url(f"https://acme.pinpointhq.com/postings/{live}") == ("pinpoint", "acme")
    assert ats_host("acme.pinpointhq.com") and not ats_host("www.pinpointhq.com")
    jobs = sources.fetch_board("pinpoint", "acme")
    assert [(j.title, j.location, j.source_id) for j in jobs] == [
        ("Marketing Executive", "Dublin", f"pinpoint:acme:{live}")]
    assert ats.get_one("pinpoint", "acme", live).title == "Marketing Executive"


def test_workday_with_keywords_searches_instead_of_paging(router, monkeypatch):
    seen = []

    def post(url, body, **kw):
        seen.append(body["searchText"])
        n = len(seen)
        return {"total": 5000, "jobPostings": [
            {"title": f"Marketing Executive {n}", "externalPath": f"/job/Dublin/M_{n}", "postedOn": "Posted Today",
             "locationsText": "Dublin, Ireland"},
            {"title": "Shared", "externalPath": "/job/Dublin/S_1", "postedOn": "Posted Today",
             "locationsText": "Dublin, Ireland"}]}
    monkeypatch.setattr(net, "post_json", post)
    jobs = sources.fetch_board("workday", "https://acme.wd3.myworkdayjobs.com/External",
                               keywords=["Marketing Executive", "Marketing Coordinator", " "])
    assert seen == ["Marketing Executive", "Marketing Coordinator"]   # one search page each, no paging
    assert sorted(j.title for j in jobs) == ["Marketing Executive 1", "Marketing Executive 2", "Shared"]


def test_remote_beside_another_country_is_that_country():
    import yaml
    from jobkit.config import Config
    from jobkit.filters import Filters
    raw = yaml.safe_load(CONFIG)
    raw["targets"]["remote"] = {"accept": True, "countries": []}
    f = Filters(Config(raw))
    assert f.location("Remote / Hybrid / Onsite, Turkey", "", None)[0] is None
    assert f.location("Remote", "", None)[0] is not None
    assert f.location("Remote / Hybrid, Dublin, Ireland", "", None)[0] is not None
