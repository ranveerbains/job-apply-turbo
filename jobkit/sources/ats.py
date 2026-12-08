"""Applicant tracking system adapters, built on each vendor's public job-board API.

Every adapter has a list function (one company board) and a single-job function
that returns None when the posting is gone. `parse_url` turns a job or board
link into (ats, slug, job_id).
"""

import datetime as dt
import re
import xml.etree.ElementTree as ET
from urllib.parse import parse_qs, quote, urlsplit

from .. import net
from ..errors import SourceError
from ..models import Job
from ._util import (country_code, country_from_location, location_countries, employment_type, html_to_text, iso_date,
                    job_from_ld, job_postings_ld, join_text, keep_since, ld_expired, one_country, plain,
                    remote_from_text, robots_allows, salary_text, throttle, today)

ATS_NAMES = ("greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "workable", "teamtailor", "workday",
             "pinpoint", "eightfold")
# boards addressed by a short slug; teamtailor and workday by site URL
SLUG_ATS = ("greenhouse", "lever", "ashby", "smartrecruiters", "recruitee", "workable", "pinpoint")

# Seconds between requests to one host, for sites without a documented public API.
SLOW_HOST_INTERVAL = 1.0
WORKDAY_PAGE = 20
WORKDAY_MAX_JOBS = 400
WORKDAY_MAX_SEARCHES = 8     # keyword searches per Workday site in one sweep
# Workday rate-limits by caller across all its tenants, so every Workday site shares one pace.
WORKDAY_THROTTLE = "workday"
SMARTRECRUITERS_MAX_JOBS = 1000
EIGHTFOLD_MAX_DETAILS = 40   # job pages read per Eightfold site in one sweep, one a second


def _gone(exc: SourceError) -> bool:
    return exc.status in (404, 410)


def _company(company: str, *fallbacks) -> str:
    for value in (company,) + fallbacks:
        if value and str(value).strip():
            return str(value).strip()
    return ""


def _slug_name(slug: str) -> str:
    return re.sub(r"[-_]+", " ", slug).strip().title()

# ---------------------------------------------------------------- URL parsing


def _workday_parts(url: str):
    """(host, tenant, site, job_path) for a Workday careers URL, or None."""
    parts = urlsplit(url if "://" in url else "https://" + url)
    host = parts.netloc.lower()
    segs = [s for s in parts.path.split("/") if s]
    if segs and re.fullmatch(r"[a-z]{2}(-[A-Za-z]{2})?", segs[0]):
        segs = segs[1:]                                          # locale
    if host.endswith(".myworkdayjobs.com"):
        if segs[:2] == ["wday", "cxs"] and len(segs) >= 4:
            tenant, site, rest = segs[2], segs[3], segs[4:]
        elif segs:
            tenant, site, rest = host.split(".")[0], segs[0], segs[1:]
        else:
            return None
    elif host.endswith(".myworkdaysite.com"):
        if segs[:1] == ["recruiting"] and len(segs) >= 3:
            tenant, site, rest = segs[1], segs[2], segs[3:]
        elif segs[:2] == ["wday", "cxs"] and len(segs) >= 4:
            tenant, site, rest = segs[2], segs[3], segs[4:]
        else:
            return None
    else:
        return None
    job_path = "/" + "/".join(rest) if rest and rest[0] == "job" else ""
    return host, tenant, site, job_path


def _workday_slug(host: str, tenant: str, site: str) -> str:
    if host.endswith(".myworkdaysite.com"):
        return f"https://{host}/recruiting/{tenant}/{site}"
    return f"https://{host}/{site}"


