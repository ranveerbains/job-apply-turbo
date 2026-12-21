"""resume.yaml + spec.json -> a neutral document model the PDF and DOCX renderers share.

Ordering rules: ids listed in `section_order` or `bullet_order` come first in
that order; anything not listed follows in file order. Use `hide` to drop
something. `rewrite` replaces the text of a bullet, list item or text section.
`skills` replaces the groups of the skills section. `chips` replaces the
words of a chip grid in the user's own Word template (one per cell); every
chip must be in resume.yaml (`chips`, a track's `chips`, a skills item) or
facts.md.
"""

import copy
import datetime as dt
import re

from .config import load_yaml
from .errors import ConfigError
from . import text as textmod

SECTION_TYPES = ("entries", "list", "skills", "text")
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
MONTH_NAMES = ["january", "february", "march", "april", "may", "june", "july", "august",
               "september", "october", "november", "december"]
NUMBER = re.compile(r"(?<![A-Za-z0-9])\d+(?:[.,]\d+)*")


def load_resume(ws) -> dict:
    data = load_yaml(ws.resume, default=None)
    if not data:
        raise ConfigError("resume.yaml is missing or empty (run /setup)")
    errors = validate_resume(data)
    if errors:
        raise ConfigError("resume.yaml: " + "; ".join(errors))
    return data


def validate_resume(data: dict) -> list:
    errors, seen = [], set()

    def claim(item_id, where):
        if not item_id:
            errors.append(f"{where} has no id")
        elif item_id in seen:
            errors.append(f"id '{item_id}' is used twice")
        seen.add(item_id)

    if not isinstance(data, dict) or not isinstance(data.get("sections"), list):
        return ["needs a 'sections' list"]
    for index, section in enumerate(data["sections"]):
        where = f"sections[{index}]"
        claim(section.get("id"), where)
        if section.get("type") not in SECTION_TYPES:
            errors.append(f"{where}: type must be one of {', '.join(SECTION_TYPES)}")
        for entry in section.get("entries") or []:
            claim(entry.get("id"), f"{where} entry")
            for bullet in entry.get("bullets") or []:
                claim(bullet.get("id") if isinstance(bullet, dict) else None, f"{where} bullet")
        for item in section.get("items") or []:
            claim(item.get("id") if isinstance(item, dict) else None, f"{where} item")
    for track_id, track in (data.get("tracks") or {}).items():
        for sid in (track or {}).get("section_order") or []:
            if sid not in seen:
                errors.append(f"track {track_id}: unknown section '{sid}'")
        problem = _chips_problem((track or {}).get("chips"))
        if problem:
            errors.append(f"track {track_id}: {problem}")
    problem = _chips_problem(data.get("chips"))
    if problem:
        errors.append(problem)
    fixes = data.get("template_fixes")
    if fixes is not None and (not isinstance(fixes, list) or not all(
            isinstance(f, dict) and str(f.get("find") or "").strip() and isinstance(f.get("replace"), str)
            for f in fixes)):
        errors.append("template_fixes must be a list of {find: <text in your template>, replace: <text>}")
    return errors


def _chips_problem(chips) -> str:
    if chips is None:
        return ""
    if not isinstance(chips, list) or any(not isinstance(c, str) or not c.strip() or "\n" in c or "\t" in c
                                          for c in chips):
        return "chips must be a list of one-line texts"
    if len({" ".join(c.split()).casefold() for c in chips}) != len(chips):
        return "chips lists the same chip twice"
    return ""


def index(data: dict) -> dict:
    """id -> (kind, object, parent id) for every section, entry, bullet and item."""
    out = {}
    for section in data["sections"]:
        out[section["id"]] = ("section", section, None)
        for entry in section.get("entries") or []:
            out[entry["id"]] = ("entry", entry, section["id"])
            for bullet in entry.get("bullets") or []:
                out[bullet["id"]] = ("bullet", bullet, entry["id"])
        for item in section.get("items") or []:
            out[item["id"]] = ("item", item, section["id"])
    return out


