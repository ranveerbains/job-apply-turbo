"""Sweep pipeline: filters, dedupe, prescore, sources, watchlist, add and score. No network."""

import datetime as dt
import json
import sys
import types

import pytest

from jobkit import paths
from jobkit.cli import main
from jobkit.config import dump_yaml, load_config, load_yaml
from jobkit.errors import SourceError
from jobkit.filters import Filters
from jobkit.dedupe import TrackerIndex
from jobkit.models import Job
from jobkit.pipeline import load_health, plan_sources, read_watchlist, window_days
from jobkit.tracker import Tracker

TODAY = dt.date.today()
DAY = lambda n: (TODAY - dt.timedelta(days=n)).isoformat()  # noqa: E731

REGIONS = {
    "au": "country: AU\nname: Australia\nmatch: [australia, queensland, qld, nsw, sydney, brisbane]\n"
          "eligibility_phrases: [must have full australian working rights]\n",
    "gb": "country: GB\nname: United Kingdom\nmatch: [united kingdom, uk, england, london, reading]\n"
          "eligibility_phrases: [we are unable to offer visa sponsorship]\n",
    "ca": "country: CA\nname: Canada\nmatch: [canada, ontario, toronto, waterloo]\neligibility_phrases: []\n",
    "us": "country: US\nname: United States\nmatch: [united states, usa, us, new york, san francisco]\n",
}
PORTALS = """portals:
  - {match: myworkdayjobs.com, status: desk, lanes: serial_by_host, account: required, playbook: workday}
  - {match: boards.greenhouse.io, status: ok, lanes: parallel, account: none}
  - {match: jobs.lever.co, status: ok, lanes: parallel, account: none}
  - {match: accountwall.example, status: try, lanes: parallel, account: required}
"""
BOARDS = """company,ats,slug,industries,countries
Acme Cloud,greenhouse,acmecloud,saas,CA;US
Beta Pay,lever,betapay,fintech,
Gamma Health,ashby,gammahealth,healthcare,AU
Delta Works,greenhouse,deltaworks,saas,GB
"""


@pytest.fixture
def packs(tmp_path, monkeypatch):
    root = tmp_path / "packs"
    (root / "regions").mkdir(parents=True)
    for code, text in REGIONS.items():
        (root / "regions" / f"{code}.yaml").write_text(text)
    (root / "portals.yaml").write_text(PORTALS)
    (root / "ats_boards.csv").write_text(BOARDS)
    monkeypatch.setattr(paths, "PACKS", root)
    return root


def job(company, title, n, *, ats="greenhouse", slug="acmecloud", location="Toronto, ON", posted=None,
        desc="You will build Python services on PostgreSQL and Docker. 2+ years of experience required.",
        url=None, etype="", remote=None):
    url = url or (f"https://boards.greenhouse.io/{slug}/jobs/{n}" if ats == "greenhouse" else f"https://jobs.lever.co/{slug}/{n}")
    return Job(company=company, title=title, url=url, apply_url=url, location=location, source=ats,
               source_id=f"{ats}:{slug}:{n}", posted=posted if posted is not None else DAY(1),
               employment_type=etype, description=desc, remote=remote)


def fake_sources(boards, *, searches=None, live=None, detect=None):
    mod = types.ModuleType("jobkit.sources")
    mod.calls = {"board": [], "search": [], "detail": [], "live": []}

    def fetch_board(ats, slug, *, company="", since=None):
        mod.calls["board"].append((ats, slug, since))
        value = boards.get(f"{ats}:{slug}")
        if isinstance(value, Exception):
            raise value
        if value is None:
            raise SourceError(f"HTTP 404 for {slug}", status=404)
        return [Job.from_dict(j.to_dict()) for j in value]

    def fetch_search(name, query, *, secrets):
        mod.calls["search"].append((name, query))
        return [Job.from_dict(j.to_dict()) for j in (searches or {}).get(name, [])]

    def fetch_detail(j):
        mod.calls["detail"].append(j.source_id)
        j.description = j.description or "Details: Python and SQL."
        return j

    def check_live(url):
        mod.calls["live"].append(url)
        return (live or {}).get(url, True)

    def detect_board(url):
        return (detect or {}).get(url)

    mod.ATS_NAMES = ("greenhouse", "lever", "ashby")
    mod.fetch_board, mod.fetch_search, mod.fetch_detail = fetch_board, fetch_search, fetch_detail
    mod.check_live, mod.detect_board = check_live, detect_board
    mod.read_url = lambda url: job("Linked Co", "Backend Developer", 900, url=url)
    mod.probe = lambda name: []
    return mod


