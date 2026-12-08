"""A cheap, explainable 0-100 first score for sweep candidates.

    title     0-35  the job title against your track titles and past job titles
    skills    0-40  skills from resume.yaml found in the description
    location  0-15  how high the place sits in targets.locations
    fresh     0-10  how recently it was posted

It is only a sort key until an agent writes a real score with `./jk score`.
"""

from __future__ import annotations

import datetime as dt

from .filters import UNKNOWN_LOCATION_RANK, _has, _stem, _stems
from .text import normalize

WEIGHTS = {"title": 35, "skills": 40, "location": 15, "fresh": 10}


def resume_terms(resume: dict | None, cfg=None) -> dict:
    """Skills and titles to look for, from resume.yaml (and config track titles)."""
    skills, titles = [], []
    for section in (resume or {}).get("sections") or []:
        kind = section.get("type")
        if kind == "skills":
            for group in section.get("groups") or []:
                skills += [str(i) for i in group.get("items") or [] if str(i).strip()]
        elif kind == "list":
            # short list items are usually certifications or tools
            skills += [str(i.get("text", "")) for i in section.get("items") or []
                       if isinstance(i, dict) and 0 < len(str(i.get("text", "")).split()) <= 4]
        elif kind == "entries" and section.get("id") not in ("education",):
            titles += [str(e.get("title", "")) for e in section.get("entries") or [] if e.get("title")]
    track_titles = []
    if cfg is not None:
        track_titles = [str(t) for tr in cfg.get("tracks") or [] for t in tr.get("titles") or []]
    seen, unique = set(), []
    for s in skills:
        key = normalize(s)
        if key and key not in seen:
            seen.add(key)
            unique.append(s)
    return {"skills": unique, "titles": titles, "track_titles": track_titles}


def _title_points(title: str, terms: dict) -> int:
    words = _stems(title)
    norm = " ".join(_stem(w) for w in normalize(title).split())
    best = 0.0
    for phrase in terms.get("track_titles") or []:
        need = _stems(phrase)
        if need and need <= words:
            # the phrase as written ("Financial Analyst") beats the same words apart ("Financial Crime Analyst")
            together = " ".join(_stem(w) for w in normalize(phrase).split())
            if f" {together} " in f" {norm} ":
                return WEIGHTS["title"]
            best = max(best, 0.75)
            continue
        if need:
            best = max(best, len(need & words) / len(need | words))
    for past in terms.get("titles") or []:
        need = _stems(past)
        if need:
            best = max(best, 0.8 * len(need & words) / len(need | words))
    return round(WEIGHTS["title"] * best)


def _skill_points(text: str, skills: list):
    if not skills:
        return 0, []
    norm = normalize(text)
    hits = [s for s in skills if _has(norm, s)]
    target = min(10, max(3, round(len(skills) * 0.4)))
    return round(WEIGHTS["skills"] * min(1.0, len(hits) / target)), hits


def _location_points(rank) -> int:
    if rank is None or rank >= UNKNOWN_LOCATION_RANK:
        return 3
    if rank >= 80:  # remote outside your listed places
        return 8
    points = WEIGHTS["location"] - 4 * (rank // 10) - (2 if rank % 10 >= 7 else 0)
    return max(2, points)


def age_days(posted: str, today: dt.date | None = None):
    try:
        day = dt.date.fromisoformat(str(posted)[:10])
    except ValueError:
        return None
    return max(0, ((today or dt.date.today()) - day).days)


def _fresh_points(posted: str, today=None) -> int:
    age = age_days(posted, today)
    if age is None:
        return 4
    for limit, points in ((2, 10), (7, 8), (14, 6), (30, 4), (60, 2)):
        if age <= limit:
            return points
    return 0


def prescore(job, terms: dict, location_rank=None, today=None):
    """(score, parts). `parts` says where every point came from."""
    text = f"{job.title}\n{job.description or ''}"
    skills, hits = _skill_points(text, terms.get("skills") or [])
    parts = {"title": _title_points(job.title, terms), "skills": skills,
             "location": _location_points(location_rank), "fresh": _fresh_points(job.posted, today)}
    score = min(100, sum(parts.values()))
    parts["skills_found"] = hits[:12]
    if not job.description:
        parts["note"] = "no description: skills judged on the title only"
    return score, parts
