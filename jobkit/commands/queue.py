"""jk queue: the ranked backlog with portal status, lane keys and closing dates."""

from .. import closing
from ..cli import emit
from ..config import load_config
from ..queueing import GROUP_LABELS, Context, rank, only_track
from ..tracker import Tracker


def _public(entry: dict, position: int | None = None) -> dict:
    row = entry["row"]
    out = {"id": row["id"], "company": row["company"], "role": row["role"], "location": row["location"],
           "status": row["status"], "years": entry["years"], "group": GROUP_LABELS[entry["group"]],
           "score": entry["score"], "track_index": entry["track_index"], "posted": entry["posted"],
           "portal": entry["portal"].get("status"), "portal_match": entry["portal"].get("match", ""),
           "account": entry["portal"].get("account", ""), "playbook": entry["portal"].get("playbook", ""),
           "session_minutes": entry["portal"].get("session_minutes"),
           "lane_keys": entry["lane_keys"], "apply_url": row.get("apply_url", ""),
           "closes": entry["closes"], "days_left": entry["days_left"], "closing_soon": closing.soon(entry["closes"])}
    if position is not None:
        out["rank"] = position
    if entry.get("hidden"):
        out["hidden"] = entry["hidden"]
    return out


def run(args, ws) -> int:
    cfg = load_config(ws)
    rows = Tracker(ws).rows()
    ctx = Context(ws, cfg, rows)
    shown, hidden = rank(ctx, rows, desk=args.desk)
    if args.track:
        shown, hidden = only_track(ctx, shown, args.track), []
    if args.closing:
        shown, hidden = [e for e in shown if closing.soon(e["closes"])], []
    if args.top:
        shown = shown[:args.top]
    items = [_public(e, i) for i, e in enumerate(shown, start=1)]
    lines = []
    soon = [i for i in items if i["closing_soon"]]
    if soon and not args.closing:
        lines.append(f"closing within {closing.SOON_DAYS} days ({len(soon)}): "
                     + ", ".join(f"{i['id']} {i['closes']}" for i in soon) + "\n")
    for item in items:
        score = "-" if item["score"] is None else item["score"]
        years = "?" if item["years"] is None else item["years"]
        closes = f" | closes {item['closes']}" if item["closes"] else ""
        lines.append(f"{item['rank']:>3}. {item['id']}  {score:>3}  {item['company']} | {item['role']} | "
                     f"{item['location'] or '?'} | {years} yrs | {item['portal']} | {' '.join(item['lane_keys'])}"
                     + closes)
    if hidden:
        lines.append(f"\nnot queued ({len(hidden)}):")
        lines += [f"  {e['row']['id']} {e['row']['company']} | {e['row']['role']}: {e['hidden']}" for e in hidden]
    empty = f"nothing in the queue closes within {closing.SOON_DAYS} days" if args.closing else "the backlog is empty"
    emit(args, {"queue": items, "hidden": [_public(e) for e in hidden]}, "\n".join(lines) or empty)
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("queue", parents=[common], help="ranked backlog")
    parser.add_argument("--desk", choices=["away", "desk"], help="away hides portals that need you at the desk")
    parser.add_argument("--top", type=int)
    parser.add_argument("--track", help="only jobs on this track id")
    parser.add_argument("--closing", action="store_true", help=f"only jobs closing within {closing.SOON_DAYS} days")
    parser.set_defaults(func=run)
