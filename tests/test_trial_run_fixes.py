"""Bugs found by re-running an already applied job end to end. Every fixture is invented."""

import datetime as dt

from jobkit import closing
from jobkit.cli import main
from jobkit.jobfolder import JobFolder, folder_for
from jobkit.safety import JobContext, other_companies_in, precheck, same_site
from jobkit.sources._util import employment_type_from_text
from jobkit.tracker import Tracker
from test_safety import add, good_dump, ready  # noqa: F401


# ---------------------------------------------------------------- Workable short links

def test_a_workable_short_link_matches_its_own_form_only():
    short = "https://apply.workable.com/j/AB12CD34EF"
    assert same_site("https://apply.workable.com/examplewidgets/j/AB12CD34EF/apply/", [short])
    assert same_site("https://examplewidgets.workable.com/j/AB12CD34EF/apply", [short])
    assert not same_site("https://apply.workable.com/otherfirm/j/ZZ99ZZ99ZZ/apply/", [short])
    full = "https://apply.workable.com/examplewidgets/j/AB12CD34EF/"
    assert same_site("https://apply.workable.com/examplewidgets/j/AB12CD34EF/apply/", [full])
    assert not same_site("https://apply.workable.com/otherfirm/j/AB12CD34EF/apply/", [full])


# ---------------------------------------------------------------- the user's own names in letters

def test_names_from_the_users_own_resume_or_facts_are_not_other_companies(ready):
    ws, job_id, folder = ready
    for company in ("Quillfeather Billing", "Lanternfish Automation", "Bramblewood Analytics"):
        add(ws, company=company, title="Analyst", url=f"https://example.org/{company.split()[0].lower()}")
    with open(ws.facts, "a", encoding="utf-8") as out:
        out.write("\n- 2026-01-10 [tool] I run invoices through Quillfeather Billing.\n")
    with open(ws.resume, "a", encoding="utf-8") as out:
        out.write("# Tools: Lanternfish Automation\n")         # in the file, though in no entry's org
    text = "I used Quillfeather Billing and Lanternfish Automation; Bramblewood Analytics was a client."
    assert other_companies_in(text, JobContext(ws, job_id)) == ["Bramblewood Analytics"]


# ---------------------------------------------------------------- marketing and talent-pool boxes

def test_a_marketing_box_needs_the_setting_or_the_users_yes_for_this_job(ready):
    ws, job_id, folder = ready
    dump = good_dump(job_id)
    dump["checkboxes"][1].update(text="Add me to your talent pool (required)", required=True)
    asks = precheck(JobContext(ws, job_id), dump).asks
    assert any("marketing" in a for a in asks), asks
    dump["checkboxes"][1]["checked"] = True
    assert any("marketing box ticked" in f for f in precheck(JobContext(ws, job_id), dump).fails)
    dump["checkboxes"][1]["approved_by_user"] = True
    assert not precheck(JobContext(ws, job_id), dump).fails


# ---------------------------------------------------------------- the fit file

def test_fit_md_is_the_fit_file_and_old_analysis_md_is_still_read(tmp_path):
    folder = JobFolder(tmp_path)
    assert folder.fit.name == "fit.md"
    (tmp_path / "analysis.md").write_text("Verdict: Apply", encoding="utf-8")
    assert folder.fit.name == "analysis.md"
    (tmp_path / "fit.md").write_text("Verdict: Apply", encoding="utf-8")
    assert folder.fit.name == "fit.md"


# ---------------------------------------------------------------- facts an ad states about itself

AD = """# Data Product Manager

- Location: Toronto
- Employment type: Full-time / Permanent
- Posted: 2026-09-02 on the company site; a job board shows "1 week ago"

Role: Contract Manager for our data platform.
"""


def test_add_jd_file_reads_the_posted_date_and_employment_type(persona, tmp_path):
    ws = persona("developer")
    ad = tmp_path / "ad.md"
    ad.write_text(AD, encoding="utf-8")
    assert main(["add", "--jd-file", str(ad), "--company", "Example Widgets", "--role", "Data Product Manager",
                 "--country", "CA"]) == 0
    meta, _ = folder_for(ws, Tracker(ws).rows()[-1]).read_jd()
    assert meta["posted"] == "2026-09-02" and meta["employment_type"] == "full_time"


def test_stated_type_and_posted_wording():
    assert employment_type_from_text("**Job type:** Part-time") == "part_time"
    assert employment_type_from_text("Role: Contract Manager") == ""
    assert employment_type_from_text("We value full-time learning.") == ""
    today = dt.date(2027, 1, 5)
    assert closing.posted_from_text("Date posted: 20 December", today=today) == "2026-12-20"
    assert closing.posted_from_text("Posted 3 days ago", today=today) == "2027-01-02"
    assert closing.posted_from_text("Posted on 2027-03-01", today=today) == ""          # never in the future
    assert closing.posted_from_text("We posted record results in 2026.", today=today) == ""


# ---------------------------------------------------------------- SmartRecruiters link shapes

