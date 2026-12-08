"""Helpers shared by the source adapters: HTML to text, dates, countries,
employment types, salaries, schema.org JobPosting and a polite per-host throttle."""

import datetime as dt
import email.utils
import html
import json
import re
import threading
import time
from html.parser import HTMLParser
from urllib.parse import urlsplit

from ..models import Job
from ..text import normalize

# ---------------------------------------------------------------- HTML to text

_BLOCK = {"p", "div", "section", "article", "header", "footer", "h1", "h2", "h3", "h4", "h5", "h6",
          "ul", "ol", "table", "tr", "blockquote", "pre", "hr", "dl", "dt", "dd"}
_SKIP = {"script", "style", "noscript", "template", "svg", "head"}
_INVISIBLE = re.compile("[​‌‍⁠﻿­]")


class _TextParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out = []
        self.skip = 0

    def handle_starttag(self, tag, attrs):
        if tag in _SKIP:
            self.skip += 1
        elif tag == "br":
            self.out.append("\n")
        elif tag == "li":
            self.out.append("\n- ")
        elif tag in _BLOCK:
            self.out.append("\n\n")

    def handle_startendtag(self, tag, attrs):
        if tag == "br":
            self.out.append("\n")

    def handle_endtag(self, tag):
        if tag in _SKIP:
            self.skip = max(0, self.skip - 1)
        elif tag in _BLOCK or tag == "li":
            self.out.append("\n")
        elif tag in ("td", "th"):
            self.out.append(" ")

    def handle_data(self, data):
        if not self.skip:
            self.out.append(data)


def html_to_text(value) -> str:
    """Clean plain text from an HTML fragment (also handles entity-escaped HTML)."""
    if not value:
        return ""
    value = str(value)
    if "&lt;" in value and "<" not in value.replace("&lt;", ""):
        value = html.unescape(value)
    parser = _TextParser()
    try:
        parser.feed(value)
        parser.close()
        text = "".join(parser.out)
    except Exception:  # malformed markup: fall back to tag stripping
        text = html.unescape(re.sub(r"<[^>]+>", " ", value))
    text = _INVISIBLE.sub("", text.replace("\xa0", " ").replace("\r", ""))
    lines = [re.sub(r"[ \t\f\v]+", " ", line).strip() for line in text.split("\n")]
    text = "\n".join(lines)
    text = re.sub(r"^-$", "", text, flags=re.M)               # empty bullets
    text = re.sub(r"\n{3,}", "\n\n", text)
    previous = None
    while previous != text:                                   # no blank line between bullets
        previous = text
        text = re.sub(r"(^- [^\n]*)\n\n(?=- )", r"\1\n", text, flags=re.M)
    return text.strip()


def plain(value) -> str:
    """One-line text: tags removed, whitespace collapsed."""
    return " ".join(html_to_text(value).split())


def join_text(*parts) -> str:
    return "\n\n".join(p.strip() for p in parts if p and p.strip())

# ---------------------------------------------------------------- dates


def iso_date(value) -> str:
    """YYYY-MM-DD from ISO strings, epoch seconds/ms, RFC 822 or dd/mm/yyyy; '' if unknown."""
    if value in (None, "", 0):
        return ""
    try:
        if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
            number = float(value)
            if number > 1e11:  # milliseconds
                number /= 1000
            return dt.datetime.fromtimestamp(number, dt.timezone.utc).date().isoformat()
        text = str(value).strip()
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", text)
        if m:
            return dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3))).isoformat()
        m = re.match(r"(\d{1,2})/(\d{1,2})/(\d{4})$", text)
        if m:  # day first (Reed and most non-US sources)
            return dt.date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        parsed = email.utils.parsedate_to_datetime(text)
        return parsed.date().isoformat() if parsed else ""
    except (ValueError, TypeError, OverflowError, IndexError):
        return ""


def today() -> dt.date:
    return dt.date.today()


def keep_since(job: Job, since) -> bool:
    """True if the job was posted on or after `since` (jobs without a date are kept)."""
    return not since or not job.posted or job.posted >= str(since)[:10]

# ---------------------------------------------------------------- countries

