"""jk cv-text FILE: print the text of a PDF, DOCX, Markdown or text file. 4 if there is none (scanned)."""

from __future__ import annotations

from pathlib import Path

from ..cli import emit
from ..errors import EXIT_HUMAN, EXIT_OK, EXIT_USAGE
from ..writing import read_text

SUPPORTED = (".pdf", ".docx", ".md", ".txt", ".markdown", ".text")


def run(args, ws) -> int:
    path = Path(args.file).expanduser()
    if not path.exists() and (ws.path / args.file).exists():
        path = ws.path / args.file
    if not path.is_file():
        print(f"no such file: {args.file}")
        return EXIT_USAGE
    if path.suffix.lower() not in SUPPORTED:
        print(f"unsupported file type {path.suffix}: use PDF, DOCX, Markdown or text")
        return EXIT_USAGE
    body = read_text(path)
    if not body.strip():
        emit(args, {"file": str(path), "text": "", "scanned": True},
             "no text found: the file is probably a scan. Ask the user for a text PDF or DOCX, or to paste it")
        return EXIT_HUMAN
    emit(args, {"file": str(path), "text": body}, body)
    return EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("cv-text", parents=[common], help="extract text from a CV file")
    parser.add_argument("file")
    parser.set_defaults(func=run)