@pytest.fixture
def install(monkeypatch):
    def put(mod):
        monkeypatch.setitem(sys.modules, "jobkit.sources", mod)
        return mod
    return put


def cfg_of(ws, **targets):
    cfg = load_config(ws)
    cfg.data["targets"].update(targets)
    return cfg


def edit_config(ws, change):
    import yaml
    data = yaml.safe_load(ws.config.read_text())
    change(data)
    ws.config.write_text(yaml.safe_dump(data))


def read_json(capsys):
    return json.loads(capsys.readouterr().out)


# -- filters --------------------------------------------------------------------

def test_seniority_words_come_only_from_config(persona, packs):
    nurse = persona("nurse")
    cfg = load_config(nurse)
    cfg.data["tracks"][0]["titles"].append("Staff Nurse")
    f = Filters(cfg)
    staff = Job("Coastal Health", "Staff Nurse - Medical Ward", "u", location="Brisbane QLD")
    assert f.check(staff).keep, "a nurse keeps Staff Nurse unless she lists Staff"
    cfg.data["targets"]["seniority_exclude"].append("Staff")
    d = Filters(cfg).check(staff)
    assert (d.keep, d.reason) == (False, "seniority")


def test_title_include_near_miss_and_aliases(persona, packs):
    cfg = load_config(persona("developer"))
    f = Filters(cfg)
    d = f.check(Job("Acme", "Staff Software Engineer", "u", location="Toronto"))
    assert d.reason == "seniority"
    assert f.check(Job("Acme", "Sr. Backend Engineer", "u", location="Toronto")).reason == "seniority"
    miss = f.check(Job("Acme", "Data Engineer", "u", location="Toronto"))
    assert miss.reason == "title" and "close to" in miss.detail
    assert f.check(Job("Acme", "Backend Engineers (Payments)", "u", location="Toronto")).keep
    assert f.check(Job("Acme", "Backend Developer Intern", "u", location="Toronto")).reason == "employment_type"
    assert f.check(Job("Maplestack Software Inc.", "Backend Developer", "u", location="Toronto")).reason == "company_excluded"


@pytest.mark.parametrize("location,remote,kept,flag", [
    ("Toronto, ON", None, True, None),
    ("Waterloo, Ontario, Canada", None, True, None),
    ("Remote - Canada", None, True, None),
    ("Remote (US)", None, False, None),
    ("Remote", None, True, "remote: check which countries"),
    ("San Francisco, CA", None, False, None),
    ("Vancouver, Canada", None, False, None),
    ("New York; Toronto", None, True, None),
    ("", True, True, None),
])
def test_developer_locations(persona, packs, location, remote, kept, flag):
    f = Filters(load_config(persona("developer")))
    d = f.check(Job("Acme", "Backend Developer", "u", location=location, remote=remote))
    assert d.keep is kept, (location, d.reason, d.detail)
    if flag:
        assert flag in d.flags


def test_nurse_locations_rank_and_city_rules(persona, packs):
    f = Filters(load_config(persona("nurse")))
    rank = lambda loc: f.location(loc)[0]  # noqa: E731
    assert rank("Brisbane QLD") < rank("Logan, Queensland") < rank("Australia")
    assert rank("Sydney NSW") is None
    assert "city not stated" in f.location("Australia")[2]
    assert rank("Queensland, Australia") is None   # a region not listed in places
    assert rank("Remote") is None


