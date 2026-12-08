"""The same ad under another employer's name: an agency or a sister brand reposting a posting.

Compares the description text of a job with every other tracked job at a
different employer, whatever its status (applied, skipped, closed, excluded),
and with ads from excluded employers remembered by the sweep
(`state/excluded_ads.json`). A hit is a flag for the user, never a drop: the
user says whether it is the same posting (skip it) or not (`./jk tracker set ID
distinct_from=J0003`, after which it is not raised again for that pair).

Shared company text must not make two different jobs look the same, so before
comparing, each ad loses:
- blocks under boilerplate headings (About <company>, benefits, equal
  opportunity, privacy and similar) and paragraphs that are equal-opportunity,
  accommodation or privacy notices;
- sentences in the company's own voice ("We are...", "Our mission...") that
  say nothing about the role;
- word runs found in ads of three or more employers, or in two or more ads of
  the same employer (boilerplate learned from the tracker itself).
What remains is mostly the role: duties and requirements. Two ads match when
most of the smaller remainder appears in the other.
"""

import datetime as dt
import json
import re
import zlib
from dataclasses import dataclass, field

from .text import company_key, normalize, same_company

SHINGLE = 5             # words per compared run
MIN_SHINGLES = 25       # a remainder shorter than this is too little to judge
CONTAINED = 0.75        # share of the smaller remainder found in the other
COMMON_EMPLOYERS = 3    # a run in ads of this many employers is boilerplate
KEEP_EXCLUDED = 300     # excluded-employer ads remembered
EXCLUDED = "excluded employer"

BOILER_HEADING = re.compile(
    r"^(about (?!(the |this )?(role|job|position|opportunity|team|you\b|the work))|who we are|our (mission|story|values|"
    r"culture|company|benefits|commitment|purpose)|why (join|work)|what we offer|what('s| is) in it for you|we offer|"
    r"benefits|perks|compensation and benefits|rewards|life at|working at|equal (employment )?opportunit|diversity|"
    r"inclusion|eeo|accommodation|reasonable adjustment|privacy|data protection|disclaimer|recruitment agenc|"
    r"how to apply|our hiring process|the company)", re.I)
BOILER_PARAGRAPH = re.compile(
    r"equal opportunit|without regard to|reasonable (accommodation|adjustment)|privacy (notice|policy|statement)|"
    r"personal data|protected (veteran|characteristic)|recruitment agenc|unsolicited (resume|cv)|e-?verify", re.I)
COMPANY_VOICE = re.compile(r"^(we|we're|we've|our|us|join us|join our|founded|since \d{4}|headquartered|"
                           r"at [A-Z]\w*)\b", re.I)
ROLE_CUE = re.compile(r"looking for|seeking|hiring|this role|the role|this position|you will|you'll|responsib|"
                      r"report(s|ing)? to|experience|skills?\b|degree|qualif", re.I)
SENTENCE = re.compile(r"(?<=[.!?])\s+")


def _is_heading(line: str, first: bool) -> bool:
    """'# Benefits', 'Benefits:', or a short unpunctuated line that opens its paragraph."""
    words = line.split()
    if not words or re.match(r"^[-*•·]\s", line):
        return False
    if line.startswith("#") or (line.endswith(":") and len(words) <= 10):
        return True
    return first and len(words) <= 8 and not re.search(r"[.!?,;]$", line)


def role_text(text: str, company: str = "") -> str:
    """The description with boilerplate blocks, notices and company-voice sentences removed."""
    kept, skipping = [], False
    own = (company_key(company).split() or [""])[0]
    for block in re.split(r"\n\s*\n", text or ""):
        lines = [ln.strip() for ln in block.splitlines() if ln.strip()]
        for n, line in enumerate(lines):
            if _is_heading(line, n == 0):
                bare = re.sub(r"^[#*_\s]+|[*_:\s]+$", "", line)
                skipping = bool(BOILER_HEADING.search(bare)) or bool(
                    company and re.match(r"about\s", bare, re.I) and same_company(bare[6:], company))
                if skipping:
                    continue
            if skipping or BOILER_PARAGRAPH.search(line):
                continue
            for sentence in SENTENCE.split(re.sub(r"^[-*•·]\s*", "", line)):
                voice = COMPANY_VOICE.search(sentence) or (own and normalize(sentence).startswith(own + " "))
                if voice and not ROLE_CUE.search(sentence):
                    continue
                kept.append(sentence)
    return "\n".join(kept)


def shingles(text: str, company: str = "") -> set:
    """Hashes of every SHINGLE-word run of the role text. The employer's own name is left out."""
    own = set(company_key(company).split())
    words = [w for w in normalize(role_text(text, company)).split() if w not in own]
    return {zlib.crc32(" ".join(words[i:i + SHINGLE]).encode()) for i in range(max(len(words) - SHINGLE + 1, 0))}


@dataclass
class Entry:
    ref: str              # tracker id, or "excluded:<n>"
    company: str
    role: str
    status: str
    marks: set = field(default_factory=set)

    def label(self) -> str:
        return f"{self.ref} [{self.status}] {self.company} | {self.role}"


@dataclass
class Hit:
    entry: Entry
    share: float

    def label(self) -> str:
        return f"same text as {self.entry.label()} ({round(self.share * 100)}% of the role text)"


