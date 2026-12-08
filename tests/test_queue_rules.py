"""Shared employer caps, closing dates, reviews bound to the facts they saw, and ads reposted under
another employer's name. No network, invented data."""

import datetime as dt
import json

import pytest
import yaml

from jobkit import caps, closing, paths, provenance, repost, runstate, writing
from jobkit.cli import main
from jobkit.config import Config, DEFAULTS, prepare, validate
from jobkit.jobfolder import add_job, folder_for
from jobkit.models import Job
from jobkit.tracker import Tracker

TODAY = dt.date.today()
DAY = lambda n: (TODAY - dt.timedelta(days=n)).isoformat()      # noqa: E731
AHEAD = lambda n: (TODAY + dt.timedelta(days=n)).isoformat()    # noqa: E731

# ---------------------------------------------------------------- invented ads

BOILER = """About Kestrel

Kestrel is a regional provider of community health services across three counties. Since 1998 we have grown
from a single clinic into a network of twenty sites serving more than 200,000 patients each year. Our mission is
to make good care easy to reach, and our people are at the heart of everything we do. We invest in training, we
promote from within and we listen to the teams who do the work.

What we offer

- 28 days of annual leave plus public holidays
- A defined contribution pension with employer matching up to 6%
- Private medical cover for you and your family
- A yearly learning budget and paid study leave
- Flexible and hybrid working where the role allows

Kestrel is an equal opportunity employer. We welcome applications from everyone and consider all qualified
applicants without regard to race, religion, sex, sexual orientation, gender identity, age or disability. If you
need reasonable adjustments during the process, tell us and we will make them."""

INTRO = ("Kestrel is growing and we are proud of the care our teams give every day across the region, in clinics, "
         "in homes and online. We believe that the people who support our clinicians matter just as much as the "
         "clinicians themselves.")

ANALYST = """The role

We are looking for a Finance Analyst to join the finance team at our head office.

What you will do

- Prepare the monthly management accounts for twelve clinic sites
- Build the annual budget with site managers and track spend against it
- Reconcile balance sheet accounts and explain variances to the finance director
- Improve the month-end close timetable and the reporting pack
- Support the external audit with schedules and working papers

What you bring

- A degree in accounting or finance, or a part-qualified CIMA or ACCA student
- Two years of experience in a finance team
- Strong Excel skills and experience with a general ledger system"""

PAYROLL = """The role

We are looking for a Payroll Officer to run payroll for our clinical and support staff.

What you will do

- Process the weekly and monthly payrolls for around 900 employees
- Handle starters, leavers, sickness absence and maternity pay
- Answer payroll questions from staff by email and phone
- Submit returns to the tax authority on time and keep pension records accurate
- Work with HR to keep employee records up to date

What you bring

- Payroll experience in an organisation with more than 500 employees
- Knowledge of statutory payments and pension auto-enrolment
- Care with confidential data and a calm approach to deadlines"""

AGENCY = ("Tidewater Recruitment is delighted to be working with a well-known healthcare provider on this "
          "permanent role.\n\n"
          + ANALYST.replace("at our head office", "at their head office").replace("We are looking", "Our client is looking")
          + "\n\nTidewater Recruitment acts as an employment agency for this vacancy. By applying you agree to our "
            "privacy notice. Only shortlisted candidates will be contacted.")

ANALYST_AD = INTRO + "\n\n" + ANALYST + "\n\n" + BOILER
PAYROLL_AD = INTRO + "\n\n" + PAYROLL + "\n\n" + BOILER


# ---------------------------------------------------------------- fixtures

@pytest.fixture
def packs(tmp_path, monkeypatch):
    root = tmp_path / "packs"
    (root / "regions").mkdir(parents=True)
    (root / "regions" / "gb.yaml").write_text("country: GB\nname: United Kingdom\nmatch: [united kingdom, uk, london]\n")
    (root / "portals.yaml").write_text("portals:\n  - {match: open.example, status: ok, lanes: parallel, account: none}\n")
    monkeypatch.setattr(paths, "PACKS", root)
    return root


@pytest.fixture
def acct(persona, packs):
    """Accountant persona: max 3 years, cap 2 per employer in 180 days, London."""
    return persona("accountant")


def set_targets(ws, **values):
    data = yaml.safe_load(ws.config.read_text(encoding="utf-8"))
    data["targets"].update(values)
    ws.config.write_text(yaml.safe_dump(data), encoding="utf-8")