def validate_spec(spec: dict, data: dict, config, extra_ids=()) -> list:
    """extra_ids: ids outside resume.yaml that `hide` and `trim_order` may name (an own_docx template's summary)."""
    errors = []
    if not isinstance(spec, dict):
        return ["spec.json must be an object"]
    ids = index(data)
    track = spec.get("track")
    if not track:
        errors.append("spec.json needs a track")
    else:
        if track not in [t.get("id") for t in config.data.get("tracks") or []]:
            errors.append(f"track '{track}' is not in config.yaml tracks")
    for sid in spec.get("section_order") or []:
        if ids.get(sid, ("",))[0] != "section":
            errors.append(f"section_order: '{sid}' is not a section id")
    for entry_id, order in (spec.get("bullet_order") or {}).items():
        if ids.get(entry_id, ("",))[0] != "entry":
            errors.append(f"bullet_order: '{entry_id}' is not an entry id")
            continue
        for bid in order or []:
            if ids.get(bid, ("", None, None))[2] != entry_id:
                errors.append(f"bullet_order: '{bid}' is not a bullet of '{entry_id}'")
    for key in ("hide", "trim_order"):
        for item_id in spec.get(key) or []:
            if item_id not in ids and item_id not in extra_ids:
                errors.append(f"{key}: unknown id '{item_id}'")
    for item_id, new in (spec.get("rewrite") or {}).items():
        kind = ids.get(item_id, ("",))[0]
        if kind not in ("bullet", "item") and not (kind == "section" and ids[item_id][1].get("type") == "text"):
            errors.append(f"rewrite: '{item_id}' is not a bullet, list item or text section")
        elif not str(new or "").strip():
            errors.append(f"rewrite: '{item_id}' is empty")
    skills = spec.get("skills")
    if skills is not None and not isinstance(skills, dict):
        errors.append("skills must map a group label to a list of skills")
    problem = _chips_problem(spec.get("chips"))
    if problem:
        errors.append(problem)
    return errors


def fmt_date(value, spelling: str = "en-GB") -> str:
    if value is None or value == "":
        return ""
    value = str(value).strip()
    if value.lower() in ("present", "now", "current"):
        return "Present"
    match = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", value)
    if match:
        return f"{MONTHS[int(match.group(2)) - 1]} {match.group(1)}"
    return value


def date_range(entry: dict, spelling: str = "en-GB") -> str:
    start, end = fmt_date(entry.get("start"), spelling), fmt_date(entry.get("end"), spelling)
    if start and end:
        return start if start == end else f"{start} - {end}"
    return start or end


def track_settings(data: dict, spec: dict) -> dict:
    track = (data.get("tracks") or {}).get(spec.get("track")) or {}
    merged = {}
    for key in ("headline", "summary", "section_order", "bullet_order", "hide", "chips"):
        value = spec.get(key)
        merged[key] = value if value else copy.deepcopy(track.get(key))
    merged["hide"] = list(dict.fromkeys(list(track.get("hide") or []) + list(spec.get("hide") or [])))
    merged["summary"] = merged["summary"] or []
    if isinstance(merged["summary"], str):
        merged["summary"] = [merged["summary"]]
    return merged


def _ordered(items, order, key=lambda x: x["id"]):
    order = list(order or [])
    by_id = {key(i): i for i in items}
    first = [by_id[i] for i in order if i in by_id]
    return first + [i for i in items if key(i) not in order]


def contact_parts(config) -> list:
    person = config.get("person") or {}
    address = person.get("address") or {}
    # A bare YAML `ON` or `NO` arrives as a boolean: leave it out rather than print "True".
    place = ", ".join(str(p) for p in (address.get("city"), address.get("region"))
                      if p and not isinstance(p, bool))
    parts = [place, person.get("email"), person.get("phone")]
    for key in ("linkedin", "github", "portfolio", "website"):
        link = (person.get("links") or {}).get(key)
        if link:
            parts.append(link)
    return [str(p) for p in parts if p and not isinstance(p, bool)]


def display_link(url: str) -> str:
    return re.sub(r"^https?://(www\.)?", "", url or "").rstrip("/")


