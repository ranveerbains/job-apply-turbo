"""jk recheck: close tracker rows whose postings are gone.

Only a definite "gone" (check_live returns False) closes a row; "cannot tell"
leaves it alone and is reported.
"""

from __future__ import annotations

import concurrent.futures as cf

from ..cli import emit
from ..tracker import Tracker


def run(args, ws) -> int:
    from ..pipeline import sources_module

    mod = sources_module()
    statuses = {s.strip() for s in args.status.split(",") if s.strip()}
    rows = [r for r in Tracker(ws).rows() if r["status"] in statuses and r.get("apply_url")]
    if args.limit:
        rows = rows[:args.limit]

    def check(row):
        try:
            return row, mod.check_live(row["apply_url"])
        except Exception:
            return row, None

    with cf.ThreadPoolExecutor(max(1, min(args.workers, 16))) as pool:
        results = list(pool.map(check, rows))
    gone = [row for row, live in results if live is False]
    unknown = [row for row, live in results if live is None]
    closed = []
    if gone:
        with Tracker(ws).edit() as editor:
            for row in gone:
                current = editor.get(row["id"])
                if current["status"] in statuses:   # it may have moved on while we checked
                    editor.set_status(row["id"], "closed", code="closed", reason="posting no longer live")
                    closed.append(row["id"])
    lines = [f"checked {len(results)}: {len(closed)} closed, {len(unknown)} could not tell, "
             f"{len(results) - len(gone) - len(unknown)} live"]
    lines += [f"  closed {r['id']} {r['company']} | {r['role']}" for r in gone if r["id"] in closed]
    lines += [f"  ?      {r['id']} {r['company']} | {r['role']}" for r in unknown]
    emit(args, {"checked": len(results), "closed": closed, "unknown": [r["id"] for r in unknown]}, "\n".join(lines))
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("recheck", parents=[common], help="close jobs whose postings are gone")
    parser.add_argument("--status", default="backlog,parked", help="statuses to check (comma separated)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--workers", type=int, default=6)
    parser.set_defaults(func=run)
