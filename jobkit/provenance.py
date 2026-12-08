"""What a review relied on: the lines of facts.md, resume.yaml, stories.md and answers.yaml.

A review stores a short hash of every line those files held when it was
recorded. Later, a line that is gone or reworded makes the review stale, so the
gate blocks until a new review checks the documents against the files as they
are now. A line that was ADDED never does: parallel runs add facts and answers
all the time, and nothing built earlier can rely on a line it never saw.

What counts as a line:
- facts.md and stories.md: each non-blank line that is not a heading, with its
  whitespace collapsed and a trailing "(YYYY-MM-DD)" date dropped (re-dating a
  fact is not withdrawing it). A facts.md line under the "Never claim" heading
  is a different line from the same text elsewhere, so moving a fact there
  withdraws it.
- resume.yaml and answers.yaml: each text value with its place (section,
  entry or answer id). Order lists (section_order, bullet_order, hide,
  trim_order), answer `patterns` and `approved` dates are not claims and are
  left out.
"""

import hashlib
import re

from .config import load_yaml

FILES = ("facts.md", "resume.yaml", "stories.md", "answers.yaml")
NOT_CLAIMS = {"section_order", "bullet_order", "hide", "trim_order", "patterns", "approved"}
_DATE_TAIL = re.compile(r"\s*\(\d{4}-\d{2}-\d{2}\)\s*$")


def _digest(*parts) -> str:
    return hashlib.sha256("\x1f".join(str(p) for p in parts).encode("utf-8")).hexdigest()[:16]


def markdown_lines(text: str, *, never_heading: bool = False) -> set:
    out, never = set(), False
    for raw in (text or "").splitlines():
        line = " ".join(raw.split())
        if not line:
            continue
        if line.startswith("#"):
            never = never_heading and bool(re.search(r"never claim", line, re.I))
            continue
        line = _DATE_TAIL.sub("", line)
        out.add(_digest("never" if never else "", line))
    return out


def _walk(node, path, out) -> None:
    if isinstance(node, dict):
        for key, value in node.items():
            if str(key) not in NOT_CLAIMS and key != "id":     # an id is the place, not a claim
                _walk(value, path + (str(key),), out)
    elif isinstance(node, list):
        for item in node:
            # Items with an id keep their place whatever the order; others are matched by content.
            ident = item.get("id") or item.get("type") if isinstance(item, dict) else None
            _walk(item, path + ((f"#{ident}",) if ident else ()), out)
    elif node is not None and str(node).strip():
        out.add(_digest("/".join(path), " ".join(str(node).split())))


def yaml_lines(data) -> set:
    out = set()
    _walk(data or {}, (), out)
    return out


def current(ws) -> dict:
    """{file name: set of line hashes}; a file that cannot be read maps to None."""
    paths = {"facts.md": ws.facts, "resume.yaml": ws.resume, "stories.md": ws.stories, "answers.yaml": ws.answers}
    out = {}
    for name, path in paths.items():
        if not path.exists():
            out[name] = set()
            continue
        try:
            if name.endswith(".md"):
                out[name] = markdown_lines(path.read_text(encoding="utf-8"), never_heading=name == "facts.md")
            else:
                out[name] = yaml_lines(load_yaml(path, default={}))
        except Exception:
            out[name] = None
    return out


def snapshot(ws) -> dict:
    """What a review stores: sorted hashes per file. Unreadable files are left out (nothing to rely on)."""
    return {name: sorted(lines) for name, lines in current(ws).items() if lines is not None}


def withdrawn(ws, reviewed: dict) -> list:
    """Messages for lines a review saw that are now gone or changed. Empty when nothing was withdrawn."""
    now = current(ws)
    out = []
    for name in FILES:
        before = set((reviewed or {}).get(name) or [])
        if not before:
            continue
        if now.get(name) is None:
            out.append(f"{name} cannot be read")
            continue
        gone = len(before - now[name])
        if gone:
            out.append(f"{gone} line(s) of {name} removed or changed")
    return out