def compose(data: dict, config, spec: dict, extra_hidden=()) -> dict:
    """The resume as a document model: header, headline, summary, sections."""
    spelling = config.get("documents.spelling") or "en-GB"
    settings = track_settings(data, spec)
    hidden = set(settings["hide"]) | set(extra_hidden)
    rewrite = spec.get("rewrite") or {}
    sections = []
    for section in _ordered(data["sections"], settings["section_order"]):
        if section["id"] in hidden:
            continue
        out = {"id": section["id"], "title": section.get("title") or section["id"].title(),
               "type": section["type"]}
        if section["type"] == "entries":
            out["entries"] = []
            for entry in section.get("entries") or []:
                if entry["id"] in hidden:
                    continue
                bullets = _ordered(entry.get("bullets") or [], (settings["bullet_order"] or {}).get(entry["id"]))
                out["entries"].append({
                    "id": entry["id"], "title": entry.get("title", ""), "org": entry.get("org", ""),
                    "location": entry.get("location", ""), "dates": date_range(entry, spelling),
                    "bullets": [rewrite.get(b["id"], b.get("text", "")) for b in bullets if b["id"] not in hidden]})
            if not out["entries"]:
                continue
        elif section["type"] == "list":
            out["items"] = [rewrite.get(i["id"], i.get("text", "")) for i in section.get("items") or []
                            if i["id"] not in hidden]
            if not out["items"]:
                continue
        elif section["type"] == "skills":
            if spec.get("skills"):
                groups = [(label, list(items or [])) for label, items in spec["skills"].items()]
            else:
                groups = [(g.get("label", ""), list(g.get("items") or [])) for g in section.get("groups") or []]
            out["groups"] = [(label, items) for label, items in groups if items]
            if not out["groups"]:
                continue
        else:
            out["text"] = rewrite.get(section["id"], section.get("text", ""))
            if not str(out["text"]).strip():
                continue
        sections.append(out)
    return {"name": config.full_name, "contact": contact_parts(config), "links": dict(config.get("person.links") or {}),
            "headline": settings["headline"] or "", "summary": [s for s in settings["summary"] if s],
            "sections": sections}


def model_text(model: dict) -> str:
    """The written content of a resume model, for the writing checks."""
    lines = [model.get("headline", "")] + list(model.get("summary") or [])
    for section in model["sections"]:
        for entry in section.get("entries") or []:
            lines += entry["bullets"]
        lines += section.get("items") or []
        for label, items in section.get("groups") or []:
            lines.append(f"{label}: {', '.join(items)}")
        if section.get("text"):
            lines.append(section["text"])
    return "\n".join(l for l in lines if l)


# ---------------------------------------------------------------- claim checks

def numbers(value: str) -> set:
    return {n.replace(",", "") for n in NUMBER.findall(value or "")}


def phrase_in(phrase: str, corpus: str) -> bool:
    words = textmod.normalize(phrase).split()
    if not words:
        return True
    return f" {' '.join(words)} " in f" {textmod.normalize(corpus)} "


def known_chips(data: dict) -> set:
    """Chip texts resume.yaml already holds: its chip pool, every track's chips and every skills item."""
    out = {textmod.normalize(c) for c in data.get("chips") or []}
    for track in (data.get("tracks") or {}).values():
        out |= {textmod.normalize(c) for c in (track or {}).get("chips") or []} if isinstance(track, dict) else set()
    return out | resume_skills(data)


def resume_skills(data: dict) -> set:
    out = set()
    for section in data["sections"]:
        for group in section.get("groups") or []:
            out |= {textmod.normalize(i) for i in group.get("items") or []}
    return out


_STOP = {"about", "after", "their", "there", "which", "while", "would", "these", "those", "where", "under",
          "years", "year", "months", "month", "every", "other"}


def _number_in_facts(number: str, sentence: str, facts: str) -> bool:
    """A new number is backed only by a facts.md line that also shares a real word with the sentence."""
    words = {w for w in textmod.normalize(sentence).split() if len(w) >= 5 and w not in _STOP}
    for line in (facts or "").splitlines():
        if number in numbers(line) and words & set(textmod.normalize(line).split()):
            return True
    return False