def parse_url(url: str):
    """(ats, slug, job_id) for a link on a known ATS; job_id is '' for a board link. None otherwise."""
    if not url:
        return None
    parts = urlsplit(url.strip() if "://" in url else "https://" + url.strip())
    host = parts.netloc.lower().split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    segs = [s for s in parts.path.split("/") if s]
    query = parse_qs(parts.query)

    if host.endswith("greenhouse.io"):
        if segs[:1] == ["embed"] and query.get("for"):
            return "greenhouse", query["for"][0], (query.get("token") or [""])[0]
        if segs[:2] == ["v1", "boards"] and len(segs) >= 3:
            segs = segs[2:]
        if segs:
            job_id = segs[2] if len(segs) >= 3 and segs[1] == "jobs" and segs[2].isdigit() else ""
            job_id = job_id or (query.get("gh_jid") or [""])[0]
            return "greenhouse", segs[0], job_id
    if host.endswith("lever.co") and host.startswith(("jobs.", "api.")):
        if segs[:2] == ["v0", "postings"]:
            segs = segs[2:]
        if segs:
            job_id = segs[1] if len(segs) >= 2 and re.fullmatch(r"[0-9a-f-]{36}", segs[1]) else ""
            return "lever", segs[0], job_id
    if host == "jobs.ashbyhq.com" and segs:
        job_id = segs[1] if len(segs) >= 2 and re.fullmatch(r"[0-9a-f-]{36}", segs[1]) else ""
        return "ashby", segs[0], job_id
    if host == "api.ashbyhq.com" and len(segs) >= 3 and segs[:2] == ["posting-api", "job-board"]:
        return "ashby", segs[2], ""
    if host in ("jobs.smartrecruiters.com", "careers.smartrecruiters.com", "smartrecruiters.com") and segs:
        if segs[0].lower() in ("oneclick-ui", "sr-jobs", "external-referrals"):
            return None
        m = re.match(r"(\d{6,})", segs[1]) if len(segs) >= 2 else None
        return "smartrecruiters", segs[0], m.group(1) if m else ""
    if host == "api.smartrecruiters.com" and len(segs) >= 3 and segs[:2] == ["v1", "companies"]:
        return "smartrecruiters", segs[2], segs[4] if len(segs) >= 5 and segs[3] == "postings" else ""
    if host.endswith(".recruitee.com") and host.count(".") == 2:
        slug = host.split(".")[0]
        if len(segs) >= 2 and segs[0] == "o":
            return "recruitee", slug, segs[1]
        if len(segs) >= 3 and segs[:2] == ["api", "offers"]:
            return "recruitee", slug, segs[2]
        return "recruitee", slug, ""
    if host == "apply.workable.com":
        if segs[:4] == ["api", "v1", "widget", "accounts"] and len(segs) >= 5:
            return "workable", segs[4], ""
        if segs[:1] == ["j"] and len(segs) >= 2:
            return "workable", "", segs[1]
        if segs:
            return "workable", segs[0], segs[2] if len(segs) >= 3 and segs[1] == "j" else ""
    if host.endswith(".workable.com") and host.count(".") == 2 and host.split(".")[0] not in ("www", "apply", "jobs"):
        code = segs[1] if len(segs) >= 2 and segs[0] in ("j", "jobs") else ""
        return "workable", host.split(".")[0], code
    if host.endswith(".teamtailor.com") and host.count(".") == 2 and host.split(".")[0] not in ("www", "app", "api"):
        m = re.search(r"/jobs/(\d+[^/?#]*)", parts.path)
        return "teamtailor", f"https://{host}", f"/jobs/{m.group(1)}" if m else ""
    if host.endswith(".pinpointhq.com") and host.count(".") == 2 and host.split(".")[0] not in ("www", "app", "api"):
        slug = host.split(".")[0]
        segs = segs[1:] if segs and re.fullmatch(r"[a-z]{2}(-[A-Za-z]{2})?", segs[0]) else segs
        m = re.fullmatch(r"[0-9a-f-]{36}", segs[1]) if len(segs) >= 2 and segs[0] == "postings" else None
        return "pinpoint", slug, m.group(0) if m else ""
    if host.endswith(".eightfold.ai") and host.count(".") == 2 and segs[:1] == ["careers"]:
        slug = _eightfold_slug(host, (query.get("domain") or [""])[0])
        m = re.fullmatch(r"(\d{5,})(?:-.*)?", segs[2]) if len(segs) >= 3 and segs[1] == "job" else None
        return "eightfold", slug, m.group(1) if m else ""
    wd = _workday_parts(url)
    if wd:
        host, tenant, site, job_path = wd
        return "workday", _workday_slug(host, tenant, site), job_path
    return None

# ---------------------------------------------------------------- Greenhouse


def _gh_job(j: dict, slug: str, company: str) -> Job:
    location = (j.get("location") or {}).get("name", "") or ""
    named = location_countries(location) - {None}
    office_codes = [country_code(o.get("name")) for o in j.get("offices") or []]
    country = "" if len(named) > 1 else country_from_location(location) or (one_country(office_codes) if not named else "")
    kind = ""
    for meta in j.get("metadata") or []:
        if re.search(r"employment|job type|time type|commitment|contract", str(meta.get("name") or ""), re.I):
            value = meta.get("value")
            kind = employment_type(value if isinstance(value, (str, list)) else "")
            if kind:
                break
    url = j.get("absolute_url") or f"https://job-boards.greenhouse.io/{slug}/jobs/{j.get('id')}"
    return Job(company=_company(company, j.get("company_name"), _slug_name(slug)), title=plain(j.get("title")),
               url=url, apply_url=url, location=location, country=country,
               remote=remote_from_text(location), source="greenhouse", source_id=f"greenhouse:{slug}:{j.get('id')}",
               posted=iso_date(j.get("first_published") or j.get("updated_at")), employment_type=kind,
               description=html_to_text(j.get("content")))


