"""Ranking the backlog and screening one job before it is claimed.

Order: jobs whose stated years are within max_years_required, then jobs that
state no years, then the rest; inside each group, jobs closing within
closing.SOON_DAYS first (soonest first), then the agent score, the track order,
the location's place in targets.locations and freshness. Jobs whose closing
date has passed are not queued.
"""

import datetime as dt

from . import caps, closing, repost
from .dedupe import TrackerIndex, distinct_ids
from .filters import Filters
from .jobfolder import folder_for
from .models import Job
from .portals import allowed, lane_keys, load_rules, lookup
from .prescore import age_days
from .text import required_years, same_company
from .tracker import APPLIED_STATUSES

QUEUE_STATUSES = ("backlog", "ready")
SCREENABLE = ("backlog", "ready", "claimed", "flagged")
GROUP_LABELS = {0: "within years", 1: "years not stated", 2: "over years"}


def row_job(row: dict, description: str = "") -> Job:
    return Job(company=str(row.get("company") or ""), title=str(row.get("role") or ""),
               url=str(row.get("apply_url") or ""), apply_url=str(row.get("apply_url") or ""),
               location=str(row.get("location") or ""), country=str(row.get("country") or ""),
               source=str(row.get("source") or ""), source_id=str(row.get("source_id") or ""),
               posted=str(row.get("posted") or ""), description=description)


def folder_data(ws, row: dict) -> tuple:
    """(description, score.json dict) for a row; empty when there is no folder."""
    if not row.get("folder"):
        return "", {}
    try:
        folder = folder_for(ws, row)
        _, description = folder.read_jd()
        score = folder.read_json(folder.score, default={}) or {}
    except Exception:
        return "", {}
    return description, score


def _number(value):
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


class Context:
    """What ranking and screening need, loaded once."""

    def __init__(self, ws, cfg, rows=None, run=None):
        self.ws, self.cfg = ws, cfg
        self.filters = Filters(cfg)
        self.rules = load_rules(ws)
        self.rows = rows
        self.run = run
        self._reposts = None

    def reposts(self, rows) -> "repost.RepostIndex":
        """Description fingerprints of every tracked job, built once per command."""
        if self._reposts is None:
            self._reposts = repost.build(self.ws, rows)
        return self._reposts

    def info(self, row: dict) -> dict:
        description, score = folder_data(self.ws, row)
        years = score.get("years_required") if "years_required" in score else None
        if years is None and description:
            years = required_years(description)
        agent = _number(score.get("score")) if score else None
        if agent is None:
            agent = _number(row.get("score"))
        track_index = len(self.filters.tracks)
        if score.get("track"):
            ids = [t.get("id") for t in self.filters.tracks]
            if score["track"] in ids:
                track_index = ids.index(score["track"])
        else:
            hit = self.filters.match_track(str(row.get("role") or ""))
            if hit:
                track_index = hit[0]
        rank, _, _ = self.filters.location(str(row.get("location") or ""), str(row.get("country") or ""))
        max_years = self.filters.max_years
        if years is None:
            group = 1
        elif max_years is None or years <= int(max_years):
            group = 0
        else:
            group = 2
        url = str(row.get("apply_url") or "")
        rule = lookup(url, self.rules)
        closes = closing.clean(row.get("closes"))   # set by add; `tracker set ID closes=` corrects or clears it
        return {"row": row, "description": description, "score_data": score, "years": years, "group": group,
                "closes": closes, "days_left": closing.days_left(closes),
                "score": agent, "track_index": track_index, "location_rank": 999 if rank is None else rank,
                "posted": str(row.get("posted") or ""), "portal": rule,
                "lane_keys": lane_keys(url, str(row.get("company") or ""), rule)}


def sort_key(entry: dict) -> tuple:
    age = age_days(entry["posted"])
    left = entry.get("days_left")
    urgency = left if closing.soon(entry.get("closes")) else closing.SOON_DAYS + 1
    return (entry["group"], urgency, -(entry["score"] if entry["score"] is not None else -1), entry["track_index"],
            entry["location_rank"], age if age is not None else 10_000, str(entry["row"].get("id")))