_COUNTRIES = (
    "AD:andorra|AE:united arab emirates,uae|AF:afghanistan|AG:antigua and barbuda|AL:albania|AM:armenia|"
    "AO:angola|AR:argentina|AT:austria|AU:australia|AZ:azerbaijan|BA:bosnia and herzegovina,bosnia|"
    "BB:barbados|BD:bangladesh|BE:belgium|BF:burkina faso|BG:bulgaria|BH:bahrain|BI:burundi|BJ:benin|"
    "BN:brunei,brunei darussalam|BO:bolivia|BR:brazil|BS:bahamas|BT:bhutan|BW:botswana|BY:belarus|BZ:belize|"
    "CA:canada|CD:democratic republic of the congo,dr congo|CF:central african republic|CG:congo,republic of the congo|"
    "CH:switzerland|CI:cote d ivoire,ivory coast|CL:chile|CM:cameroon|CN:china,mainland china,prc|CO:colombia|"
    "CR:costa rica|CU:cuba|CV:cape verde,cabo verde|CY:cyprus|CZ:czech republic,czechia|DE:germany,deutschland|"
    "DJ:djibouti|DK:denmark|DM:dominica|DO:dominican republic|DZ:algeria|EC:ecuador|EE:estonia|EG:egypt|"
    "ER:eritrea|ES:spain,espana|ET:ethiopia|FI:finland|FJ:fiji|FR:france|GA:gabon|"
    "GB:united kingdom,uk,u k,great britain,britain,england,scotland,wales,northern ireland|GD:grenada|"
    "GE:georgia|GH:ghana|GM:gambia|GN:guinea|GQ:equatorial guinea|GR:greece|GT:guatemala|GW:guinea bissau|"
    "GY:guyana|HK:hong kong,hong kong sar,hong kong sar china|HN:honduras|HR:croatia|HT:haiti|HU:hungary|"
    "ID:indonesia|IE:ireland,republic of ireland|IL:israel|IN:india|IQ:iraq|IR:iran|IS:iceland|IT:italy|"
    "JM:jamaica|JO:jordan|JP:japan|KE:kenya|KG:kyrgyzstan|KH:cambodia|KM:comoros|KN:saint kitts and nevis|"
    "KR:south korea,korea,republic of korea,korea republic of|KW:kuwait|KZ:kazakhstan|LA:laos|LB:lebanon|"
    "LC:saint lucia|LI:liechtenstein|LK:sri lanka|LR:liberia|LS:lesotho|LT:lithuania|LU:luxembourg|LV:latvia|"
    "LY:libya|MA:morocco|MC:monaco|MD:moldova|ME:montenegro|MG:madagascar|MK:north macedonia,macedonia|ML:mali|"
    "MM:myanmar|MN:mongolia|MO:macau,macao|MR:mauritania|MT:malta|MU:mauritius|MV:maldives|MW:malawi|"
    "MX:mexico|MY:malaysia|MZ:mozambique|NA:namibia|NE:niger|NG:nigeria|NI:nicaragua|NL:netherlands,the netherlands,holland|"
    "NO:norway|NP:nepal|NZ:new zealand,aotearoa|OM:oman|PA:panama|PE:peru|PG:papua new guinea|PH:philippines|"
    "PK:pakistan|PL:poland|PR:puerto rico|PS:palestine|PT:portugal|PY:paraguay|QA:qatar|RO:romania|RS:serbia|"
    "RU:russia,russian federation|RW:rwanda|SA:saudi arabia,ksa|SC:seychelles|SD:sudan|SE:sweden|SG:singapore|"
    "SI:slovenia|SK:slovakia|SL:sierra leone|SN:senegal|SO:somalia|SR:suriname|SS:south sudan|SV:el salvador|"
    "SY:syria|SZ:eswatini,swaziland|TD:chad|TG:togo|TH:thailand|TJ:tajikistan|TL:timor leste,east timor|"
    "TM:turkmenistan|TN:tunisia|TR:turkey,turkiye|TT:trinidad and tobago|TW:taiwan|TZ:tanzania|UA:ukraine|"
    "UG:uganda|US:united states,united states of america,usa,us,u s,u s a,america|UY:uruguay|UZ:uzbekistan|"
    "VE:venezuela|VN:vietnam,viet nam|YE:yemen|ZA:south africa|ZM:zambia|ZW:zimbabwe"
)
COUNTRY_CODES = {}
for _entry in _COUNTRIES.split("|"):
    _code, _names = _entry.split(":")
    COUNTRY_CODES[_code.lower()] = _code
    for _name in _names.split(","):
        COUNTRY_CODES[_name] = _code