def greenhouse_list(slug: str, company: str = "") -> list:
    data = net.get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs?content=true")
    return [_gh_job(j, slug, company) for j in data.get("jobs") or []]


def greenhouse_one(slug: str, job_id: str, company: str = ""):
    try:
        data = net.get_json(f"https://boards-api.greenhouse.io/v1/boards/{quote(slug)}/jobs/{quote(str(job_id))}")
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    return _gh_job(data, slug, company)

# ---------------------------------------------------------------- Lever


def _lever_get(path: str):
    """Lever has a US and an EU instance; try the US one first."""
    try:
        return net.get_json(f"https://api.lever.co/v0/postings/{path}")
    except SourceError as exc:
        if not _gone(exc):
            raise
        return net.get_json(f"https://api.eu.lever.co/v0/postings/{path}")


def _lever_job(j: dict, slug: str, company: str) -> Job:
    cats = j.get("categories") or {}
    locations = [x for x in (cats.get("allLocations") or [cats.get("location")]) if x]
    location = "; ".join(locations)
    workplace = str(j.get("workplaceType") or "").lower()
    remote = True if workplace == "remote" else False if workplace in ("onsite", "on-site", "hybrid") else remote_from_text(location)
    lists = [f"{plain(item.get('text'))}\n{html_to_text(item.get('content'))}" for item in j.get("lists") or []]
    description = join_text(html_to_text(j.get("description")) or j.get("descriptionPlain") or "", *lists,
                            html_to_text(j.get("additional")) or j.get("additionalPlain") or "")
    pay = j.get("salaryRange") or {}
    url = j.get("hostedUrl") or f"https://jobs.lever.co/{slug}/{j.get('id')}"
    return Job(company=_company(company, _slug_name(slug)), title=plain(j.get("text")), url=url,
               apply_url=j.get("applyUrl") or url + "/apply", location=location,
               country=(j.get("country") or "").upper() or country_from_location(location), remote=remote,
               source="lever", source_id=f"lever:{slug}:{j.get('id')}", posted=iso_date(j.get("createdAt")),
               employment_type=employment_type(cats.get("commitment")),
               salary=salary_text(pay.get("min"), pay.get("max"), pay.get("currency") or "", pay.get("interval") or ""),
               description=description)


def lever_list(slug: str, company: str = "") -> list:
    data = _lever_get(f"{quote(slug)}?mode=json")
    if not isinstance(data, list):
        raise SourceError(f"lever:{slug}: unexpected response")
    return [_lever_job(j, slug, company) for j in data]


def lever_one(slug: str, job_id: str, company: str = ""):
    try:
        data = _lever_get(f"{quote(slug)}/{quote(job_id)}?mode=json")
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    return _lever_job(data, slug, company) if isinstance(data, dict) and data.get("id") else None

# ---------------------------------------------------------------- Ashby


def _ashby_job(j: dict, slug: str, company: str) -> Job:
    locations = [j.get("location") or ""] + [s.get("location") or "" for s in j.get("secondaryLocations") or []]
    location = "; ".join(x for x in locations if x)
    addresses = [j] + list(j.get("secondaryLocations") or [])
    codes = [country_code(((a.get("address") or {}).get("postalAddress") or {}).get("addressCountry")) for a in addresses]
    workplace = str(j.get("workplaceType") or "").lower()
    if j.get("isRemote") or workplace == "remote":
        remote = True
    elif workplace in ("onsite", "hybrid"):
        remote = False
    else:
        remote = remote_from_text(location)
    pay = j.get("compensation") or {}
    return Job(company=_company(company, _slug_name(slug)), title=plain(j.get("title")),
               url=j.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{j.get('id')}",
               apply_url=j.get("applyUrl") or "", location=location,
               country=one_country(codes) or country_from_location(location), remote=remote,
               source="ashby", source_id=f"ashby:{slug}:{j.get('id')}", posted=iso_date(j.get("publishedAt")),
               employment_type=employment_type(j.get("employmentType")),
               salary=pay.get("scrapeableCompensationSalarySummary") or pay.get("compensationTierSummary") or "",
               description=html_to_text(j.get("descriptionHtml")) or (j.get("descriptionPlain") or "").strip())


def _ashby_board(slug: str) -> list:
    data = net.get_json(f"https://api.ashbyhq.com/posting-api/job-board/{quote(slug)}?includeCompensation=true")
    return [j for j in data.get("jobs") or [] if j.get("isListed") is not False]


def ashby_list(slug: str, company: str = "") -> list:
    return [_ashby_job(j, slug, company) for j in _ashby_board(slug)]


