"""jk screen ID: duplicate, company cap, years, eligibility and portal checks.

Exit 0 ok, 1 blocked, 4 needs the user.
"""

from __future__ import annotations

from .. import runstate
from ..cli import emit
from ..config import load_config
from ..queueing import Context, screen
from ..tracker import Tracker

MARKS = {"ok": "ok   ", "note": "note ", "ask": "ASK  ", "block": "BLOCK"}


def run(args, ws) -> int:
    cfg = load_config(ws)
    rows = Tracker(ws).rows()
    row = next((r for r in rows if r["id"] == args.id.upper()), None)
    if row is None:
        from ..errors import CheckFailed
        raise CheckFailed(f"no job with id {args.id}")
    run_ = runstate.active(ws)
    result = screen(Context(ws, cfg, rows, run_), row, rows, run_, desk=args.desk)
    verdict = {0: "ok", 1: "blocked", 4: "needs you"}[result["result"]]
    lines = [f"{row['id']} {row['company']} | {row['role']}: {verdict}"]
    lines += [f"  {MARKS[c['level']]} {c['check']}" + (f": {c['detail']}" if c["detail"] else "") for c in result["checks"]]
    emit(args, result, "\n".join(lines))
    return result["result"]


def register(subparsers, common):
    parser = subparsers.add_parser("screen", parents=[common], help="may this job be worked on now?")
    parser.add_argument("id")
    parser.add_argument("--desk", choices=["away", "desk"], help="default: the active run's setting")
    parser.set_defaults(func=run)