def claim_checks(spec: dict, data: dict, facts: str, notes: str) -> tuple:
    """(fails, warns) for claims the spec adds.

    `notes` must be the doc-writer's part of changes.md only, never text that
    `build` wrote, or a check could pass by reading its own earlier output.
    """
    fails, warns = [], []
    ids = index(data)
    for item_id, new in (spec.get("rewrite") or {}).items():
        if item_id not in ids:
            continue
        original = ids[item_id][1].get("text", "")
        added = {n for n in numbers(new) - numbers(original) if not _number_in_facts(n, new, facts)}
        if added:
            fails.append(f"rewrite of {item_id} adds numbers not in the original or facts.md: {', '.join(sorted(added))}")
        if not re.search(r"(?<![A-Za-z0-9_])" + re.escape(item_id) + r"(?![A-Za-z0-9_])", notes):
            fails.append(f"rewrite of {item_id} has no claim source in changes.md")
    known = resume_skills(data)
    for label, items in (spec.get("skills") or {}).items():
        for skill in items or []:
            if textmod.normalize(skill) in known:
                continue
            if not phrase_in(skill, facts):
                fails.append(f"skill '{skill}' is not in resume.yaml or facts.md")
            elif not phrase_in(skill, notes):
                fails.append(f"skill '{skill}' comes from facts.md but changes.md does not give its source")
    chips = known_chips(data)
    for chip in spec.get("chips") or []:
        if textmod.normalize(chip) in chips:
            continue
        if not phrase_in(chip, facts):
            fails.append(f"chip '{chip}' is not in resume.yaml (chips, a track's chips, skills) or facts.md")
        elif not phrase_in(chip, notes):
            fails.append(f"chip '{chip}' comes from facts.md but changes.md does not give its source")
    return fails, warns


# ---------------------------------------------------------------- resume-check

def _month_forms(year: int, month: int) -> list:
    short, full = MONTHS[month - 1].lower(), MONTH_NAMES[month - 1]
    return [f"{short} {year}", f"{full} {year}", f"{year}-{month:02d}", f"{month:02d}/{year}",
            f"{month}/{year}", f"{short}. {year}", f"{short}-{year}"]


def source_check(data: dict, corpus: str) -> tuple:
    """(flags, warns): numbers, employers and dates in resume.yaml missing from the sources."""
    flags, warns = [], []
    low = " ".join(corpus.lower().split())
    corpus_numbers = numbers(corpus)
    for section in data["sections"]:
        texts = []
        for entry in section.get("entries") or []:
            org = entry.get("org")
            if org and not phrase_in(org, corpus):
                flags.append(f"{entry['id']}: employer '{org}' not found in uploads or facts.md")
            for key in ("start", "end"):
                value = str(entry.get(key) or "")
                match = re.fullmatch(r"(\d{4})-(\d{1,2})(?:-\d{1,2})?", value)
                if match:
                    year, month = int(match.group(1)), int(match.group(2))
                    if str(year) not in corpus_numbers:
                        flags.append(f"{entry['id']}: {key} date {value} not found in uploads or facts.md")
                    elif not any(form in low for form in _month_forms(year, month)):
                        warns.append(f"{entry['id']}: {key} {value}: the year is in your sources but not the month")
                elif re.fullmatch(r"\d{4}", value) and value not in corpus_numbers:
                    flags.append(f"{entry['id']}: {key} date {value} not found in uploads or facts.md")
            texts += [entry.get("title", "")] + [b.get("text", "") for b in entry.get("bullets") or []]
        texts += [i.get("text", "") for i in section.get("items") or []]
        texts += [i for g in section.get("groups") or [] for i in g.get("items") or []]
        texts.append(section.get("text", ""))
        for value in texts:
            missing = numbers(value) - corpus_numbers
            if missing:
                flags.append(f"{section['id']}: '{value[:70]}' has numbers not in uploads or facts.md: "
                             f"{', '.join(sorted(missing))}")
    for value in data.get("chips") or []:
        missing = numbers(value) - corpus_numbers
        if missing:
            flags.append(f"chips: '{value[:70]}' has numbers not in uploads or facts.md: {', '.join(sorted(missing))}")
    for track_id, track in (data.get("tracks") or {}).items():
        for value in [track.get("headline", "")] + list(track.get("summary") or []) + list(track.get("chips") or []):
            missing = numbers(value) - corpus_numbers
            if missing:
                flags.append(f"track {track_id}: '{value[:70]}' has numbers not in sources: {', '.join(sorted(missing))}")
    return flags, warns


def letter_date(spelling: str, when: dt.date | None = None) -> str:
    when = when or dt.date.today()
    month = MONTH_NAMES[when.month - 1].title()
    if (spelling or "").lower() == "en-us":
        return f"{month} {when.day}, {when.year}"
    return f"{when.day} {month} {when.year}"
