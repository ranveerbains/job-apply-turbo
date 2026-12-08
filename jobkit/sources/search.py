"""Keyword search sources: MyCareersFuture (SG), Adzuna, Reed (UK), NHS Jobs (England and Wales) and any RSS or Atom feed."""

import base64
import datetime as dt
import os
import re
import threading
import xml.etree.ElementTree as ET
from urllib.parse import urlencode, urlsplit

from .. import net
from ..errors import SourceError
from ..models import Job, SearchQuery
from ..text import matches_any
from ._util import (country_code, country_from_location, employment_type, html_to_text, iso_date, keep_since,
                    plain, remote_from_text, salary_text, throttle, today)

SEARCH_NAMES = ("mycareersfuture", "adzuna", "reed", "nhsjobs", "rss")
API_INTERVAL = 0.5      # seconds between requests to one search API

# Keys passed to fetch_search are remembered for fetch_detail and check_live in the same process.
_KEYS = {}
_KEYS_LOCK = threading.Lock()


def remember_secrets(secrets: dict) -> None:
    with _KEYS_LOCK:
        _KEYS.update({k: v for k, v in (secrets or {}).items() if v})


def secret(name: str, secrets: dict | None = None) -> str:
    return (secrets or {}).get(name) or _KEYS.get(name) or os.environ.get(name, "")


def _keywords(query: SearchQuery) -> list:
    return [k for k in (query.keywords or []) if str(k).strip()] or [""]


def _wants_country(query: SearchQuery, code: str) -> bool:
    """A single-country board is searched when no location is set or one is in that country."""
    countries = {str(loc.get("country") or "").upper() for loc in query.locations or [] if isinstance(loc, dict)}
    return not countries or code in countries


def _dedupe(jobs: list, limit: int) -> list:
    seen, out = set(), []
    for job in jobs:
        key = job.source_id or job.url
        if key not in seen:
            seen.add(key)
            out.append(job)
    return out[:limit] if limit else out

# ---------------------------------------------------------------- MyCareersFuture (Singapore government job board)

MCF_API = "https://api.mycareersfuture.gov.sg/v2"


def _mcf_job(r: dict) -> Job:
    meta = r.get("metadata") or {}
    address = r.get("address") or {}
    hiring = r.get("hiringCompany") or {}
    company = (hiring.get("name") if hiring and not meta.get("isHideHiringEmployerName") else "") \
        or (r.get("postedCompany") or {}).get("name") or ""
    if address.get("isOverseas"):
        country = country_code(address.get("overseasCountry"))
        location = address.get("overseasCountry") or ""
    else:
        country = "SG"
        districts = [d.get("location") for d in address.get("districts") or [] if d.get("location")]
        location = ", ".join(["Singapore"] + districts[:1]) if districts else "Singapore"
    arrangements = " ".join(str(f.get("flexibleWorkArrangement") or f) for f in r.get("flexibleWorkArrangements") or [])
    pay = r.get("salary") or {}
    salary = "" if meta.get("isHideSalary") else salary_text(
        pay.get("minimum"), pay.get("maximum"), "SGD", ((pay.get("type") or {}).get("salaryType") or ""))
    uuid = r.get("uuid") or ""
    url = meta.get("jobDetailsUrl") or f"https://www.mycareersfuture.gov.sg/job/{uuid}"
    return Job(company=company.strip(), title=plain(r.get("title")), url=url, apply_url=url, location=location,
               country=country, remote=remote_from_text(arrangements), source="mycareersfuture",
               source_id=f"mycareersfuture:{uuid}",
               posted=iso_date(meta.get("newPostingDate") or meta.get("originalPostingDate")),
               employment_type=employment_type([e.get("employmentType") for e in r.get("employmentTypes") or []]),
               salary=salary, description=html_to_text(r.get("description")), closes=iso_date(meta.get("expiryDate")))


def search_mycareersfuture(query: SearchQuery) -> list:
    if not _wants_country(query, "SG"):
        return []
    out = []
    per_page = 100
    for keyword in _keywords(query):
        page = 0
        while len(out) < (query.limit or 10 ** 6):
            throttle("mycareersfuture", API_INTERVAL)
            data = net.post_json(f"{MCF_API}/search?limit={per_page}&page={page}",
                                 {"search": keyword, "sortBy": ["new_posting_date"]})
            results = data.get("results") or []
            jobs = [_mcf_job(r) for r in results]
            fresh = [j for j in jobs if keep_since(j, query.since)]
            out.extend(fresh)
            page += 1
            if not results or len(fresh) < len(jobs) or page * per_page >= int(data.get("total") or 0):
                break   # newest first, so an old result means the rest are old too
    return _dedupe(out, query.limit)


