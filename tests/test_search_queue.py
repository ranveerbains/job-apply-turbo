"""Queue, screen, apply-run claims, recheck and import-history. No network."""

import datetime as dt
import json
import sys
import threading
import types

import pytest

from jobkit import paths, runstate
from jobkit.cli import main
from jobkit.jobfolder import add_job, folder_for
from jobkit.models import Job
from jobkit.tracker import Tracker

TODAY = dt.date.today()
DAY = lambda n: (TODAY - dt.timedelta(days=n)).isoformat()  # noqa: E731
PORTALS = """portals:
  - {match: deskonly.example, status: desk, lanes: serial_by_host, account: required, playbook: deskportal}
  - {match: blocked.example, status: never, lanes: parallel}
  - {match: shared.example, status: ok, lanes: serial_by_host, account: none}
  - {match: open.example, status: ok, lanes: parallel, account: none}
"""


@pytest.fixture
def packs(tmp_path, monkeypatch):
    root = tmp_path / "packs"
    (root / "regions").mkdir(parents=True)
    (root / "regions" / "gb.yaml").write_text(
        "country: GB\nname: United Kingdom\nmatch: [united kingdom, uk, london, reading]\n"
        "eligibility_phrases: [we are unable to offer visa sponsorship]\n")
    (root / "portals.yaml").write_text(PORTALS)
    monkeypatch.setattr(paths, "PACKS", root)
    return root


@pytest.fixture
def acct(persona, packs):
    """The accountant persona: max 3 years, cap 2 per company in 180 days, London."""
    return persona("accountant")


def seed(ws, jobs):
    """jobs: dicts with company, role, url and optional desc, status, applied, posted, score."""
    ids = []
    with Tracker(ws).edit() as ed:
        for spec in jobs:
            j = Job(company=spec["company"], title=spec["role"], url=spec["url"], apply_url=spec.get("apply_url", spec["url"]),
                    location=spec.get("location", "London"), country="GB", posted=spec.get("posted", DAY(2)),
                    description=spec.get("desc", "Join our finance team."), source_id=spec.get("source_id", ""))
            row = add_job(ws, ed, j)
            if spec.get("status"):
                ed.set_status(row["id"], spec["status"], force=True)
            if spec.get("applied"):
                ed.update(row["id"], applied=spec["applied"])
            if spec.get("score") is not None:
                folder = folder_for(ws, row)
                folder.write_json(folder.score, spec["score"])
            ids.append(row["id"])
    return ids


def out_json(capsys):
    return json.loads(capsys.readouterr().out)


def test_queue_order_and_desk_mode(acct, capsys):
    ids = seed(acct, [
        {"company": "Unstated Co", "role": "Finance Analyst", "url": "https://open.example/1"},
        {"company": "Over Co", "role": "Finance Analyst", "url": "https://open.example/2",
         "desc": "Minimum 6 years of experience required."},
        {"company": "Within Low", "role": "Finance Analyst", "url": "https://open.example/3",
         "desc": "2 years of experience required.", "score": {"score": 60, "verdict": "apply"}},
        {"company": "Within High", "role": "Finance Analyst", "url": "https://open.example/4",
         "desc": "At least 3 years of experience.", "score": {"score": 85, "verdict": "apply"}},
        {"company": "Desk Co", "role": "Finance Analyst", "url": "https://deskonly.example/5",
         "desc": "1 year of experience required."},
        {"company": "Never Co", "role": "Finance Analyst", "url": "https://blocked.example/6"},
        {"company": "Skip Co", "role": "Finance Analyst", "url": "https://open.example/7",
         "score": {"score": 20, "verdict": "skip", "reason_code": "domain"}},
        {"company": "Same Track", "role": "Management Accountant", "url": "https://open.example/8",
         "desc": "2 years of experience required."},
    ])
    assert main(["queue", "--json", "--desk", "desk"]) == 0
    data = out_json(capsys)
    order = [q["company"] for q in data["queue"]]
    assert order == ["Within High", "Within Low", "Desk Co", "Same Track", "Unstated Co", "Over Co"]
    assert data["queue"][0]["lane_keys"] == ["company:within high"]
    assert {h["company"] for h in data["hidden"]} == {"Never Co", "Skip Co"}
    assert main(["queue", "--json", "--desk", "away"]) == 0
    away = out_json(capsys)
    assert "Desk Co" not in [q["company"] for q in away["queue"]]
    assert ids