def test_years_and_work_rights(persona, packs):
    ws = persona("accountant")
    cfg = load_config(ws)
    f = Filters(cfg)
    many = Job("Acme", "Management Accountant", "u", location="London", description="At least 5 years of experience in finance.")
    d = f.check(many)
    assert f.check_text(many, d).reason == "years"
    none = Job("Acme", "Management Accountant", "u", location="London", description="Join our finance team.")
    assert f.check_text(none, f.check(none)).keep
    cfg.data["targets"]["unstated_years"] = "skip"
    f2 = Filters(cfg)
    assert f2.check_text(none, f2.check(none)).reason == "years_unstated"
    cfg.data["targets"]["unstated_years"] = "apply"
    sponsor = Job("Acme", "Finance Analyst", "u", location="London, UK",
                  description="Please note we are unable to offer visa sponsorship for this role.")
    assert Filters(cfg).check_text(sponsor, Filters(cfg).check(sponsor)).keep
    cfg.data["work_rights"]["GB"]["needs_sponsorship"] = True
    f3 = Filters(cfg)
    assert f3.check_text(sponsor, f3.check(sponsor)).reason == "work_rights"


# -- dedupe ---------------------------------------------------------------------

def test_dedupe_checks_every_match_and_prefers_applied():
    rows = [
        {"id": "J0001", "company": "Acme Ltd", "role": "Backend Developer", "status": "backlog", "apply_url": "a", "source_id": ""},
        {"id": "J0002", "company": "Acme", "role": "Backend Developer - Toronto", "status": "applied", "apply_url": "b", "source_id": ""},
        {"id": "J0003", "company": "Acme", "role": "Backend Developer Platform Team", "status": "rejected", "apply_url": "c", "source_id": ""},
        {"id": "J0004", "company": "Acme", "role": "Data Analyst", "status": "closed", "apply_url": "d", "source_id": ""},
    ]
    index = TrackerIndex(rows)
    v = index.check(Job("Acme Inc", "Backend Developer", "x", location="Toronto"))
    assert v.duplicate.row_id == "J0002" and v.duplicate.why == "applied before"
    v2 = index.fuzzy("Acme", "Backend Developer, Platform Team Payments")
    assert v2.duplicate is None and [m.row_id for m in v2.similar] == ["J0003"]
    v3 = index.fuzzy("Acme", "Data Analyst")
    assert v3.duplicate is None and v3.similar[0].why == "re-posted?"
    assert index.exact(Job("Other", "Thing", "https://x", source_id="")) is None


# -- sweep ----------------------------------------------------------------------

def test_window_days():
    assert window_days("standard", None, None, TODAY) == 180
    assert window_days("quick", None, None, TODAY) == 3
    assert window_days("standard", DAY(5), None, TODAY) == 6
    assert window_days("quick", DAY(10), None, TODAY) == 3
    assert window_days("deep", DAY(2), None, TODAY) == 30
    assert window_days("deep", DAY(2), 7, TODAY) == 7


def test_plan_uses_industries_countries_config_and_watchlist(persona, packs):
    ws = persona("developer")
    cfg = load_config(ws)
    cfg.data["sources"]["boards"] = [{"company": "Own Pick", "ats": "ashby", "slug": "ownpick"}]
    cfg.data["sources"]["workday"] = [{"company": "Big Co", "url": "https://bigco.wd1.myworkdayjobs.com/Careers"}]
    cfg.data["sources"]["rss"] = [{"name": "feed", "url": "https://example.org/rss"}]
    cfg.data["sources"]["apis"]["adzuna"] = True
    (ws.state / "watchlist.csv").write_text("company,ats,slug,added,via\nWatched,lever,watched,2026-01-01,probe\n")
    keys = {s["key"] for s in plan_sources(ws, cfg)[0]}
    assert {"greenhouse:acmecloud", "lever:betapay", "ashby:ownpick", "lever:watched", "api:adzuna", "rss:feed",
            "workday:https://bigco.wd1.myworkdayjobs.com/Careers"} == keys
    quick = {s["key"] for s in plan_sources(ws, cfg, depth="quick")[0]}
    assert "rss:feed" not in quick and "api:adzuna" in quick
    only = plan_sources(ws, cfg, only=["greenhouse:somethingnew"])[0]
    assert [s["key"] for s in only] == ["greenhouse:somethingnew"]


