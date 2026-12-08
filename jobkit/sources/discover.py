"""Turning web-search results and job-alert leads into company job boards.

Search results and alert emails are untrusted text. Nothing here fetches a link
taken from them: a link only counts when it parses as a board on one of the
applicant tracking systems below, and the board is then read through that
system's own public API. `ats_host` lists every host that may be called while
`./jk discover` runs; jobkit.net refuses any other host, also after redirects.
"""

from __future__ import annotations

import html
import re
from urllib.parse import urlsplit

from . import ats as _ats

# Hosts the board adapters call. Nothing else is fetched during discovery.
ATS_API_HOSTS = frozenset({
    "boards-api.greenhouse.io",
    "api.lever.co", "api.eu.lever.co",
    "api.ashbyhq.com",
    "api.smartrecruiters.com",
    "apply.workable.com",
})
_WILDCARD_HOSTS = re.compile(
    r"^(?:[a-z0-9][a-z0-9-]{0,62}\.recruitee\.com"
    r"|[a-z0-9][a-z0-9-]{0,62}\.teamtailor\.com"
    r"|[a-z0-9][a-z0-9-]{0,62}\.pinpointhq\.com"
    r"|(?:[a-z0-9][a-z0-9-]{0,62}\.){1,3}myworkdayjobs\.com"
    r"|(?:[a-z0-9][a-z0-9-]{0,62}\.){1,3}myworkdaysite\.com)$")
_NOT_TENANTS = {"www", "app", "api", "apply", "jobs"}

# Hosts a search may point at; used to build the search queries in the find-jobs skill.
SEARCH_DOMAINS = ("greenhouse.io", "lever.co", "ashbyhq.com", "workable.com", "smartrecruiters.com",
                  "recruitee.com", "teamtailor.com", "myworkdayjobs.com", "myworkdaysite.com", "pinpointhq.com")

_SLUG = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,80}")
_LABEL = re.compile(r"[a-z0-9][a-z0-9-]{0,62}")
_WORKABLE_CODE = re.compile(r"[A-Za-z0-9]{4,20}")
_NOT_SLUGS = {"embed", "api", "v0", "v1", "js", "static", "assets", "images", "img", "css", "widget", "j", "o",
              "oneclick-ui", "favicon.ico", "posting-api", "jobs", "careers", "search", "login", "signin",
              "privacy", "terms", "about", "sitemap.xml", "robots.txt"}
URL_IN_TEXT = re.compile(r"https?://[^\s<>\"'`)\]]+", re.I)


def ats_host(host: str) -> bool:
    """True for a host the board adapters may call."""
    host = (host or "").lower().rstrip(".")
    if host in ATS_API_HOSTS:
        return True
    if not _WILDCARD_HOSTS.match(host):
        return False
    return host.split(".")[0] not in _NOT_TENANTS


def _clean_site(slug: str):
    """A Workday or Teamtailor site URL rebuilt from its parts, or None if anything about it is odd."""
    parts = urlsplit(slug)
    host = (parts.hostname or "").lower()
    if parts.scheme != "https" or "@" in parts.netloc or parts.port or "\\" in slug or not ats_host(host):
        return None
    if parts.netloc.lower() != host:
        return None
    path = parts.path.rstrip("/")
    if not re.fullmatch(r"(/[A-Za-z0-9_.-]{1,80}){0,3}", path):
        return None
    return f"https://{host}{path}"


def board_from_url(url: str):
    """(ats, slug) for a link that parses as a board on a supported ATS and passes strict checks, else None.
    A Workable link without its account (apply.workable.com/j/CODE) returns ("workable", "", CODE)."""
    url = html.unescape(str(url or "")).strip().rstrip(".,;:")
    if not url.lower().startswith("https://") and not url.lower().startswith("http://"):
        return None
    parts = urlsplit(url)
    host = (parts.hostname or "").lower()
    if "@" in parts.netloc or "\\" in url or not host:
        return None
    try:
        parsed = _ats.parse_url(url)
    except ValueError:
        return None
    if not parsed:
        return None
    ats, slug, job_id = parsed
    if ats in ("workday", "teamtailor"):
        site = _clean_site(slug)
        return (ats, site) if site else None
    if ats == "workable" and not slug:
        return ("workable", "", job_id) if _WORKABLE_CODE.fullmatch(job_id or "") else None
    if not slug or slug.lower() in _NOT_SLUGS or not _SLUG.fullmatch(slug):
        return None
    if ats in ("recruitee", "pinpoint") and not _LABEL.fullmatch(slug.lower()):
        return None
    return ats, slug


def urls_in(text: str) -> list:
    """Every http(s) link in a block of text (a search-results file), in order, without repeats."""
    out = []
    for raw in URL_IN_TEXT.findall(text or ""):
        url = raw.rstrip(".,;:")
        if url not in out:
            out.append(url)
    return out


def parse_leads(text: str) -> list:
    """Lines like 'Company | Role | Place' (place optional) from an alert-email or search summary."""
    leads = []
    for line in (text or "").splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        cells = [c.strip() for c in line.split("|")]
        if len(cells) < 2 or not cells[0] or not cells[1]:
            continue
        company = re.sub(r"\s+", " ", cells[0])[:120]
        if URL_IN_TEXT.search(company) or "/" in company:
            continue                     # a company name, never a link
        leads.append({"company": company, "role": re.sub(r"\s+", " ", cells[1])[:160],
                      "place": re.sub(r"\s+", " ", cells[2])[:120] if len(cells) > 2 else ""})
    return leads


def board_label(ats: str, slug: str) -> str:
    """A readable name for a board whose API did not name the company."""
    if ats in ("workday", "teamtailor"):
        host = (urlsplit(slug).hostname or "").split(".")[0]
        return _ats._slug_name(re.sub(r"-\d+$", "", host))
    return _ats._slug_name(slug)
