"""Job sources: company job boards (ATS APIs), keyword search APIs, feeds and single links.

Public interface (see docs/contracts.md, "Python interfaces"):
    fetch_board(ats, slug, *, company="", since=None) -> list[Job]
    fetch_search(name, query, *, secrets) -> list[Job]
    fetch_detail(job) -> Job
    read_url(url) -> Job                  raises NeedsHuman; SourceError(status=404) when closed
    check_live(url) -> bool | None
    greenhouse_jid(url) -> str            the gh_jid on an employer's own page link
    greenhouse_live(job_id, boards, *, confirm_host='') -> (bool | None, why)
    probe(name_or_url) -> list[BoardCandidate]
    detect_board(url) -> (ats, slug) | None

Only public, documented endpoints are used, through jobkit.net. Sites whose terms
bar automated collection are never fetched: read_url raises NeedsHuman for them.
"""

import csv
import dataclasses
import html
import re
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import parse_qs, quote, urlsplit

from .. import net
from ..errors import NeedsHuman, SourceError
from ..models import BoardCandidate, Job, SearchQuery
from ..paths import PACKS
from ..text import company_key, same_company
from . import ats as _ats
from . import search as _search
from ._util import job_from_ld, job_postings_ld, ld_expired

ATS_NAMES = _ats.ATS_NAMES
SEARCH_NAMES = _search.SEARCH_NAMES

__all__ = ["ATS_NAMES", "SEARCH_NAMES", "fetch_board", "fetch_search", "fetch_detail", "read_url",
           "check_live", "greenhouse_jid", "greenhouse_live", "probe", "probe_name", "detect_board", "blocked_site"]

# ---------------------------------------------------------------- sites that must not be read automatically

_BLOCKED = re.compile(
    r"(^|\.)("
    r"(linkedin|indeed|glassdoor|seek|jobstreet|jobsdb|ziprecruiter|monster|stepstone|totaljobs|cwjobs|"
    r"simplyhired|careerbuilder|jora|jooble|adzuna|efinancialcareers|naukri|xing|wellfound|caterer|cv-library)"
    r"\.(com|co|net|org|jobs|de|fr|es|it|nl|be|ch|at|ie|ca|in|sg|hk|my|ph|id|vn|th|jp|au|nz|uk|pl|se|dk|no|fi|"
    r"com\.[a-z]{2}|co\.[a-z]{2})"
    r"|lnkd\.in|angel\.co|dice\.com)$", re.I)


def blocked_site(url: str) -> str:
    """The host name if the site's terms bar automated collection, else ''."""
    host = urlsplit(url if "://" in (url or "") else "https://" + (url or "")).netloc.lower().split(":")[0]
    return host if _BLOCKED.search(host) else ""


def _needs_browser(host: str, what: str = "read") -> NeedsHuman:
    return NeedsHuman(f"{host} does not allow automated {what}ing. Open the link in your browser and paste the "
                      f"job description (./jk add --jd-file FILE --company C --role R --url URL).")

# ---------------------------------------------------------------- boards and searches


def fetch_board(ats: str, slug: str, *, company: str = "", since: str | None = None, keywords=None) -> list:
    """Every open posting on one company board. For workday and teamtailor, slug is the careers site URL.
    `keywords` (the user's track titles) are used only where reading every posting is costly: Workday."""
    return _ats.list_board(ats, slug, company, since, keywords)


def fetch_search(name: str, query: SearchQuery, *, secrets: dict) -> list:
    """Keyword search on mycareersfuture, adzuna, reed, nhsjobs, or an RSS/Atom feed (query.url)."""
    _search.remember_secrets(secrets)
    if name == "mycareersfuture":
        return _search.search_mycareersfuture(query)
    if name == "adzuna":
        return _search.search_adzuna(query, secrets)
    if name == "reed":
        return _search.search_reed(query, secrets)
    if name == "nhsjobs":
        return _search.search_nhsjobs(query)
    if name in ("rss", "atom"):
        return _search.search_rss(query)
    raise SourceError(f"unknown search source '{name}' (known: {', '.join(SEARCH_NAMES)})")

# ---------------------------------------------------------------- single postings


def detect_board(url: str):
    """(ats, slug) for a link on a known ATS, without any network request; None otherwise."""
    parsed = _ats.parse_url(url)
    if not parsed or not parsed[1]:
        return None
    return parsed[0], parsed[1]


def _from_ats(parsed, company: str = ""):
    ats, slug, job_id = parsed
    return _ats.get_one(ats, slug, job_id, company)


def _closed(url: str) -> SourceError:
    return SourceError(f"the posting is closed or removed: {url}", status=404)