def test_screen_cap_years_eligibility_duplicates(acct, capsys):
    ids = seed(acct, [
        {"company": "Capped plc", "role": "Finance Analyst", "url": "https://open.example/a", "status": "applied", "applied": DAY(10)},
        {"company": "Capped", "role": "FP&A Analyst", "url": "https://open.example/b", "status": "applied", "applied": DAY(20)},
        {"company": "Capped", "role": "Management Accountant", "url": "https://open.example/c"},
        {"company": "Old Cap", "role": "Finance Analyst", "url": "https://open.example/d", "status": "applied", "applied": DAY(400)},
        {"company": "Old Cap", "role": "Financial Analyst", "url": "https://open.example/e", "status": "applied", "applied": DAY(300)},
        {"company": "Old Cap", "role": "Management Accountant", "url": "https://open.example/f"},
        {"company": "Again Ltd", "role": "Finance Analyst", "url": "https://open.example/g", "status": "applied", "applied": DAY(5)},
        {"company": "Again", "role": "Finance Analyst - London", "url": "https://open.example/h"},
        {"company": "Sponsor Co", "role": "Finance Analyst", "url": "https://open.example/i",
         "desc": "Sadly we are unable to offer visa sponsorship."},
    ])
    capped, old_cap, again, sponsor = ids[2], ids[5], ids[7], ids[8]
    assert main(["screen", capped]) == 1
    assert "cap" in capsys.readouterr().out
    assert main(["screen", old_cap]) == 0
    capsys.readouterr()
    assert main(["screen", again, "--json"]) == 1
    checks = {c["check"]: c for c in out_json(capsys)["checks"]}
    assert checks["duplicate"]["level"] == "block" and "applied before" in checks["duplicate"]["detail"]
    # an override raises the cap for one company
    import yaml
    data = yaml.safe_load(acct.config.read_text())
    data["targets"]["company_cap"] = {"roles": 2, "days": 180, "overrides": {"Capped": 3}}
    data["work_rights"]["GB"]["needs_sponsorship"] = True
    acct.config.write_text(yaml.safe_dump(data))
    assert main(["screen", capped]) == 0
    assert main(["screen", sponsor, "--json"]) == 1
    capsys.readouterr()


def test_run_claims_respect_company_host_count_and_parallel(acct, capsys):
    ids = seed(acct, [
        {"company": "One", "role": "Finance Analyst", "url": "https://open.example/1", "desc": "1 year of experience required."},
        {"company": "One", "role": "Management Accountant", "url": "https://open.example/2", "desc": "1 year of experience required."},
        {"company": "Two", "role": "Finance Analyst", "url": "https://shared.example/two/3", "desc": "1 year of experience required."},
        {"company": "Three", "role": "Finance Analyst", "url": "https://shared.example/three/4", "desc": "1 year of experience required."},
        {"company": "Four", "role": "Finance Analyst", "url": "https://deskonly.example/5", "desc": "1 year of experience required."},
        {"company": "Five", "role": "Finance Analyst", "url": "https://open.example/6"},
    ])
    assert main(["run", "start", "--count", "3", "--parallel", "11"]) == 2
    assert main(["run", "next"]) == 1            # no run yet
    assert main(["run", "start", "--count", "3", "--parallel", "5"]) == 0
    assert runstate.active(acct)["submit_mode"] == "never"   # from the persona's config
    assert main(["run", "start", "--count", "3"]) == 1       # one run at a time
    capsys.readouterr()
    assert main(["run", "next", "--n", "5", "--json"]) == 0
    got = out_json(capsys)
    claimed = [c["id"] for c in got["claimed"]]
    assert len(claimed) == 3                                  # count 3, never more
    companies = [c["company"] for c in got["claimed"]]
    assert len(set(companies)) == 3 and "Four" not in companies   # away: no desk portal
    hosts = [k for c in got["claimed"] for k in c["lane_keys"] if k.startswith("host:")]
    assert len(hosts) == len(set(hosts))
    rows = {r["id"]: r for r in Tracker(acct).rows()}
    assert all(rows[i]["status"] == "claimed" for i in claimed)
    assert main(["run", "next"]) == 1                         # count used up
    # release: back to backlog only while still claimed
    first, second = claimed[0], claimed[1]
    with Tracker(acct).edit() as ed:
        ed.set_status(second, "submitting")
    assert main(["run", "release", first]) == 0
    assert main(["run", "release", second]) == 0
    rows = {r["id"]: r for r in Tracker(acct).rows()}
    assert rows[first]["status"] == "backlog" and rows[second]["status"] == "submitting"
    assert first not in runstate.load(acct)["claims"]
    assert main(["run", "end"]) == 0
    rows = {r["id"]: r for r in Tracker(acct).rows()}
    assert claimed[2] in rows and rows[claimed[2]]["status"] == "backlog"
    assert ids


