"""workspace/tracker.xlsx: one row per job, one sheet, locked and atomic writes."""

import datetime as dt
import os
import shutil
from contextlib import contextmanager

from .errors import CheckFailed, EnvError
from .locking import locked

SHEET = "Jobs"
COLUMNS = [  # (key, header, width)
    ("id", "ID", 8), ("added", "Added", 11), ("company", "Company", 22), ("role", "Role", 40),
    ("location", "Location", 20), ("country", "Country", 8), ("status", "Status", 12),
    ("score", "Score", 7), ("source", "Source", 14), ("posted", "Posted", 11), ("portal", "Portal", 8),
    ("applied", "Applied", 11), ("stage", "Stage", 16), ("next_action", "Next action", 28),
    ("action_due", "Action due", 11), ("assessment", "Assessment", 11), ("interview", "Interview", 10),
    ("reason_code", "Reason code", 13), ("reason", "Reason", 36), ("salary", "Salary", 18),
    ("apply_url", "Apply URL", 48), ("source_id", "Source ID", 24), ("folder", "Folder", 36),
    ("notes", "Notes", 40), ("updated", "Updated", 17),
    ("closes", "Closes", 11),            # closing date, YYYY-MM-DD (jobkit.closing)
    ("distinct_from", "Distinct from", 14),   # ids the user said are other postings despite the same text
    ("user_approved", "User approved", 14),   # screen checks the user waived for this job only: score, title
]
USER_APPROVABLE = ("score", "title")
KEYS = [c[0] for c in COLUMNS]
HEADER_TO_KEY = {c[1]: c[0] for c in COLUMNS}

STATUSES = ("backlog", "claimed", "ready", "submitting", "applied", "interviewing", "offer",
            "rejected", "withdrawn", "flagged", "parked", "skipped", "closed")
APPLIED_STATUSES = ("submitting", "applied", "interviewing", "offer", "rejected", "withdrawn")
REASON_CODES = ("seniority", "years", "domain", "function", "work_rights", "location", "language",
                "degree", "cap", "duplicate", "closed", "dealbreaker", "salary", "portal", "score",
                "missing_answer", "legal", "user_choice", "error", "other")
TRANSITIONS = {
    "backlog": {"claimed", "ready", "applied", "flagged", "parked", "skipped", "closed"},
    "claimed": {"backlog", "ready", "submitting", "flagged", "parked", "skipped", "closed"},
    "ready": {"backlog", "claimed", "submitting", "applied", "flagged", "skipped", "closed"},
    "submitting": {"applied", "flagged", "ready"},   # "ready" only when the click never happened
    "flagged": {"backlog", "claimed", "ready", "applied", "parked", "skipped", "closed", "withdrawn"},
    "parked": {"backlog", "skipped", "closed"},
    "applied": {"interviewing", "offer", "rejected", "withdrawn", "closed"},
    "interviewing": {"offer", "rejected", "withdrawn"},
    "offer": {"rejected", "withdrawn"},
    "rejected": {"interviewing"},
    "withdrawn": set(),
    "skipped": {"backlog"},
    "closed": {"backlog"},
}


def today() -> str:
    return dt.date.today().isoformat()


def now() -> str:
    return dt.datetime.now().strftime("%Y-%m-%d %H:%M")


def _openpyxl():
    try:
        import openpyxl
    except ImportError:
        raise EnvError("openpyxl is not installed. Run ./jk install")
    return openpyxl


