"""jk import-history FILE: seed the tracker with past applications.

Reads CSV or XLSX. Columns are guessed from their headers (Company, Employer,
Job title, Position, Date applied, Link ...) or given with
`--map company=Employer,role=Position,date=When,url=Link`. Every row becomes
status `applied`, so the same role is never applied to twice. Rows already in
the tracker are skipped.
"""

from __future__ import annotations

import csv
import datetime as dt
from pathlib import Path

from ..cli import emit
from ..dedupe import TrackerIndex
from ..errors import ConfigError
from ..models import Job
from ..text import normalize
from ..tracker import Tracker, _openpyxl

FIELDS = ("company", "role", "date", "url", "location", "status", "notes")
GUESSES = {
    "company": ["company", "company name", "employer", "organisation", "organization", "firm", "business", "hiring company"],
    "role": ["role", "title", "job title", "position", "job", "role title", "position title", "vacancy", "job name"],
    "date": ["date applied", "applied on", "applied date", "application date", "date", "applied", "submitted", "date submitted"],
    "url": ["url", "link", "job link", "apply url", "application link", "job url", "posting", "posting url", "website"],
    "location": ["location", "city", "place", "office"],
    "status": ["status", "stage", "outcome", "result"],
    "notes": ["notes", "note", "comments", "comment"],
}
DATE_FORMATS = ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y", "%d-%m-%Y", "%d.%m.%Y", "%d %b %Y", "%d %B %Y",
                "%b %d, %Y", "%B %d, %Y", "%Y/%m/%d", "%d/%m/%y", "%m/%d/%y")


def read_table(path: Path, sheet: str | None = None) -> tuple:
    """(headers, rows as lists)."""
    if path.suffix.lower() in (".xlsx", ".xlsm"):
        book = _openpyxl().load_workbook(path, read_only=True, data_only=True)
        try:
            ws = book[sheet] if sheet else book.worksheets[0]
            values = [list(r) for r in ws.iter_rows(values_only=True)]
        finally:
            book.close()
    elif path.suffix.lower() in (".csv", ".tsv", ".txt"):
        text = path.read_text(encoding="utf-8-sig")
        try:
            dialect = csv.Sniffer().sniff(text[:4096], delimiters=",;\t")
        except csv.Error:
            dialect = csv.excel
        values = [r for r in csv.reader(text.splitlines(), dialect)]
    else:
        raise ConfigError("import-history reads .csv or .xlsx files")
    values = [r for r in values if any(c not in (None, "") for c in r)]
    if not values:
        return [], []
    return [str(h or "").strip() for h in values[0]], values[1:]


def guess_columns(headers, mapping: dict) -> dict:
    """{field: column index}."""
    norm = [normalize(h) for h in headers]
    out = {}
    for field, header in mapping.items():
        if normalize(header) not in norm:
            raise ConfigError(f"--map {field}={header}: no such column (columns: {', '.join(headers)})")
        out[field] = norm.index(normalize(header))
    for field in FIELDS:
        if field in out:
            continue
        for guess in GUESSES[field]:
            if guess in norm and norm.index(guess) not in out.values():
                out[field] = norm.index(guess)
                break
    return out


def parse_date(value) -> str:
    if value in (None, ""):
        return ""
    if isinstance(value, (dt.date, dt.datetime)):
        return value.strftime("%Y-%m-%d")
    text = str(value).strip()
    for fmt in DATE_FORMATS:
        try:
            return dt.datetime.strptime(text, fmt).strftime("%Y-%m-%d")
        except ValueError:
            continue
    try:
        return dt.date.fromisoformat(text[:10]).isoformat()
    except ValueError:
        return ""


def _map(value: str) -> dict:
    out = {}
    for pair in [p for p in (value or "").split(",") if p.strip()]:
        key, sep, header = pair.partition("=")
        if not sep or key.strip() not in FIELDS:
            raise ConfigError(f"--map takes field=Column pairs, fields: {', '.join(FIELDS)}")
        out[key.strip()] = header.strip()
    return out


def run(args, ws) -> int:
    path = Path(args.file).expanduser()
    if not path.exists():
        raise ConfigError(f"{path} not found")
    headers, rows = read_table(path, args.sheet)
    columns = guess_columns(headers, _map(args.map))
    if "company" not in columns or "role" not in columns:
        raise ConfigError("could not find the company and role columns. Columns: " + ", ".join(headers)
                          + ". Use --map company=Column,role=Column")
    cell = lambda r, f: (r[columns[f]] if f in columns and columns[f] < len(r) else "")  # noqa: E731
    added, skipped, unread_dates = [], [], 0
    tracker = Tracker(ws)
    with tracker.edit() as editor:
        index = TrackerIndex(editor.rows)
        for number, record in enumerate(rows, start=2):
            company, role = str(cell(record, "company") or "").strip(), str(cell(record, "role") or "").strip()
            if not company or not role:
                skipped.append({"line": number, "reason": "no company or role"})
                continue
            url = str(cell(record, "url") or "").strip()
            date = parse_date(cell(record, "date"))
            if cell(record, "date") not in (None, "") and not date:
                unread_dates += 1
            job = Job(company=company, title=role, url=url, apply_url=url,
                      location=str(cell(record, "location") or "").strip())
            verdict = index.check(job)
            if verdict.duplicate:
                skipped.append({"line": number, "reason": "already tracked", "detail": verdict.duplicate.label()})
                continue
            notes = [f"imported from {path.name}"]
            for extra in ("status", "notes"):
                if cell(record, extra) not in (None, ""):
                    notes.append(f"{extra}: {cell(record, extra)}")
            if args.dry_run:
                added.append({"id": "(dry run)", "company": company, "role": role, "applied": date})
                index.add({"id": f"dry{number}", "company": company, "role": role, "status": "applied", "apply_url": url})
                continue
            row = editor.add(company=company, role=role, location=job.location, status="applied",
                             applied=date or "", source="import", apply_url=url, notes="; ".join(notes))
            index.add(row)
            added.append({"id": row["id"], "company": company, "role": role, "applied": date})
        if args.dry_run:
            editor.dirty = False
    found = ", ".join(f"{k}={headers[v]}" for k, v in sorted(columns.items()))
    lines = [f"columns: {found}", f"{'would add' if args.dry_run else 'added'} {len(added)} as applied, skipped {len(skipped)}"]
    if unread_dates:
        lines.append(f"{unread_dates} dates could not be read and were left blank")
    lines += [f"  - line {s['line']}: {s['reason']} {s.get('detail', '')}".rstrip() for s in skipped[:20]]
    emit(args, {"columns": {k: headers[v] for k, v in columns.items()}, "added": added, "skipped": skipped},
         "\n".join(lines))
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("import-history", parents=[common], help="add past applications (status applied)")
    parser.add_argument("file", help=".csv or .xlsx")
    parser.add_argument("--map", help="field=Column pairs: company, role, date, url, location, status, notes")
    parser.add_argument("--sheet", help="sheet name for .xlsx (default: the first)")
    parser.add_argument("--dry-run", action="store_true")
    parser.set_defaults(func=run)