def mycareersfuture_one(uuid: str):
    try:
        data = net.get_json(f"{MCF_API}/jobs/{uuid}")
    except SourceError as exc:
        if exc.status in (404, 410):
            return None
        raise
    job = _mcf_job(data)
    status = str(((data.get("status") or {}).get("jobStatus")) or "").lower()
    expiry = iso_date((data.get("metadata") or {}).get("expiryDate"))
    closed = "close" in status or bool(expiry and expiry < today().isoformat())
    return job, not closed


def mcf_uuid(url: str) -> str:
    m = re.search(r"([0-9a-f]{32})(?:[/?#]|$)", url or "")
    return m.group(1) if m else ""

# ---------------------------------------------------------------- Adzuna (needs a free API key)

ADZUNA_COUNTRIES = {"GB", "US", "AT", "AU", "BE", "BR", "CA", "CH", "DE", "ES", "FR", "IN", "IT", "MX", "NL",
                    "NZ", "PL", "SG", "ZA"}


def _adzuna_job(r: dict, code: str) -> Job:
    loc = r.get("location") or {}
    area = loc.get("area") or []
    kind = "contract" if r.get("contract_type") == "contract" else employment_type(r.get("contract_time"))
    salary = ""
    if str(r.get("salary_is_predicted") or "0") not in ("1", "true", "True"):
        salary = salary_text(r.get("salary_min"), r.get("salary_max"), "", "")
    location = loc.get("display_name") or ", ".join(reversed(area))
    url = r.get("redirect_url") or ""
    return Job(company=plain((r.get("company") or {}).get("display_name")), title=plain(r.get("title")), url=url,
               apply_url=url, location=location, country=code, remote=remote_from_text(r.get("title"), location),
               source="adzuna", source_id=f"adzuna:{code.lower()}:{r.get('id')}", posted=iso_date(r.get("created")),
               employment_type=kind, salary=salary, description=html_to_text(r.get("description")))


def search_adzuna(query: SearchQuery, secrets: dict) -> list:
    app_id, app_key = secret("ADZUNA_APP_ID", secrets), secret("ADZUNA_APP_KEY", secrets)
    if not app_id or not app_key:
        raise SourceError("adzuna needs ADZUNA_APP_ID and ADZUNA_APP_KEY in workspace/secrets.env "
                          "(free keys at https://developer.adzuna.com)")
    targets = []
    for loc in query.locations or []:
        code = str(loc.get("country") or "").upper()
        if code in ADZUNA_COUNTRIES:
            targets.extend((code, place) for place in (loc.get("places") or [""]))
    if not targets:
        raise SourceError("adzuna needs a location in one of its countries: " + ", ".join(sorted(ADZUNA_COUNTRIES)))
    days = None
    if query.since:
        days = max(1, (today() - dt.date.fromisoformat(query.since[:10])).days + 1)
    out, per_page = [], 50
    for code, place in targets:
        for keyword in _keywords(query):
            page = 1
            while len(out) < (query.limit or 10 ** 6) and page <= 20:
                params = {"app_id": app_id, "app_key": app_key, "results_per_page": per_page, "sort_by": "date",
                          "content-type": "application/json"}
                if keyword:
                    params["what"] = keyword
                if place:
                    params["where"] = place
                if days:
                    params["max_days_old"] = days
                throttle("adzuna", API_INTERVAL)
                data = net.get_json(f"https://api.adzuna.com/v1/api/jobs/{code.lower()}/search/{page}?{urlencode(params)}")
                results = data.get("results") or []
                out.extend(j for j in (_adzuna_job(r, code) for r in results) if keep_since(j, query.since))
                if len(results) < per_page or page * per_page >= int(data.get("count") or 0):
                    break
                page += 1
    return _dedupe(out, query.limit)

# ---------------------------------------------------------------- Reed (UK, needs a free API key)

REED_API = "https://www.reed.co.uk/api/1.0"


def _reed_headers(key: str) -> dict:
    token = base64.b64encode(f"{key}:".encode()).decode()
    return {"Authorization": f"Basic {token}"}


