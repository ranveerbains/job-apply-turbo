"""A sign-in-free route to a posting whose portal needs an account.

Before a job waits for the user because its portal needs a sign-in (Workday, Oracle, a job board
account), look for the same posting where anyone can apply as a guest:

1. ATS links already in the job's own text or on the page it came from (`source_url`), such as a
   careers page that embeds a Greenhouse or Lever job.
2. The employer's boards on guest-apply systems, found by name through the ATS APIs only
   (`probe_name`), and read through their public board APIs.

A route is used only when the match is clear: the same employer as the ATS itself names it (its
company name, or the board's slug where the ATS names none; never the name we asked with), the
same title once places and work modes are set aside, the same place (both sides must name one),
exactly one such posting, and a portal rule that says the route needs no account and no user.
Anything less is reported as possible, never switched. A link in the ad or on its page is data,
not evidence of the employer.
"""

import dataclasses
import re

from . import net
from .portals import host, load_rules, lookup, needs_account, sign_in_free
from .text import normalize, same_company, title_similarity, urls_match

ELIGIBLE = ("backlog", "flagged", "parked")
MAX_BOARDS = 3            # guest-apply boards read per employer
PLACE_NOISE = {"remote", "hybrid", "onsite", "on", "site", "office", "and", "or", "the", "of", "in", "any", "location",
               "locations", "multiple", "various"}


@dataclasses.dataclass
class Route:
    url: str              # the sign-in-free application form
    job_url: str          # the posting it belongs to
    ats: str
    title: str
    company: str
    location: str
    evidence: str         # why the employer is the same


def form_link(job) -> str:
    """The guest application form for a posting on a guest-apply ATS (form-only or embed link)."""
    parts = (job.source_id or "").split(":", 2)
    ats = parts[0] if len(parts) == 3 else job.source
    if ats == "greenhouse" and len(parts) == 3 and parts[2].isdigit():
        return f"https://job-boards.greenhouse.io/embed/job_app?for={parts[1]}&token={parts[2]}"
    base = (job.url or "").split("?")[0].rstrip("/")
    if ats == "lever" and re.search(r"lever\.co/[^/]+/[0-9a-f-]{36}$", base):
        return base + "/apply"
    if ats == "ashby" and re.search(r"ashbyhq\.com/[^/]+/[0-9a-f-]{36}$", base):
        return base + "/application"
    return job.apply_url or job.url


def _place_words(text: str) -> set:
    return {w for w in normalize(text).split() if w not in PLACE_NOISE and not w.isdigit()}


def same_place(row: dict, job) -> bool | None:
    """True or False when both sides name a place, None when either names none."""
    row_country, job_country = str(row.get("country") or "").upper(), str(job.country or "").upper()
    if row_country and job_country and row_country != job_country:
        return False
    row_words, job_words = _place_words(str(row.get("location") or "")), _place_words(job.location or "")
    if row_words and job_words:
        return bool(row_words & job_words)
    if row_country and job_country:
        return True
    return None


def same_role(row: dict, job) -> bool:
    location = str(row.get("location") or "")
    return title_similarity(str(row.get("role") or ""), job.title, location) == "same" \
        or title_similarity(str(row.get("role") or ""), job.title, job.location or "") == "same"


def _candidates_from_text(mod, text: str) -> list:
    """(ats, slug, job_id) for ATS job links found in a page or a description."""
    return [p for p in mod._ats_links(text or "") if p[2]]


def find_routes(row: dict, description: str, meta: dict, rules: list, mod=None) -> dict:
    """{'routes': [Route], 'possible': [str], 'checked': [str]} for one tracker row."""
    from .sources import ats as _ats
    from .sources import discover as disc
    mod = mod or _sources()
    company, apply_url = str(row.get("company") or ""), str(row.get("apply_url") or "")
    out = {"routes": [], "possible": [], "checked": []}
    seen = set()

    def consider(job, evidence: str):
        if job is None or not job.title:
            return
        link = form_link(job)
        if link in seen or urls_match(link, apply_url):
            return
        seen.add(link)
        if not same_role(row, job):
            return
        place = same_place(row, job)
        label = f"{job.title} | {job.location or '?'} | {link}"
        if place is False:
            out["possible"].append(f"{label}: same title, different place")
            return
        if place is None:
            out["possible"].append(f"{label}: same title, but no place to confirm it is the same job")
            return
        rule = lookup(link, rules)
        if not sign_in_free(rule):
            out["possible"].append(f"{label}: portal {rule.get('match') or host(link)} is not known to be sign-in free")
            return
        out["routes"].append(Route(url=link, job_url=job.url, ats=job.source, title=job.title,
                                   company=job.company or company, location=job.location, evidence=evidence))

    # 1. ATS links in the job's own text, then on the page it came from
    texts = [("the job description", description)]
    source_url = str(meta.get("source_url") or "")
    if source_url and host(source_url) != host(apply_url) and not mod.blocked_site(source_url):
        try:
            texts.append((f"the posting page {host(source_url)}", mod._get_page(source_url)))
            out["checked"].append(f"page {host(source_url)}")
        except Exception:
            out["checked"].append(f"page {host(source_url)} (could not be read)")
    for where, text in texts:
        for parsed in _candidates_from_text(mod, text):
            if parsed[0] == "workday":
                continue                  # Workday needs an account anyway
            try:
                job = _ats.get_one(*parsed)        # no name passed: the employer is what the ATS says
            except Exception:
                continue
            if job is not None and not same_company(company, job.company):
                if job.title:
                    out["possible"].append(f"{job.title} | {job.location or '?'} | {form_link(job)}: linked from "
                                           f"{where}, but the ATS names the employer '{job.company or '?'}'")
                continue
            consider(job, f"linked from {where}")

    # 2. the employer's boards on guest-apply systems, by name (ATS hosts only)
    if not out["routes"] and company:
        with net.only_hosts(disc.ats_host, "applicant tracking system hosts"):
            try:
                boards = mod.probe_name(company)
            except Exception:
                boards = []
            boards = [b for b in boards if b.ats in _ats.SLUG_ATS and b.jobs_count > 0][:MAX_BOARDS]
            for board in boards:
                out["checked"].append(f"{board.ats}:{board.slug}")
                named = board.ats not in ("lever", "ashby", "pinpoint")
                if not same_company(company, board.company if named else board.slug):
                    out["possible"].append(f"{board.ats}:{board.slug}: another employer's board, not read")
                    continue
                try:
                    jobs = mod.fetch_board(board.ats, board.slug, company=board.company)
                except Exception:
                    continue
                for job in jobs:
                    consider(job, f"{board.ats} board {board.slug}" + (" named by the ATS" if named else
                                                                        " (name from the slug)"))
    return out


def _sources():
    from . import sources
    return sources


def eligible(row: dict, rules: list) -> bool:
    return row.get("status") in ELIGIBLE and needs_account(lookup(str(row.get("apply_url") or ""), rules))


def decide(found: dict) -> tuple:
    """(Route or None, reason). Exactly one route counts as a clear match."""
    routes = found["routes"]
    if len(routes) == 1:
        return routes[0], ""
    if len(routes) > 1:
        return None, f"{len(routes)} postings match; not switched (pick one: ./jk tracker set ID apply_url=URL)"
    return None, "no sign-in-free route found"


__all__ = ["Route", "form_link", "same_place", "same_role", "find_routes", "eligible", "decide", "load_rules"]
