"""Employer names from public investor-portfolio job pages.

Investors (venture firms, accelerators, angel networks) often publish one public page listing
the open jobs at the companies they back. `./jk discover --portfolio URL` reads such a page once
and takes only the employers' names and any applicant tracking system links on it. The jobs
themselves are then read from each employer's own board through the ATS APIs, like any other
discovery lead, so nothing else on the investor's site is called.

Rules:
- the page itself only: an https address the user gave, fetched once, never an API behind it;
- robots.txt on that host is read first and obeyed for this tool's user agent; a page it
  disallows, or a robots.txt that cannot be read, is not fetched;
- sites whose terms bar automated reading (`blocked_site`) are never fetched;
- every request and redirect stays on the page's own host, at most one request a second.
A page that builds its list with scripts can still be used: the user (or Claude in the
browser) copies the employer names into a file for `--names-file`.
"""

import html
import json
import re
from html.parser import HTMLParser
from urllib.parse import urlsplit

from .. import net
from ..errors import SourceError
from ..text import company_key, same_company
from ._util import _LD_SCRIPT, robots_allows, throttle

PAGE_INTERVAL = 1.0                # seconds between requests to one host (as _util.robots_allows)
MAX_NAMES = 1000
MAX_NAME_CHARS = 60
MAX_NAME_WORDS = 6

_KEY_NAME = re.compile(r'"(?:companyName|company_name|organizationName|organization_name|employerName|'
                       r'employer_name)"\s*:\s*"((?:[^"\\]|\\.){2,80})"')
_NESTED_NAME = re.compile(r'"(?:organization|company|employer|hiringOrganization)"\s*:\s*\{[^{}]{0,400}?'
                          r'"name"\s*:\s*"((?:[^"\\]|\\.){2,80})"')
_NAME_CLASS = re.compile(r"(company|organi[sz]ation|employer|startup)", re.I)
_NOT_NAME_CLASS = re.compile(r"(logo|icon|image|img|avatar|count|filter|search|select|button|btn|"
                             r"description|desc|tagline|about|size|stage|industry|location|link-list)", re.I)
JUNK = {"company", "companies", "jobs", "job", "careers", "apply", "apply now", "view all", "see all", "view jobs",
        "see jobs", "all companies", "all jobs", "load more", "show more", "search", "filter", "filters", "location",
        "locations", "remote", "portfolio", "portfolio companies", "our companies", "featured", "new", "hiring",
        "open roles", "open positions", "learn more", "read more", "website", "visit website", "next", "previous",
        "sign in", "log in", "sign up", "subscribe", "talent network", "join talent network", "unknown", "stealth",
        "confidential", "n a", "none", "other"}


def clean_name(value) -> str:
    """A plausible employer name, or ''."""
    text = " ".join(html.unescape(str(value or "")).split()).strip(" -|·•,;:")
    if not text or len(text) < 2 or len(text) > MAX_NAME_CHARS or len(text.split()) > MAX_NAME_WORDS:
        return ""
    if "http" in text.lower() or "/" in text or "@" in text or "{" in text or "<" in text:
        return ""
    key = company_key(text)
    if not key or key in JUNK or key.replace(" ", "").isdigit() or not re.search(r"[A-Za-z]", text):
        return ""
    return text


_VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "source", "track", "wbr"}