def rank(ctx: Context, rows, *, desk: str | None = None, statuses=QUEUE_STATUSES):
    """(ordered entries, hidden entries with a 'hidden' reason)."""
    shown, hidden = [], []
    for row in rows:
        if row.get("status") not in statuses:
            continue
        entry = ctx.info(row)
        if entry["score_data"].get("verdict") == "skip":
            entry["hidden"] = "agent verdict skip"
        elif entry["portal"].get("status") == "never":
            entry["hidden"] = "portal marked never"
        elif closing.passed(entry["closes"]):
            entry["hidden"] = f"closing date {entry['closes']} has passed"
        elif desk and not allowed(entry["portal"], desk):
            entry["hidden"] = f"portal needs you at the desk ({entry['portal'].get('match')})"
        (hidden if entry.get("hidden") else shown).append(entry)
    shown.sort(key=sort_key)
    return shown, hidden


# -- screening -----------------------------------------------------------------

def only_track(ctx: "Context", entries: list, track: str | None) -> list:
    """Entries on one track (by title match or the scorer's track), for a pass over one kind of job."""
    if not track:
        return entries
    ids = [t.get("id") for t in ctx.filters.tracks]
    if track not in ids:
        from .errors import ConfigError
        raise ConfigError(f"unknown track '{track}': one of {', '.join(map(str, ids))}")
    return [e for e in entries if e["track_index"] == ids.index(track)]


def approved(row: dict) -> set:
    """Screen checks the user waived for this one job (tracker column user_approved)."""
    return {v.strip().lower() for v in str(row.get("user_approved") or "").split(",") if v.strip()}


def title_check(ctx: Context, row: dict, score: dict, add) -> None:
    """A job whose title matches none of the track titles came from a link, an alert or a search,
    not the title filter. Ask, unless a scorer already placed it on one of the user's tracks."""
    if not ctx.filters.tracks:
        return
    role = str(row.get("role") or "")
    hit = ctx.filters.match_track(role)
    if hit:
        add("title", "ok", f"track {hit[1]}" if hit[1] else "")
        return
    ids = [t.get("id") for t in ctx.filters.tracks]
    if score.get("track") and score["track"] in ids and score.get("verdict") in ("apply", "caveats"):
        add("title", "note", f"title matches none of your track titles; the scorer placed it on track {score['track']}")
        return
    if "title" in approved(row):
        add("title", "note", "title matches none of your track titles; the user approved this job anyway")
        return
    hint = ctx.filters.near_miss(role)
    add("title", "ask", "title matches none of your track titles" + (f" ({hint})" if hint else "")
        + ". Add the title to a track in config.yaml, or skip the job", "function")