# Two-letter words that are also common location words, so they are only read as codes when alone.
_AMBIGUOUS_CODES = {"in", "it", "me", "no", "or", "to", "be", "is", "at", "id", "us", "ca", "de", "al", "ga", "pa", "la"}


def country_code(value) -> str:
    """ISO alpha-2 code for a country name or code; '' if not recognised."""
    if isinstance(value, dict):
        value = value.get("alpha2Code") or value.get("name") or value.get("descriptor") or ""
    key = normalize(value)
    if not key:
        return ""
    return COUNTRY_CODES.get(key, "")


def country_from_location(location: str) -> str:
    """Country code from the last part of a location string ('Leeds, United Kingdom'), if every
    listed location agrees. Two-letter parts other than a lone value are not trusted (US states)."""
    found = location_countries(location)
    return found.pop() if len(found) == 1 and None not in found else ""


def location_countries(location: str) -> set:
    """Country codes named in a location string; None in the set marks a place that could not be read."""
    found = set()
    for place in re.split(r"[;|/]| or ", location or ""):
        parts = [p.strip() for p in re.split(r"[,(\)\-–]", place) if p.strip()]
        if not parts:
            continue
        code = ""
        for part in reversed(parts):
            key = normalize(part)
            if len(key) == 2 and (len(parts) > 1 or key in _AMBIGUOUS_CODES):
                continue
            code = COUNTRY_CODES.get(key, "")
            if code:
                break
        if code:
            found.add(code)
        elif not re.search(r"\bremote\b|anywhere|worldwide", place, re.I):
            found.add(None)  # one location we cannot place: do not guess
    return found


def one_country(codes) -> str:
    codes = {c for c in codes if c}
    return codes.pop() if len(codes) == 1 else ""

# ---------------------------------------------------------------- employment type and remote


def employment_type(value) -> str:
    """One of models.EMPLOYMENT_TYPES from free text, codes or a list of them; '' if unknown."""
    values = value if isinstance(value, (list, tuple)) else [value]
    found = []
    for item in values:
        key = re.sub(r"[^a-z]", "", str(item or "").lower())
        if not key:
            continue
        if "intern" in key or "trainee" in key or "apprentice" in key or "attachment" in key:
            found.append("internship")
        elif "fixedterm" in key or "contract" in key or "freelance" in key or "perdiem" in key:
            found.append("contract")
        elif "temp" in key or "seasonal" in key or "casual" in key:
            found.append("temporary")
        elif "part" in key:
            found.append("part_time")
        elif "full" in key or "permanent" in key or "regular" in key:
            found.append("full_time")
    if "full_time" in found:
        return "full_time"
    return found[0] if found else ""



_TYPE_LINE = re.compile(r"^[\s*•#>|_-]*(?:employment(?:\s+type)?|(?:job|contract|work|position|role|engagement)"
                        r"\s+type)[*_\s]*[:|–-]\s*(.+)$", re.I | re.M)


def employment_type_from_text(text) -> str:
    """The employment type an ad states on a labelled line ("Employment type: Full-time"), or ''."""
    for match in _TYPE_LINE.finditer(str(text or "")):
        kind = employment_type(match.group(1)[:80])
        if kind:
            return kind
    return ""


def remote_from_text(*values):
    """True if any value says remote, else None (silence is not 'on-site')."""
    for value in values:
        if value and re.search(r"\bremote\b|work from home|\bwfh\b|telecommut", str(value), re.I):
            return True
    return None

# ---------------------------------------------------------------- salary


def _amount(value) -> str:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return ""
    return f"{number:,.0f}" if number >= 100 or number == int(number) else f"{number:,.2f}"


_PERIODS = {"year": "per year", "yearly": "per year", "annual": "per year", "annually": "per year",
            "peryearsalary": "per year", "1year": "per year", "month": "per month", "monthly": "per month",
            "permonthsalary": "per month", "1month": "per month", "week": "per week", "weekly": "per week",
            "perweeksalary": "per week", "day": "per day", "daily": "per day", "perdaysalary": "per day",
            "hour": "per hour", "hourly": "per hour", "perhoursalary": "per hour", "1hour": "per hour"}