_URL_IN_PAGE = re.compile(
    r"(?:https?:)?//[A-Za-z0-9.-]*(?:greenhouse\.io|lever\.co|ashbyhq\.com|smartrecruiters\.com|recruitee\.com|"
    r"workable\.com|teamtailor\.com|myworkdayjobs\.com|myworkdaysite\.com|pinpointhq\.com)[^\s\"'<>\\)]*", re.I)
_NOT_SLUGS = {"embed", "api", "v0", "v1", "js", "static", "assets", "images", "img", "css", "widget", "j", "o",
              "oneclick-ui", "favicon.ico", "posting-api"}


def _ats_links(page: str) -> list:
    """(ats, slug, job_id) for every ATS link or embed found in a page."""
    found = []
    for raw in _URL_IN_PAGE.findall(page or ""):
        link = html.unescape(raw)
        link = "https:" + link if link.startswith("//") else link
        parsed = _ats.parse_url(link)
        if parsed and parsed[0] not in ("workday", "teamtailor") and (
                not parsed[1] or parsed[1].lower() in _NOT_SLUGS or not re.fullmatch(r"[A-Za-z0-9_.-]+", parsed[1])):
            continue
        if parsed and parsed not in found:
            found.append(parsed)
    return found


def _get_page(url: str) -> str:
    return net.get_text(url, headers={"Accept": "text/html,application/xhtml+xml"})


def _from_page(url: str, page: str):
    """A Job from a page's JSON-LD or from an ATS job embedded in it; None if neither."""
    postings = job_postings_ld(page)
    if postings:
        return job_from_ld(postings[0], url)
    links = _ats_links(page)
    gh_jid = (parse_qs(urlsplit(url).query).get("gh_jid") or [""])[0]
    if gh_jid:
        for ats, slug, _ in links:
            if ats == "greenhouse":
                links.insert(0, ("greenhouse", slug, gh_jid))
                break
    for parsed in links:
        if parsed[2]:
            job = _from_ats(parsed)
            if job is None:
                raise _closed(url)
            return job
    return None


def read_url(url: str) -> Job:
    """Any job link as a Job. Raises NeedsHuman when it cannot be read automatically
    and SourceError (status 404) when the posting is closed."""
    url = (url or "").strip()
    if not url:
        raise NeedsHuman("no link given")
    host = blocked_site(url)
    if host:
        raise _needs_browser(host)
    parsed = _ats.parse_url(url)
    if parsed:
        if not parsed[2]:
            raise NeedsHuman(f"{url} is a {parsed[0]} job board, not one posting. Pick a job from it "
                             f"(./jk probe {url}) or give the posting's own link.")
        job = _from_ats(parsed)
        if job is None:
            raise _closed(url)
        return job
    if "mycareersfuture.gov.sg" in url:
        uuid = _search.mcf_uuid(url)
        if not uuid:
            raise NeedsHuman(f"could not find a job id in {url}")
        found = _search.mycareersfuture_one(uuid)
        if not found or not found[1]:
            raise _closed(url)
        return found[0]
    if "reed.co.uk" in url:
        job_id = _search.reed_id(url)
        job, live = _search.reed_one(job_id) if job_id else (None, None)
        if live is False:
            raise _closed(url)
        if job is None:
            raise NeedsHuman("Reed links are read through the Reed API: add REED_API_KEY to workspace/secrets.env, "
                             "or open the link in your browser and paste the job description.")
        return job
    try:
        page = _get_page(url)
    except SourceError as exc:
        if exc.status in (404, 410):
            raise _closed(url)
        raise
    job = _from_page(url, page)
    if job is None or not job.title:
        raise NeedsHuman(f"could not read a job description from {url}. Open it in your browser and paste the "
                         f"description (./jk add --jd-file FILE --company C --role R --url URL).")
    return job


def check_live(url: str):
    """True if the posting is open, False if it is gone, None if that cannot be told."""
    url = (url or "").strip()
    if not url or blocked_site(url):
        return None
    try:
        parsed = _ats.parse_url(url)
        if parsed:
            return None if not parsed[2] else _from_ats(parsed) is not None
        if "mycareersfuture.gov.sg" in url:
            uuid = _search.mcf_uuid(url)
            found = _search.mycareersfuture_one(uuid) if uuid else None
            return None if not uuid else bool(found and found[1])
        if "reed.co.uk" in url:
            job_id = _search.reed_id(url)
            return _search.reed_one(job_id)[1] if job_id else None
        try:
            page = _get_page(url)
        except SourceError as exc:
            if exc.status in (404, 410):
                return False
            return None
        postings = job_postings_ld(page)
        if postings:
            return not ld_expired(postings[0])
        return None
    except SourceError:
        return None