def ashby_one(slug: str, job_id: str, company: str = ""):
    try:
        board = _ashby_board(slug)
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    for j in board:
        if str(j.get("id")) == job_id:
            return _ashby_job(j, slug, company)
    return None

# ---------------------------------------------------------------- SmartRecruiters


def _sr_job(j: dict, slug: str, company: str) -> Job:
    loc = j.get("location") or {}
    location = loc.get("fullLocation") or ", ".join(x for x in (loc.get("city"), loc.get("region"), loc.get("country")) if x)
    if loc.get("remote") and "remote" not in location.lower():
        location = f"{location} (remote)" if location else "Remote"
    remote = True if loc.get("remote") else False if loc.get("remote") is False else None
    sections = ((j.get("jobAd") or {}).get("sections") or {})
    description = join_text(*(f"{s.get('title') or ''}\n{html_to_text(s.get('text'))}" for s in sections.values()
                              if isinstance(s, dict) and html_to_text(s.get("text"))))
    url = j.get("postingUrl") or f"https://jobs.smartrecruiters.com/{slug}/{j.get('id')}"
    return Job(company=_company(company, (j.get("company") or {}).get("name"), _slug_name(slug)),
               title=plain(j.get("name")), url=url, apply_url=j.get("applyUrl") or url, location=location,
               country=(loc.get("country") or "").upper(), remote=remote, source="smartrecruiters",
               source_id=f"smartrecruiters:{slug}:{j.get('id')}", posted=iso_date(j.get("releasedDate")),
               employment_type=employment_type((j.get("typeOfEmployment") or {}).get("label")
                                               or (j.get("typeOfEmployment") or {}).get("id")),
               description=description)


def smartrecruiters_list(slug: str, company: str = "") -> list:
    out, offset = [], 0
    while offset < SMARTRECRUITERS_MAX_JOBS:
        data = net.get_json(f"https://api.smartrecruiters.com/v1/companies/{quote(slug)}/postings?limit=100&offset={offset}")
        page = data.get("content") or []
        out.extend(_sr_job(j, slug, company) for j in page)
        offset += 100
        if not page or offset >= int(data.get("totalFound") or 0):
            break
    return out


def smartrecruiters_one(slug: str, job_id: str, company: str = ""):
    try:
        data = net.get_json(f"https://api.smartrecruiters.com/v1/companies/{quote(slug)}/postings/{quote(job_id)}")
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    if data.get("active") is False:
        return None
    return _sr_job(data, slug, company)

# ---------------------------------------------------------------- Recruitee


def _recruitee_job(o: dict, slug: str, company: str) -> Job:
    places = []
    for loc in o.get("locations") or []:
        place = ", ".join(x for x in (loc.get("city") or loc.get("name"), loc.get("country")) if x)
        if place and place not in places:
            places.append(place)
    location = "; ".join(places) or o.get("location") or ""
    codes = [c.get("country_code") for c in o.get("locations") or []] or [o.get("country_code")]
    if o.get("remote"):
        remote = True
    elif o.get("on_site") or o.get("hybrid"):
        remote = False
    else:
        remote = None
    pay = o.get("salary") or {}
    url = o.get("careers_url") or f"https://{slug}.recruitee.com/o/{o.get('slug')}"
    return Job(company=_company(company, o.get("company_name"), _slug_name(slug)), title=plain(o.get("title")),
               url=url, apply_url=o.get("careers_apply_url") or url, location=location,
               country=one_country((c or "").upper() for c in codes) or country_code(o.get("country")),
               remote=remote, source="recruitee", source_id=f"recruitee:{slug}:{o.get('id')}",
               posted=iso_date(o.get("published_at") or o.get("created_at")),
               employment_type=employment_type(o.get("employment_type_code")),
               salary=salary_text(pay.get("min"), pay.get("max"), pay.get("currency") or "", pay.get("period") or ""),
               description=join_text(html_to_text(o.get("description")), html_to_text(o.get("requirements"))))


def recruitee_list(slug: str, company: str = "") -> list:
    data = net.get_json(f"https://{quote(slug)}.recruitee.com/api/offers/")
    return [_recruitee_job(o, slug, company) for o in data.get("offers") or []]


def recruitee_one(slug: str, job_id: str, company: str = ""):
    try:
        data = net.get_json(f"https://{quote(slug)}.recruitee.com/api/offers/{quote(job_id)}")
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    offer = data.get("offer") if isinstance(data.get("offer"), dict) else data
    return _recruitee_job(offer, slug, company) if offer.get("title") else None

# ---------------------------------------------------------------- Workable