def salary_text(low=None, high=None, currency: str = "", period: str = "") -> str:
    """'GBP 30,000-35,000 per year'; '' when no amount is given."""
    low_s, high_s = _amount(low), _amount(high)
    if not low_s and not high_s:
        return ""
    if low_s and high_s and low_s != high_s:
        amount = f"{low_s}-{high_s}"
    else:
        amount = low_s or high_s
    per = _PERIODS.get(re.sub(r"[^a-z0-9]", "", str(period or "").lower()), "")
    return " ".join(x for x in ((currency or "").upper(), amount, per) if x)

# ---------------------------------------------------------------- schema.org JobPosting

_LD_SCRIPT = re.compile(r"<script[^>]*type\s*=\s*[\"']?application/ld\+json[\"']?[^>]*>(.*?)</script>", re.I | re.S)


def _walk_ld(node):
    if isinstance(node, list):
        for item in node:
            yield from _walk_ld(item)
    elif isinstance(node, dict):
        kind = node.get("@type")
        kinds = kind if isinstance(kind, list) else [kind]
        if "JobPosting" in kinds:
            yield node
        for key in ("@graph", "mainEntity", "itemListElement", "item"):
            if key in node:
                yield from _walk_ld(node[key])


def job_postings_ld(page: str) -> list:
    """Every schema.org JobPosting object in a page's JSON-LD blocks."""
    found = []
    for block in _LD_SCRIPT.findall(page or ""):
        block = block.strip()
        if block.startswith("<!--"):
            block = block[4:].rsplit("-->", 1)[0]
        try:
            data = json.loads(block, strict=False)
        except ValueError:
            try:
                data = json.loads(html.unescape(block), strict=False)
            except ValueError:
                continue
        found.extend(_walk_ld(data))
    return found


def _text(value) -> str:
    if isinstance(value, dict):
        value = value.get("name") or value.get("value") or ""
    if isinstance(value, list):
        value = value[0] if value else ""
    return plain(value) if isinstance(value, str) else str(value or "")


def _ld_locations(posting: dict):
    places, codes = [], []
    locs = posting.get("jobLocation") or []
    for loc in locs if isinstance(locs, list) else [locs]:
        address = loc.get("address") if isinstance(loc, dict) else None
        if isinstance(address, str):
            places.append(address)
            continue
        if not isinstance(address, dict):
            continue
        raw_country = address.get("addressCountry")
        country_name = _text(raw_country)
        code = country_code(country_name)
        codes.append(code)
        parts = [_text(address.get("addressLocality")), _text(address.get("addressRegion")), country_name]
        seen = []
        for part in parts:
            if part and part not in seen and not re.fullmatch(r"(?i)apac|emea|amer|latam|na", part):
                seen.append(part)
        if seen:
            places.append(", ".join(seen))
    return places, codes


def job_from_ld(posting: dict, url: str, *, source: str = "link") -> Job:
    org = posting.get("hiringOrganization")
    company = _text(org) if org else ""
    places, codes = _ld_locations(posting)
    remote = True if str(posting.get("jobLocationType") or "").upper() == "TELECOMMUTE" else None
    if not places and remote:
        req = posting.get("applicantLocationRequirements")
        reqs = req if isinstance(req, list) else [req] if req else []
        names = [_text(r) for r in reqs]
        codes.extend(country_code(n) for n in names)
        places = ["Remote" + (f" ({', '.join(n for n in names if n)})" if any(names) else "")]
    salary = ""
    base = posting.get("baseSalary")
    if isinstance(base, dict):
        value = base.get("value")
        if isinstance(value, dict):
            salary = salary_text(value.get("minValue", value.get("value")), value.get("maxValue"),
                                 base.get("currency") or value.get("currency") or "", value.get("unitText") or "")
        elif value not in (None, ""):
            salary = salary_text(value, None, base.get("currency") or "", base.get("unitText") or "")
    ident = posting.get("identifier")
    ident = ident.get("value") if isinstance(ident, dict) else ident
    page_url = posting.get("url") if isinstance(posting.get("url"), str) else ""
    return Job(company=company, title=_text(posting.get("title")), url=page_url or url, apply_url=url,
               location="; ".join(places), country=one_country(codes), remote=remote, source=source,
               source_id=f"{source}:{urlsplit(url).netloc}:{ident}" if ident else "",
               posted=iso_date(posting.get("datePosted")),
               employment_type=employment_type(posting.get("employmentType")), salary=salary,
               description=html_to_text(posting.get("description")), closes=iso_date(posting.get("validThrough")))