def test_sweep_end_to_end(persona, packs, install, capsys):
    ws = persona("developer")
    with Tracker(ws).edit() as ed:
        ed.add(company="Acme Cloud", role="Platform Engineer", status="applied", applied=DAY(30))
    mod = install(fake_sources({
        "greenhouse:acmecloud": [
            job("Acme Cloud", "Backend Developer", 1, location="Toronto, ON"),
            job("Acme Cloud", "Backend Developer", 2, location="Waterloo, ON"),        # another city, same role
            job("Acme Cloud", "Senior Backend Developer", 3),                          # seniority
            job("Acme Cloud", "Platform Engineer", 4),                                 # applied before
            job("Acme Cloud", "Software Engineer", 5, posted=DAY(400)),                # too old
            job("Acme Cloud", "Software Engineer", 6, location="Remote (US)"),         # location
            job("Acme Cloud", "Site Reliability Engineer", 7, desc="Requires 8+ years of experience with Go."),
        ],
        "lever:betapay": SourceError("HTTP 500 for betapay", status=500),
    }))
    assert main(["sweep", "--explain"]) == 0
    out = capsys.readouterr().out
    assert "dropped" in out and "seniority" in out and "Senior Backend Developer" in out
    latest = (ws.sweeps / "latest.txt").read_text().strip()
    data = json.loads((ws.sweeps / latest / "candidates.json").read_text())
    titles = [(c["job"]["title"], c["job"]["location"]) for c in data["candidates"]]
    assert titles == [("Backend Developer", "Toronto, ON")]
    cand = data["candidates"][0]
    assert "also: Waterloo, ON" in cand["flags"] and cand["portal"] == "ok"
    assert cand["years_required"] == 2 and cand["prescore"] > 50 and cand["score"] is None
    assert "description" not in cand["job"]
    assert (ws.sweeps / latest / cand["jd"]).read_text().count("PostgreSQL") == 1
    assert data["dropped"] == {"seniority": 1, "duplicate": 1, "too_old": 1, "location": 1, "years": 1, "same_posting": 1}
    assert data["sources"]["lever:betapay"]["ok"] is False
    health = load_health(ws)
    assert health["lever:betapay"]["consecutive_failures"] == 1 and health["greenhouse:acmecloud"]["last_count"] == 7
    since = dict((s, d) for _, s, d in mod.calls["board"])["acmecloud"]
    assert since == DAY(180)   # first ever run backfills


def test_no_account_copy_wins_and_aggregator_results_are_verified(persona, packs, install):
    ws = persona("developer")
    cfg_change = lambda d: d["sources"].setdefault("apis", {}).update(adzuna=True)  # noqa: E731
    edit_config(ws, cfg_change)
    walled = job("Acme Cloud", "Backend Developer", 11, url="https://accountwall.example/acme/11", ats="adzuna", slug="x")
    walled.source_id = "adzuna:11"
    gone = job("Zeta", "Backend Developer", 12, url="https://zeta.example/jobs/12", ats="adzuna", slug="x")
    gone.source_id = "adzuna:12"
    fresh = job("Newco", "Backend Engineer", 13, url="https://jobs.lever.co/newco/13", ats="adzuna", slug="x")
    fresh.source_id = "adzuna:13"
    install(fake_sources({"greenhouse:acmecloud": [job("Acme Cloud", "Backend Developer", 1)], "lever:betapay": []},
                         searches={"adzuna": [walled, gone, fresh]},
                         live={"https://zeta.example/jobs/12": False},
                         detect={"https://jobs.lever.co/newco/13": ("lever", "newco")}))
    assert main(["sweep"]) == 0
    latest = (ws.sweeps / "latest.txt").read_text().strip()
    data = json.loads((ws.sweeps / latest / "candidates.json").read_text())
    by_company = {c["job"]["company"]: c for c in data["candidates"]}
    assert by_company["Acme Cloud"]["job"]["url"].startswith("https://boards.greenhouse.io")
    assert "Zeta" not in by_company and data["dropped"]["closed"] == 1
    assert [(r["ats"], r["slug"]) for r in read_watchlist(ws)] == [("lever", "newco")]
    assert data["watchlist_added"][0]["company"] == "Newco"
    assert "lever:newco" in {s["key"] for s in plan_sources(ws, load_config(ws))[0]}