def _workable_job(j: dict, slug: str, company: str) -> Job:
    places, codes = [], []
    for loc in j.get("locations") or [{"city": j.get("city"), "region": j.get("state"), "country": j.get("country")}]:
        place = ", ".join(x for x in (loc.get("city"), loc.get("country")) if x)
        if place and place not in places:
            places.append(place)
        codes.append((loc.get("countryCode") or "").upper() or country_code(loc.get("country")))
    location = "; ".join(places)
    code = j.get("shortcode") or ""
    url = f"https://apply.workable.com/{slug}/j/{code}/" if slug and code else j.get("url") or j.get("shortlink") or ""
    return Job(company=company, title=plain(j.get("title")), url=url,
               apply_url=j.get("application_url") or (url.rstrip("/") + "/apply/" if url else ""),
               location=location, country=one_country(codes), remote=True if j.get("telecommuting") else None,
               source="workable", source_id=f"workable:{slug}:{code}",
               posted=iso_date(j.get("published_on") or j.get("created_at")),
               employment_type=employment_type(j.get("employment_type")),
               description=join_text(*(html_to_text(j.get(k)) for k in ("description", "requirements", "benefits"))))


def _workable_board(slug: str):
    throttle("apply.workable.com", SLOW_HOST_INTERVAL)   # one host for every account; it rate-limits bursts
    data = net.get_json(f"https://apply.workable.com/api/v1/widget/accounts/{quote(slug)}?details=true")
    return data.get("name") or "", data.get("jobs") or []


def workable_list(slug: str, company: str = "") -> list:
    name, jobs = _workable_board(slug)
    company = _company(company, name, _slug_name(slug))
    return [_workable_job(j, slug, company) for j in jobs]


def _workable_slug_for(code: str) -> str:
    """apply.workable.com/j/<code> links omit the account; the page names it."""
    page = net.get_text(f"https://apply.workable.com/j/{quote(code)}", headers={"Accept": "text/html"})
    m = re.search(r"apply\.workable\.com/([a-z0-9][a-z0-9-]*)/j/" + re.escape(code), page, re.I)
    return m.group(1) if m else ""


def workable_one(slug: str, job_id: str, company: str = ""):
    try:
        slug = slug or _workable_slug_for(job_id)
        if not slug:
            raise SourceError(f"could not find the Workable account for job {job_id}")
        name, jobs = _workable_board(slug)
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    for j in jobs:
        if str(j.get("shortcode") or "").lower() == job_id.lower():
            return _workable_job(j, slug, _company(company, name, _slug_name(slug)))
    return None

# ---------------------------------------------------------------- Teamtailor


def _site_root(slug: str) -> str:
    parts = urlsplit(slug if "://" in slug else "https://" + slug)
    return f"https://{parts.netloc.lower()}"


def _child(elem, name: str):
    for child in elem:
        if child.tag == name or child.tag.endswith("}" + name):
            return child
    return None


def _children(elem, name: str) -> list:
    return [c for c in elem.iter() if c.tag == name or c.tag.endswith("}" + name)]


def _child_text(elem, name: str) -> str:
    child = _child(elem, name)
    return (child.text or "").strip() if child is not None else ""


def teamtailor_list(slug: str, company: str = "") -> list:
    root_url = _site_root(slug)
    host = urlsplit(root_url).netloc
    throttle(host, SLOW_HOST_INTERVAL)
    raw = net.request(f"{root_url}/jobs.rss", headers={"Accept": "application/rss+xml, application/xml"})
    try:
        root = ET.fromstring(raw)
    except ET.ParseError as exc:
        raise SourceError(f"teamtailor:{host}: feed is not XML ({exc})")
    channel = root.find("channel")
    if channel is None:
        raise SourceError(f"teamtailor:{host}: not an RSS feed")
    company = _company(company, _child_text(channel, "title"), host.split(".")[0].title())
    out = []
    for item in channel.findall("item"):
        link = _child_text(item, "link")
        places, codes = [], []
        for loc in _children(item, "location"):
            city, country = _child_text(loc, "city"), _child_text(loc, "country")
            place = ", ".join(x for x in (city, country) if x) or _child_text(loc, "name")
            if place and place not in places:
                places.append(place)
            codes.append(country_code(country))
        status = _child_text(item, "remoteStatus").lower()
        remote = True if status in ("fully", "remote", "full") else False if status in ("none", "hybrid") else None
        m = re.search(r"/jobs/(\d+)", link)
        out.append(Job(company=company, title=plain(_child_text(item, "title")), url=link, apply_url=link,
                       location="; ".join(places), country=one_country(codes), remote=remote, source="teamtailor",
                       source_id=f"teamtailor:{host}:{m.group(1) if m else _child_text(item, 'guid')}",
                       posted=iso_date(_child_text(item, "pubDate")),
                       description=html_to_text(_child_text(item, "description"))))
    return out