def _reed_job(r: dict) -> Job:
    kind = employment_type(r.get("contractType"))      # Permanent, Contract or Temporary
    if kind in ("", "full_time"):
        if r.get("partTime") and not r.get("fullTime"):
            kind = "part_time"
        elif r.get("fullTime"):
            kind = "full_time"
    location = r.get("locationName") or ""
    job_id = r.get("jobId")
    url = r.get("jobUrl") or f"https://www.reed.co.uk/jobs/{job_id}"
    return Job(company=plain(r.get("employerName")), title=plain(r.get("jobTitle")), url=url,
               apply_url=r.get("externalUrl") or url, location=location, country="GB",
               remote=remote_from_text(location, r.get("jobTitle")), source="reed", source_id=f"reed:{job_id}",
               posted=iso_date(r.get("datePosted") or r.get("date")), employment_type=kind,
               salary=salary_text(r.get("minimumSalary"), r.get("maximumSalary"), r.get("currency") or "GBP",
                                  r.get("salaryType") or ("year" if (r.get("minimumSalary") or 0) > 1000 else "")),
               description=html_to_text(r.get("jobDescription")), closes=iso_date(r.get("expirationDate")))


def search_reed(query: SearchQuery, secrets: dict) -> list:
    key = secret("REED_API_KEY", secrets)
    if not key:
        raise SourceError("reed needs REED_API_KEY in workspace/secrets.env (free key at https://www.reed.co.uk/developers)")
    if not _wants_country(query, "GB"):
        return []
    places = [p for loc in query.locations or [] if str(loc.get("country") or "").upper() == "GB"
              for p in (loc.get("places") or [])] or [""]
    out, per_page = [], 100
    for place in places:
        for keyword in _keywords(query):
            skip = 0
            while len(out) < (query.limit or 10 ** 6) and skip < 1000:
                params = {"resultsToTake": per_page, "resultsToSkip": skip}
                if keyword:
                    params["keywords"] = keyword
                if place:
                    params["locationName"] = place
                throttle("reed", API_INTERVAL)
                data = net.get_json(f"{REED_API}/search?{urlencode(params)}", headers=_reed_headers(key))
                results = data.get("results") or []
                out.extend(j for j in (_reed_job(r) for r in results) if keep_since(j, query.since))
                skip += per_page
                if len(results) < per_page or skip >= int(data.get("totalResults") or 0):
                    break
    return _dedupe(out, query.limit)


def reed_one(job_id: str):
    key = secret("REED_API_KEY")
    if not key:
        return None, None
    try:
        data = net.get_json(f"{REED_API}/jobs/{job_id}", headers=_reed_headers(key))
    except SourceError as exc:
        if exc.status in (404, 410):
            return None, False
        raise
    job = _reed_job(data)
    expiry = iso_date(data.get("expirationDate"))
    return job, not (expiry and expiry < today().isoformat())


def reed_id(url: str) -> str:
    m = re.search(r"reed\.co\.uk/jobs/(?:[^/?#]+/)?(\d+)", url or "")
    return m.group(1) if m else ""

# ---------------------------------------------------------------- RSS 2.0 and Atom feeds

_DC = "{http://purl.org/dc/elements/1.1/}"


# ---------------------------------------------------------------- NHS Jobs (England and Wales, keyless XML)

NHS_API = "https://www.jobs.nhs.uk/api/v1/search_xml"
NHS_MAX_PAGES = 5          # 10 vacancies a page
NHS_DISTANCE_MILES = 10
NHS_TYPES = {"permanent": "full_time", "fixed term": "contract", "fixed-term": "contract", "bank": "temporary",
             "locum": "temporary", "apprenticeship": "internship"}


def _nhs_job(item) -> Job:
    def get(name):
        return plain(_first(item, name))
    places = [plain(loc.text or "") for loc in item.iter() if _local(loc.tag) == "location" and (loc.text or "").strip()]
    kind = get("type").lower()
    return Job(company=get("employer"), title=get("title"), url=get("url"), apply_url=get("url"),
               location="; ".join(places), country="GB", source="nhsjobs", source_id=f"nhsjobs:{get('id')}",
               posted=iso_date(get("postDate")[:10]), employment_type=next((v for k, v in NHS_TYPES.items() if k in kind), ""),
               salary=get("salary"), description=get("description"))


