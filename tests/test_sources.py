"""Job source adapters, against synthetic fixtures shaped like each public API."""

import base64
import csv
import json
import re
from pathlib import Path

import pytest

from jobkit import net, sources
from jobkit.cli import main
from jobkit.errors import NeedsHuman, SourceError
from jobkit.models import Job, SearchQuery
from jobkit.sources import _util, ats, search

FIX = Path(__file__).parent / "fixtures" / "sources"
GH = "https://boards-api.greenhouse.io/v1/boards/northwind"
WD = "https://harbourview.wd3.myworkdayjobs.com/wday/cxs/harbourview/Careers"


class Router:
    """Serves fixture files for URL patterns; unmatched URLs fail like a 404."""

    def __init__(self):
        self.routes = []
        self.calls = []

    def add(self, pattern, fixture=None, *, status=None, body=None):
        self.routes.append((re.compile(pattern), fixture, status, body))

    def __call__(self, url, **kwargs):
        self.calls.append((url, kwargs))
        for pattern, fixture, status, body in self.routes:
            if pattern.search(url):
                if status:
                    raise SourceError(f"HTTP {status} for {url}", status=status)
                if body is not None:
                    return body.encode()
                return (FIX / fixture).read_bytes()
        raise SourceError(f"HTTP 404 for {url}", status=404)


