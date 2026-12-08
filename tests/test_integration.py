"""Whole-system checks: pieces built separately that must agree with each other.

No network. The concurrency test runs real `./jk` processes against one workspace."""

import json
import os
import subprocess
import sys
import urllib.error
from concurrent.futures import ThreadPoolExecutor

import pytest
import yaml

from jobkit import net, portals, runstate
from jobkit.cli import main
from jobkit.commands import dashboard
from jobkit.config import Config, dump_yaml, load_yaml
from jobkit.filters import Filters
from jobkit.jobfolder import add_job
from jobkit.models import Job, SearchQuery
from jobkit.paths import PACKS, ROOT
from jobkit.sources import search
from jobkit.tracker import Tracker

REAL_REQUEST = net.request          # saved before the autouse fixture blocks the network
PERSONAS = ROOT / "examples" / "personas"
LINKEDIN_URL = "https://www.linkedin.com/jobs/view/4000000001"


def set_config(ws, **changes):
    data = load_yaml(ws.config)
    for dotted, value in changes.items():
        node = data
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    dump_yaml(ws.config, data)


def add(ws, company, title="Backend Developer", url="https://boards.greenhouse.io/examplewidgets/jobs/1", **fields):
    with Tracker(ws).edit() as editor:
        row = add_job(ws, editor, Job(company=company, title=title, url=url, apply_url=url, country="CA",
                                      location="Toronto", description="Build Python services."), **fields)
    return row["id"]


def jk(args, capsys):
    capsys.readouterr()
    code = main(args)
    out = capsys.readouterr()
    return code, out.out + out.err


# ---------------------------------------------------------------- packs agree with code

def _pack_boards():
    for path in sorted((PACKS / "regions").glob("*.yaml")) + sorted((PACKS / "fields").glob("*.yaml")):
        for board in (yaml.safe_load(path.read_text(encoding="utf-8")) or {}).get("job_boards") or []:
            yield path.name, board


def test_every_scripted_pack_board_has_an_adapter():
    """`access: api` or `rss` promises the sweep reads it; anything else is honest `browser` or `manual`."""
    for name, board in _pack_boards():
        access = board.get("access", "browser")
        assert access in ("api", "rss", "browser", "manual"), (name, board["name"])
        if access == "api":
            assert board.get("adapter") in search.SEARCH_NAMES and board["adapter"] != "rss", (name, board["name"])
        if access == "rss":
            assert board.get("adapter") == "rss" and board["url"].startswith("https://"), (name, board["name"])