def teamtailor_one(slug: str, job_path: str, company: str = ""):
    root_url = _site_root(slug)
    host = urlsplit(root_url).netloc
    url = root_url + job_path
    throttle(host, SLOW_HOST_INTERVAL)
    try:
        page = net.get_text(url, headers={"Accept": "text/html"})
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    postings = job_postings_ld(page)
    if not postings:
        return None
    job = job_from_ld(postings[0], url, source="teamtailor")
    m = re.search(r"/jobs/(\d+)", job_path)
    job.source_id = f"teamtailor:{host}:{m.group(1)}" if m else job.source_id
    job.url = url
    job.company = _company(company, job.company)
    return job

# ---------------------------------------------------------------- Workday (careers sites the user names)


def _workday_age(posted_on: str):
    """(days, exact) from 'Posted Today', 'Posted 3 Days Ago', 'Posted 30+ Days Ago'; (None, False) if unknown."""
    text = (posted_on or "").lower()
    if "today" in text:
        return 0, True
    if "yesterday" in text:
        return 1, True
    m = re.search(r"(\d+)(\+?)\s*day", text)
    if m:
        return int(m.group(1)), not m.group(2)
    return None, False


def _workday_base(slug: str):
    parts = _workday_parts(slug)
    if not parts:
        raise SourceError(f"not a Workday careers site URL: {slug}")
    host, tenant, site, _ = parts
    return host, tenant, site, f"https://{host}/wday/cxs/{tenant}/{site}", _workday_slug(host, tenant, site)


def _workday_id(path: str) -> str:
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    return tail.rsplit("_", 1)[-1] if "_" in tail else tail


def _workday_page(api: str, offset: int, search: str = "") -> dict:
    throttle(WORKDAY_THROTTLE, SLOW_HOST_INTERVAL)
    return net.post_json(f"{api}/jobs", {"appliedFacets": {}, "limit": WORKDAY_PAGE, "offset": offset,
                                         "searchText": search})


def workday_list(slug: str, company: str = "", since: str | None = None, keywords=None) -> list:
    """Postings on a Workday site. With `keywords`, the site's own search is used, one page per keyword
    (best matches first): big employers list thousands of jobs and Workday rate-limits long paging."""
    host, tenant, site, api, public = _workday_base(slug)
    company = _company(company, _slug_name(tenant))
    cutoff = dt.date.fromisoformat(str(since)[:10]) if since else None
    out, seen = [], set()

    def take(page) -> bool:
        """Add a page's postings; True when every one of them is older than the window."""
        all_old = bool(page)
        for j in page:
            path = j.get("externalPath") or ""
            days, exact = _workday_age(j.get("postedOn"))
            posted = (today() - dt.timedelta(days=days)).isoformat() if exact else ""
            if cutoff and days is not None and today() - dt.timedelta(days=days) < cutoff:
                continue  # known to be older than the window (also for "30+ days")
            all_old = False
            if path in seen:
                continue
            seen.add(path)
            location = j.get("locationsText") or ""
            out.append(Job(company=company, title=plain(j.get("title")), url=public + path,
                           apply_url=public + path + "/apply" if path else "",
                           location=location, country=country_from_location(location),
                           remote=remote_from_text(location, j.get("remoteType")), source="workday",
                           source_id=f"workday:{tenant}/{site}:{_workday_id(path)}", posted=posted))
        return all_old

    words = [str(k).strip() for k in keywords or [] if str(k).strip()][:WORKDAY_MAX_SEARCHES]
    if words:
        for word in words:
            try:
                take(_workday_page(api, 0, word).get("jobPostings") or [])
            except SourceError as exc:
                if exc.status == 429 and out:
                    break     # rate limited part way: keep what was read, the next sweep reads again
                raise
        return out
    offset, total = 0, None
    while offset < WORKDAY_MAX_JOBS:
        try:
            data = _workday_page(api, offset)
        except SourceError as exc:
            if exc.status == 429 and out:
                break     # rate limited part way: keep the pages read so far, the next sweep reads again
            raise
        page = data.get("jobPostings") or []
        if total is None:
            total = int(data.get("total") or 0)   # later pages report 0
        all_old = take(page)
        offset += WORKDAY_PAGE
        if not page or offset >= total or (cutoff and all_old):
            break
    return out


