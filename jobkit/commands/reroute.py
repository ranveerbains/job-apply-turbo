"""jk reroute: before a job waits for the desk because its portal needs an account, look for the
same posting where anyone can apply as a guest.

    ./jk reroute ID [ID ...]     these jobs
    ./jk reroute --all           every backlog, flagged or parked job on a portal that needs an account
    --dry-run                    report what would change, change nothing

The apply link is switched only on a clear match (see jobkit/reroute.py). A switched job keeps its
folder and documents; a parked one, or one flagged for its portal, goes back to the backlog.
Exit 0 always; the report says what changed.
"""

from ..cli import emit
from ..errors import ConfigError, EXIT_OK
from ..jobfolder import folder_for
from ..reroute import decide, eligible, find_routes
from ..portals import load_rules, lookup
from ..safety import unresolved_submit
from ..text import urls_match
from ..tracker import Tracker, today

MAX_ALL = 40          # jobs checked by one --all call; run it again for the rest


def _switch(ws, row: dict, route, folder) -> list:
    """Point the job at the route: tracker row, jd.md front matter, stale form questions. Returns notes."""
    notes = []
    old = str(row.get("apply_url") or "")
    with Tracker(ws).edit() as editor:
        current = editor.get(row["id"])
        note = f"{today()} apply link moved from {old} (needs an account) to {route.url} ({route.evidence})"
        editor.update(row["id"], apply_url=route.url,
                      notes=(str(current.get("notes") or "") + " | " if current.get("notes") else "") + note)
        if current["status"] == "parked" or (current["status"] == "flagged" and current.get("reason_code") == "portal"):
            editor.set_status(row["id"], "backlog")
            notes.append(f"{current['status']} -> backlog")
        elif current["status"] == "flagged":
            notes.append(f"still flagged: {current.get('reason') or current.get('reason_code')}")
    meta, description = folder.read_jd()
    if meta:
        meta["apply_url"] = route.url
        folder.write_jd(meta, description)
    saved = folder.read_json(folder.form_questions, default={}) or {}
    if saved and urls_match(str(saved.get("url") or ""), old):
        folder.form_questions.unlink()
        notes.append("old form_questions.json removed: run ./jk questions " + row["id"])
    return notes


def run(args, ws) -> int:
    if not ws.exists():
        raise ConfigError(f"workspace {ws.path} not found. Run ./jk init")
    if not args.ids and not args.all:
        raise ConfigError("give job ids or --all")
    rules = load_rules(ws)
    rows = Tracker(ws).rows()
    if args.all:
        targets = [r for r in rows if eligible(r, rules)]
    else:
        wanted = {i.upper() for i in args.ids}
        targets = [r for r in rows if r["id"] in wanted]
        missing = wanted - {r["id"] for r in targets}
        if missing:
            raise ConfigError(f"no such job: {', '.join(sorted(missing))}")
    over = max(0, len(targets) - MAX_ALL) if args.all else 0
    targets = targets[:MAX_ALL] if args.all else targets
    results, lines = [], []
    for row in targets:
        entry = {"id": row["id"], "company": row["company"], "role": row["role"], "from": row.get("apply_url", ""),
                 "switched": False, "to": "", "why": "", "possible": [], "checked": []}
        results.append(entry)
        rule = lookup(str(row.get("apply_url") or ""), rules)
        if not eligible(row, rules):
            entry["why"] = (f"status {row['status']}" if row.get("status") not in ("backlog", "flagged", "parked")
                            else f"portal {rule.get('match') or 'unknown'} needs no account")
        else:
            try:
                folder = folder_for(ws, row)
                meta, description = folder.read_jd()
            except Exception:
                folder, meta, description = None, {}, ""
            if folder is not None and unresolved_submit(folder):
                entry["why"] = "a submit was started on the current link; never moved"
            else:
                found = find_routes(row, description, meta, rules)
                entry["possible"], entry["checked"] = found["possible"], found["checked"]
                route, why = decide(found)
                entry["why"] = why
                if route:
                    entry.update(to=route.url, evidence=route.evidence, title=route.title, location=route.location)
                    if not args.dry_run and folder is not None:
                        entry["notes"] = _switch(ws, row, route, folder)
                        entry["switched"] = True
                    elif folder is None:
                        entry["why"] = "no job folder; not switched"
        if entry["to"]:
            verb = "switched" if entry["switched"] else ("would switch" if args.dry_run else "not switched")
            lines.append(f"{row['id']} {row['company']} | {row['role']}: {verb} to {entry['to']}"
                         f" ({entry.get('evidence', '')})" + (f"; {entry['why']}" if entry["why"] else ""))
            lines += [f"    {n}" for n in entry.get("notes") or []]
        else:
            lines.append(f"{row['id']} {row['company']} | {row['role']}: {entry['why']}")
        lines += [f"    possible, not used: {p}" for p in entry["possible"][:5]]
    if over:
        lines.append(f"{over} more jobs not checked this time; run ./jk reroute --all again")
    switched = [e["id"] for e in results if e["switched"]]
    lines.append(f"switched {len(switched)} of {len(results)}" + (" (dry run)" if args.dry_run else ""))
    emit(args, {"results": results, "switched": switched, "not_checked": over}, "\n".join(lines))
    return EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("reroute", parents=[common],
                                   help="find a sign-in-free route to jobs whose portal needs an account")
    parser.add_argument("ids", nargs="*", metavar="ID")
    parser.add_argument("--all", action="store_true", help="every backlog, flagged or parked job on an account portal")
    parser.add_argument("--dry-run", action="store_true", help="report only, change nothing")
    parser.set_defaults(func=run)
