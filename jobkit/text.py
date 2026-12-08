"""The one place for matching companies, titles, URLs and years of experience."""

from __future__ import annotations

import re
import unicodedata
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

LEGAL_SUFFIXES = {"inc", "incorporated", "ltd", "limited", "llc", "llp", "plc", "pty", "pte",
                  "gmbh", "ag", "bv", "nv", "sa", "sas", "srl", "oy", "ab", "corp",
                  "corporation", "co", "company"}
# Extra words that may follow a company name without making it a different employer.
NAME_DESCRIPTORS = {"group", "holdings", "global", "international", "technologies", "technology",
                    "labs", "payments", "services", "singapore", "uk", "us", "usa", "europe",
                    "asia", "apac", "emea", "australia", "canada", "india", "ireland"}
TRACKING_PARAMS = {"ref", "refid", "referrer", "source", "src", "gh_src", "lever-source",
                   "lever-origin", "trk", "trackingid", "tracking_id", "fbclid", "gclid",
                   "mc_cid", "mc_eid", "_hsenc", "_hsmi"}


def normalize(value: str) -> str:
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c)).lower()
    value = value.replace("&", " and ")
    return " ".join(re.sub(r"[^a-z0-9+#]+", " ", value).split())


def company_key(name: str) -> str:
    words = normalize(name).split()
    while len(words) > 1 and words[-1] in LEGAL_SUFFIXES:
        words.pop()
    if len(words) > 1 and words[0] == "the":
        words.pop(0)
    return " ".join(words)


def same_company(a: str, b: str) -> bool:
    x, y = company_key(a).split(), company_key(b).split()
    if not x or not y:
        return False
    if x == y or "".join(x) == "".join(y):
        return True
    short, long = sorted((x, y), key=len)
    return long[:len(short)] == short and all(w in NAME_DESCRIPTORS | LEGAL_SUFFIXES for w in long[len(short):])


def title_key(title: str, location: str = "") -> str:
    """Normalised title with location, work-mode and year decorations removed."""
    noise = set(normalize(location).split()) | {"remote", "hybrid", "onsite", "on", "site"}

    def is_noise(chunk: str) -> bool:
        words = normalize(chunk).split()
        return bool(words) and all(w in noise or re.fullmatch(r"20\d\d", w) for w in words)

    title = re.sub(r"[\(\[]([^\)\]]*)[\)\]]", lambda m: " " if is_noise(m.group(1)) else f" {m.group(1)} ", title or "")
    parts = re.split(r"\s+[-–—|]\s+|,\s+", title)
    while len(parts) > 1 and is_noise(parts[-1]):
        parts.pop()
    words = normalize(" ".join(parts)).split()
    return " ".join(w for w in words if not re.fullmatch(r"20\d\d", w))


def title_similarity(a: str, b: str, location: str = "") -> str | None:
    """'same', 'similar' (worth a human look) or None."""
    x, y = set(title_key(a, location).split()), set(title_key(b, location).split())
    if not x or not y:
        return None
    if x == y:
        return "same"
    return "similar" if len(x & y) / len(x | y) >= 0.75 else None


def matches_any(title: str, phrases) -> str | None:
    """Return the first phrase whose words all appear in the title, as whole words."""
    words = set(normalize(title).split())
    for phrase in phrases or []:
        needed = normalize(phrase).split()
        if needed and all(w in words for w in needed):
            return phrase
    return None


def canonical_url(url: str) -> str:
    """Comparable URL: tracking parameters dropped, job id parameters kept."""
    url = (url or "").strip()
    if not url:
        return ""
    parts = urlsplit(url if "://" in url else "https://" + url)
    query = [(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True)
             if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS]
    host = parts.netloc.lower()
    if host.startswith("www."):
        host = host[4:]
    return urlunsplit(("https", host, parts.path.rstrip("/"), urlencode(sorted(query)), ""))


def urls_match(a: str, b: str) -> bool:
    x = canonical_url(a)
    return bool(x) and x == canonical_url(b)


_WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                 "seven": 7, "eight": 8, "nine": 9, "ten": 10, "twelve": 12, "fifteen": 15}
_NUM = r"(\d{1,2}|" + "|".join(_WORD_NUMBERS) + r")"
_YEARS = re.compile(
    r"(?P<upto>up to\s+|less than\s+|under\s+|no more than\s+)?"
    + _NUM + r"\s*(?:\+|plus)?\s*(?:(?:-|–|—|to)\s*" + _NUM + r"\s*\+?\s*)?(?:years?|yrs?)\b", re.I)
_REQUIREMENT_CUE = re.compile(
    r"experience|\bexp\b|minimum|at least|requir|you have|you'?ve|years? (?:in|of|as|working)|"
    # a requirement bullet: "Have 5+ years building ...", "Bring 3 years leading ..."
    r"^\s*(?:[-*]\s*)?(?:have|bring|possess)\b|"
    r"years? (?:building|developing|designing|leading|managing|running|writing|shipping|operating|supporting)\b",
    re.I)
_NOT_A_REQUIREMENT = re.compile(
    r"\b(?:we(?:'ve| have)? been|founded|our (?:\w+ )?history|for over \d+ years|"
    r"(?:last|past|next) \d+ years|years? old|preferred|nice to have|ideally|a plus|bonus|"
    r"spent \w+ years)\b", re.I)


def required_years(text: str) -> int | None:
    """Largest minimum number of years the text requires; None if it states none.

    "3-5 years" counts as 3, "up to 2 years" as 0. Preferred or company-history
    sentences are ignored.
    """
    found = []
    for sentence in re.split(r"[\n\r•]+|(?<=[.;!?])\s+", text or ""):
        if not _REQUIREMENT_CUE.search(sentence) or _NOT_A_REQUIREMENT.search(sentence):
            continue
        for m in _YEARS.finditer(sentence):
            low = m.group(2).lower()
            value = _WORD_NUMBERS.get(low, int(low) if low.isdigit() else 0)
            if value <= 25:
                found.append(0 if m.group("upto") else value)
    return max(found) if found else None
