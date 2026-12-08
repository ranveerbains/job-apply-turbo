"""Reading documents as text, and the writing checks run on everything we produce.

The rules come from `packs/writing_rules.yaml` (format in docs/contracts.md).
When the pack is missing only the built-in checks run: hidden characters and
the user's `guard.never_claim` and `guard.confidential` terms.
"""

import math
from collections import Counter
import re
import unicodedata
from pathlib import Path

from .config import load_yaml
from .errors import ConfigError, EnvError
from .paths import PACKS

RULES_PATH = PACKS / "writing_rules.yaml"
KINDS = ("resume", "letter", "answers")

# Zero-width, bidirectional controls, soft hyphen, word joiners, BOM, Unicode tag characters.
HIDDEN = re.compile("[­᠎​-‏‪-‮⁠-⁤⁦-⁩﻿\U000E0000-\U000E007F]")


# ---------------------------------------------------------------- reading files

def read_text(path) -> str:
    """Plain text of a PDF, DOCX, Markdown or text file."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        try:
            from pypdf import PdfReader
        except ImportError:
            raise EnvError("pypdf is not installed. Run ./jk install")
        reader = PdfReader(str(path))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if suffix == ".docx":
        try:
            import docx
        except ImportError:
            raise EnvError("python-docx is not installed. Run ./jk install")
        document = docx.Document(str(path))
        lines = [p.text for p in document.paragraphs]
        for table in document.tables:
            for row in table.rows:
                lines.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(lines)
    return path.read_text(encoding="utf-8", errors="replace")


def pdf_pages(path) -> int:
    from pypdf import PdfReader
    return len(PdfReader(str(path)).pages)


def flat(text: str) -> str:
    """Collapse whitespace so phrases broken across PDF lines still match."""
    return " ".join((text or "").split())


def answers_only(text: str) -> str:
    """Drop the question headings and limit lines from answers_draft.md: the questions are the employer's words."""
    keep = []
    for line in (text or "").splitlines():
        if re.match(r"^\s*##\s*Q:", line) or re.match(r"^\s*Limit:", line, re.I):
            continue
        keep.append(line)
    return "\n".join(keep)


# ---------------------------------------------------------------- rules

def load_rules(path=None) -> dict:
    path = Path(path) if path else RULES_PATH
    data = load_yaml(path, default=None)
    if data is None:
        return {"version": 1, "soft_limit": 3, "hidden_characters": True, "hard": [], "soft": [], "missing": True}
    if not isinstance(data, dict):
        raise ConfigError(f"{path.name}: expected a mapping")
    out = {"version": data.get("version", 1), "soft_limit": int(data.get("soft_limit", 3)),
           "soft_per_words": int(data.get("soft_per_words") or 0),
           "hidden_characters": data.get("hidden_characters", True) is not False, "missing": False}
    for level in ("hard", "soft"):
        compiled = []
        for index, rule in enumerate(data.get(level) or []):
            if not isinstance(rule, dict) or not rule.get("pattern"):
                raise ConfigError(f"{path.name}: {level}[{index}] needs a pattern")
            try:
                regex = re.compile(rule["pattern"], re.I)
            except re.error as exc:
                raise ConfigError(f"{path.name}: {level} rule {rule.get('id') or index}: bad pattern ({exc})")
            compiled.append({"id": rule.get("id") or f"{level}{index}", "regex": regex,
                             "message": rule.get("message", ""), "kinds": list(rule.get("kinds") or KINDS)})
        out[level] = compiled
    return out


def phrase_regex(phrase: str):
    """Whole-phrase, case-insensitive, any whitespace between words."""
    words = [re.escape(w) for w in str(phrase).split()]
    if not words:
        return None
    return re.compile(r"(?<![A-Za-z0-9])" + r"\s+".join(words) + r"(?![A-Za-z0-9])", re.I)


def guard_hits(text: str, guard: dict | None) -> list:
    """[(kind, term)] for guard.never_claim and guard.confidential terms found in text."""
    hits = []
    for kind in ("never_claim", "confidential"):
        for term in (guard or {}).get(kind) or []:
            regex = phrase_regex(term)
            if regex and regex.search(text or ""):
                hits.append((kind, str(term)))
    return hits


def hidden_hits(text: str) -> list:
    return [f"U+{ord(m.group(0)):04X} {unicodedata.name(m.group(0), 'unnamed')}" for m in HIDDEN.finditer(text or "")]


def check_text(text: str, kind: str, *, rules: dict | None = None, guard: dict | None = None,
               own_text: str | None = None) -> dict:
    """Run every writing check. Returns a dict with `ok` and the hits.

    Fails on any hard rule, hidden character or guard term, or when soft hits
    exceed the limit: soft_limit, lowered for short texts by soft_per_words.

    `own_text` is wording the user wrote themselves (their own resume template).
    Style hits already in it are theirs and are not counted; only extra ones are.
    Hidden characters and guard terms always count.
    """
    rules = rules if rules is not None else load_rules()
    raw = text or ""
    body = flat(raw)
    limit, per = rules.get("soft_limit", 3), rules.get("soft_per_words") or 0
    if per:
        limit = min(limit, max(1, math.ceil(len(body.split()) / per)))
    result = {"kind": kind, "hard": [], "soft": [], "hidden": [], "guard": [],
              "soft_limit": limit, "rules_missing": bool(rules.get("missing"))}
    if rules.get("hidden_characters", True):
        result["hidden"] = hidden_hits(raw)
    for level in ("hard", "soft"):
        for rule in rules.get(level) or []:
            if kind not in rule["kinds"]:
                continue
            for match in rule["regex"].finditer(body):
                result[level].append({"id": rule["id"], "match": match.group(0), "message": rule["message"]})
    if own_text:
        theirs = flat(own_text)
        for level in ("hard", "soft"):
            found = [(r["id"], m.group(0)) for r in rules.get(level) or [] if kind in r["kinds"]
                     for m in r["regex"].finditer(theirs)]
            allowed = Counter((i, " ".join(m.split()).lower()) for i, m in found)
            extra = []
            for hit in result[level]:
                key = (hit["id"], " ".join(hit["match"].split()).lower())
                if allowed[key]:
                    allowed[key] -= 1
                else:
                    extra.append(hit)
            result[level] = extra
    result["guard"] = [{"kind": k, "term": t} for k, t in guard_hits(body, guard)]
    result["ok"] = not (result["hard"] or result["hidden"] or result["guard"]) and \
        len(result["soft"]) <= result["soft_limit"]
    return result


def describe(result: dict, name: str = "") -> list:
    """Human-readable lines for a check_text result."""
    lines = []
    prefix = f"{name}: " if name else ""
    for hit in result["hidden"]:
        lines.append(f"{prefix}HARD hidden character {hit}")
    for hit in result["guard"]:
        label = "never-claim term" if hit["kind"] == "never_claim" else "confidential term"
        lines.append(f"{prefix}HARD {label} '{hit['term']}'")
    for hit in result["hard"]:
        lines.append(f"{prefix}HARD {hit['id']}: '{hit['match']}' {hit['message']}".rstrip())
    for hit in result["soft"]:
        lines.append(f"{prefix}soft {hit['id']}: '{hit['match']}' {hit['message']}".rstrip())
    if len(result["soft"]) > result["soft_limit"]:
        lines.append(f"{prefix}too many soft hits ({len(result['soft'])}, allowed {result['soft_limit']})")
    return lines


def kind_for(path) -> str:
    name = Path(path).name.lower()
    if "resume" in name or name.startswith("cv"):
        return "resume"
    if "answer" in name:
        return "answers"
    return "letter"