def test_failing_sources_retire_and_all_failed_exits_1(persona, packs, install, capsys):
    ws = persona("developer")
    install(fake_sources({}))   # every board 404s
    for _ in range(3):
        assert main(["sweep", "--depth", "quick"]) == 1
    health = load_health(ws)
    assert health["greenhouse:acmecloud"]["retired"] and "404" in health["greenhouse:acmecloud"]["retired_reason"]
    out = capsys.readouterr().out
    assert "retired: greenhouse:acmecloud" in out
    assert main(["sources", "--json"]) == 0
    table = read_json(capsys)
    assert {r["source"]: r["state"] for r in table}["lever:betapay"] == "retired"
    assert main(["sweep"]) == 1   # every source is retired: as bad as every source failing


def test_sweep_uses_last_success_window(persona, packs, install):
    ws = persona("developer")
    mod = install(fake_sources({"greenhouse:acmecloud": [], "lever:betapay": []}))
    (ws.state / "sources.json").write_text(json.dumps({"greenhouse:acmecloud": {"last_success": DAY(4) + "T09:00:00"}}))
    assert main(["sweep"]) == 0
    since = {slug: s for _, slug, s in mod.calls["board"]}
    assert since == {"acmecloud": DAY(5), "betapay": DAY(180)}


def test_track_lookback_days_widens_the_window_for_that_track_only(persona, packs, install, capsys):
    ws = persona("developer")
    config = load_yaml(ws.config)
    config["tracks"][1]["lookback_days"] = 60          # platform roles stay open longer
    dump_yaml(ws.config, config)
    mod = install(fake_sources({"greenhouse:acmecloud": [
        job("Acme Cloud", "Platform Engineer", 1, posted=DAY(40)),
        job("Acme Cloud", "Backend Developer", 2, posted=DAY(40)),
        job("Acme Cloud", "Backend Engineer", 3, posted=DAY(2))]}))
    (ws.state / "sources.json").write_text(json.dumps({"greenhouse:acmecloud": {"last_success": DAY(4) + "T09:00:00"}}))
    assert main(["sweep", "--only", "greenhouse:acmecloud", "--json"]) == 0
    assert [s for _, _, s in mod.calls["board"]] == [DAY(60)]
    titles = {c["job"]["title"] for c in read_json(capsys)["candidates"]}
    assert titles == {"Platform Engineer", "Backend Engineer"}       # the old backend job keeps the normal window


# -- score and add ----------------------------------------------------------------

def test_score_validation_and_add_from_sweep_prefers_agent_score(persona, packs, install, capsys, tmp_path):
    ws = persona("developer")
    install(fake_sources({"greenhouse:acmecloud": [job("Acme Cloud", "Backend Developer", 1),
                                                   job("Acme Cloud", "Platform Engineer", 2)],
                          "lever:betapay": [job("Beta Pay", "Backend Engineer", 3, ats="lever", slug="betapay")]}))
    assert main(["sweep", "--json"]) == 0
    data = read_json(capsys)
    cands = {c["job"]["title"]: c for c in data["candidates"]}
    backend = cands["Backend Developer"]
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"score": 140, "verdict": "maybe"}))
    assert main(["score", backend["cid"], "--file", str(bad)]) == 1
    low = tmp_path / "low.json"
    low.write_text(json.dumps({"score": backend["prescore"] - 1, "verdict": "caveats", "track": "backend"}))
    assert main(["score", backend["cid"], "--file", str(low)]) == 0
    high = tmp_path / "high.json"
    high.write_text(json.dumps({"score": 99, "verdict": "apply", "years_required": 2, "track": "backend"}))
    assert main(["score", f"{data['run']}/{cands['Backend Engineer']['cid']}", "--file", str(high)]) == 0
    capsys.readouterr()
    assert main(["add", "--from-sweep", "--min-score", str(backend["prescore"]), "--json"]) == 0
    result = read_json(capsys)
    added = {a["role"] for a in result["added"]}
    assert "Backend Developer" not in added and "Backend Engineer" in added
    rows = Tracker(ws).rows()
    row = next(r for r in rows if r["role"] == "Backend Engineer")
    assert row["score"] == 99 and row["portal"] == "ok" and row["source_id"] == "lever:betapay:3"
    folder = ws.path / row["folder"]
    assert json.loads((folder / "score.json").read_text())["score"] == 99
    assert "PostgreSQL" in (folder / "jd.md").read_text()
    # idempotent: added candidates are marked and never added twice
    assert main(["add", "--from-sweep", "--json"]) == 0
    again = read_json(capsys)
    assert "Backend Engineer" not in {a["role"] for a in again["added"]}
    assert len(Tracker(ws).rows()) == 3
    # scoring a tracker job writes score.json and the Score column
    assert main(["score", row["id"], "--file", str(low)]) == 0
    assert Tracker(ws).get(row["id"])["score"] == backend["prescore"] - 1