def seed(ws, jobs):
    ids = []
    with Tracker(ws).edit() as ed:
        for n, spec in enumerate(jobs):
            job = Job(company=spec["company"], title=spec.get("role", "Finance Analyst"),
                      url=spec.get("url", f"https://open.example/{n}-{spec['company'].replace(' ', '')}"),
                      location="London", country="GB", posted=spec.get("posted", DAY(2)),
                      description=spec.get("desc", "Join our finance team."), closes=spec.get("closes", ""))
            job.apply_url = job.url
            row = add_job(ws, ed, job)
            if spec.get("status"):
                ed.set_status(row["id"], spec["status"], force=True)
            if spec.get("applied"):
                ed.update(row["id"], applied=spec["applied"])
            if spec.get("score") is not None:
                folder = folder_for(ws, row)
                folder.write_json(folder.score, {"score": spec["score"], "verdict": "apply"})
            ids.append(row["id"])
    return ids


def screen_json(job_id, capsys):
    capsys.readouterr()
    code = main(["screen", job_id, "--json"])
    return code, json.loads(capsys.readouterr().out)


def checks(out, name):
    return [c for c in out["checks"] if c["check"] == name]


# ---------------------------------------------------------------- 1. caps shared across employers

def test_group_cap_is_shared_by_every_brand(acct, capsys):
    set_targets(acct, employer_groups=[{"name": "Example Retail Group", "brands": ["Bluefinch Stores", "Greyowl Home"],
                                        "roles": 2, "days": 365}])
    ids = seed(acct, [
        {"company": "Bluefinch Stores", "status": "applied", "applied": DAY(30)},
        {"company": "Greyowl Home Ltd", "role": "Management Accountant", "status": "rejected", "applied": DAY(200)},
        {"company": "Greyowl Home", "role": "Financial Analyst"},
        {"company": "Bluefinch Stores", "status": "applied", "applied": DAY(400)},   # outside 365 days
        {"company": "Unrelated Co"},
    ])
    code, out = screen_json(ids[2], capsys)
    assert code == 1
    blocked = [c for c in checks(out, "cap") if c["level"] == "block"]
    assert len(blocked) == 1 and blocked[0]["detail"].startswith("group cap") and ids[0] in blocked[0]["detail"]
    # the employer's own cap (2 in 180 days) is not reached: only the group blocks
    assert any(c["level"] == "ok" and c["detail"].startswith("company cap") for c in checks(out, "cap"))
    assert screen_json(ids[4], capsys)[0] == 0


def test_override_with_its_own_window(acct, capsys):
    set_targets(acct, company_cap={"roles": 2, "days": 180, "overrides": {"Slowhire Partners": {"roles": 1, "days": 730}}})
    ids = seed(acct, [{"company": "Slowhire Partners", "status": "rejected", "applied": DAY(500)},
                      {"company": "Slowhire Partners", "role": "Management Accountant"}])
    code, out = screen_json(ids[1], capsys)
    assert code == 1 and "730 days" in checks(out, "cap")[0]["detail"]
    own = caps.caps_for(Config(prepare(yaml.safe_load(acct.config.read_text()))), "Slowhire Partners")[0]
    assert (own.roles, own.days) == (1, 730)
    # the old form, a bare number, still works and keeps the default window
    set_targets(acct, company_cap={"roles": 2, "days": 180, "overrides": {"Slowhire Partners": 1}})
    assert screen_json(ids[1], capsys)[0] == 0          # the application is 500 days old


def test_one_active_waits_for_the_outcome(acct, capsys):
    set_targets(acct, employer_groups=[{"name": "Oneatatime Bank", "brands": ["Oneatatime Bank"], "one_active": True}])
    ids = seed(acct, [{"company": "Oneatatime Bank", "status": "interviewing", "applied": DAY(400)},
                      {"company": "Oneatatime Bank", "role": "Management Accountant"}])
    code, out = screen_json(ids[1], capsys)
    blocked = [c for c in checks(out, "cap") if c["level"] == "block"]
    assert code == 1 and blocked[0]["detail"].startswith("one at a time") and ids[0] in blocked[0]["detail"]
    with Tracker(acct).edit() as ed:
        ed.set_status(ids[0], "rejected")
    assert screen_json(ids[1], capsys)[0] == 0


