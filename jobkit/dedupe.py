"""Duplicate detection against the tracker and inside one sweep.

Against the tracker, in order: the same source id, the same canonical URL,
then the same company with the same or a similar title. Every matching row is
checked, and an applied match is reported before a backlog one. A "similar"
title is a flag for a human, never a drop. A closed row with the same title is
also only a flag: employers often re-post.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .text import canonical_url, company_key, same_company, title_similarity, title_key
from .tracker import APPLIED_STATUSES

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

    def fuzzy(self, company: str, title: str, location: str = "", exclude_id: str = "") -> Verdict:
        verdict = Verdict()
        same, similar = [], []
        for row in self.company_rows(company):
            if row.get("id") == exclude_id:
                continue
            kind = title_similarity(title, str(row.get("role") or ""), location)
            if kind is None:
                kind = title_similarity(title, str(row.get("role") or ""), str(row.get("location") or ""))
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

    def check(self, job, exclude_id: str = "") -> Verdict:
        exact = self.exact(job, exclude_id)
        if exact:
            return Verdict(duplicate=exact)
        return self.fuzzy(job.company, job.title, job.location, exclude_id)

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
