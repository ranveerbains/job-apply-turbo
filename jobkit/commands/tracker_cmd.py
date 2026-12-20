"""jk tracker: read and edit the tracker without opening Excel."""

from ..cli import emit
from ..errors import CheckFailed, EXIT_USAGE
from ..tracker import KEYS, STATUSES, REASON_CODES, Tracker


def _line(row: dict) -> str:
    return (f"{row['id']}  {row['status']:<12} {str(row['score']):>3}  {row['company']} | {row['role']}"
            f"{' | ' + row['location'] if row['location'] else ''}")


def run(args, ws) -> int:
    tracker = Tracker(ws)
    if args.action == "list":
        rows = tracker.rows()
        if args.status:
            wanted = set(args.status.split(","))
            rows = [r for r in rows if r["status"] in wanted]
        if args.limit:
            rows = rows[-args.limit:]
        emit(args, rows, "\n".join(_line(r) for r in rows) or "no matching jobs")
        return 0
    if args.action == "counts":
        counts = {}
        for row in tracker.rows():
            counts[row["status"]] = counts.get(row["status"], 0) + 1
        emit(args, counts, "\n".join(f"{k:<12} {v}" for k, v in sorted(counts.items())) or "tracker is empty")
        return 0
    if args.action == "arrange":
        from .. import layout
        if args.dry_run:
            moves = layout.plan(ws, tracker.rows())
            emit(args, [{"id": r["id"], "from": old, "to": new} for r, old, new in moves],
                 "\n".join(f"{r['id']}  {old} -> {new}" for r, old, new in moves) or "every folder is in place")
            return 0
        with tracker.edit() as editor:
            moves = layout.plan(ws, editor.rows)
            editor.dirty = bool(moves)      # saving the tracker moves the folders
        stuck = [r["id"] for r, old, new in moves if r["folder"] == old]
        emit(args, {"moved": len(moves) - len(stuck), "not_moved": stuck},
             f"moved {len(moves) - len(stuck)} folder(s) into applications/<status>/<country>/"
             + (f"; not moved (a folder of that name is already there): {', '.join(stuck)}" if stuck else ""))
        return 0
    if not args.id:
        print("a job id is required")
        return EXIT_USAGE
    if args.action == "show":
        row = tracker.get(args.id)
        emit(args, row, "\n".join(f"{k}: {v}" for k, v in row.items() if v != ""))
        return 0
    with tracker.edit() as editor:
        if args.action == "set":
            changes = {}
            for pair in args.values:
                key, sep, value = pair.partition("=")
                if not sep or key not in KEYS or key in ("id", "status"):
                    raise CheckFailed(f"cannot set '{pair}'")
                if key == "closes" and value.strip():
                    from ..closing import parse
                    value = parse(value, country=str(editor.get(args.id).get("country") or "")) or ""
                    if not value:
                        raise CheckFailed(f"closes: cannot read '{pair.partition('=')[2]}' as a date (YYYY-MM-DD)")
                elif key == "user_approved":
                    from ..tracker import USER_APPROVABLE
                    items = [v.strip().lower() for v in value.split(",") if v.strip()]
                    bad = [v for v in items if v not in USER_APPROVABLE]
                    if bad:
                        raise CheckFailed(f"user_approved takes {', '.join(USER_APPROVABLE)}, not {', '.join(bad)}")
                    value = ",".join(dict.fromkeys(items))
                elif key == "distinct_from":
                    value = ",".join(dict.fromkeys(v.strip().upper() for v in value.split(",") if v.strip()))
                changes[key] = value
            row = editor.update(args.id, **changes)
        else:  # status
            if not args.values:
                raise CheckFailed(f"give a status: {', '.join(STATUSES)}")
            # 'submitting' is entered only through the gate and left only through ./jk record, which
            # keeps submission.md honest about a click that may have happened.
            if "submitting" in (args.values[0], editor.get(args.id)["status"]):
                raise CheckFailed(f"use ./jk record {args.id} (submit-start, submitted, flagged, or ready "
                                  "--not-clicked) for a job that is or would be 'submitting'")
            row = editor.set_status(args.id, args.values[0], code=args.code or "", reason=args.reason or "",
                                    force=args.force)
    emit(args, row, _line(row))
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("tracker", parents=[common], help="list, show or edit jobs; arrange job folders by status and country")
    parser.add_argument("action", choices=["list", "counts", "show", "set", "status", "arrange"])
    parser.add_argument("id", nargs="?")
    parser.add_argument("values", nargs="*", help="field=value pairs for set, or the new status")
    parser.add_argument("--status", help="filter for list (comma separated)")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--code", choices=REASON_CODES)
    parser.add_argument("--reason")
    parser.add_argument("--force", action="store_true", help="allow an unusual status change")
    parser.add_argument("--dry-run", action="store_true", help="with arrange: list the moves, change nothing")
    parser.set_defaults(func=run)