GREENHOUSE_API = "boards-api.greenhouse.io"


def _bare_host(url) -> str:
    host = (urlsplit(str(url or "")).hostname or "").lower()
    return host[4:] if host.startswith("www.") else host


def greenhouse_jid(url: str) -> str:
    """The Greenhouse job id on an employer's own careers page link (`?gh_jid=123`), or ''.
    '' for links on Greenhouse itself, which check_live reads directly."""
    parts = urlsplit((url or "").strip())
    host = (parts.hostname or "").lower()
    if not host or host == "greenhouse.io" or host.endswith(".greenhouse.io"):
        return ""
    value = (parse_qs(parts.query).get("gh_jid") or [""])[0].strip()
    return value if value.isdigit() else ""


def _gh_board_hosts(board: str) -> set:
    jobs = net.get_json(f"https://{GREENHOUSE_API}/v1/boards/{quote(board)}/jobs").get("jobs") or []
    return {_bare_host(j.get("absolute_url")) for j in jobs} - {""}


def greenhouse_live(job_id: str, boards, *, confirm_host: str = "") -> tuple:
    """(live, why) for one Greenhouse job id, asked of the Greenhouse job board API on each board:
    True once a board has the job, False when every board answers 404 or 410, None otherwise.
    Greenhouse also answers 404 for a board token that does not exist, so with `confirm_host` (boards
    found by company name, not by the job's own source id) a 404 counts only when the board lists
    jobs whose links are on that host. Callers that may meet redirects run it inside
    net.only_hosts(lambda h: h == GREENHOUSE_API)."""
    gone, unsure = [], []
    for board in boards:
        try:
            if _ats.greenhouse_one(board, job_id) is not None:
                return True, f"open on Greenhouse board {board}"
            if confirm_host and _bare_host("https://" + confirm_host) not in _gh_board_hosts(board):
                unsure.append(f"board {board} not confirmed as the one behind {confirm_host}")
            else:
                gone.append(board)
        except SourceError as exc:
            unsure.append(f"{board}: {exc}")
    if not boards:
        return None, f"gh_jid={job_id} but no Greenhouse board is known for this company"
    if unsure:
        return None, f"Greenhouse API gave no clear answer for job {job_id} ({'; '.join(unsure)})"
    return False, f"Greenhouse API: job {job_id} is no longer on board {', '.join(gone)}"


_FILL = ("apply_url", "location", "country", "posted", "employment_type", "salary", "company")
SNIPPET_SOURCES = {"reed"}      # list results carry only the first lines of the description


def _merge(job: Job, detail: Job) -> Job:
    out = dataclasses.replace(job)
    for name in _FILL:
        if not getattr(out, name) and getattr(detail, name):
            setattr(out, name, getattr(detail, name))
    if out.remote is None and detail.remote is not None:
        out.remote = detail.remote
    if len(detail.description or "") > len(out.description or ""):
        out.description = detail.description
    return out


def _parsed_from_id(job: Job):
    """(ats, slug, job_id) from a board job's source_id, for postings shown on a company's own domain."""
    parts = job.source_id.split(":", 2)
    if len(parts) != 3 or parts[0] not in ("greenhouse", "lever", "ashby", "smartrecruiters", "workable", "recruitee"):
        return None
    if parts[0] == "recruitee":   # the offer API takes the offer slug from the posting path
        m = re.search(r"/o/([^/?#]+)", job.url or "")
        return ("recruitee", parts[1], m.group(1)) if m else None
    return parts[0], parts[1], parts[2]


def fetch_detail(job: Job) -> Job:
    """The job with its description and any missing fields filled from the posting.
    Returned unchanged when nothing more can be read; SourceError(status=404) if the posting is gone."""
    if job.description and job.source not in SNIPPET_SOURCES:
        return job
    url = job.url or job.apply_url
    if not url or blocked_site(url) or job.source == "adzuna":
        return job
    if job.source == "mycareersfuture" or "mycareersfuture.gov.sg" in url:
        uuid = job.source_id.split(":", 1)[1] if job.source_id.startswith("mycareersfuture:") else _search.mcf_uuid(url)
        found = _search.mycareersfuture_one(uuid) if uuid else None
        if uuid and not found:
            raise _closed(url)
        return _merge(job, found[0]) if found else job
    if job.source == "reed" or "reed.co.uk" in url:
        job_id = job.source_id.split(":", 1)[1] if job.source_id.startswith("reed:") else _search.reed_id(url)
        detail, live = _search.reed_one(job_id) if job_id else (None, None)
        if live is False:
            raise _closed(url)
        return _merge(job, detail) if detail else job
    parsed = _ats.parse_url(url) or _ats.parse_url(job.apply_url) or _parsed_from_id(job)
    if parsed and parsed[2]:
        detail = _from_ats(parsed, job.company)
        if detail is None:
            raise _closed(url)
        return _merge(job, detail)
    try:
        page = _get_page(url)
    except SourceError as exc:
        if exc.status in (404, 410):
            raise _closed(url)
        raise
    detail = _from_page(url, page)
    return _merge(job, detail) if detail else job

