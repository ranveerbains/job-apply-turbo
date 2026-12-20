"""Where a job's folder lives inside workspace/applications.

documents.folder_layout:
  by_status_country (default)  applications/<pending|done|closed|skipped>/<Country>/<J0123_Company_Role>
  flat                         applications/<J0123_Company_Role>

A folder moves when its job's status or country changes. Only the tracker editor moves folders, so the
tracker's Folder column and the disk always agree. The folder's own name never changes.
"""

import shutil
from pathlib import Path

LAYOUTS = ("by_status_country", "flat")
BUCKETS = {"applied": "done", "interviewing": "done", "offer": "done", "rejected": "done", "withdrawn": "done",
           "closed": "closed", "skipped": "skipped"}          # every other status is "pending"
SHORT_NAMES = {"GB": "UK", "US": "USA", "AE": "UAE"}


def bucket(status: str) -> str:
    return BUCKETS.get(str(status or ""), "pending")


def country_dir(row: dict) -> str:
    code = str(row.get("country") or "").upper()
    if code in SHORT_NAMES:
        return SHORT_NAMES[code]
    if code:
        from .sources._util import _COUNTRIES
        for entry in _COUNTRIES.split("|"):
            entry_code, names = entry.split(":")
            if entry_code == code:
                return "".join(word.capitalize() for word in names.split(",")[0].split())
        return code
    return "Remote" if "remote" in str(row.get("location") or "").lower() else "Unknown"


def layout_of(ws) -> str:
    try:
        from .config import load_config
        value = load_config(ws, strict=False).get("documents.folder_layout") or LAYOUTS[0]
    except Exception:      # no config yet (init, tests): the default layout
        value = LAYOUTS[0]
    return value if value in LAYOUTS else LAYOUTS[0]


def target(ws, row: dict, layout: str) -> str:
    """The folder path, relative to the workspace, this row should have."""
    name = Path(str(row["folder"])).name
    if layout == "flat":
        return str(Path("applications") / name)
    return str(Path("applications") / bucket(row.get("status")) / country_dir(row) / name)


def plan(ws, rows, layout: str | None = None) -> list:
    """[(row, old, new)] for every row whose folder exists and is not where it belongs."""
    layout = layout or layout_of(ws)
    moves = []
    root = ws.applications.resolve()
    for row in rows:
        old = str(row.get("folder") or "")
        if not old:
            continue
        source = (ws.path / old).resolve()
        if root not in source.parents or not source.is_dir():
            continue
        new = target(ws, row, layout)
        if Path(new) != Path(old):
            moves.append((row, old, new))
    return moves


def move(ws, moves) -> list:
    """Move the folders and update each row's folder. Returns the moves done, for undo()."""
    done = []
    try:
        for row, old, new in moves:
            destination = ws.path / new
            if destination.exists():
                continue     # never merge into or overwrite another folder
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(ws.path / old), str(destination))
            row["folder"] = new
            done.append((row, old, new))
    except Exception:
        undo(ws, done)
        raise
    _prune(ws)
    return done


def undo(ws, done) -> None:
    for row, old, new in reversed(done):
        if (ws.path / new).is_dir() and not (ws.path / old).exists():
            (ws.path / old).parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(ws.path / new), str(ws.path / old))
            row["folder"] = old
    _prune(ws)


def _prune(ws) -> None:
    """Remove empty bucket and country folders left behind by a move."""
    for name in ("pending", "done", "closed", "skipped"):
        bucket_dir = ws.applications / name
        if not bucket_dir.is_dir():
            continue
        for country in bucket_dir.iterdir():
            if country.is_dir() and not any(country.iterdir()):
                country.rmdir()
        if not any(bucket_dir.iterdir()):
            bucket_dir.rmdir()