def ld_expired(posting: dict) -> bool:
    until = iso_date(posting.get("validThrough"))
    return bool(until) and until < today().isoformat()

# ---------------------------------------------------------------- polite request pacing

_THROTTLE_LOCK = threading.Lock()
_LAST_CALL = {}


def throttle(key: str, interval: float) -> None:
    """Wait until `interval` seconds have passed since the last call with this key."""
    if interval <= 0:
        return
    with _THROTTLE_LOCK:
        wait = _LAST_CALL.get(key, 0) + interval - time.monotonic()
        _LAST_CALL[key] = time.monotonic() + max(wait, 0)
    if wait > 0:
        time.sleep(wait)


# ---------------------------------------------------------------- robots.txt (RFC 9309)

ROBOTS_AGENT = "jobkit"            # the product token of net.USER_AGENT
_ROBOTS_LOCK = threading.Lock()
_ROBOTS = {}                       # host -> list of (allow, pattern), or a refusal reason; kept for this process


def robots_rules(text: str, agent: str = ROBOTS_AGENT) -> list:
    """(allow, pattern) rules that apply to `agent`: its own group(s) if any name it, else the '*' group."""
    groups, current, in_rules = [], None, False
    for raw in (text or "").splitlines():
        line = raw.split("#", 1)[0].strip()
        if ":" not in line:
            continue
        field, value = (x.strip() for x in line.split(":", 1))
        field = field.lower()
        if field == "user-agent":
            if current is None or in_rules:
                current, in_rules = {"agents": [], "rules": []}, False
                groups.append(current)
            current["agents"].append(value.lower())
        elif field in ("allow", "disallow") and current is not None:
            in_rules = True
            if value or field == "allow":
                current["rules"].append((field == "allow", value))
    own = [g for g in groups if any(a != "*" and a and a in agent.lower() for a in g["agents"])]
    chosen = own or [g for g in groups if "*" in g["agents"]]
    return [rule for g in chosen for rule in g["rules"]]


def _robots_match(pattern: str, path: str) -> bool:
    if not pattern:
        return False
    regex = re.escape(pattern).replace(r"\*", ".*")
    if regex.endswith(r"\$"):
        regex = regex[:-2] + "$"
    return re.match(regex, path) is not None


def robots_permits(rules: list, path: str) -> bool:
    """The longest matching rule decides; Allow wins a tie; no matching rule allows (RFC 9309)."""
    best = None
    for allow, pattern in rules:
        if _robots_match(pattern, path):
            length = len(pattern)
            if best is None or length > best[0] or (length == best[0] and allow):
                best = (length, allow)
    return True if best is None else best[1]


def robots_allows(url: str) -> tuple:
    """(allowed, why) for this tool's user agent, from the host's robots.txt (read once per process).
    No robots.txt (404, 410) allows; one that cannot be read, or answers 401 or 403, refuses."""
    from .. import net
    from ..errors import SourceError

    parts = urlsplit(url)
    host = (parts.hostname or "").lower().rstrip(".")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    with _ROBOTS_LOCK:
        cached = _ROBOTS.get(host)
    if cached is None:
        throttle(f"page:{host}", 1.0)
        try:
            with net.only_hosts(lambda h: h == host, f"the page's own host ({host})"):
                cached = robots_rules(net.get_text(f"https://{host}/robots.txt", retries=0))
        except SourceError as exc:
            if exc.status in (404, 410):
                cached = []
            elif exc.status in (401, 403):
                cached = f"robots.txt answered HTTP {exc.status}"
            else:
                return False, f"robots.txt could not be read ({exc})"   # not cached: may work next time
        with _ROBOTS_LOCK:
            _ROBOTS[host] = cached
    if isinstance(cached, str):
        return False, cached
    if robots_permits(cached, path):
        return True, "robots.txt allows" if cached else "no robots.txt rules for this tool"
    return False, "robots.txt disallows this page"


def forget_robots() -> None:
    """Tests start from an empty robots.txt cache."""
    with _ROBOTS_LOCK:
        _ROBOTS.clear()