# ---------------------------------------------------------------- finding a company's board


def _board_url(ats: str, slug: str) -> str:
    return {"greenhouse": f"https://job-boards.greenhouse.io/{slug}", "lever": f"https://jobs.lever.co/{slug}",
            "ashby": f"https://jobs.ashbyhq.com/{slug}", "smartrecruiters": f"https://careers.smartrecruiters.com/{slug}",
            "recruitee": f"https://{slug}.recruitee.com", "workable": f"https://apply.workable.com/{slug}/",
            "teamtailor": f"{slug.rstrip('/')}/jobs", "workday": slug,
            "pinpoint": f"https://{slug}.pinpointhq.com", "eightfold": slug}[ats]


PROBE_TOP_LOCATIONS = 3
PROBE_SAMPLES = 2


def _summary(pairs) -> tuple:
    """(most common locations, sample titles) from (title, location) pairs, so a reader can see at a
    glance whether a board belongs to the company and place they meant."""
    counts = {}
    for _, location in pairs:
        for place in re.split(r"\s*[;|]\s*", str(location or "")):
            place = ", ".join(x.strip() for x in place.split(",") if x.strip())   # "Dublin, , Ireland"
            if place:
                counts[place] = counts.get(place, 0) + 1
    top = [p for p, _ in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:PROBE_TOP_LOCATIONS]]
    titles = []
    for title, _ in pairs:
        title = str(title or "").strip()
        if title and title not in titles:
            titles.append(title)
        if len(titles) >= PROBE_SAMPLES:
            break
    return top, titles


def _place(*parts) -> str:
    return ", ".join(dict.fromkeys(str(p).strip() for p in parts if p and str(p).strip()))


def board_info(ats: str, slug: str, expect: str = ""):
    """A BoardCandidate if the board exists (and, where the ATS names the company, it matches `expect`),
    with its most common locations and two sample titles."""
    try:
        name, count, pairs = "", 0, []
        if ats == "greenhouse":
            name = net.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}").get("name") or ""
            jobs = net.get_json(f"https://boards-api.greenhouse.io/v1/boards/{slug}/jobs").get("jobs") or []
            count = len(jobs)
            pairs = [(j.get("title"), (j.get("location") or {}).get("name")) for j in jobs]
        elif ats == "lever":
            data = _ats._lever_get(f"{slug}?mode=json")
            data = data if isinstance(data, list) else []
            count = len(data)
            pairs = [(j.get("text"), "; ".join(x for x in ((j.get("categories") or {}).get("allLocations")
                                                           or [(j.get("categories") or {}).get("location")]) if x))
                     for j in data]
        elif ats == "ashby":
            jobs = _ats._ashby_board(slug)
            count = len(jobs)
            pairs = [(j.get("title"), j.get("location")) for j in jobs]
        elif ats == "smartrecruiters":
            data = net.get_json(f"https://api.smartrecruiters.com/v1/companies/{slug}/postings?limit=100")
            count = int(data.get("totalFound") or 0)
            if not count:
                return None  # unknown companies also answer with an empty list
            content = data.get("content") or [{}]
            name = (content[0].get("company") or {}).get("name") or ""
            pairs = [(j.get("name"), (j.get("location") or {}).get("fullLocation")
                      or _place((j.get("location") or {}).get("city"), (j.get("location") or {}).get("country")))
                     for j in content]
        elif ats == "recruitee":
            offers = net.get_json(f"https://{slug}.recruitee.com/api/offers/").get("offers") or []
            count, name = len(offers), (offers[0].get("company_name") if offers else "") or ""
            pairs = [(o.get("title"), o.get("location") or _place(o.get("city"), o.get("country"))) for o in offers]
        elif ats == "workable":
            data = net.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{slug}")
            jobs = data.get("jobs") or []
            name, count = data.get("name") or "", len(jobs)
            pairs = [(j.get("title"), _place(j.get("city"), j.get("country"))) for j in jobs]
        elif ats == "teamtailor":
            jobs = _ats.teamtailor_list(slug)
            count, name = len(jobs), (jobs[0].company if jobs else "")
            pairs = [(j.title, j.location) for j in jobs]
            slug = _ats._site_root(slug)
        elif ats == "pinpoint":
            jobs = _ats._pinpoint_board(slug)
            count = len(jobs)
            pairs = [(j.get("title"), _place((j.get("location") or {}).get("city") or (j.get("location") or {}).get("name"),
                                             (j.get("location") or {}).get("province"))) for j in jobs]
        elif ats == "eightfold":
            jobs = _ats.eightfold_list(slug)       # sitemap only: titles come from the job links
            count = len(jobs)
            pairs = [(j.title, j.location) for j in jobs]
        elif ats == "workday":
            host, tenant, site, api, public = _ats._workday_base(slug)
            data = net.post_json(f"{api}/jobs", {"appliedFacets": {}, "limit": 20, "offset": 0, "searchText": ""})
            count, name, slug = int(data.get("total") or 0), _ats._slug_name(tenant), public
            pairs = [(j.get("title"), j.get("locationsText")) for j in data.get("jobPostings") or []]
        else:
            return None
    except SourceError:
        return None
    if expect and name and not same_company(expect, name):
        return None
    locations, samples = _summary(pairs)
    return BoardCandidate(ats=ats, slug=slug, company=name or expect or _ats._slug_name(slug), jobs_count=count,
                          url=_board_url(ats, slug), locations=locations, samples=samples)