def test_every_region_pack_names_its_remote_regions():
    for path in sorted((PACKS / "regions").glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data.get("remote_regions"), path.name


def test_config_template_lists_every_search_api():
    skeleton = yaml.safe_load((ROOT / "jobkit" / "templates" / "config.skeleton.yaml").read_text(encoding="utf-8"))
    assert set(skeleton["sources"]["apis"]) == {n for n in search.SEARCH_NAMES if n != "rss"}


# ---------------------------------------------------------------- LinkedIn consent

def test_linkedin_is_never_automated_unless_browser_mode(persona, capsys):
    ws = persona("developer")
    # Even a workspace rule saying LinkedIn is fine cannot switch it on: only sources.linkedin.mode can.
    ws.portals.write_text("portals:\n  - {match: linkedin.com, status: ok, lanes: parallel, account: none}\n",
                          encoding="utf-8")
    for mode in ("links", "off", None):
        set_config(ws, **{"sources.linkedin.mode": mode})
        assert portals.lookup(LINKEDIN_URL, portals.load_rules(ws))["status"] == "never", mode

    job_id = add(ws, "Example Widgets", url=LINKEDIN_URL)
    other = add(ws, "Other Co", url="https://boards.greenhouse.io/otherco/jobs/2")
    set_config(ws, **{"sources.linkedin.mode": "links"})
    assert main(["run", "start", "--count", "5", "--parallel", "2"]) == 0
    code, out = jk(["run", "next", "--n", "5", "--json"], capsys)
    claimed = [c["id"] for c in json.loads(out)["claimed"]]
    assert job_id not in claimed and other in claimed

    with runstate.edit(ws) as run:                 # even if something claimed it, the gate says no
        run["claims"][job_id] = {"lane_keys": [], "at": "2026-01-01T09:00:00"}
    code, out = jk(["gate", job_id], capsys)
    assert code == 1 and "linkedin.com" in out

    set_config(ws, **{"sources.linkedin.mode": "browser"})
    ws.portals.write_text("portals: []\n", encoding="utf-8")
    rule = portals.lookup(LINKEDIN_URL, portals.load_rules(ws))
    assert rule["status"] == "try" and rule["origin"] == "pack"


# ---------------------------------------------------------------- runs: modes, ready, practice

def test_browser_none_runs_are_never_mode(persona, capsys):
    ws = persona("developer")
    set_config(ws, **{"run.browser": "none", "run.submit": "auto"})
    code, out = jk(["run", "start", "--count", "3"], capsys)
    assert code == 0 and runstate.load(ws)["submit_mode"] == "never"


@pytest.mark.parametrize("mode", ["ask", "never"])
def test_ready_job_keeps_its_place_and_counts_in_ask_and_never(persona, capsys, mode):
    ws = persona("developer")
    set_config(ws, **{"run.submit": mode})
    a = add(ws, "Alpha Co", url="https://boards.greenhouse.io/alpha/jobs/1")
    b = add(ws, "Beta Co", url="https://boards.greenhouse.io/beta/jobs/2")
    assert main(["run", "start", "--count", "1", "--parallel", "2"]) == 0
    code, out = jk(["run", "next", "--json"], capsys)
    first = json.loads(out)["claimed"][0]["id"]
    assert main(["record", first, "ready"]) == 0

    code, out = jk(["run", "next"], capsys)
    assert code == 1 and "count is used up" in out          # ready counts toward the run's number
    code, out = jk(["run", "release", first], capsys)
    assert code == 0 and first in runstate.load(ws)["claims"]
    assert Tracker(ws).get(first)["status"] == "ready"
    assert Tracker(ws).get(b if first == a else a)["status"] == "backlog"


def test_ready_job_frees_its_lane_in_auto_mode(persona, capsys):
    ws = persona("developer")
    set_config(ws, **{"run.submit": "auto"})
    add(ws, "Alpha Co", url="https://boards.greenhouse.io/alpha/jobs/1")
    add(ws, "Beta Co", url="https://boards.greenhouse.io/beta/jobs/2")
    assert main(["run", "start", "--count", "2", "--parallel", "1"]) == 0
    code, out = jk(["run", "next", "--json"], capsys)
    first = json.loads(out)["claimed"][0]["id"]
    code, out = jk(["run", "next"], capsys)
    assert code == 1                                          # the only lane is busy
    assert main(["record", first, "ready"]) == 0
    code, out = jk(["run", "next", "--json"], capsys)
    assert code == 0 and json.loads(out)["claimed"]          # ready no longer occupies a lane


def test_practice_runs_and_real_runs_never_mix(persona, capsys):
    ws = persona("developer")
    real = add(ws, "Real Employer")
    assert main(["practice", "seed", "--count", "2"]) == 0
    assert main(["run", "start", "--practice", "--count", "5", "--parallel", "5"]) == 0
    code, out = jk(["run", "next", "--n", "5", "--json"], capsys)
    ids = [c["id"] for c in json.loads(out)["claimed"]]
    assert ids and real not in ids
    assert all(Tracker(ws).get(i)["source"] == "practice" for i in ids)
    assert main(["run", "end"]) == 0

    assert main(["run", "start", "--count", "5", "--parallel", "5"]) == 0
    code, out = jk(["run", "next", "--n", "5", "--json"], capsys)
    assert [c["id"] for c in json.loads(out)["claimed"]] == [real]
    with runstate.edit(ws) as run:
        run["claims"][ids[0]] = {"lane_keys": [], "at": "2026-01-01T09:00:00"}
    code, out = jk(["gate", ids[0]], capsys)
    assert code == 1 and "practice" in out


def test_ten_lanes_at_once_lose_nothing_and_never_double_claim(persona, tmp_path):
    """Ten real processes claim and record against one workspace at the same moment."""
    ws = persona("developer")
    assert main(["practice", "seed", "--count", "10"]) == 0
    assert main(["run", "start", "--practice", "--count", "10", "--parallel", "10"]) == 0
    env = dict(os.environ, JOBKIT_WORKSPACE=str(ws.path), PYTHONDONTWRITEBYTECODE="1")
    boot = f"import sys; sys.path.insert(0, {str(ROOT)!r}); from jobkit.cli import main; sys.exit(main(sys.argv[1:]))"

    def cli(*args):
        p = subprocess.run([sys.executable, "-c", boot, *args], env=env, capture_output=True, text=True, timeout=120)
        return p.returncode, p.stdout

    with ThreadPoolExecutor(10) as pool:
        results = list(pool.map(lambda _: cli("run", "next", "--json"), range(10)))
    claimed = [c["id"] for code, out in results if code == 0 for c in json.loads(out)["claimed"]]
    assert len(claimed) == len(set(claimed)) == 10
    with ThreadPoolExecutor(10) as pool:
        codes = list(pool.map(lambda i: cli("record", i, "flagged", "--code", "other", "--reason", "lane test")[0],
                              claimed))
    assert codes == [0] * 10
    rows = Tracker(ws).rows()
    assert len(rows) == 10 and {r["status"] for r in rows} == {"flagged"}
    assert runstate.load(ws)["claims"] == {}
    assert not list(ws.path.rglob("*.lock"))


# ---------------------------------------------------------------- sweep coverage, locations, sources

def test_sweep_with_nothing_scripted_still_points_somewhere(persona, capsys):
    ws = persona("nurse")
    set_config(ws, sources={"linkedin": {"mode": "off"}})
    code, out = jk(["sweep"], capsys)
    assert code == 0 and "coverage: no company board" in out
    run = (ws.sweeps / "latest.txt").read_text(encoding="utf-8").strip()
    cover = json.loads((ws.sweeps / run / "candidates.json").read_text(encoding="utf-8"))["coverage"]
    assert cover["thin"] and not cover["scripted_sources"]
    assert "Mater careers feed" in [f["name"] for f in cover["suggest_rss"]]   # AU healthcare feed, not yet on
    assert "nhsjobs" not in cover["suggest_keyless_apis"]                      # England only

    set_config(ws, **{"targets.locations": [{"country": "GB", "places": ["London"]}],
                      "work_rights": {"GB": {"status": "citizen"}}})
    code, out = jk(["sweep"], capsys)
    assert "nhsjobs" in out


@pytest.mark.parametrize("where, kept", [
    ("Remote - EMEA", False), ("Remote (Europe)", False), ("Remote, APAC", False),
    ("Remote, Americas", True), ("Remote - North America", True), ("Toronto, ON", True), ("London, UK", False)])
def test_remote_regions_follow_the_users_countries(where, kept):
    cfg = Config(yaml.safe_load((PERSONAS / "developer" / "config.yaml").read_text(encoding="utf-8")))
    assert (Filters(cfg).location(where, "", None)[0] is not None) == kept


def test_country_then_place_feeds_are_one_place():
    cfg = Config(yaml.safe_load((PERSONAS / "nurse" / "config.yaml").read_text(encoding="utf-8")))
    filters = Filters(cfg)
    assert filters.location("Australia|South Brisbane", "", None)[0] is not None
    assert filters.location("Australia|Townsville", "", None)[0] is None


def test_greenhouse_hosts_share_one_lane():
    rules = portals.load_rules()
    keys = {tuple(portals.lane_keys(url, "Acme", portals.lookup(url, rules)))
            for url in ("https://boards.greenhouse.io/acme/jobs/1", "https://job-boards.greenhouse.io/acme/jobs/2")}
    assert len(keys) == 1


NHS_XML = b"""<?xml version='1.0' encoding='UTF-8'?><nhsJobs><vacancyDetails><id>5752595</id>
<title>Registered Nurse</title><description>Ward nurse.</description><employer>Example NHS Trust</employer>
<type>Permanent</type><salary>&#163;31,000</salary><postDate>2026-11-26T06:08:40.0016</postDate>
<url>https://beta.jobs.nhs.uk/candidate/jobadvert/X1</url><locations><location>London, NW8 0HJ</location></locations>
</vacancyDetails><totalPages>1</totalPages></nhsJobs>"""


def test_nhs_jobs_adapter_reads_the_xml(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "request", lambda url, **kw: calls.append(url) or NHS_XML)
    query = SearchQuery(keywords=["Registered Nurse"], locations=[{"country": "GB", "places": ["London"]}])
    jobs = search.search_nhsjobs(query)
    assert [(j.company, j.title, j.location, j.posted, j.employment_type, j.country) for j in jobs] == [
        ("Example NHS Trust", "Registered Nurse", "London, NW8 0HJ", "2026-11-26", "full_time", "GB")]
    assert "location=London" in calls[0] and "keyword=Registered+Nurse" in calls[0]
    assert search.search_nhsjobs(SearchQuery(keywords=["Nurse"], locations=[{"country": "AU"}])) == []


def test_rate_limits_wait_as_the_server_asks(monkeypatch):
    waits, tries = [], []

    def throttled(req, timeout):
        tries.append(1)
        raise urllib.error.HTTPError(req.full_url, 429, "Too Many Requests", {"Retry-After": "12"}, None)

    monkeypatch.setattr(net, "_open", throttled)
    monkeypatch.setattr(net, "check_url", lambda url: None)   # no DNS lookup in tests
    monkeypatch.setattr(net.time, "sleep", waits.append)
    with pytest.raises(Exception, match="429"):
        REAL_REQUEST("https://example.invalid/jobs")
    assert len(tries) == 3 and waits == [12.0, 12.0]


# ---------------------------------------------------------------- adding and the dashboard

def test_add_from_sweep_only_scored_and_a_few_per_employer(persona, capsys):
    ws = persona("developer")
    run = "20260101T0900"
    (ws.sweeps / run).mkdir(parents=True)

    def cand(n, company, score=None):
        job = Job(company=company, title=f"Developer {n}", url=f"https://boards.greenhouse.io/x/jobs/{n}",
                  apply_url=f"https://boards.greenhouse.io/x/jobs/{n}", country="CA", location="Toronto")
        scored = {"score": score, "verdict": "apply"} if score else None
        return {"cid": f"c{n:04d}", "job": job.to_dict(), "prescore": 80, "score": scored, "flags": []}

    cands = [cand(1, "Big Co", 90), cand(2, "Big Co", 85), cand(3, "Big Co", 88), cand(4, "Small Co", 75),
             cand(5, "Unscored Co")]
    (ws.sweeps / run / "candidates.json").write_text(json.dumps({"candidates": cands}), encoding="utf-8")
    (ws.sweeps / "latest.txt").write_text(run, encoding="utf-8")
    code, out = jk(["add", "--from-sweep", run, "--scored", "--min-score", "70", "--per-company", "2"], capsys)
    assert code == 0
    added = sorted((r["company"], r["role"]) for r in Tracker(ws).rows())
    assert added == [("Big Co", "Developer 1"), ("Big Co", "Developer 3"), ("Small Co", "Developer 4")]
    assert "not scored" in out and "over 2 for Big Co" in out


def test_add_a_saved_ad_with_its_link(persona, tmp_path, capsys):
    ws = persona("developer")
    ad = tmp_path / "ad.md"
    ad.write_text("Backend Developer at Example Widgets, Toronto. Python and SQL.", encoding="utf-8")
    code, out = jk(["add", "--jd-file", str(ad), "--company", "Example Widgets", "--role", "Backend Developer",
                    "--url", "https://boards.greenhouse.io/examplewidgets/jobs/9"], capsys)
    assert code == 0
    row = Tracker(ws).rows()[0]
    assert row["apply_url"] == "https://boards.greenhouse.io/examplewidgets/jobs/9"


def test_dashboard_lists_manual_boards_safely():
    html = dashboard.render([], manual=[{"name": "<b>SEEK</b>", "url": "https://www.seek.com.au/?a=1&b=2"},
                                        {"name": "Bad", "url": "javascript:alert(1)"}])
    assert "\\u003cb\\u003eSEEK" in html and "a=1\\u0026b=2" in html and "<b>SEEK" not in html
    assert "javascript:" not in html


# ---------------------------------------------------------------- the worked examples are finished setups

@pytest.mark.parametrize("name", ["developer", "nurse", "accountant"])
def test_persona_folders_pass_setup_check(ws, name, capsys):
    for item in ("config.yaml", "resume.yaml", "facts.md", "stories.md", "setup.yaml"):
        (ws.path / item).write_bytes((PERSONAS / name / item).read_bytes())
    (ws.uploads / "cv.md").write_bytes((PERSONAS / name / "cv.md").read_bytes())
    code, out = jk(["setup-check"], capsys)
    assert code == 0, out