class _NameParser(HTMLParser):
    """Text of elements whose class, itemprop or test id says they hold a company name.
    Captures nest, so a name inside a matching list container is still found on its own."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.names, self.stack = [], []        # stack of (tag, buffer or None)

    def handle_starttag(self, tag, attrs):
        if tag in _VOID:
            return
        a = {k: v or "" for k, v in attrs}
        marker = " ".join((a.get("class", ""), a.get("itemprop", ""), a.get("data-testid", ""), a.get("data-test", "")))
        hit = _NAME_CLASS.search(marker) and not _NOT_NAME_CLASS.search(marker) and tag not in ("svg", "script", "style")
        self.stack.append((tag, [] if hit else None))

    def handle_endtag(self, tag):
        if not any(t == tag for t, _ in self.stack):
            return
        while self.stack:
            open_tag, buffer = self.stack.pop()
            if buffer is not None:
                self.names.append("".join(buffer))
            if open_tag == tag:
                break

    def handle_data(self, data):
        for _, buffer in self.stack:
            if buffer is not None:
                buffer.append(data)


def _ld_names(page: str) -> list:
    names = []

    def walk(node):
        if isinstance(node, list):
            for item in node:
                walk(item)
        elif isinstance(node, dict):
            kind = node.get("@type")
            kinds = kind if isinstance(kind, list) else [kind]
            if "JobPosting" in kinds:
                org = node.get("hiringOrganization")
                names.append(org.get("name") if isinstance(org, dict) else org)
            elif {"Organization", "Corporation", "LocalBusiness"} & set(k for k in kinds if isinstance(k, str)):
                names.append(node.get("name"))
            for key in ("@graph", "mainEntity", "itemListElement", "item"):
                if key in node:
                    walk(node[key])

    for block in _LD_SCRIPT.findall(page or ""):
        try:
            walk(json.loads(block.strip(), strict=False))
        except ValueError:
            continue
    return names


def _unescape_json(value: str) -> str:
    try:
        return json.loads(f'"{value}"')
    except ValueError:
        return value


def names_from_page(page: str, own_name: str = "") -> list:
    """Employer names on a portfolio jobs page, in page order, without repeats or the investor's own name."""
    raw = _ld_names(page)
    raw += [_unescape_json(m) for m in _KEY_NAME.findall(page or "")]
    raw += [_unescape_json(m) for m in _NESTED_NAME.findall(page or "")]
    parser = _NameParser()
    try:
        parser.feed(page or "")
    except Exception:
        pass
    raw += parser.names
    out, seen = [], set()
    for value in raw:
        name = clean_name(value)
        key = company_key(name)
        if not name or key in seen or (own_name and same_company(name, own_name)):
            continue
        seen.add(key)
        out.append(name)
        if len(out) >= MAX_NAMES:
            break
    return out


def names_from_text(text: str) -> list:
    """Names typed or copied into a file, one per line; '#' starts a comment."""
    out, seen = [], set()
    for line in (text or "").splitlines():
        name = clean_name(line.split("#", 1)[0])
        if name and company_key(name) not in seen:
            seen.add(company_key(name))
            out.append(name)
    return out[:MAX_NAMES]


def _host(url: str) -> str:
    return (urlsplit(url).hostname or "").lower().rstrip(".")


def read_page(url: str, *, blocked=None) -> dict:
    """{'url', 'names', 'links', 'robots'} for one public portfolio page. Raises SourceError when it may not
    or cannot be read."""
    url = (url or "").strip()
    parts = urlsplit(url)
    host = _host(url)
    if parts.scheme != "https" or not host or "@" in parts.netloc or parts.port not in (None, 443):
        raise SourceError(f"refused: give the page's plain https address ({url})")
    if blocked and blocked(url):
        raise SourceError(f"refused: {host} does not allow automated reading; copy the names into --names-file")
    allowed, why = robots_allows(url)
    if not allowed:
        raise SourceError(f"refused: {why} ({url}); copy the names into --names-file instead")
    throttle(f"page:{host}", PAGE_INTERVAL)
    with net.only_hosts(lambda h: h == host, f"the page's own host ({host})"):
        page = net.get_text(url, headers={"Accept": "text/html,application/xhtml+xml"}, retries=1)
    own = host.split(".")[-2] if host.count(".") >= 1 else host
    from .discover import board_from_url, urls_in
    links = [u for u in urls_in(html.unescape(page)) if _host(u) != host and board_from_url(u)]
    return {"url": url, "names": names_from_page(page, own), "links": links, "robots": why}