def test_a_smartrecruiters_form_matches_its_job_link_in_every_shape():
    form = "https://jobs.smartrecruiters.com/oneclick-ui/company/ExampleWidgets/publication/815f51c0-aaaa-bbbb"
    for job in ("https://jobs.smartrecruiters.com/ni/ExampleWidgets/5049641f-cccc-graduate-analyst",
                "https://jobs.smartrecruiters.com/ExampleWidgets/744000012345678-graduate-analyst",
                "https://jobs.smartrecruiters.com/en/examplewidgets/744000012345678-graduate-analyst",
                "https://careers.smartrecruiters.com/ExampleWidgets"):
        assert same_site(form, [job]), job
    assert same_site("https://jobs.smartrecruiters.com/ExampleWidgets/744000012345678-graduate-analyst",
                     ["https://jobs.smartrecruiters.com/ni/examplewidgets/744000012345678-graduate-analyst"])
    other = "https://jobs.smartrecruiters.com/oneclick-ui/company/OtherFirm/publication/815f51c0-aaaa-bbbb"
    assert not same_site(other, ["https://jobs.smartrecruiters.com/ni/ExampleWidgets/5049641f-cccc-analyst"])
    assert not same_site(other, ["https://jobs.smartrecruiters.com/ExampleWidgets/744000012345678-analyst"])
    assert not same_site("https://jobs.smartrecruiters.com/oneclick-ui/publication/815f51c0",
                         ["https://jobs.smartrecruiters.com/ExampleWidgets/744000012345678-analyst"])


def test_other_path_tenant_sites_still_compare_the_first_segment():
    assert same_site("https://job-boards.greenhouse.io/examplewidgets/jobs/123",
                     ["https://boards.greenhouse.io/examplewidgets/jobs/123"])
    assert not same_site("https://jobs.lever.co/otherfirm/abc/apply", ["https://jobs.lever.co/examplewidgets/abc"])
    assert not same_site("https://jobs.ashbyhq.com/ni/abc", ["https://jobs.ashbyhq.com/examplewidgets/abc"])


# ---------------------------------------------------------------- page options are not free text

def test_an_option_picked_from_the_page_is_not_scanned_for_other_companies(ready):
    ws, job_id, folder = ready
    add(ws, company="Searchwell", title="Analyst", url="https://example.org/searchwell")
    dump = good_dump(job_id)
    dump["fields"].append({"label": "How did you hear about us?", "type": "select", "required": True,
                           "value": "Search Engine (e.g. Searchwell, Findly)"})
    fails = precheck(JobContext(ws, job_id), dump).fails
    assert not any("another company" in f for f in fails), fails
    for ftype in ("radio", "dropdown", "multiselect"):
        dump["fields"][-1]["type"] = ftype
        assert not any("another company" in f for f in precheck(JobContext(ws, job_id), dump).fails), ftype
    for ftype in ("text", "textarea", "combobox"):     # a type-ahead box can hold typed text
        dump["fields"][-1]["type"] = ftype
        fails = precheck(JobContext(ws, job_id), dump).fails
        assert any("another company you track ('Searchwell')" in f for f in fails), (ftype, fails)


def test_a_smartrecruiters_link_without_a_company_matches_nothing():
    s = "https://jobs.smartrecruiters.com"
    assert not same_site(s + "/oneclick-ui/publication/815f", [s])
    assert not same_site(s + "/oneclick-ui/publication/815f", [s + "/"])
    assert not same_site(s + "/oneclick-ui/publication/815f", ["https://www.smartrecruiters.com/"])
    assert not same_site(s + "/oneclick-ui/publication/1", [s + "/oneclick-ui/publication/2"])
    assert not same_site(s + "/oneclick-ui/company/", [s])
    assert not same_site(s + "/oneclick-ui/company/", [s + "/oneclick-ui/company/"])


def test_a_two_letter_smartrecruiters_company_is_not_taken_for_a_prefix():
    s = "https://jobs.smartrecruiters.com"
    form = s + "/oneclick-ui/company/EY/publication/815f51c0-aaaa-bbbb"
    assert same_site(form, [s + "/EY/744000012345678-graduate-analyst/apply"])
    assert same_site(form, [s + "/ni/EY/5049641f-cccc-dddd-graduate-analyst"])
    assert not same_site(form, [s + "/ni/ExampleWidgets/5049641f-cccc-dddd-graduate-analyst"])


def test_smartrecruiters_links_with_trailing_slashes_and_queries():
    s = "https://jobs.smartrecruiters.com"
    form = s + "/oneclick-ui/company/ExampleWidgets/publication/815f51c0-aaaa-bbbb/?dcr_ci=ExampleWidgets"
    assert same_site(form, [s + "/ni/ExampleWidgets/5049641f-cccc-graduate-analyst/"])
    assert same_site(form, [s + "/ExampleWidgets/744000012345678-graduate-analyst?trid=abc&utm_source=board"])
    assert same_site(form + "&sid=1", [s + "/examplewidgets/"])
    assert not same_site(form, [s + "/OtherFirm/744000012345678-analyst/?trid=abc"])
