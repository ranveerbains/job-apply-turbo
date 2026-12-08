"""The current apply run: what the user agreed to at its start. The gate reads it."""

import datetime as dt
import json
import os
from contextlib import contextmanager

from .errors import CheckFailed
from .locking import locked

MAX_AGE_HOURS = 24


def _path(ws):
    return ws.state / "run.json"


def load(ws) -> dict | None:
    path = _path(ws)
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        raise CheckFailed("state/run.json is damaged: nothing is submitted until ./jk run start --replace")


def hold(ws):
    """The run.json lock without changing it, for a check and a tracker write that must happen together."""
    return locked(_path(ws))


def active(ws) -> dict | None:
    run = load(ws)
    if not run or run.get("ended_at"):
        return None
    age = dt.datetime.now() - dt.datetime.fromisoformat(run["started_at"])
    return run if age < dt.timedelta(hours=MAX_AGE_HOURS) else None


def used_ids(run: dict | None) -> set:
    """Jobs that count against the run's count: submitted ones, and submits whose result is unknown."""
    run = run or {}
    return set(run.get("submitted") or []) | set(run.get("unconfirmed") or [])


def is_practice_row(row: dict) -> bool:
    return str(row.get("source") or "") == "practice"


def _write(ws, run: dict) -> None:
    ws.state.mkdir(parents=True, exist_ok=True)
    temp = _path(ws).with_suffix(".tmp")
    temp.write_text(json.dumps(run, indent=2) + "\n", encoding="utf-8")
    os.replace(temp, _path(ws))          # a crash mid-write never leaves half a file


def start(ws, *, count: int, parallel: int, desk: str, submit_mode: str, practice: bool = False) -> dict:
    with locked(_path(ws)):
        started = dt.datetime.now().isoformat(timespec="seconds")
        run = {"id": started.replace(":", "").replace("-", ""), "started_at": started, "count": count,
               "parallel": parallel, "desk": desk, "submit_mode": submit_mode, "practice": practice,
               "submitted": [], "claims": {}, "ended_at": None}
        _write(ws, run)
        return run


@contextmanager
def edit(ws):
    with locked(_path(ws)):
        run = load(ws)
        if not run or run.get("ended_at"):
            raise CheckFailed("no active run. Start one with ./jk run start")
        yield run
        _write(ws, run)