class RepostIndex:
    def __init__(self, entries=()):
        self.entries = []
        self.employers = {}        # shingle -> company keys
        self.by_company = {}       # company key -> list of entries
        for entry in entries:
            self.add(entry)

    def add(self, entry: Entry) -> None:
        if not entry.marks:
            return
        self.entries.append(entry)
        key = company_key(entry.company)
        self.by_company.setdefault(key, []).append(entry)
        for mark in entry.marks:
            self.employers.setdefault(mark, set()).add(key)

    def _boiler(self, company: str, extra=None, skip_ref: str = "") -> set:
        """Runs found in two or more ads of this employer (with `extra`, the ad being checked)."""
        ads = [e.marks for e in self.by_company.get(company_key(company), []) if e.ref != skip_ref]
        if extra is not None:
            ads.append(extra)
        seen, twice = set(), set()
        for marks in ads:
            twice |= seen & marks
            seen |= marks
        return twice

    def check(self, company: str, marks: set, *, exclude_ref: str = "", skip_refs=()) -> list:
        """Ads at other employers whose role text this one repeats, best match first."""
        if len(marks) < MIN_SHINGLES:
            return []
        own_boiler = self._boiler(company, marks, skip_ref=exclude_ref)
        mine = marks - own_boiler
        hits, cache = [], {}
        for entry in self.entries:
            if entry.ref == exclude_ref or entry.ref.upper() in skip_refs or same_company(company, entry.company):
                continue
            if len(mine & entry.marks) < MIN_SHINGLES:
                continue
            key = company_key(entry.company)
            if key not in cache:
                cache[key] = self._boiler(entry.company)
            drop = own_boiler | cache[key]
            pair = {company_key(company), key}

            def role(found):   # minus both employers' boilerplate and runs other employers share
                return {m for m in found - drop if len(self.employers.get(m, set()) - pair) < COMMON_EMPLOYERS}

            a, b = role(marks), role(entry.marks)
            small, shared = min(len(a), len(b)), len(a & b)
            if small >= MIN_SHINGLES and shared >= MIN_SHINGLES and shared / small >= CONTAINED:
                hits.append(Hit(entry, shared / small))
        return sorted(hits, key=lambda h: -h.share)


# ---------------------------------------------------------------- building the index

def _excluded_path(ws):
    return ws.state / "excluded_ads.json"


def load_excluded(ws) -> list:
    path = _excluded_path(ws)
    try:
        data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else []
    except (OSError, ValueError):
        return []
    return data if isinstance(data, list) else []


def remember_excluded(ws, jobs) -> int:
    """Keep the role text marks of ads from excluded employers, so a repost under another name is caught."""
    from .locking import locked

    path = _excluded_path(ws)
    path.parent.mkdir(parents=True, exist_ok=True)
    with locked(path):
        items = load_excluded(ws)
        known = {(i.get("company"), i.get("url")) for i in items}
        added = 0
        for job in jobs:
            marks = shingles(job.description, job.company)
            if len(marks) < MIN_SHINGLES or (job.company, job.apply_url or job.url) in known:
                continue
            items.append({"company": job.company, "role": job.title, "url": job.apply_url or job.url,
                          "seen": dt.date.today().isoformat(), "marks": sorted(marks)})
            added += 1
        if added:
            temp = path.with_name(path.name + ".tmp")
            temp.write_text(json.dumps(items[-KEEP_EXCLUDED:]) + "\n", encoding="utf-8")
            temp.replace(path)
    return added


def build(ws, rows, *, cfg=None) -> RepostIndex:
    """Every tracked job with a description, any status, plus remembered excluded-employer ads."""
    from .jobfolder import folder_for

    index = RepostIndex()
    for row in rows:
        if not row.get("folder"):
            continue
        try:
            _, description = folder_for(ws, row).read_jd()
        except Exception:
            continue
        index.add(row_entry(row, description))
    for item in load_excluded(ws):
        company, url = str(item.get("company") or ""), str(item.get("url") or "")
        index.add(Entry(f"X{zlib.crc32(f'{company}|{url}'.encode()):08X}", company, str(item.get("role") or ""),
                        EXCLUDED, set(item.get("marks") or [])))
    return index


def row_entry(row: dict, description: str) -> Entry:
    return Entry(str(row.get("id")), str(row.get("company") or ""), str(row.get("role") or ""),
                 str(row.get("status") or ""), shingles(description, str(row.get("company") or "")))


def distinct_from(row: dict) -> set:
    return {v.strip().upper() for v in str(row.get("distinct_from") or "").split(",") if v.strip()}


def hits_for(index: RepostIndex, row: dict, description: str, rows) -> list:
    """Same-text matches for a tracked job, minus pairs the user already called different (either side)."""
    job_id = str(row.get("id") or "").upper()
    skip = distinct_from(row) | {str(r.get("id")).upper() for r in rows if job_id and job_id in distinct_from(r)}
    company = str(row.get("company") or "")
    return index.check(company, shingles(description, company), exclude_ref=str(row.get("id") or ""), skip_refs=skip)


def matters(entry: Entry, cfg=None) -> bool:
    """A match the user must decide on: an application already made, a job ruled out, an excluded employer.
    A match with another job still waiting in the queue is only a note: the first one applied to raises it."""
    from .tracker import APPLIED_STATUSES

    excluded = any(same_company(entry.company, name) for name in (cfg.get("targets.exclude_companies") or [])) \
        if cfg is not None else False
    return excluded or entry.status in APPLIED_STATUSES + (EXCLUDED, "skipped", "flagged", "parked", "closed")


def advice(hit: Hit, job_id: str) -> str:
    return (f"{hit.label()}. The same posting under another name? If so skip this job; if not, "
            f"./jk tracker set {job_id} distinct_from={hit.entry.ref}")