def test_claims_count_towards_a_group_in_one_run(acct, capsys):
    set_targets(acct, employer_groups=[{"name": "Pair", "brands": ["Alder Foods", "Birch Foods"], "one_active": True}])
    ids = seed(acct, [{"company": "Alder Foods", "desc": "1 year of experience required."},
                      {"company": "Birch Foods", "desc": "1 year of experience required."}])
    assert main(["run", "start", "--count", "5", "--parallel", "3", "--desk", "away"]) == 0
    capsys.readouterr()
    assert main(["run", "next", "--n", "3", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert len(out["claimed"]) == 1
    other = next(i for i in ids if i != out["claimed"][0]["id"])
    assert any(p["id"] == other and "one at a time" in p["why"] for p in out["passed"])


def test_cap_settings_are_validated():
    def errors(targets):
        return validate(prepare({"targets": targets}))
    assert errors({}) == []
    assert errors({"employer_groups": [{"brands": ["A", "B"], "roles": 2}]}) == []
    assert errors({"employer_groups": [{"brands": ["A"], "one_active": True}]}) == []
    assert any("needs roles or one_active" in e for e in errors({"employer_groups": [{"brands": ["A"]}]}))
    assert any("needs brands" in e for e in errors({"employer_groups": [{"roles": 1}]}))
    assert any("days" in e for e in errors({"employer_groups": [{"brands": ["A"], "roles": 1, "days": 0}]}))
    assert any("one_active" in e for e in errors({"employer_groups": [{"brands": ["A"], "one_active": "yes"}]}))
    assert any("overrides.X" in e for e in errors({"company_cap": {"roles": 2, "days": 180, "overrides": {"X": -1}}}))
    assert errors({"company_cap": {"roles": 2, "days": 180, "overrides": {"X": {"roles": 1, "days": 365}}}}) == []
    assert DEFAULTS["targets"]["employer_groups"] == []
    skeleton = yaml.safe_load((paths.TEMPLATES / "config.skeleton.yaml").read_text(encoding="utf-8"))
    assert skeleton["targets"]["employer_groups"] == []


def test_gate_blocks_at_a_group_cap(gate_ready, capsys):
    ws, job_id, _ = gate_ready
    with Tracker(ws).edit() as editor:
        editor.add(company="Example Widgets Labs", role="Data Engineer", status="applied", applied=DAY(3),
                   apply_url="https://example.org/sister")
    code, out = gate_json(job_id, capsys)
    assert code == 0, out                         # "Labs" is a descriptor: a cap of 2 is not reached
    set_cfg(ws, **{"targets.employer_groups": [{"name": "Widgets", "brands": ["Example Widgets", "Sprocket Works"],
                                                "roles": 1}]})
    with Tracker(ws).edit() as editor:
        editor.add(company="Sprocket Works", role="Data Engineer", status="applied", applied=DAY(3),
                   apply_url="https://example.org/sprocket")
    code, out = gate_json(job_id, capsys)
    assert code == 1 and any(b.startswith("group cap") for b in out["blocks"]), out


# ---------------------------------------------------------------- 2. closing dates

def test_closing_dates_are_read_from_ad_text():
    today = dt.date(2026, 12, 8)
    cases = {
        "Closing date: 15 January 2027": "2027-01-15",
        "Applications close at 17:00 on Friday 15 January 2027.": "2027-01-15",
        "Please apply by 2027-01-05.": "2027-01-05",
        "Deadline: January 15, 2027": "2027-01-15",
        "The advert closes on 31st Dec": "2026-12-31",
        "Applications close: 5pm, Fri 9 Jan": "2027-01-09",       # no year: the next one
        "Closes 03/01/2027": "2027-01-03",                         # day first by default
        "This post discloses 15 January 2027 figures": "",
        "Experience with month-end closing and budgets.": "",
        "Expires 2099-01-01": "",                                  # placeholder, not a deadline
    }
    for text, expected in cases.items():
        assert closing.from_text(text, today=today) == expected, text
    assert closing.from_text("Closes 03/01/2027", country="US", today=today) == "2027-03-01"
    assert closing.parse("15 Jan 2027") == "2027-01-15" and closing.parse("soon") == ""
    assert closing.soon(AHEAD(3)) and not closing.soon(AHEAD(30)) and closing.passed(DAY(1))


def test_closes_is_kept_in_jd_and_tracker(acct, capsys, tmp_path):
    ad = tmp_path / "ad.txt"
    ad.write_text(f"Finance Analyst at Pasted Co.\n\nClosing date: {AHEAD(5)}\n\n- Two years of experience required.\n")
    assert main(["add", "--jd-file", str(ad), "--company", "Pasted Co", "--role", "Finance Analyst", "--json"]) == 0
    row = Tracker(acct).rows()[-1]
    assert row["closes"] == AHEAD(5)
    assert folder_for(acct, row).read_jd()[0]["closes"] == AHEAD(5)
    # --closes wins over the text; a typed date in other formats is understood
    assert main(["add", "--jd-file", str(ad), "--company", "Other Co", "--role", "Finance Analyst",
                 "--closes", "31 Dec 2026", "--force"]) == 0
    assert Tracker(acct).rows()[-1]["closes"] == "2026-12-31"
    assert main(["add", "--jd-file", str(ad), "--company", "Third Co", "--role", "Finance Analyst",
                 "--closes", "whenever"]) == 2
    # sources: a placeholder far ahead is dropped, a real date kept
    with Tracker(acct).edit() as ed:
        far = add_job(acct, ed, Job(company="Far Co", title="Finance Analyst", url="https://open.example/far",
                                    closes="2099-01-01"))
    assert far["closes"] == ""
    # the tracker column can be corrected or cleared
    assert main(["tracker", "set", row["id"], f"closes={AHEAD(9)}"]) == 0
    assert Tracker(acct).get(row["id"])["closes"] == AHEAD(9)
    assert main(["tracker", "set", row["id"], "closes=not a date"]) == 1


def test_source_adapters_report_closing_dates():
    from jobkit.sources import _util, search
    from jobkit.sources.ats import _pinpoint_job
    page = {"@type": "JobPosting", "title": "Clerk", "validThrough": "2027-02-01T00:00:00Z",
            "hiringOrganization": {"name": "Example"}}
    assert _util.job_from_ld(page, "https://example.org/job/1").closes == "2027-02-01"
    assert search._reed_job({"jobId": 1, "jobTitle": "Clerk", "expirationDate": "01/02/2027"}).closes == "2027-02-01"
    assert search._mcf_job({"uuid": "x", "title": "Clerk", "metadata": {"expiryDate": "2027-02-01"}}).closes == "2027-02-01"
    assert _pinpoint_job({"title": "Clerk", "deadline_at": "2027-02-01T12:00:00Z"}, "example", "").closes == "2027-02-01"


def test_closing_soon_moves_up_inside_its_years_group(acct, capsys):
    ids = seed(acct, [
        {"company": "High Score", "desc": "2 years of experience required.", "score": 90},
        {"company": "Closing Soon", "desc": "2 years of experience required.", "score": 65, "closes": AHEAD(2)},
        {"company": "Closing Later", "desc": "2 years of experience required.", "score": 70, "closes": AHEAD(40)},
        {"company": "Unstated Soon", "score": 99, "closes": AHEAD(1)},
        {"company": "Over Years Soon", "desc": "6 years of experience required.", "score": 99, "closes": AHEAD(1)},
        {"company": "Already Closed", "desc": "1 year of experience required.", "score": 99, "closes": DAY(1)},
    ])
    capsys.readouterr()
    assert main(["queue", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    order = [q["company"] for q in data["queue"]]
    # years-first grouping holds: a closing job never jumps a group
    assert order == ["Closing Soon", "High Score", "Closing Later", "Unstated Soon", "Over Years Soon"]
    assert data["queue"][0]["closing_soon"] and data["queue"][0]["closes"] == AHEAD(2)
    assert [h["company"] for h in data["hidden"]] == ["Already Closed"]
    assert "has passed" in data["hidden"][0]["hidden"]
    assert main(["queue"]) == 0
    text = capsys.readouterr().out
    assert text.startswith("closing within 7 days (3)") and f"closes {AHEAD(40)}" in text
    assert main(["queue", "--closing", "--json"]) == 0
    assert [q["company"] for q in json.loads(capsys.readouterr().out)["queue"]] == \
        ["Closing Soon", "Unstated Soon", "Over Years Soon"]
    code, out = screen_json(ids[5], capsys)
    assert code == 1 and checks(out, "closes")[0]["code"] == "closed"


# ---------------------------------------------------------------- 3. reviews bound to the facts they saw

def test_withdrawn_lines_are_found_and_added_lines_are_not(ws):
    ws.facts.write_text("# Facts\n\n## Skills\n- [resume] Excel, advanced (2026-01-10)\n- [resume] SQL, basic (2026-01-10)\n"
                        "\n## Never claim\n- CPA licence\n", encoding="utf-8")
    ws.resume.write_text(yaml.safe_dump({"sections": [{"id": "exp", "type": "entries", "entries": [
        {"id": "acme", "title": "Analyst", "org": "Acme", "bullets": [{"id": "a1", "text": "Closed the books"},
                                                                      {"id": "a2", "text": "Built forecasts"}]}]}],
        "tracks": {"main": {"headline": "Analyst", "section_order": ["exp"]}}}), encoding="utf-8")
    ws.answers.write_text(yaml.safe_dump({"questions": [{"id": "notice", "patterns": ["notice"], "answer": "4 weeks",
                                                         "approved": "2026-01-10"}]}), encoding="utf-8")
    seen = provenance.snapshot(ws)
    assert provenance.withdrawn(ws, seen) == []

    # additions, re-dating, re-ordering, new patterns and a new heading change nothing
    facts = ws.facts.read_text(encoding="utf-8")
    ws.facts.write_text(facts.replace("## Skills\n", "## Languages\n- [form] Spanish, fluent (2026-02-01)\n\n## Skills\n")
                        .replace("advanced (2026-01-10)", "advanced (2026-03-01)"), encoding="utf-8")
    data = yaml.safe_load(ws.resume.read_text(encoding="utf-8"))
    bullets = data["sections"][0]["entries"][0]["bullets"]
    bullets.reverse()
    bullets.append({"id": "a3", "text": "Ran payroll"})
    data["tracks"]["main"]["section_order"] = []
    ws.resume.write_text(yaml.safe_dump(data), encoding="utf-8")
    answers = yaml.safe_load(ws.answers.read_text(encoding="utf-8"))
    answers["questions"][0]["patterns"].append("how soon can you start")
    answers["questions"].append({"id": "relocate", "patterns": ["relocate"], "answer": "No"})
    ws.answers.write_text(yaml.safe_dump(answers), encoding="utf-8")
    assert provenance.withdrawn(ws, seen) == []

    # rewording a fact, moving one under Never claim, dropping a bullet, changing an answer all count
    ws.facts.write_text(ws.facts.read_text(encoding="utf-8").replace("SQL, basic", "SQL, intermediate"), encoding="utf-8")
    assert provenance.withdrawn(ws, seen) == ["1 line(s) of facts.md removed or changed"]
    text = ws.facts.read_text(encoding="utf-8").replace("- [resume] Excel, advanced (2026-03-01)\n", "")
    ws.facts.write_text(text + "- [resume] Excel, advanced\n", encoding="utf-8")     # now under Never claim
    assert provenance.withdrawn(ws, seen) == ["2 line(s) of facts.md removed or changed"]
    data["sections"][0]["entries"][0]["bullets"] = [b for b in bullets if b["id"] != "a2"]
    ws.resume.write_text(yaml.safe_dump(data), encoding="utf-8")
    answers["questions"][0]["answer"] = "2 weeks"
    ws.answers.write_text(yaml.safe_dump(answers), encoding="utf-8")
    assert provenance.withdrawn(ws, seen)[1:] == ["1 line(s) of resume.yaml removed or changed",
                                                   "1 line(s) of answers.yaml removed or changed"]
    ws.answers.write_text("questions: [unclosed", encoding="utf-8")
    assert "answers.yaml cannot be read" in provenance.withdrawn(ws, seen)


def test_gate_blocks_after_a_fact_is_withdrawn_until_a_new_review(gate_ready, capsys):
    ws, job_id, folder = gate_ready
    assert gate_json(job_id, capsys)[0] == 0
    # a parallel run adds facts and answers: nothing goes stale
    ws.facts.write_text(ws.facts.read_text(encoding="utf-8") + "\n## Other facts\n- [form] Driving licence (2026-02-01)\n",
                        encoding="utf-8")
    ws.answers.write_text("questions:\n  - {id: shifts, patterns: [weekend], answer: 'Yes'}\n", encoding="utf-8")
    assert gate_json(job_id, capsys)[0] == 0
    # a fact the documents were checked against is reworded
    facts = ws.facts.read_text(encoding="utf-8")
    ws.facts.write_text(facts.replace("Python, advanced, 5 years", "Python, advanced, 4 years"), encoding="utf-8")
    code, out = gate_json(job_id, capsys)
    stale = [b for b in out["blocks"] if "removed or changed" in b]
    assert code == 1 and {b.split(" review")[0] for b in stale} == {"docs", "form"}
    assert all("facts.md" in b for b in stale)
    assert main(["review", job_id, "--kind", "docs", "--verdict", "pass"]) == 0
    assert main(["review", job_id, "--kind", "form", "--verdict", "pass"]) == 0
    assert gate_json(job_id, capsys)[0] == 0
    # reviews recorded before this feature (no "sources") are checked by file hashes only
    reviews = json.loads(folder.reviews.read_text(encoding="utf-8"))
    for entry in reviews:
        entry.pop("sources", None)
    folder.reviews.write_text(json.dumps(reviews), encoding="utf-8")
    ws.facts.write_text("# Verified facts\n", encoding="utf-8")
    assert gate_json(job_id, capsys)[0] == 0


# ---------------------------------------------------------------- 4. the same ad under another employer's name

def test_shared_boilerplate_is_not_a_repost():
    """Two different jobs at sister brands share a long intro, benefits and notices: no match."""
    marks_a = repost.shingles(ANALYST_AD, "Kestrel Clinics")
    marks_b = repost.shingles(PAYROLL_AD, "Kestrel Care Partners")
    index = repost.RepostIndex([repost.Entry("J0001", "Kestrel Clinics", "Finance Analyst", "applied", marks_a)])
    assert index.check("Kestrel Care Partners", marks_b) == []
    # without the boilerplate handling the two ads look alike
    raw = lambda t: {hash(w) for w in zip(*[t.lower().split()[i:] for i in range(5)])}   # noqa: E731
    a, b = raw(ANALYST_AD), raw(PAYROLL_AD)
    assert len(a & b) / min(len(a), len(b)) > 0.5


def test_agency_repost_and_word_for_word_copy_are_found():
    index = repost.RepostIndex([repost.Entry("J0001", "Kestrel Clinics", "Finance Analyst", "applied",
                                             repost.shingles(ANALYST_AD, "Kestrel Clinics"))])
    agency = index.check("Tidewater Recruitment", repost.shingles(AGENCY, "Tidewater Recruitment"))
    assert [h.entry.ref for h in agency] == ["J0001"] and agency[0].share >= 0.85
    assert "same text as J0001 [applied] Kestrel Clinics" in agency[0].label()
    copy = index.check("Another Name Ltd", repost.shingles(ANALYST_AD, "Another Name Ltd"))
    assert copy and copy[0].share == 1
    assert index.check("Kestrel Clinics", repost.shingles(ANALYST_AD, "Kestrel Clinics")) == []   # same employer
    assert index.check("Tidewater Recruitment", repost.shingles(AGENCY, "Tidewater Recruitment"),
                       skip_refs={"J0001"}) == []


def test_boilerplate_learned_from_an_employers_other_ads():
    """Unheaded company prose shared by two ads of one employer is not counted against a third employer."""
    prose = ("Harrow Mutual has served members across the north for decades and runs four regional offices with "
             "a member services centre, a claims team and an investment desk that all work closely together. ")
    ads = {"J1": prose * 3 + ANALYST, "J2": prose * 3 + PAYROLL}
    index = repost.RepostIndex([repost.Entry(ref, "Harrow Mutual", "role", "applied", repost.shingles(text, "Harrow Mutual"))
                                for ref, text in ads.items()])
    other = prose * 3 + "The role\n\n- Lead the claims handling team\n- Report weekly figures to the board\n" \
        "- Coach six claims handlers and agree their targets\n- Two years of experience in insurance claims"
    assert index.check("Harrow Mutual Brokers Partnership", repost.shingles(other, "Harrow Mutual Brokers Partnership")) == []


def test_screen_add_and_gate_raise_the_same_text(acct, capsys):
    ids = seed(acct, [
        {"company": "Kestrel Clinics", "desc": ANALYST_AD, "status": "applied", "applied": DAY(20)},
        {"company": "Kestrel Care Partners", "role": "Payroll Officer", "desc": PAYROLL_AD},
    ])
    code, out = screen_json(ids[1], capsys)
    assert not checks(out, "same_text"), out
    capsys.readouterr()
    ad = acct.path / "agency.txt"
    ad.write_text(AGENCY, encoding="utf-8")
    assert main(["add", "--jd-file", str(ad), "--company", "Tidewater Recruitment", "--role", "Finance Analyst",
                 "--json"]) == 0
    added = json.loads(capsys.readouterr().out)["added"][0]
    assert any(f.startswith(f"same text as {ids[0]}") for f in added["flags"])
    assert "same text as" in Tracker(acct).get(added["id"])["notes"]
    code, out = screen_json(added["id"], capsys)
    same = checks(out, "same_text")
    assert code == 4 and same[0]["level"] == "ask" and f"distinct_from={ids[0]}" in same[0]["detail"]
    # the user says these are different jobs: not raised again, from either side
    assert main(["tracker", "set", added["id"], f"distinct_from={ids[0].lower()}"]) == 0
    assert not checks(screen_json(added["id"], capsys)[1], "same_text")


def test_a_queued_match_is_a_note_and_excluded_employers_are_remembered(acct, capsys):
    ids = seed(acct, [{"company": "Kestrel Clinics", "desc": ANALYST_AD},
                      {"company": "Tidewater Recruitment", "desc": AGENCY}])
    code, out = screen_json(ids[1], capsys)
    assert code == 0 and checks(out, "same_text")[0]["level"] == "note"
    # the accountant excludes Harbourside Logistics: its ads seen in a sweep are remembered
    job = Job(company="Harbourside Logistics", title="Finance Analyst", url="https://open.example/hl",
              description=ANALYST_AD)
    assert repost.remember_excluded(acct, [job]) == 1 and repost.remember_excluded(acct, [job]) == 0
    seeded = seed(acct, [{"company": "Quayside Staffing", "desc": AGENCY}])
    code, out = screen_json(seeded[0], capsys)
    asks = [c for c in checks(out, "same_text") if c["level"] == "ask"]
    assert code == 4 and "[excluded employer] Harbourside Logistics" in asks[0]["detail"]


def test_gate_asks_about_the_same_text_as_an_application(gate_ready, capsys):
    ws, job_id, folder = gate_ready
    meta, _ = folder.read_jd()
    folder.write_jd(meta, ANALYST_AD)
    with Tracker(ws).edit() as editor:
        row = add_job(ws, editor, Job(company="Tidewater Recruitment", title="Finance Analyst",
                                      url="https://example.org/agency", description=AGENCY))
        editor.set_status(row["id"], "applied", force=True)
    code, out = gate_json(job_id, capsys)
    assert code == 4 and any(a.startswith(f"same text as {row['id']}") for a in out["asks"]), out
    assert main(["tracker", "set", job_id, f"distinct_from={row['id']}"]) == 0
    assert gate_json(job_id, capsys)[0] == 0


# ---------------------------------------------------------------- the gate fixture (from test_safety)

RULES = """
version: 1
soft_limit: 2
hidden_characters: true
hard:
  - {id: em_dash, pattern: "—", message: "em dash", kinds: [letter, answers, resume]}
soft: []
"""


def set_cfg(ws, **changes):
    data = yaml.safe_load(ws.config.read_text(encoding="utf-8"))
    for dotted, value in changes.items():
        node = data
        parts = dotted.split(".")
        for part in parts[:-1]:
            node = node.setdefault(part, {})
        node[parts[-1]] = value
    ws.config.write_text(yaml.safe_dump(data), encoding="utf-8")


def gate_json(job_id, capsys):
    capsys.readouterr()
    code = main(["gate", job_id, "--json"])
    return code, json.loads(capsys.readouterr().out)


@pytest.fixture
def gate_ready(persona, tmp_path, monkeypatch):
    """A developer-persona job that the gate allows: built and reviewed documents, a reviewed form, a run."""
    import test_safety as ts

    path = tmp_path / "writing_rules.yaml"
    path.write_text(RULES, encoding="utf-8")
    monkeypatch.setattr(writing, "RULES_PATH", path)
    ws = persona("developer")
    job_id, folder = ts.add(ws)
    ts.build_and_review(ws, job_id, folder)
    ts.save_dump(ws, job_id, folder, ts.good_dump(job_id))
    runstate.start(ws, count=5, parallel=1, desk="away", submit_mode="auto", practice=False)
    with runstate.edit(ws) as run:
        run["claims"][job_id] = {"lane_keys": [], "at": "2026-01-01T09:00:00"}
    with Tracker(ws).edit() as editor:
        editor.set_status(job_id, "claimed")
    return ws, job_id, folder