@pytest.fixture
def router(monkeypatch):
    r = Router()
    monkeypatch.setattr(net, "request", r)
    monkeypatch.setattr(ats, "SLOW_HOST_INTERVAL", 0)
    monkeypatch.setattr(search, "API_INTERVAL", 0)
    monkeypatch.setattr(sources, "PACKS", FIX / "no_packs_here")
    monkeypatch.setattr(_util, "today", lambda: __import__("datetime").date(2026, 12, 8))
    monkeypatch.setattr(ats, "today", lambda: __import__("datetime").date(2026, 12, 8))
    monkeypatch.setattr(search, "today", lambda: __import__("datetime").date(2026, 12, 8))
    for name in ("REED_API_KEY", "ADZUNA_APP_ID", "ADZUNA_APP_KEY"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setattr(search, "_KEYS", {})
    return r


def no_tags(text):
    return "<" not in text and "&lt;" not in text and "&nbsp;" not in text

# ---------------------------------------------------------------- boards


def test_greenhouse_board(router):
    router.add(r"boards/northwind/jobs\?content=true", "greenhouse_jobs.json")
    jobs = sources.fetch_board("greenhouse", "northwind")
    first, second = jobs
    assert first.company == "Northwind Analytics" and first.title == "Product Analyst"
    assert first.url == "https://job-boards.greenhouse.io/northwind/jobs/4001" == first.apply_url
    assert (first.country, first.posted, first.employment_type, first.source) == ("GB", "2026-11-18", "full_time", "greenhouse")
    assert first.source_id == "greenhouse:northwind:4001"
    assert "- Plan quarterly releases\n- Talk to growers every week" in first.description and no_tags(first.description)
    # several countries in the location: no single country, remote seen in the text, updated_at as date
    assert (second.country, second.remote, second.posted) == ("", True, "2026-10-02")


def test_since_filters_by_posted_date(router):
    router.add(r"boards/northwind/jobs", "greenhouse_jobs.json")
    jobs = sources.fetch_board("greenhouse", "northwind", since="2026-11-01")
    assert [j.title for j in jobs] == ["Product Analyst"]


def test_lever_board(router):
    router.add(r"api\.lever\.co/v0/postings/fernhill\?mode=json", "lever_postings.json")
    clinic, support = sources.fetch_board("lever", "fernhill", company="Fernhill Health")
    assert clinic.company == "Fernhill Health" and clinic.country == "GB" and clinic.remote is False
    assert clinic.employment_type == "part_time" and clinic.salary == "GBP 24,000-27,000 per year"
    assert clinic.posted == "2025-11-18" and clinic.apply_url.endswith("/apply")
    assert "What you bring\n- Calm under pressure\n- Scheduling experience" in clinic.description
    assert "flexible hours" in clinic.description and no_tags(clinic.description)
    assert support.remote is True and support.employment_type == "full_time"


def test_lever_falls_back_to_eu_instance(router):
    router.add(r"api\.lever\.co/", status=404)
    router.add(r"api\.eu\.lever\.co/v0/postings/fernhill", "lever_postings.json")
    assert len(sources.fetch_board("lever", "fernhill")) == 2


def test_ashby_board(router):
    router.add(r"posting-api/job-board/quillon", "ashby_board.json")
    jobs = sources.fetch_board("ashby", "quillon", company="Quillon Labs")
    assert len(jobs) == 1  # unlisted job skipped
    job = jobs[0]
    assert (job.location, job.country, job.remote) == ("Berlin; Munich", "DE", False)
    assert (job.employment_type, job.salary, job.posted) == ("full_time", "EUR 50K - 60K", "2026-11-30")
    assert job.description == "Quillon Labs makes lab notebooks.\n\n- Run supplier calls"


def test_smartrecruiters_board_and_detail(router):
    router.add(r"companies/brightwater/postings\?limit=100&offset=0", "smartrecruiters_list.json")
    router.add(r"companies/brightwater/postings/700000000000001$", "smartrecruiters_detail.json")
    (job,) = sources.fetch_board("smartrecruiters", "brightwater")
    assert (job.company, job.country, job.remote, job.employment_type) == ("Brightwater Foods", "IE", False, "full_time")
    assert job.description == ""
    full = sources.fetch_detail(job)
    assert full.description.startswith("Company Description\nBrightwater Foods sells local produce.")
    assert "- Lead a team of twelve" in full.description and "Additional Information" not in full.description
    assert full.url == job.url  # existing fields are kept


def test_recruitee_board(router):
    router.add(r"larkspur\.recruitee\.com/api/offers/$", "recruitee_offers.json")
    (job,) = sources.fetch_board("recruitee", "larkspur")
    assert (job.company, job.country, job.remote, job.employment_type) == ("Larkspur Accounting", "NL", False, "contract")
    assert job.salary == "EUR 2,800-3,200 per month" and job.posted == "2026-12-03"
    assert job.description == "Larkspur keeps books for bakeries.\n\n- MBO 4 in finance"


def test_workable_board(router):
    router.add(r"widget/accounts/tidewell\?details=true", "workable_widget.json")
    (job,) = sources.fetch_board("workable", "tidewell")
    assert job.company == "Tidewell Logistics" and job.url == "https://apply.workable.com/tidewell/j/AB12CD34EF/"
    assert (job.country, job.remote, job.posted, job.employment_type) == ("AU", None, "2026-12-05", "full_time")
    assert job.description == "About Tidewell\n\nWe move pallets."


def test_teamtailor_feed(router):
    router.add(r"careers\.copperline\.example/jobs\.rss$", "teamtailor.rss")
    designer, illustrator = sources.fetch_board("teamtailor", "https://careers.copperline.example/jobs")
    assert designer.company == "Copperline Studio" and designer.location == "Hobart, Australia"
    assert (designer.country, designer.remote, designer.posted) == ("AU", False, "2026-12-01")
    assert designer.source_id == "teamtailor:careers.copperline.example:5550001"
    assert designer.description == "Copperline designs signs.\n\n- Draw things"
    assert illustrator.remote is True


def test_workday_board_and_detail(router):
    router.add(re.escape(WD) + r"/jobs$", "workday_jobs.json")
    router.add(re.escape(WD) + r"/job/Toronto/Payroll-Analyst_R100$", "workday_job.json")
    jobs = sources.fetch_board("workday", "https://harbourview.wd3.myworkdayjobs.com/en-US/Careers", since="2026-11-20")
    assert [j.title for j in jobs] == ["Payroll Analyst", "Nurse Educator"]   # "30+ days" is outside the window
    payroll = jobs[0]
    assert payroll.url == "https://harbourview.wd3.myworkdayjobs.com/Careers/job/Toronto/Payroll-Analyst_R100"
    assert (payroll.posted, payroll.country, payroll.company) == ("2026-12-08", "CA", "Harbourview")
    assert jobs[1].posted == "2026-12-05"
    url, kwargs = router.calls[0]
    assert kwargs["method"] == "POST" and json.loads(kwargs["data"])["limit"] == 20
    full = sources.fetch_detail(payroll)
    assert full.employment_type == "full_time" and "- One year of payroll work" in full.description


def test_unknown_ats_and_failures(router):
    with pytest.raises(SourceError):
        sources.fetch_board("taleo", "x")
    router.add(r"boards/gone/jobs", status=404)
    with pytest.raises(SourceError):
        sources.fetch_board("greenhouse", "gone")

# ---------------------------------------------------------------- links


@pytest.mark.parametrize("url,expected", [
    ("https://boards.greenhouse.io/northwind/jobs/4001?gh_src=abc", ("greenhouse", "northwind")),
    ("https://job-boards.eu.greenhouse.io/northwind/jobs/4001", ("greenhouse", "northwind")),
    ("https://boards.greenhouse.io/embed/job_app?for=northwind&token=4001", ("greenhouse", "northwind")),
    ("https://jobs.lever.co/fernhill/11111111-2222-3333-4444-555555555555/apply", ("lever", "fernhill")),
    ("https://jobs.eu.lever.co/fernhill", ("lever", "fernhill")),
    ("https://jobs.ashbyhq.com/quillon/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee/application", ("ashby", "quillon")),
    ("https://jobs.smartrecruiters.com/brightwater/700000000000001-store-manager", ("smartrecruiters", "brightwater")),
    ("https://larkspur.recruitee.com/o/junior-bookkeeper", ("recruitee", "larkspur")),
    ("https://apply.workable.com/tidewell/j/AB12CD34EF/", ("workable", "tidewell")),
    ("https://copperline.teamtailor.com/jobs/5550001-junior-designer", ("teamtailor", "https://copperline.teamtailor.com")),
    ("https://harbourview.wd3.myworkdayjobs.com/en-US/Careers/job/Toronto/Payroll-Analyst_R100",
     ("workday", "https://harbourview.wd3.myworkdayjobs.com/Careers")),
    ("https://wd3.myworkdaysite.com/recruiting/harbourview/Careers/job/Toronto/X_R1",
     ("workday", "https://wd3.myworkdaysite.com/recruiting/harbourview/Careers")),
    ("https://apply.workable.com/j/AB12CD34EF", None),         # account not in the link
    ("https://www.example.com/careers/123", None),
])
def test_detect_board(url, expected):
    assert sources.detect_board(url) == expected


def test_read_url_ats_link(router):
    router.add(re.escape(GH) + r"/jobs/4001$", "greenhouse_job.json")
    job = sources.read_url("https://boards.greenhouse.io/northwind/jobs/4001")
    assert job.title == "Product Analyst" and job.source == "greenhouse" and job.country == "GB"


def test_read_url_closed_posting(router):
    router.add(re.escape(GH) + r"/jobs/4999$", status=404)
    with pytest.raises(SourceError) as err:
        sources.read_url("https://boards.greenhouse.io/northwind/jobs/4999")
    assert err.value.status == 404
    assert sources.check_live("https://boards.greenhouse.io/northwind/jobs/4999") is False


@pytest.mark.parametrize("url", ["https://www.linkedin.com/jobs/view/123", "https://uk.indeed.com/viewjob?jk=1",
                                 "https://www.seek.com.au/job/1", "https://www.glassdoor.co.uk/job-listing/x",
                                 "https://lnkd.in/abc"])
def test_read_url_blocked_sites_never_fetched(router, url):
    with pytest.raises(NeedsHuman) as err:
        sources.read_url(url)
    assert "browser" in str(err.value) and "paste" in str(err.value)
    assert sources.check_live(url) is None
    assert router.calls == []


def test_read_url_json_ld(router):
    router.add(r"care\.example/vacancies/7", "jsonld_page.html")
    job = sources.read_url("https://care.example/vacancies/7")
    assert (job.company, job.title, job.source) == ("Harbourview Care", "Pharmacy Technician", "link")
    assert (job.location, job.country, job.posted) == ("Auckland, New Zealand", "NZ", "2026-11-29")
    assert (job.employment_type, job.salary) == ("part_time", "NZD 28-32 per hour")
    assert job.description == "Prepare medicines.\n\n- Check stock"
    assert sources.check_live("https://care.example/vacancies/7") is True


def test_read_url_greenhouse_embed_with_gh_jid(router):
    router.add(r"northwind\.example/careers", "embed_page.html")
    router.add(re.escape(GH) + r"/jobs/4001$", "greenhouse_job.json")
    job = sources.read_url("https://northwind.example/careers?gh_jid=4001")
    assert job.title == "Product Analyst" and job.source == "greenhouse"


def test_read_url_unreadable_page_needs_human(router):
    router.add(r"plain\.example", "plain_page.html")
    with pytest.raises(NeedsHuman):
        sources.read_url("https://plain.example/jobs/1")
    assert sources.check_live("https://plain.example/jobs/1") is None


def test_read_url_board_link_needs_human(router):
    with pytest.raises(NeedsHuman):
        sources.read_url("https://jobs.lever.co/fernhill")


def test_read_url_workable_short_link(router):
    router.add(r"apply\.workable\.com/j/AB12CD34EF$", body='<a href="https://apply.workable.com/tidewell/j/AB12CD34EF/">x</a>')
    router.add(r"widget/accounts/tidewell", "workable_widget.json")
    job = sources.read_url("https://apply.workable.com/j/AB12CD34EF")
    assert job.title == "Warehouse Planner" and job.source_id == "workable:tidewell:AB12CD34EF"


def test_check_live(router):
    router.add(r"api\.lever\.co/v0/postings/fernhill/11111111", body=json.dumps(json.loads((FIX / "lever_postings.json").read_text())[0]))
    router.add(r"posting-api/job-board/quillon", "ashby_board.json")
    router.add(r"expired\.example", "expired_page.html")
    router.add(r"broken\.example", status=503)
    assert sources.check_live("https://jobs.lever.co/fernhill/11111111-2222-3333-4444-555555555555") is True
    assert sources.check_live("https://jobs.ashbyhq.com/quillon/aaaaaaaa-bbbb-cccc-dddd-eeeeeeeeeeee") is True
    assert sources.check_live("https://jobs.ashbyhq.com/quillon/ffffffff-0000-1111-2222-333333333333") is False
    assert sources.check_live("https://expired.example/job") is False
    assert sources.check_live("https://broken.example/job") is None
    assert sources.check_live("https://gone.example/job") is False      # unmatched routes answer 404
    assert sources.check_live("https://jobs.lever.co/fernhill") is None   # a board, not a posting


def test_greenhouse_job_id_on_an_employer_page(router):
    assert sources.greenhouse_jid("https://www.northwind.example/careers/apply/4001?gh_jid=4001") == "4001"
    assert sources.greenhouse_jid("https://job-boards.greenhouse.io/northwind/jobs/4001?gh_jid=4001") == ""
    assert sources.greenhouse_jid("https://northwind.example/careers?gh_jid=abc") == ""
    assert sources.greenhouse_jid("https://northwind.example/careers/4001") == ""
    router.add(re.escape(GH) + r"/jobs/4001$", "greenhouse_job.json")
    router.add(r"boards/northwind-eu/jobs/4999$", status=503)
    assert sources.greenhouse_live("4001", ["northwind"]) == (True, "open on Greenhouse board northwind")
    live, why = sources.greenhouse_live("4999", ["northwind"])          # unmatched routes answer 404
    assert live is False and "4999 is no longer on board northwind" in why
    assert sources.greenhouse_live("4001", ["northwind-eu", "northwind"])[0] is True   # any board that has it
    assert sources.greenhouse_live("4999", ["northwind", "northwind-eu"])[0] is None   # 503: cannot tell
    assert sources.greenhouse_live("4001", [])[0] is None
    router.add(re.escape(GH) + r"/jobs$", "greenhouse_jobs.json")   # links on job-boards.greenhouse.io
    assert sources.greenhouse_live("4999", ["northwind"], confirm_host="job-boards.greenhouse.io")[0] is False
    live, why = sources.greenhouse_live("4999", ["northwind"], confirm_host="northwind.example")
    assert live is None and "not confirmed" in why           # a wrong or stale board token also 404s
    assert all(u.startswith("https://boards-api.greenhouse.io/v1/boards/") for u, _ in router.calls)


def test_teamtailor_job_page(router):
    router.add(r"copperline\.teamtailor\.com/jobs/5550001", "teamtailor_job.html")
    job = sources.read_url("https://copperline.teamtailor.com/jobs/5550001-junior-designer")
    assert job.source == "teamtailor" and job.source_id == "teamtailor:copperline.teamtailor.com:5550001"
    assert (job.location, job.country, job.employment_type) == ("Hobart, AU", "AU", "full_time")


def test_fetch_detail_leaves_complete_jobs_alone(router):
    job = Job(company="Acme", title="Clerk", url="https://example.com/x", description="Already here.")
    assert sources.fetch_detail(job) is job
    assert router.calls == []


def test_fetch_detail_recruitee_on_custom_domain(router):
    router.add(r"larkspur\.recruitee\.com/api/offers/junior-bookkeeper$",
               body=json.dumps({"offer": json.loads((FIX / "recruitee_offers.json").read_text())["offers"][0]}))
    job = Job(company="Larkspur", title="Junior Bookkeeper", url="https://careers.larkspur.example/o/junior-bookkeeper",
              source="recruitee", source_id="recruitee:larkspur:3001")
    assert "MBO 4" in sources.fetch_detail(job).description

# ---------------------------------------------------------------- searches


def test_mycareersfuture_search_and_detail(router):
    router.add(r"mycareersfuture\.gov\.sg/v2/search\?limit=100&page=0", "mcf_search_page0.json")
    router.add(r"mycareersfuture\.gov\.sg/v2/search\?limit=100&page=1", "mcf_search_page1.json")
    router.add(r"mycareersfuture\.gov\.sg/v2/jobs/a{32}$", "mcf_job.json")
    jobs = sources.fetch_search("mycareersfuture", SearchQuery(keywords=["nurse"], since="2026-12-01"), secrets={})
    assert [j.title for j in jobs] == ["Staff Nurse", "Enrolled Nurse"]
    first = jobs[0]
    assert (first.company, first.country, first.employment_type) == ("HARBOURVIEW CARE PTE LTD", "SG", "full_time")
    assert first.salary == "SGD 3,500-4,200 per month" and first.posted == "2026-12-07"
    body = json.loads(router.calls[0][1]["data"])
    assert body["search"] == "nurse" and router.calls[0][1]["method"] == "POST"
    full = sources.fetch_detail(first)
    assert full.description == "Care for patients on a 30-bed ward.\n\n- Registered with the nursing board"
    assert sources.check_live(first.url) is True


def test_mycareersfuture_skipped_for_other_countries(router):
    query = SearchQuery(keywords=["nurse"], locations=[{"country": "GB", "places": []}])
    assert sources.fetch_search("mycareersfuture", query, secrets={}) == []
    assert router.calls == []


def test_adzuna_needs_keys(router):
    with pytest.raises(SourceError, match="ADZUNA_APP_ID"):
        sources.fetch_search("adzuna", SearchQuery(keywords=["payroll"], locations=[{"country": "GB"}]), secrets={})


def test_adzuna_search(router):
    router.add(r"api\.adzuna\.com/v1/api/jobs/gb/search/1\?", "adzuna_search.json")
    query = SearchQuery(keywords=["payroll"], locations=[{"country": "GB", "places": ["Leeds"]}], since="2026-12-01")
    (job,) = sources.fetch_search("adzuna", query, secrets={"ADZUNA_APP_ID": "id1", "ADZUNA_APP_KEY": "key1"})
    assert (job.title, job.company, job.country) == ("Payroll Officer", "Tidewell Logistics", "GB")
    assert (job.employment_type, job.salary, job.posted) == ("full_time", "28,000-31,000", "2026-12-02")
    url = router.calls[0][0]
    assert "what=payroll" in url and "where=Leeds" in url and "max_days_old=8" in url and "app_key=key1" in url


def test_reed_needs_key(router):
    with pytest.raises(SourceError, match="REED_API_KEY"):
        sources.fetch_search("reed", SearchQuery(keywords=["baker"]), secrets={})


def test_reed_search_and_detail(router):
    router.add(r"reed\.co\.uk/api/1\.0/search\?", "reed_search.json")
    router.add(r"reed\.co\.uk/api/1\.0/jobs/5001$", "reed_job.json")
    (job,) = sources.fetch_search("reed", SearchQuery(keywords=["bakery"]), secrets={"REED_API_KEY": "k"})
    assert (job.company, job.country, job.posted, job.salary) == ("Brightwater Foods", "GB", "2026-12-01", "GBP 26,000-28,000 per year")
    auth = router.calls[0][1]["headers"]["Authorization"]
    assert base64.b64decode(auth.split()[1]).decode() == "k:"
    full = sources.fetch_detail(job)   # list results only carry a snippet
    assert full.employment_type == "part_time" and "Food hygiene level 2" in full.description
    assert sources.check_live(job.url) is True


def test_rss_and_atom(router):
    router.add(r"board\.example/feed", "feed.rss")
    router.add(r"quillon\.example/feed", "feed.atom")
    jobs = sources.fetch_search("rss", SearchQuery(url="https://board.example/feed"), secrets={})
    nurse, clerk = jobs
    assert (nurse.title, nurse.company, nurse.country, nurse.posted) == ("Community Nurse", "Fernhill Health", "", "2026-12-02")
    assert clerk.company == "Larkspur Accounting"
    only = sources.fetch_search("rss", SearchQuery(url="https://board.example/feed", keywords=["nurse"], since="2026-11-01"),
                                secrets={})
    assert [j.title for j in only] == ["Community Nurse"]
    (lab,) = sources.fetch_search("rss", SearchQuery(url="https://quillon.example/feed"), secrets={})
    assert (lab.title, lab.company, lab.url, lab.posted) == ("Lab Technician", "Quillon Labs",
                                                             "https://quillon.example/careers/lab-tech", "2026-12-04")
    assert lab.description == "Keep the lab running."


def test_unknown_search_source(router):
    with pytest.raises(SourceError):
        sources.fetch_search("monster", SearchQuery(), secrets={})

# ---------------------------------------------------------------- probe


def test_probe_by_name(router):
    router.add(r"boards-api\.greenhouse\.io/v1/boards/northwindanalytics$", "greenhouse_board.json")
    router.add(r"boards-api\.greenhouse\.io/v1/boards/northwindanalytics/jobs$", "greenhouse_jobs.json")
    router.add(r"api\.smartrecruiters\.com/v1/companies/northwind", body='{"totalFound": 0, "content": []}')
    router.add(r"widget/accounts/northwind-analytics", "workable_widget.json")   # a different company
    found = sources.probe("Northwind Analytics Ltd")
    assert [(c.ats, c.slug, c.company, c.jobs_count) for c in found] == [
        ("greenhouse", "northwindanalytics", "Northwind Analytics", 2)]
    assert found[0].url == "https://job-boards.greenhouse.io/northwindanalytics"


def test_probe_careers_page(router):
    router.add(r"fernhill\.example", "careers_page.html")
    router.add(r"api\.lever\.co/v0/postings/fernhill\?mode=json", "lever_postings.json")
    router.add(r"posting-api/job-board/quillon", "ashby_board.json")
    found = sources.probe("https://fernhill.example/careers")
    assert [(c.ats, c.slug, c.jobs_count) for c in found] == [("lever", "fernhill", 2), ("ashby", "quillon", 1)]


def test_probe_uses_pack(router, tmp_path, monkeypatch):
    (tmp_path / "ats_boards.csv").write_text("company,ats,slug,industries,countries\nFernhill Health,lever,fernhill,healthcare,GB\n")
    monkeypatch.setattr(sources, "PACKS", tmp_path)
    router.add(r"api\.lever\.co/v0/postings/fernhill\?mode=json", "lever_postings.json")
    found = sources.probe("Fernhill Health")
    assert [(c.ats, c.slug, c.company) for c in found] == [("lever", "fernhill", "Fernhill Health")]


def test_probe_command(router, ws, capsys):
    router.add(r"api\.lever\.co/v0/postings/fernhill-health\?mode=json", "lever_postings.json")
    assert main(["probe", "Fernhill Health", "--add"]) == 0
    assert "lever:fernhill-health" in capsys.readouterr().out
    assert main(["probe", "Fernhill Health", "--add", "--json"]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["added"] == [] and out["missing"] == []          # already on the watchlist
    assert out["results"]["Fernhill Health"][0]["jobs_count"] == 2
    with (ws.state / "watchlist.csv").open() as handle:
        rows = list(csv.DictReader(handle))
    assert [(r["company"], r["ats"], r["slug"], r["via"]) for r in rows] == [("Fernhill Health", "lever", "fernhill-health", "probe")]
    assert main(["probe", "Nobody Here Co"]) == 4

# ---------------------------------------------------------------- helpers


def test_html_to_text():
    assert _util.html_to_text("<p>One&nbsp;two</p><ul><li>A</li><li>B</li></ul><script>x()</script><p>End</p>") == \
        "One two\n\n- A\n- B\n\nEnd"
    assert _util.html_to_text("&lt;p&gt;Escaped &amp;amp; fine&lt;/p&gt;") == "Escaped & fine"
    assert _util.html_to_text("Line one<br>Line two​") == "Line one\nLine two"


@pytest.mark.parametrize("value,expected", [
    ("Full-time", "full_time"), ("FULL_TIME", "full_time"), ("Regular Full Time (Salary)", "full_time"),
    ("PartTime", "part_time"), ("Intern", "internship"), ("CONTRACTOR", "contract"),
    ("fulltime_fixed_term", "contract"), ("Temporary", "temporary"), (["PART_TIME", "FULL_TIME"], "full_time"),
    ("Internship/Attachment", "internship"), ("", ""), ("Volunteer", "")])
def test_employment_type(value, expected):
    assert _util.employment_type(value) == expected


@pytest.mark.parametrize("value,expected", [
    ("Leeds, United Kingdom", "GB"), ("Remote, Canada; Remote, United States", ""), ("Austin, TX", ""),
    ("Singapore", "SG"), ("Berlin, Germany; Munich, Germany", "DE"), ("Remote", ""), ("UK", "GB")])
def test_country_from_location(value, expected):
    assert _util.country_from_location(value) == expected


def test_dates():
    assert _util.iso_date(1763452800000) == "2025-11-18"
    assert _util.iso_date("2026-12-03 13:26:40 UTC") == "2026-12-03"
    assert _util.iso_date("Tue, 01 Dec 2026 11:23:25 +1100") == "2026-12-01"
    assert _util.iso_date("01/12/2026") == "2026-12-01"
    assert _util.iso_date("soon") == ""