class Editor:
    """Rows held in memory while the tracker lock is held."""

    def __init__(self, rows: list):
        self.rows = rows
        self.dirty = False

    def get(self, job_id: str) -> dict:
        for row in self.rows:
            if row["id"] == job_id:
                return row
        raise CheckFailed(f"no job with id {job_id}")

    def add(self, **fields) -> dict:
        unknown = set(fields) - set(KEYS)
        if unknown:
            raise ValueError(f"unknown tracker fields: {unknown}")
        number = max([int(r["id"][1:]) for r in self.rows if r["id"][1:].isdigit()] or [0]) + 1
        row = {key: "" for key in KEYS}
        row.update(fields)
        row.update(id=f"J{number:04d}", added=fields.get("added") or today(),
                   status=fields.get("status") or "backlog", updated=now())
        self.rows.append(row)
        self.dirty = True
        return row

    def update(self, job_id: str, **fields) -> dict:
        if "status" in fields:
            raise ValueError("use set_status to change status")
        if "id" in fields:
            raise ValueError("id cannot change")
        row = self.get(job_id)
        row.update(fields)
        row["updated"] = now()
        self.dirty = True
        return row

    def set_status(self, job_id: str, status: str, *, code: str = "", reason: str = "", force: bool = False) -> dict:
        if status not in STATUSES:
            raise CheckFailed(f"unknown status '{status}'")
        if code and code not in REASON_CODES:
            raise CheckFailed(f"unknown reason code '{code}'")
        row = self.get(job_id)
        current = row["status"]
        if status != current and not force and status not in TRANSITIONS.get(current, set()):
            raise CheckFailed(f"{job_id}: cannot go from {current} to {status}")
        row["status"] = status
        row["reason_code"], row["reason"] = code, reason
        if status == "applied" and not row["applied"]:
            row["applied"] = today()
        row["updated"] = now()
        self.dirty = True
        return row


class Tracker:
    def __init__(self, ws):
        self.ws = ws
        self.path = ws.tracker

    def create(self) -> bool:
        if self.path.exists():
            return False
        self._save([])
        return True

    def rows(self) -> list:
        if not self.path.exists():
            raise EnvError("tracker not found. Run ./jk init")
        book = _openpyxl().load_workbook(self.path, read_only=True, data_only=True)
        try:
            sheet = book[SHEET]
            values = sheet.iter_rows(values_only=True)
            header = [str(h) if h is not None else "" for h in next(values, [])]
            keys = [HEADER_TO_KEY.get(h, h) for h in header]
            rows = []
            for record in values:
                row = {key: "" for key in KEYS}
                for key, value in zip(keys, record):
                    if isinstance(value, (dt.date, dt.datetime)):
                        value = value.strftime("%Y-%m-%d")
                    row[key] = "" if value is None else value
                if row["id"]:
                    rows.append(row)
            return rows
        finally:
            book.close()

    def get(self, job_id: str) -> dict:
        return Editor(self.rows()).get(job_id)

    @contextmanager
    def edit(self):
        if (self.path.parent / f"~${self.path.name}").exists():
            raise EnvError("the tracker is open in Excel: close it first")
        with locked(self.path):
            editor = Editor(self.rows())
            yield editor
            if editor.dirty:
                from . import layout
                moved = layout.move(self.ws, layout.plan(self.ws, editor.rows))   # status or country changed
                try:
                    self._backup()
                    self._save(editor.rows)
                except Exception:
                    layout.undo(self.ws, moved)
                    raise

    def _backup(self, keep: int = 20) -> None:
        if not self.path.exists():
            return
        self.ws.backups.mkdir(parents=True, exist_ok=True)
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S-%f")
        shutil.copy2(self.path, self.ws.backups / f"tracker-{stamp}.xlsx")
        for old in sorted(self.ws.backups.glob("tracker-*.xlsx"))[:-keep]:
            old.unlink()

    def _save(self, rows: list) -> None:
        openpyxl = _openpyxl()
        from openpyxl.styles import Font

        if self.path.exists():
            book = openpyxl.load_workbook(self.path)
            if SHEET in book.sheetnames:
                del book[SHEET]
            sheet = book.create_sheet(SHEET, 0)
        else:
            book = openpyxl.Workbook()
            sheet = book.active
            sheet.title = SHEET
        # Columns a user added by hand are kept after the built-in ones.
        extra = [k for k in dict.fromkeys(k for row in rows for k in row) if k not in KEYS]
        headers = [c[1] for c in COLUMNS] + extra
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True)
        for index, row in enumerate(rows, start=2):
            for column, key in enumerate(KEYS + extra, start=1):
                value = row.get(key, "")
                cell = sheet.cell(row=index, column=column, value=None if value == "" else value)
                if isinstance(value, str) and value.startswith("="):
                    cell.data_type = "s"  # job ads must never become spreadsheet formulas
        for column, (_, _, width) in enumerate(COLUMNS, start=1):
            sheet.column_dimensions[openpyxl.utils.get_column_letter(column)].width = width
        sheet.freeze_panes = "D2"
        sheet.auto_filter.ref = sheet.dimensions
        self.path.parent.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix(".tmp.xlsx")
        book.save(temp)
        os.replace(temp, self.path)