def workday_one(slug: str, job_path: str, company: str = ""):
    host, tenant, site, api, public = _workday_base(slug)
    throttle(WORKDAY_THROTTLE, SLOW_HOST_INTERVAL)
    try:
        data = net.get_json(api + job_path)
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    info = data.get("jobPostingInfo") or {}
    if not info or info.get("posted") is False:
        return None
    locations = [x for x in [info.get("location")] + list(info.get("additionalLocations") or []) if x]
    location = "; ".join(locations)
    req_loc = info.get("jobRequisitionLocation") or {}
    country = ((req_loc.get("country") or {}).get("alpha2Code") or "").upper() or country_code(info.get("country"))
    if len(locations) > 1:
        country = country if country_from_location(location) == country else ""
    remote_type = str(info.get("remoteType") or "")
    remote = True if re.search(r"remote", remote_type, re.I) else False if remote_type else remote_from_text(location)
    days, exact = _workday_age(info.get("postedOn"))
    posted = iso_date(info.get("startDate")) or ((today() - dt.timedelta(days=days)).isoformat() if exact else "")
    url = public + job_path
    return Job(company=_company(company, _slug_name(tenant)), title=plain(info.get("title")), url=url,
               apply_url=url + "/apply", location=location, country=country, remote=remote, source="workday",
               source_id=f"workday:{tenant}/{site}:{_workday_id(job_path)}", posted=posted,
               employment_type=employment_type(info.get("timeType")),
               description=html_to_text(info.get("jobDescription")))

# ---------------------------------------------------------------- Pinpoint (public postings.json)


def _pinpoint_job(j: dict, slug: str, company: str) -> Job:
    loc = j.get("location") or {}
    city = (loc.get("city") or loc.get("name") or "").strip()
    province = (loc.get("province") or "").strip()
    location = ", ".join(dict.fromkeys(x for x in (city, province) if x))
    workplace = str(j.get("workplace_type") or "").lower()
    remote = True if workplace == "remote" else False if workplace in ("onsite", "on_site", "hybrid") else None
    salary = ""
    if j.get("compensation_visible"):
        salary = salary_text(j.get("compensation_minimum"), j.get("compensation_maximum"),
                             j.get("compensation_currency") or "", j.get("compensation_frequency") or "")
    parts = [html_to_text(j.get("description"))]
    for key in ("key_responsibilities", "skills_knowledge_expertise", "benefits"):
        text = html_to_text(j.get(key))
        if text:
            parts.append(f"{j.get(key + '_header') or key.replace('_', ' ').title()}\n{text}")
    url = j.get("url") or f"https://{slug}.pinpointhq.com{j.get('path') or ''}"
    m = re.search(r"/postings/([0-9a-f-]{36})", url)
    return Job(company=_company(company, _slug_name(slug)), title=plain(j.get("title")), url=url,
               apply_url=url, location=location, country=country_from_location(location), remote=remote,
               source="pinpoint", source_id=f"pinpoint:{slug}:{m.group(1) if m else j.get('id')}",
               posted="", employment_type=employment_type(j.get("employment_type")), salary=salary,
               description=join_text(*parts), closes=iso_date(j.get("deadline_at")))


def _pinpoint_board(slug: str) -> list:
    return net.get_json(f"https://{quote(slug)}.pinpointhq.com/postings.json").get("data") or []


def pinpoint_list(slug: str, company: str = "") -> list:
    """Pinpoint lists no posting date, only a deadline; postings past it are left out."""
    now = today().isoformat()
    return [_pinpoint_job(j, slug, company) for j in _pinpoint_board(slug)
            if not (iso_date(j.get("deadline_at")) and iso_date(j.get("deadline_at")) < now)]


def pinpoint_one(slug: str, job_id: str, company: str = ""):
    try:
        board = _pinpoint_board(slug)
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    for j in board:
        if job_id in str(j.get("url") or j.get("path") or "") or str(j.get("id")) == job_id:
            return _pinpoint_job(j, slug, company)
    return None

# ---------------------------------------------------------------- Eightfold (the career site's sitemap)
#
# Eightfold career sites on *.eightfold.ai publish /careers/sitemap.xml, which their robots.txt
# allows, and each job page carries a schema.org JobPosting. Only those two are read: never the
# site's internal search API. Sites on an employer's own domain fall under that employer's terms
# and are not read here. robots.txt is checked before every site, one request a second per host.


def _eightfold_slug(host: str, domain: str = "") -> str:
    domain = domain if re.fullmatch(r"[a-z0-9.-]{3,80}", domain or "") else ""
    return f"https://{host}/careers" + (f"?domain={domain}" if domain else "")


def _eightfold_site(slug: str):
    parts = urlsplit(slug)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or not host.endswith(".eightfold.ai") or host.count(".") != 2 or "@" in parts.netloc:
        raise SourceError(f"not an Eightfold career site on eightfold.ai: {slug}")
    domain = (parse_qs(parts.query).get("domain") or [""])[0]
    return host, domain


def _eightfold_get(url: str, host: str) -> str:
    allowed, why = robots_allows(url)
    if not allowed:
        raise SourceError(f"{host}: {why}; not read")
    throttle(f"page:{host}", SLOW_HOST_INTERVAL)
    return net.get_text(url, headers={"Accept": "text/html,application/xml"})