def test_parallel_claims_never_overlap(acct):
    seed(acct, [{"company": f"Firm {n}", "role": "Finance Analyst", "url": f"https://shared.example/{n}",
                 "desc": "1 year of experience required."} for n in range(4)]
         + [{"company": f"Firm {n}", "role": "Finance Analyst", "url": f"https://open.example/{n}",
             "desc": "1 year of experience required."} for n in range(4, 8)])
    assert main(["run", "start", "--count", "8", "--parallel", "8"]) == 0
    results = []
    threads = [threading.Thread(target=lambda: results.append(main(["run", "next", "--n", "2"]))) for _ in range(5)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    claims = runstate.load(acct)["claims"]
    keys = [k for c in claims.values() for k in c["lane_keys"]]
    assert len(keys) == len(set(keys))                        # no company or serial host twice
    assert sum(1 for k in keys if k.startswith("host:shared.example")) == 1
    assert len(claims) == 5                                   # 4 open + 1 shared host
    claimed = [r for r in Tracker(acct).rows() if r["status"] == "claimed"]
    assert sorted(r["id"] for r in claimed) == sorted(claims)


def test_recheck_closes_only_definite_gone(acct, monkeypatch, capsys):
    ids = seed(acct, [{"company": c, "role": "Finance Analyst", "url": f"https://open.example/{c}"}
                      for c in ("Live", "Gone", "Unknown")])
    mod = types.ModuleType("jobkit.sources")
    mod.check_live = lambda url: {"https://open.example/Gone": False, "https://open.example/Unknown": None}.get(url, True)
    mod.greenhouse_jid = lambda url: ""
    monkeypatch.setitem(sys.modules, "jobkit.sources", mod)
    assert main(["recheck", "--json"]) == 0
    out = out_json(capsys)
    assert out["closed"] == [ids[1]] and out["unknown"] == [ids[2]]
    statuses = [r["status"] for r in Tracker(acct).rows()]
    assert statuses == ["backlog", "closed", "backlog"]


def test_recheck_asks_greenhouse_about_gh_jid_on_employer_pages(acct, packs, monkeypatch, capsys):
    from jobkit import net, sources
    from jobkit.errors import SourceError
    (packs / "ats_boards.csv").write_text("company,ats,slug,industries,countries\n"
                                          "Contoso Finance,greenhouse,contoso,finance,GB\n"
                                          "Litware,greenhouse,litware,finance,GB\n")
    api = "https://boards-api.greenhouse.io/v1/boards/"
    ids = seed(acct, [
        {"company": "Fabrikam", "role": "Finance Analyst", "url": "https://www.fabrikam.example/apply/7001?gh_jid=7001",
         "source_id": "greenhouse:fabrikam:7001"},                    # board from the source id: 200, live
        {"company": "Contoso Finance", "role": "Finance Analyst",
         "url": "https://contoso.example/careers/job?gh_jid=7002"},   # pack board, 404, board confirmed: closed
        {"company": "Litware", "role": "Finance Analyst",
         "url": "https://www.litware.example/jobs?gh_jid=7004"},      # pack board, 404, links elsewhere: not closed
        {"company": "Nobody Ltd", "role": "Finance Analyst", "url": "https://nobody.example/jobs?gh_jid=7003"},
        {"company": "Plain Co", "role": "Finance Analyst", "url": "https://open.example/plain"},
        {"company": "Contoso Finance", "role": "Credit Analyst", "url": "https://contoso.example/job?gh_jid=7005",
         "apply_url": "https://open.example/lever-live"},             # another live ATS in apply_url wins
        {"company": "Contoso Finance", "role": "Tax Analyst", "url": "https://contoso.example/job?gh_jid=7006",
         "apply_url": "https://open.example/unsure"},                 # apply link cannot tell: source gh_jid used
    ])
    asked = []

    def request(url, **kwargs):
        asked.append(url)
        allowed = net._HOST_GUARD[0]                                  # only the Greenhouse API inside the guard
        assert allowed("boards-api.greenhouse.io") and not allowed("contoso.example")
        if url == api + "fabrikam/jobs/7001":
            return json.dumps({"id": 7001, "title": "Finance Analyst", "location": {"name": "London"}}).encode()
        if url == api + "contoso/jobs":
            return json.dumps({"jobs": [{"absolute_url": "https://contoso.example/careers/job?gh_jid=1"}]}).encode()
        if url == api + "litware/jobs":
            return json.dumps({"jobs": [{"absolute_url": "https://job-boards.greenhouse.io/litware/jobs/1"}]}).encode()
        raise SourceError(f"HTTP 404 for {url}", status=404)

    monkeypatch.setattr(net, "request", request)
    pages = []
    monkeypatch.setattr(sources, "check_live", lambda url: pages.append(url) or {
        "https://open.example/plain": True, "https://open.example/lever-live": True}.get(url))
    assert main(["recheck", "--json"]) == 0
    out = out_json(capsys)
    assert sorted(out["closed"]) == sorted([ids[1], ids[6]]) and sorted(out["unknown"]) == sorted([ids[2], ids[3]])
    assert "no Greenhouse board is known" in out["why"][ids[3]]
    assert "not confirmed" in out["why"][ids[2]]
    assert api + "contoso/jobs/7005" not in asked
    assert sorted(pages) == ["https://nobody.example/jobs?gh_jid=7003", "https://open.example/lever-live",
                             "https://open.example/plain", "https://open.example/unsure"]
    rows = {r["id"]: r for r in Tracker(acct).rows()}
    assert [rows[i]["status"] for i in ids] == ["backlog", "closed", "backlog", "backlog", "backlog", "backlog",
                                                "closed"]
    assert "Greenhouse API: job 7002 is no longer on board contoso" in rows[ids[1]]["reason"]
    assert net._HOST_GUARD is None


def test_import_history_csv_and_xlsx(acct, tmp_path, capsys):
    csv_file = tmp_path / "history.csv"
    csv_file.write_text("Employer,Job Title,Date Applied,Link,Outcome\n"
                        "Northwind,Finance Analyst,14/03/2026,https://open.example/n1,Rejected\n"
                        "Northwind Ltd,Finance Analyst,15/03/2026,,\n"
                        ",Missing Company,2026-03-01,,\n")
    assert main(["import-history", str(csv_file), "--json"]) == 0
    out = out_json(capsys)
    assert out["columns"]["company"] == "Employer" and out["columns"]["role"] == "Job Title"
    assert len(out["added"]) == 1 and len(out["skipped"]) == 2
    row = Tracker(acct).rows()[0]
    assert (row["status"], row["applied"], row["source"]) == ("applied", "2026-03-14", "import")
    assert "Rejected" in row["notes"]

    import openpyxl
    book = openpyxl.Workbook()
    sheet = book.active
    sheet.append(["Firm", "What", "When"])
    sheet.append(["Fabrikam", "Management Accountant", dt.datetime(2026, 2, 1)])
    book.save(tmp_path / "old.xlsx")
    assert main(["import-history", str(tmp_path / "old.xlsx")]) == 2    # columns not guessable
    capsys.readouterr()
    assert main(["import-history", str(tmp_path / "old.xlsx"), "--map", "company=Firm,role=What,date=When"]) == 0
    rows = Tracker(acct).rows()
    assert rows[-1]["company"] == "Fabrikam" and rows[-1]["applied"] == "2026-02-01"
    # the imported role now blocks a new copy of it
    seed(acct, [{"company": "Fabrikam", "role": "Management Accountant", "url": "https://open.example/f2"}])
    new_id = Tracker(acct).rows()[-1]["id"]
    assert main(["screen", new_id]) == 1


def test_imported_application_records_outcomes_without_a_folder(acct, tmp_path, capsys):
    csv_file = tmp_path / "history.csv"
    csv_file.write_text("Employer,Job Title,Date Applied\nNorthwind,Finance Analyst,2026-03-14\n")
    assert main(["import-history", str(csv_file)]) == 0
    job_id = Tracker(acct).rows()[0]["id"]
    assert not Tracker(acct).get(job_id).get("folder")
    assert main(["record", job_id, "outcome", "--status", "interviewing", "--stage", "second round",
                 "--next-action", "reply with times", "--due", "2026-03-20", "--note", "recruiter asked"]) == 0
    row = Tracker(acct).get(job_id)
    assert (row["status"], row["stage"], row["action_due"]) == ("interviewing", "second round", "2026-03-20")
    assert main(["record", job_id, "outcome", "--status", "rejected"]) == 0
    assert Tracker(acct).get(job_id)["status"] == "rejected"
    # events that write submission.md still need a folder
    assert main(["record", job_id, "submit-start"]) != 0


def test_sources_report_yield(acct, capsys):
    (acct.state / "sources.json").write_text(json.dumps({
        "greenhouse:acme": {"last_success": DAY(1), "total_found": 30, "consecutive_failures": 0}}))
    with Tracker(acct).edit() as ed:
        ed.add(company="Acme", role="A", source="greenhouse", source_id="greenhouse:acme:1", status="applied")
        ed.add(company="Acme", role="B", source="greenhouse", source_id="greenhouse:acme:2", status="interviewing")
        ed.add(company="Acme", role="C", source="greenhouse", source_id="greenhouse:acme:3")
        ed.add(company="Else", role="D", source="manual")
    assert main(["sources", "--json"]) == 0
    table = {r["source"]: r for r in out_json(capsys)}
    acme = table["greenhouse:acme"]
    assert (acme["applied"], acme["interviews"], acme["queued"], acme["state"]) == (2, 1, 1, "ok")
    assert table["manual"]["queued"] == 1