def test_add_url_and_jd_file(persona, packs, install, tmp_path, capsys):
    ws = persona("developer")
    install(fake_sources({}, live={"https://gone.example/1": False},
                         detect={"https://jobs.lever.co/linked/5": ("lever", "linked")}))
    assert main(["add", "https://gone.example/1"]) == 1
    sys.modules["jobkit.sources"].read_url = lambda url: (_ for _ in ()).throw(SourceError("closed", status=404))
    assert main(["add", "https://other.example/2"]) == 1          # read_url says closed
    sys.modules["jobkit.sources"].read_url = lambda url: (_ for _ in ()).throw(SourceError("HTTP 403"))
    assert main(["add", "https://other.example/3"]) == 4          # unreadable: a human is needed
    sys.modules["jobkit.sources"].read_url = lambda url: job("Linked Co", "Backend Developer", 900, url=url)
    assert main(["add", "https://jobs.lever.co/linked/5"]) == 0
    assert [r["slug"] for r in read_watchlist(ws)] == ["linked"]
    assert main(["add", "https://jobs.lever.co/linked/5"]) == 1   # duplicate
    ad = tmp_path / "ad.md"
    ad.write_text("We need a backend developer. Minimum 6 years of experience.")
    capsys.readouterr()
    assert main(["add", "--jd-file", str(ad), "--company", "Paper Co", "--role", "Backend Developer",
                 "--location", "Toronto", "--json"]) == 0
    added = read_json(capsys)["added"][0]
    assert any("years" in f for f in added["flags"])
    assert [r["company"] for r in Tracker(ws).rows()] == ["Linked Co", "Paper Co"]


# -- boards the user names for agents ----------------------------------------------

def test_agent_boards_listed_every_sweep_and_manual_flagged_not_searched(persona, packs, install, capsys):
    ws = persona("developer")
    edit_config(ws, lambda d: d["sources"].update(
        agent_boards=[{"name": "Niche Jobs", "url": "https://niche.example/jobs", "notes": "use /pm-jobs"},
                      {"name": "Signed In Board", "url": "https://signed.example", "browser": True}],
        manual=[{"name": "Paper Board", "url": "https://paper.example"}]))
    install(fake_sources({"greenhouse:acmecloud": [job("Acme Cloud", "Backend Developer", 1)]}))
    assert main(["sweep"]) == 0
    out = capsys.readouterr().out
    # listed even though the scripted sweep found enough (coverage not thin)
    assert "your boards for researcher agents" in out and "Niche Jobs" in out and "Signed In Board (browser)" in out
    assert "not searched, links only (sources.manual, 1): Paper Board" in out
    latest = (ws.sweeps / "latest.txt").read_text().strip()
    cover = json.loads((ws.sweeps / latest / "candidates.json").read_text())["coverage"]
    own = [b for b in cover["for_agents"] if b["own"]]
    assert [b["name"] for b in own] == ["Niche Jobs", "Signed In Board"]
    assert own[0]["notes"] == "use /pm-jobs" and own[1]["browser"] is True
    assert cover["for_agents"][:2] == own


def test_agent_boards_are_validated(persona):
    ws = persona("developer")
    edit_config(ws, lambda d: d["sources"].update(agent_boards=[{"name": "", "url": "http://x.example"}]))
    from jobkit.config import validate
    errors = validate(load_config(ws, strict=False).data)
    assert any("sources.agent_boards" in e for e in errors)