def _eightfold_title(path: str) -> str:
    """Words of the job's URL slug ('1234-senior-analyst-leeds' -> 'Senior Analyst Leeds'). The place is part
    of the slug, so this is only good enough to choose which job pages to read."""
    tail = path.rstrip("/").rsplit("/", 1)[-1]
    words = tail.split("-")[1:]
    return " ".join(w.capitalize() for w in words if w)


def eightfold_list(slug: str, company: str = "", keywords=None) -> list:
    """Jobs from the sitemap. With `keywords` (track titles), the job pages whose slug matches one are read
    for their exact title, place, date and description (at most EIGHTFOLD_MAX_DETAILS)."""
    from ..text import matches_any
    host, domain = _eightfold_site(slug)
    suffix = f"?domain={domain}" if domain else ""
    text = _eightfold_get(f"https://{host}/careers/sitemap.xml{suffix}", host)
    try:
        root = ET.fromstring(text.encode("utf-8"))
    except ET.ParseError as exc:
        raise SourceError(f"{host}: sitemap is not XML ({exc})")
    name = _company(company, _slug_name((domain or host).split(".")[0]))
    jobs = []
    for node in root.iter():
        if not node.tag.endswith("url"):
            continue
        loc = lastmod = ""
        for child in node:
            if child.tag.endswith("loc"):
                loc = (child.text or "").strip()
            elif child.tag.endswith("lastmod"):
                lastmod = (child.text or "").strip()
        parsed = parse_url(loc) if loc else None
        if not parsed or parsed[0] != "eightfold" or not parsed[2]:
            continue
        path = urlsplit(loc).path
        public = f"https://{host}{path}{suffix}"
        jobs.append(Job(company=name, title=_eightfold_title(path), url=public, apply_url=public, source="eightfold",
                        source_id=f"eightfold:{host}:{parsed[2]}", posted=iso_date(lastmod)))
    words = [str(k).strip() for k in keywords or [] if str(k).strip()]
    if not words:
        return jobs
    out, read = [], 0
    for job in jobs:
        if not matches_any(job.title, words):
            continue
        if read < EIGHTFOLD_MAX_DETAILS:
            read += 1
            try:
                detail = eightfold_one(slug, job.source_id.rsplit(":", 1)[1], name, url=job.url)
            except SourceError:
                detail = job
            out.append(detail or job)
        else:
            out.append(job)
    return out


def eightfold_one(slug: str, job_id: str, company: str = "", url: str = ""):
    host, domain = _eightfold_site(slug)
    url = url or f"https://{host}/careers/job/{job_id}" + (f"?domain={domain}" if domain else "")
    try:
        page = _eightfold_get(url, host)
    except SourceError as exc:
        if _gone(exc):
            return None
        raise
    postings = job_postings_ld(page)
    if not postings or ld_expired(postings[0]):
        return None
    job = job_from_ld(postings[0], url, source="eightfold")
    job.url = job.apply_url = url
    job.source_id = f"eightfold:{host}:{job_id}"
    job.company = _company(company, job.company)
    return job

# ---------------------------------------------------------------- dispatch

_LIST = {"greenhouse": greenhouse_list, "lever": lever_list, "ashby": ashby_list,
         "smartrecruiters": smartrecruiters_list, "recruitee": recruitee_list, "workable": workable_list,
         "teamtailor": teamtailor_list, "pinpoint": pinpoint_list}
_ONE = {"greenhouse": greenhouse_one, "lever": lever_one, "ashby": ashby_one,
        "smartrecruiters": smartrecruiters_one, "recruitee": recruitee_one, "workable": workable_one,
        "teamtailor": teamtailor_one, "workday": workday_one, "pinpoint": pinpoint_one, "eightfold": eightfold_one}


def list_board(ats: str, slug: str, company: str = "", since: str | None = None, keywords=None) -> list:
    if ats not in ATS_NAMES:
        raise SourceError(f"unknown ATS '{ats}' (known: {', '.join(ATS_NAMES)})")
    if not slug:
        raise SourceError(f"{ats}: no board given")
    if ats == "workday":
        jobs = workday_list(slug, company, since, keywords)
    elif ats == "eightfold":
        jobs = eightfold_list(slug, company, keywords)
    else:
        jobs = _LIST[ats](slug, company)
    return [j for j in jobs if j.title and keep_since(j, since)]


def get_one(ats: str, slug: str, job_id: str, company: str = ""):
    """The posting as a Job, or None when the ATS says it is gone."""
    if ats not in _ONE:
        raise SourceError(f"unknown ATS '{ats}'")
    if not job_id:
        raise SourceError(f"{ats}: link has no job id")
    return _ONE[ats](slug, job_id, company)
