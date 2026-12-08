"""Hard filters for sweep candidates and queued jobs.

Every rule comes from config.yaml and the region packs; nothing here names a
title, place or employer. A word only rules a title out when the user listed
it: a nurse keeps "Staff Nurse" unless she put "Staff" in seniority_exclude.

`Filters.check(job)` runs the cheap checks (title, seniority, company,
employment type, location). `Filters.check_text(job, decision)` runs the ones
that need the description (years, work-rights phrases).
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from . import paths
from .config import _country, load_yaml
from .errors import JobkitError
from .text import matches_any, normalize, required_years, same_company

REMOTE_WORDS = {"remote", "anywhere", "worldwide", "wfh", "distributed", "telecommute", "virtual"}
# Words that, beside "remote", mean no country limit at all.
GLOBAL_WORDS = {"global", "globally", "international", "earth"}
# Words that say nothing about where a job is, so a location made only of them names no city.
FILLER_WORDS = REMOTE_WORDS | {"hybrid", "onsite", "on", "site", "office", "work", "from", "home", "fully",
                               "based", "in", "or", "and", "the", "flexible", "location", "locations",
                               "multiple", "various", "any", "country", "nationwide", "first", "remotely"} | GLOBAL_WORDS
# Abbreviations that mean the same as a word the user listed.
WORD_ALIASES = {"senior": ["sr", "snr"], "junior": ["jr"], "manager": ["mgr"], "assistant": ["asst"],
                "associate": ["assoc"], "vice president": ["vp"], "executive": ["exec"]}
TITLE_TYPES = [  # (employment type, phrases that say so in a title)
    ("internship", ["intern", "internship", "co op", "coop", "placement year", "work experience student"]),
    ("part_time", ["part time", "parttime"]),
    ("contract", ["contract", "contractor", "fixed term", "freelance", "ftc"]),
    ("temporary", ["temporary", "temp", "locum", "seasonal"]),
]
UNKNOWN_LOCATION_RANK = 99


def _named_countries(location: str) -> set:
    """Every country a location names, from the full country list (not only the region packs)."""
    try:
        from .sources._util import location_countries
    except ImportError:          # a stand-in sources module in tests
        return set()
    return {c for c in location_countries(location or "") if c}


def _has(text_norm: str, phrase: str) -> bool:
    p = normalize(phrase)
    return bool(p) and f" {p} " in f" {text_norm} "


def _stem(word: str) -> str:
    return word[:-1] if len(word) > 3 and word.endswith("s") and not word.endswith("ss") else word


def _stems(text: str) -> set:
    return {_stem(w) for w in normalize(text).split()}


def phrase_in_title(title: str, phrase: str) -> bool:
    """Every word of the phrase is in the title (plural-insensitive, any order)."""
    need = _stems(phrase)
    return bool(need) and need <= _stems(title)


def load_regions(warnings: list | None = None) -> dict:
    """{country code: region pack} for every packs/regions/*.yaml that parses."""
    out = {}
    folder = paths.PACKS / "regions"
    if not folder.is_dir():
        return out
    for file in sorted(folder.glob("*.yaml")):
        try:
            data = load_yaml(file, default={}) or {}
        except JobkitError as exc:
            if warnings is not None:
                warnings.append(f"region pack {file.name}: {exc}")
            continue
        code = _country(data.get("country") or file.stem)
        out[code] = data
    return out


def infer_employment_type(title: str) -> str:
    norm = normalize(title)
    for kind, phrases in TITLE_TYPES:
        if any(_has(norm, p) for p in phrases):
            return kind
    return ""


@dataclass
class Decision:
    keep: bool = True
    reason: str = ""          # why it was dropped (a key of REASONS)
    detail: str = ""
    track: str = ""
    track_index: int = 0
    location_rank: int = UNKNOWN_LOCATION_RANK
    location_label: str = ""
    countries: list = field(default_factory=list)
    years: int | None = None
    flags: list = field(default_factory=list)

    def drop(self, reason: str, detail: str = "") -> "Decision":
        self.keep, self.reason, self.detail = False, reason, detail
        return self


REASONS = {
    "title": "title matches none of your track titles",
    "title_excluded": "title has a phrase from exclude_titles",
    "seniority": "title has a word from seniority_exclude",
    "employment_type": "employment type not in employment_types",
    "company_excluded": "company is in exclude_companies",
    "location": "location is not one of yours",
    "years": "asks for more years than max_years_required",
    "years_unstated": "years not stated and unstated_years is skip",
    "work_rights": "says it cannot sponsor or needs a right to work you lack",
    "too_old": "posted before the sweep window",
    "duplicate": "already in your tracker",
    "same_posting": "another copy of a posting in this sweep",
    "closed": "posting is no longer live",
}


class Filters:
    def __init__(self, cfg, regions: dict | None = None):
        self.cfg = cfg
        self.regions = load_regions() if regions is None else regions
        t = lambda key, default=None: cfg.get(f"targets.{key}", default)  # noqa: E731
        self.tracks = [tr for tr in cfg.get("tracks") or [] if isinstance(tr, dict)]
        self.exclude_titles = list(t("exclude_titles") or [])
        self.seniority = []
        for word in t("seniority_exclude") or []:
            self.seniority.append(word)
            self.seniority += WORD_ALIASES.get(normalize(word), [])
        self.employment_types = [str(e) for e in (t("employment_types") or [])]
        self.max_years = t("max_years_required")
        self.unstated = t("unstated_years") or "apply"
        self.exclude_companies = list(t("exclude_companies") or [])
        self.locations = [loc for loc in (t("locations") or []) if isinstance(loc, dict) and loc.get("country")]
        remote = t("remote") or {}
        self.remote_accept = bool(remote.get("accept"))
        self.remote_countries = [_country(c) for c in remote.get("countries") or []]
        self.relocate = bool(t("relocate"))
        self.work_rights = cfg.get("work_rights") or {}
        # country words: every pack's `match` and name, plus configured places for their country
        self.country_words = {}
        for code, pack in self.regions.items():
            words = [str(w) for w in pack.get("match") or []]
            if pack.get("name"):
                words.append(str(pack["name"]))
            self.country_words[code] = words
        for loc in self.locations:
            words = self.country_words.setdefault(loc["country"], [])
            words += [p for p in loc.get("places") or [] if p not in words]
        # wider regions ("EMEA", "APAC", "Americas") that each country belongs to, from the region packs
        self.region_words = {code: [str(w) for w in pack.get("remote_regions") or []]
                             for code, pack in self.regions.items()}

    # -- titles -------------------------------------------------------------
    def match_track(self, title: str):
        """(index, track id, phrase) of the first track whose title phrase is in the title."""
        for index, track in enumerate(self.tracks):
            for phrase in track.get("titles") or []:
                if phrase_in_title(title, phrase):
                    if matches_any(title, track.get("exclude_titles") or []):
                        continue
                    return index, track.get("id", ""), phrase
        return None

    def near_miss(self, title: str) -> str:
        """A hint for --explain: the title shares the main noun of a track title."""
        words = _stems(title)
        for track in self.tracks:
            for phrase in track.get("titles") or []:
                head = normalize(phrase).split()[-1:] if normalize(phrase) else []
                if head and _stem(head[0]) in words:
                    return f"close to '{phrase}'"
        return ""

    # -- locations ----------------------------------------------------------
    def _part_countries(self, part_norm: str, part_raw: str) -> set:
        found = set()
        for code, words in self.country_words.items():
            # a bare code counts only on its own: ", CA" is often a state, not Canada
            if any(_has(part_norm, w) for w in words) or part_raw.strip().upper() == code:
                found.add(code)
        return found

    def _residue(self, part_norm: str, countries: set) -> list:
        words = part_norm.split()
        drop = set(FILLER_WORDS)
        for code in countries:
            # only the country's own name counts: pack `match` words also hold cities and states
            drop.update(normalize((self.regions.get(code) or {}).get("name") or "").split())
            drop.add(code.lower())
        return [w for w in words if w not in drop and not w.isdigit()]

    def _remote_ok(self, code: str, loc: dict | None) -> bool:
        if loc is not None and loc.get("remote"):
            return True
        return self.remote_accept and (not self.remote_countries or code in self.remote_countries)

    def _named_regions(self, part_norm: str) -> tuple:
        """(region words found in a location part, the countries those regions include)."""
        found, codes = [], set()
        for code, words in self.region_words.items():
            for word in words:
                if _has(part_norm, word):
                    found.append(normalize(word))
                    codes.add(code)
        return sorted(set(found)), codes

    def _remote_region_option(self, part_norm: str, residue: list):
        """For a remote part naming a wider region: (rank, label, flags), or False when the
        region leaves the user out, or None when no known region is named."""
        regions, codes = self._named_regions(part_norm)
        if not regions:
            return None
        # A region decides only if it explains every leftover word ("Remote, EMEA"),
        # not when it sits beside a city or country the packs do not know.
        leftover = set(residue) - {w for r in regions for w in r.split()}
        if leftover:
            return None
        wanted = set(self.remote_countries) or {loc["country"] for loc in self.locations}
        if not self.remote_countries and not self.locations:
            return 85, "remote " + regions[0], []
        if wanted & codes:
            return 85, "remote " + regions[0], []
        return False

    def _hierarchy(self, location: str) -> str:
        """'Australia|South Brisbane' (some ATS feeds) is one place inside a country, not two choices."""
        if location.count("|") != 1 or ";" in location:
            return location
        first, rest = (p.strip() for p in location.split("|"))
        names = {normalize(w) for words in self.country_words.values() for w in words}
        names |= {normalize((pack or {}).get("name") or "") for pack in self.regions.values()}
        if first and rest and normalize(first) in names and normalize(first) not in {normalize(rest)}:
            return f"{rest}, {first}"
        return location

    def location(self, location: str, country: str = "", remote=None):
        """(rank or None, label, flags). Lower rank is a better place; None means not wanted."""
        if not self.locations and not self.remote_accept:
            return 0, "any", []
        location = self._hierarchy(location or "")
        raw_parts = [p.strip() for p in re.split(r"[;|/\n]| or ", location) if p.strip()]
        job_country = _country(country) if country else ""
        if not raw_parts:
            if job_country:
                raw_parts = [job_country]
            elif remote:
                raw_parts = ["remote"]
            else:
                return UNKNOWN_LOCATION_RANK, "not stated", ["location not stated"]
        best = None
        # When some part names a country the packs know, a part the packs cannot place
        # ("Sofia", "Europe") is one more place on that list, not a worldwide remote job.
        names_country = bool(job_country) or any(self._part_countries(normalize(p), p) for p in raw_parts)
        # "Remote / Hybrid / Onsite, Turkey": a bare "remote" beside a country with no region pack is
        # remote in that country, not anywhere.
        elsewhere = bool(_named_countries(location) - {loc["country"] for loc in self.locations}
                         - set(self.remote_countries)) and not job_country
        for part in raw_parts:
            norm = normalize(part)
            is_remote = bool(remote) or any(w in REMOTE_WORDS for w in norm.split())
            countries = self._part_countries(norm, part)
            if job_country:
                countries.add(job_country)
            for index, loc in enumerate(self.locations):
                code = loc["country"]
                if countries and code not in countries:
                    continue
                places = loc.get("places") or []
                hit = next((i for i, p in enumerate(places) if _has(norm, p)), None)
                option = None
                if hit is not None:
                    option = (index * 10 + min(hit, 6), places[hit], [])
                elif code in countries:
                    if is_remote:
                        if self._remote_ok(code, loc):
                            option = (index * 10 + 8, f"remote {code}", [])
                    elif not places or self.relocate:
                        option = (index * 10 + 7, code, [])
                    elif not self._residue(norm, countries):
                        option = (index * 10 + 7, code, ["city not stated"])
                if option and (best is None or option[0] < best[0]):
                    best = option
            if best is None and is_remote and self.remote_accept:
                residue = self._residue(norm, countries)
                region = None if countries else self._remote_region_option(norm, residue)
                if countries and (not self.remote_countries or countries & set(self.remote_countries)):
                    best = (80, "remote", [])
                elif region is False:
                    continue                      # a region that leaves the user's countries out
                elif region:
                    best = region
                elif not countries and not residue and not elsewhere:
                    best = (90, "remote", ["remote: check which countries"])
                elif not countries and not names_country and not elsewhere:
                    best = (95, "remote", [f"remote region unclear ({part})"])
        if best is None:
            return None, "", []
        return best

    # -- the checks ---------------------------------------------------------
    def check(self, job) -> Decision:
        d = Decision()
        title = job.title or ""
        if self.tracks:
            hit = self.match_track(title)
            if not hit:
                return d.drop("title", self.near_miss(title))
            d.track_index, d.track, _ = hit
        phrase = matches_any(title, self.exclude_titles)
        if phrase:
            return d.drop("title_excluded", phrase)
        phrase = matches_any(title, self.seniority)
        if phrase:
            return d.drop("seniority", phrase)
        for name in self.exclude_companies:
            if same_company(job.company, name):
                return d.drop("company_excluded", name)
        kind = job.employment_type or infer_employment_type(title)
        if kind and self.employment_types and kind not in self.employment_types:
            return d.drop("employment_type", kind)
        if not job.employment_type and kind:
            d.flags.append(f"{kind} (from title)")
        rank, label, flags = self.location(job.location, job.country, job.remote)
        if rank is None:
            return d.drop("location", job.location or job.country or "")
        d.location_rank, d.location_label = rank, label
        d.flags += flags
        d.countries = sorted(self._job_countries(job))
        return d

    def _job_countries(self, job) -> set:
        found = set()
        if job.country:
            found.add(_country(job.country))
        text = job.location or ""
        found |= self._part_countries(normalize(text), text)
        return found

    def needs_sponsorship(self, code: str) -> bool:
        rights = self.work_rights.get(code) or {}
        return bool(rights.get("needs_sponsorship")) or rights.get("authorised") is False

    def eligibility_problem(self, text: str, countries) -> str:
        """The region-pack phrase that rules this job out for someone needing sponsorship."""
        codes = [c for c in (countries or []) if c] or [loc["country"] for loc in self.locations]
        norm = normalize(text)
        for code in codes:
            if not self.needs_sponsorship(code):
                continue
            for phrase in (self.regions.get(code) or {}).get("eligibility_phrases") or []:
                if _has(norm, phrase):
                    return f"{code}: {phrase}"
        return ""

    def years_verdict(self, years):
        """(drop reason or '', flag or '') for a required-years value."""
        if years is None:
            if self.unstated == "skip":
                return "years_unstated", ""
            return "", "years not stated" if self.unstated == "review" else ""
        if self.max_years is not None and years > int(self.max_years):
            return "years", ""
        return "", ""

    def check_text(self, job, d: Decision) -> Decision:
        """Checks that need the description. Call after `check` kept the job."""
        text = job.description or ""
        d.years = required_years(text) if text else None
        if not text:
            d.flags.append("no description")
        reason, flag = self.years_verdict(d.years)
        if reason and text:
            return d.drop(reason, f"{d.years} years" if d.years is not None else "not stated")
        if reason and not text:
            d.flags.append("years unknown (no description)")
        elif flag:
            d.flags.append(flag)
        problem = self.eligibility_problem(text, d.countries)
        if problem:
            return d.drop("work_rights", problem)
        return d
