"""jk resume-check: flag numbers, employers and dates in resume.yaml not found in uploads or facts.md."""

from __future__ import annotations

from ..cli import emit
from ..errors import EXIT_FAIL, EXIT_OK
from ..resume import load_resume, source_check
from ..writing import read_text

SOURCE_TYPES = (".pdf", ".docx", ".md", ".txt")


def sources_text(ws) -> tuple:
    texts, used = [], []
    if ws.facts.exists():
        texts.append(ws.facts.read_text(encoding="utf-8"))
        used.append("facts.md")
    if ws.uploads.exists():
        for path in sorted(ws.uploads.iterdir()):
            if path.is_file() and path.suffix.lower() in SOURCE_TYPES:
                try:
                    texts.append(read_text(path))
                    used.append(f"uploads/{path.name}")
                except Exception as exc:  # a broken upload should not hide the other sources
                    used.append(f"uploads/{path.name} (unreadable: {exc})")
    return "\n".join(texts), used


def run(args, ws) -> int:
    data = load_resume(ws)
    corpus, used = sources_text(ws)
    flags, warns = source_check(data, corpus)
    lines = [f"sources: {', '.join(used) or 'none'}"] + [f"FLAG {m}" for m in flags] + [f"warn {m}" for m in warns]
    lines.append(f"{len(flags)} flag(s), {len(warns)} warning(s)")
    emit(args, {"sources": used, "flags": flags, "warns": warns}, "\n".join(lines))
    return EXIT_FAIL if flags else EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("resume-check", parents=[common],
                                   help="check resume.yaml numbers, employers and dates against your sources")
    parser.set_defaults(func=run)
