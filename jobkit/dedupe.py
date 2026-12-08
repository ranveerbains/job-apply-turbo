"""Duplicate detection against the tracker and inside one sweep.

Against the tracker, in order: the same source id, the same canonical URL,
then the same company with the same or a similar title (`text.role_match`:
word order, plurals, abbreviations, levels and place decorations such as
"(London)" are compared sensibly). Every matching row is checked, and an
applied match is reported before a backlog one. A "similar" title is a flag
for a human, never a drop. A closed row with the same title is also only a
flag: employers often re-post. A pair the user called different (the tracker
`distinct_from` column, either side) is not raised as similar again.
"""

import functools
from dataclasses import dataclass, field

from .text import canonical_url, company_key, normalize, role_match, same_company, title_key
from .tracker import APPLIED_STATUSES

# Wider regions a title may name as a decoration ("Sales Manager - EMEA").
REGION_WORDS = {"emea", "apac", "apj", "americas", "latam", "europe", "european", "asia", "africa", "anz",
                "nordics", "dach", "benelux", "mena", "gcc", "eu", "na", "sea", "global", "worldwide",
                "international", "north", "south", "east", "west", "central", "pacific", "middle"}


def known_places() -> frozenset:
    """Place words from the region packs and the country list."""
    from . import paths
    return _known_places(str(paths.PACKS))


@functools.lru_cache(maxsize=4)
def _known_places(_packs: str) -> frozenset:
    words = set(REGION_WORDS)
    try:
        from .filters import load_regions
        packs = load_regions()
    except Exception:
        packs = {}
    for pack in packs.values():
        for phrase in list(pack.get("match") or []) + [pack.get("name") or ""] + list(pack.get("remote_regions") or []):
            words.update(normalize(str(phrase)).split())
    try:
        from .sources._util import COUNTRY_CODES
    except ImportError:
        COUNTRY_CODES = {}
    for name in COUNTRY_CODES:
        if len(name) >= 3:
            words.update(normalize(name).split())
    return frozenset(w for w in words if not w.isdigit() and w not in {"and", "of", "the"})


def location_words(location: str) -> set:
    """Words of a location that name a place ("3 days in office" names none)."""
    from .filters import FILLER_WORDS
    skip = FILLER_WORDS | {"days", "day", "week", "per", "office", "offices", "city", "area", "region", "hq",
                           "headquarters", "campus", "site", "sites"}
    return {w for w in normalize(location or "").split() if len(w) >= 2 and not w.isdigit() and w not in skip}


def distinct_ids(row: dict, rows) -> set:
    """Ids the user said are other jobs than this row (its own distinct_from, and rows naming it)."""
    from .repost import distinct_from
    job_id = str(row.get("id") or "").upper()
    return distinct_from(row) | {str(r.get("id")).upper() for r in rows if job_id and job_id in distinct_from(r)}

STATUS_WEIGHT = {s: 0 for s in APPLIED_STATUSES}
REPOST_STATUSES = ("closed",)


@dataclass
class Match:
    kind: str          # "duplicate" or "similar"
    row_id: str
    status: str
    company: str
    role: str
    why: str

    def label(self) -> str:
        return f"{self.row_id} [{self.status}] {self.company} | {self.role} ({self.why})"


@dataclass
class Verdict:
    duplicate: Match | None = None
    similar: list = field(default_factory=list)

    def flags(self) -> list:
        return [f"similar to {m.row_id} [{m.status}] {m.role}" for m in self.similar]


def _weight(row) -> int:
    """Applied rows first, then live queue rows, then the rest."""
    status = row.get("status", "")
    if status in APPLIED_STATUSES:
        return 0
    if status in ("backlog", "claimed", "ready", "flagged", "parked"):
        return 1
    return 2


class TrackerIndex:
    def __init__(self, rows):
        self.rows = list(rows)
        self.by_source_id, self.by_url, self.by_company = {}, {}, {}
        self.places = set(known_places())
        for row in self.rows:
            self._index(row)

    def _index(self, row) -> None:
        sid = str(row.get("source_id") or "").strip()
        if sid:
            self.by_source_id.setdefault(sid, []).append(row)
        url = canonical_url(str(row.get("apply_url") or ""))
        if url:
            self.by_url.setdefault(url, []).append(row)
        first = (company_key(str(row.get("company") or "")).split() or [""])[0]
        if first:
            self.by_company.setdefault(first, []).append(row)
        self.places |= location_words(str(row.get("location") or ""))

    def add(self, row) -> None:
        """Index a row added during this command, so later candidates see it."""
        self.rows.append(row)
        self._index(row)

    def _best(self, rows, exclude_id):
        rows = [r for r in rows if r.get("id") != exclude_id]
        return sorted(rows, key=_weight)[0] if rows else None

    def exact(self, job, exclude_id: str = "") -> Match | None:
        if job.source_id:
            row = self._best(self.by_source_id.get(job.source_id, []), exclude_id)
            if row:
                return self._match("duplicate", row, "same source id")
        for url in (job.apply_url, job.url):
            key = canonical_url(url)
            row = self._best(self.by_url.get(key, []), exclude_id) if key else None
            if row:
                return self._match("duplicate", row, "same link")
        return None

    def company_rows(self, company: str) -> list:
        first = (company_key(company).split() or [""])[0]
        return [r for r in self.by_company.get(first, []) if same_company(company, str(r.get("company") or ""))]

    def fuzzy(self, company: str, title: str, location: str = "", exclude_id: str = "", distinct=()) -> Verdict:
        """`distinct`: row ids the user called other jobs; they are never reported as similar."""
        verdict = Verdict()
        same, similar = [], []
        places = self.places | location_words(location)
        distinct = {str(d).upper() for d in distinct or ()}
        for row in self.company_rows(company):
            if row.get("id") == exclude_id:
                continue
            kind = role_match(title, str(row.get("role") or ""), places)
            if kind == "similar" and str(row.get("id") or "").upper() in distinct:
                continue
            if kind == "same" and row.get("status") not in REPOST_STATUSES:
                same.append(row)
            elif kind:
                similar.append(row)
        same.sort(key=_weight)
        if same:
            row = same[0]
            why = "applied before" if row.get("status") in APPLIED_STATUSES else "already tracked"
            verdict.duplicate = self._match("duplicate", row, why)
        verdict.similar = [self._match("similar", r, "re-posted?" if r.get("status") in REPOST_STATUSES
                                       else "similar title") for r in sorted(similar, key=_weight)]
        return verdict

    def check(self, job, exclude_id: str = "", distinct=()) -> Verdict:
        exact = self.exact(job, exclude_id)
        if exact:
            return Verdict(duplicate=exact)
        return self.fuzzy(job.company, job.title, job.location, exclude_id, distinct)

    @staticmethod
    def _match(kind, row, why) -> Match:
        return Match(kind, str(row.get("id")), str(row.get("status")), str(row.get("company")),
                     str(row.get("role")), why)


def sweep_key(job) -> tuple:
    """Jobs with this key in one sweep are copies of one posting (other cities, other boards)."""
    return company_key(job.company), title_key(job.title, job.location)


def collapse(items, key, rank):
    """Group items by key(item); keep the lowest rank(item) of each group.

    Returns (kept, [(dropped, kept_item), ...])."""
    groups = {}
    order = []
    for item in items:
        k = key(item)
        if k not in groups:
            groups[k] = []
            order.append(k)
        groups[k].append(item)
    kept, dropped = [], []
    for k in order:
        group = sorted(groups[k], key=rank)
        kept.append(group[0])
        dropped += [(other, group[0]) for other in group[1:]]
    return kept, dropped