def _pack_boards(name: str) -> list:
    path = PACKS / "ats_boards.csv"
    if not path.exists():
        return []
    with path.open(encoding="utf-8", newline="") as handle:
        return [(row.get("ats", "").strip(), row.get("slug", "").strip(), row.get("company", "").strip())
                for row in csv.DictReader(handle)
                if row.get("company") and same_company(name, row["company"]) and row.get("ats") in ATS_NAMES]


def slug_guesses(name: str) -> list:
    words = [re.sub(r"[^a-z0-9]", "", w) for w in company_key(name).split()]
    words = [w for w in words if w]
    if not words:
        return []
    guesses = ["".join(words)]
    if len(words) > 1:
        guesses.append("-".join(words))
    return guesses


def _is_url(value: str) -> bool:
    value = value.strip()
    return "://" in value or (" " not in value and "/" in value and "." in value.split("/")[0])


def _check_all(pairs: list, expect: str) -> list:
    if not pairs:
        return []
    with ThreadPoolExecutor(max_workers=min(6, len(pairs))) as pool:
        found = list(pool.map(lambda p: board_info(p[0], p[1], expect), pairs))
    out, seen = [], set()
    for cand in found:
        if cand and (cand.ats, cand.slug.lower()) not in seen:
            seen.add((cand.ats, cand.slug.lower()))
            out.append(cand)
    return sorted(out, key=lambda c: -c.jobs_count)


def probe(name_or_url: str) -> list:
    """Job boards for a company name, or for a careers page or job link. Best first."""
    value = (name_or_url or "").strip()
    if not value:
        return []
    if _is_url(value):
        url = value if "://" in value else "https://" + value
        if blocked_site(url):
            return []
        parsed = _ats.parse_url(url)
        if parsed and parsed[1]:
            return _check_all([(parsed[0], parsed[1])], "")
        try:
            page = _get_page(url)
        except SourceError:
            return []
        pairs = []
        for ats, slug, _ in _ats_links(page):
            if (ats, slug) not in pairs and slug:
                pairs.append((ats, slug))
        if re.search(r"teamtailor", page, re.I):
            root = "https://" + urlsplit(url).netloc
            if ("teamtailor", root) not in pairs:
                pairs.append(("teamtailor", root))
        return _check_all(pairs, "")
    return probe_name(value)


def probe_name(name: str) -> list:
    """Job boards for a company name only: the pack list, then slug guesses on the ATS APIs.
    Never fetches anything but applicant tracking system APIs, whatever the name holds."""
    value = (name or "").strip()
    if not value:
        return []
    known = _pack_boards(value)
    if known:
        found = _check_all([(a, s) for a, s, _ in known], "")
        for cand in found:
            cand.company = next((c for a, s, c in known if a == cand.ats and s.lower() == cand.slug.lower()), cand.company)
        if found:
            return found
    pairs = [(ats, slug) for slug in slug_guesses(value) for ats in _ats.SLUG_ATS]
    # Some APIs answer any guessed slug with an empty board, so a guess counts only with open jobs.
    found = [c for c in _check_all(pairs, value) if c.jobs_count > 0]
    for cand in found:
        if cand.ats in ("lever", "ashby"):   # these APIs do not name the company
            cand.company = value
    return found