def screen(ctx: Context, row: dict, rows, run=None, desk: str | None = None) -> dict:
    """Every check for one job. result: 0 ok, 1 blocked, 4 needs the user."""
    checks = []

    def add(name, level, detail="", code=""):
        checks.append({"check": name, "level": level, "detail": detail, "code": code})

    entry = ctx.info(row)
    status = row.get("status")
    if status not in SCREENABLE:
        add("status", "block", f"status is {status}", "other")
    others = [r for r in rows if r.get("id") != row.get("id")]
    index = TrackerIndex(others)
    verdict = index.check(row_job(row), distinct=distinct_ids(row, rows))
    if verdict.duplicate:
        dup = verdict.duplicate
        if dup.status in APPLIED_STATUSES:
            add("duplicate", "block", dup.label(), "duplicate")
        elif dup.status in ("skipped",):
            add("duplicate", "block", dup.label(), "duplicate")
        else:
            add("duplicate", "ask", f"the same role is also tracked: {dup.label()}", "duplicate")
    for match in verdict.similar:
        level = "ask" if match.status in APPLIED_STATUSES else "note"
        detail = match.label()
        if level == "ask":
            detail += (f". The same job? If so skip this one; if not, ./jk tracker set {row.get('id')} "
                       f"distinct_from={match.row_id}")
        add("similar", level, detail, "duplicate")
    if not verdict.duplicate and not verdict.similar:
        add("duplicate", "ok")
    for hit in repost.hits_for(ctx.reposts(rows), row, entry["description"], rows)[:3]:
        add("same_text", "ask" if repost.matters(hit.entry, ctx.cfg) else "note",
            repost.advice(hit, str(row.get("id"))), "duplicate")

    for result in caps.check(ctx.cfg, str(row.get("company") or ""), rows, claims=(run or {}).get("claims"),
                             exclude_id=row.get("id")):
        if result["blocked"]:
            add("cap", "block", result["message"] + " (applied or claimed)", "cap")
        else:
            add("cap", "ok", result["message"])

    for name in ctx.filters.exclude_companies:
        if same_company(str(row.get("company") or ""), name):
            add("company", "block", f"in exclude_companies ({name})", "user_choice")

    reason, flag = ctx.filters.years_verdict(entry["years"])
    if reason == "years":
        add("years", "block", f"asks for {entry['years']} years (limit {ctx.filters.max_years})", "years")
    elif reason == "years_unstated":
        add("years", "block", "years not stated and unstated_years is skip", "years")
    elif flag:
        add("years", "ask", "years not stated and unstated_years is review", "years")
    else:
        add("years", "ok", "not stated" if entry["years"] is None else f"{entry['years']} years")

    job = row_job(row, entry["description"])
    countries = sorted(ctx.filters._job_countries(job))
    problem = ctx.filters.eligibility_problem(entry["description"], countries)
    if problem:
        add("eligibility", "block", problem, "work_rights")
    else:
        add("eligibility", "ok")

    rank_, _, _ = ctx.filters.location(job.location, job.country)
    if rank_ is None:
        add("location", "block", job.location or job.country, "location")

    if closing.passed(entry["closes"]):
        add("closes", "block", f"the closing date {entry['closes']} has passed", "closed")
    elif entry["closes"]:
        add("closes", "ok", f"{entry['closes']} ({entry['days_left']} days left)")

    score = entry["score_data"]
    title_check(ctx, row, score, add)
    if score.get("verdict") == "skip":
        add("score", "block", score.get("notes") or "agent verdict skip", score.get("reason_code") or "score")
    elif entry["score"] is not None and entry["score"] < int(ctx.cfg.get("targets.min_score") or 0):
        if "score" in approved(row):
            add("score", "note", f"score {entry['score']} under min_score; the user approved this job anyway")
        else:
            add("score", "block", f"score {entry['score']} under min_score. If the user wants it anyway: "
                f"./jk tracker set {row.get('id')} user_approved=score", "score")
    elif score.get("dealbreakers"):
        add("score", "ask", "dealbreakers: " + "; ".join(map(str, score["dealbreakers"])), "dealbreaker")

    rule = entry["portal"]
    desk = desk or (run or {}).get("desk")
    if rule.get("status") == "never":
        add("portal", "block", f"{rule.get('match')}: {rule.get('note') or 'marked never'}", "portal")
    elif rule.get("status") == "desk" and desk == "away":
        add("portal", "ask", f"{rule.get('match')} needs you at the desk", "portal")
    else:
        note = rule.get("status", "try") + (f", account {rule['account']}" if rule.get("account") else "")
        add("portal", "ok", note)

    levels = {c["level"] for c in checks}
    result = 1 if "block" in levels else 4 if "ask" in levels else 0
    return {"id": row.get("id"), "company": row.get("company"), "role": row.get("role"), "result": result,
            "checks": checks, "lane_keys": entry["lane_keys"], "portal": rule.get("status"),
            "playbook": rule.get("playbook", "")}