def search_nhsjobs(query: SearchQuery) -> list:
    """NHS Jobs search results as XML. Keyless; England and Wales, mostly health and care roles."""
    if not _wants_country(query, "GB"):
        return []
    places = [p for loc in query.locations or [] if str(loc.get("country") or "").upper() == "GB"
              for p in (loc.get("places") or [])] or [""]
    out = []
    for keyword in _keywords(query):
        for place in places:
            for page in range(1, NHS_MAX_PAGES + 1):
                params = {"keyword": keyword, "page": page}
                if place:
                    params.update(location=place, distance=NHS_DISTANCE_MILES)
                throttle("nhsjobs", API_INTERVAL)
                raw = net.request(f"{NHS_API}?{urlencode(params)}", headers={"Accept": "application/xml"})
                try:
                    root = ET.fromstring(raw)
                except ET.ParseError as exc:
                    raise SourceError(f"nhsjobs: not XML ({exc})")
                items = [c for c in root if _local(c.tag) == "vacancyDetails"]
                jobs = [_nhs_job(i) for i in items]
                out += [j for j in jobs if j.title and keep_since(j, query.since)]
                total = plain(_first(root, "totalPages"))
                pages = int(total) if total.isdigit() else 1
                if not items or page >= pages or (query.since and all(j.posted and j.posted < str(query.since)[:10]
                                                                      for j in jobs)):
                    break
    return _dedupe(out, query.limit)


def _local(tag: str) -> str:
    return tag.rsplit("}", 1)[-1]


def _first(elem, *names) -> str:
    for name in names:
        for child in elem:
            if _local(child.tag) == name:
                if name == "link" and child.get("href"):
                    return child.get("href")
                text = "".join(child.itertext()).strip()
                if text:
                    return text
    return ""


def _split_title(title: str):
    """'Role at Company' -> (role, company); otherwise (title, '')."""
    m = re.match(r"(.+?)\s+at\s+([^,|]+?)(?:\s*[,|(].*)?$", title)
    if m and len(m.group(2).split()) <= 6:
        return m.group(1).strip(), m.group(2).strip()
    return title, ""


def _feed_item(item, feed_title: str, feed_url: str) -> Job:
    title = plain(_first(item, "title"))
    company = plain(_first(item, "company", "hiringOrganization", "employer", "creator", "author"))
    if company and "@" in company:
        company = ""
    role, from_title = _split_title(title)
    if not company and from_title:
        title, company = role, from_title
    link = _first(item, "link", "guid", "id")
    location = plain(_first(item, "location", "region", "city"))
    places = []
    for loc in item.iter():
        if _local(loc.tag) == "location" and len(loc):
            city, country = _first(loc, "city"), _first(loc, "country")
            place = ", ".join(x for x in (city, country) if x) or _first(loc, "name")
            if place and place not in places:
                places.append(place)
    location = "; ".join(places) or location
    status = _first(item, "remoteStatus").lower()
    remote = True if status in ("fully", "remote") else remote_from_text(location, title)
    description = html_to_text(_first(item, "encoded", "content", "description", "summary"))
    kind = employment_type(_first(item, "type", "jobType", "employmentType"))
    host = urlsplit(feed_url).netloc
    return Job(company=company or feed_title, title=title, url=link, apply_url=link, location=location,
               country=country_from_location(location), remote=remote, source="rss",
               source_id=f"rss:{host}:{_first(item, 'guid', 'id') or link}",
               posted=iso_date(_first(item, "pubDate", "published", "updated", "date")),
               employment_type=kind, description=description)


def search_rss(query: SearchQuery) -> list:
    if not query.url:
        raise SourceError("rss needs a feed URL")
    raw = net.request(query.url, headers={"Accept": "application/rss+xml, application/atom+xml, application/xml"})
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise SourceError(f"feed is not XML: {query.url} ({exc})")
    if _local(root.tag) == "rss":
        channel = next((c for c in root if _local(c.tag) == "channel"), root)
        items = [c for c in channel if _local(c.tag) == "item"]
        feed_title = plain(_first(channel, "title"))
    elif _local(root.tag) == "feed":
        items = [c for c in root if _local(c.tag) == "entry"]
        feed_title = plain(_first(root, "title"))
    elif _local(root.tag) == "RDF":
        items = [c for c in root if _local(c.tag) == "item"]
        feed_title = ""
    else:
        raise SourceError(f"not an RSS or Atom feed: {query.url}")
    feed_title = "" if re.search(r"\bjobs?\b|careers?|vacanc", feed_title, re.I) and " at " not in feed_title else feed_title
    jobs = [_feed_item(item, feed_title, query.url) for item in items]
    keywords = [k for k in query.keywords or [] if str(k).strip()]
    jobs = [j for j in jobs if j.title and keep_since(j, query.since)
            and (not keywords or matches_any(j.title, keywords))]
    return _dedupe(jobs, query.limit)
