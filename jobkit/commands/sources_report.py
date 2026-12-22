"""jk sources: source health (state/sources.json) and what each source led to (tracker)."""

from ..cli import emit
from ..errors import EnvError
from ..tracker import APPLIED_STATUSES, Tracker

QUEUED = ("backlog", "claimed", "ready", "flagged", "parked")
INTERVIEWED = ("interviewing", "offer")


def _source_of(row: dict, keys) -> str:
    sid = str(row.get("source_id") or "")
    for key in keys:
        if sid.startswith(key + ":") or sid == key:
            return key
    parts = sid.split(":")
    if len(parts) >= 3:
        return f"{parts[0]}:{parts[1]}"
    return str(row.get("source") or "unknown")


def yields(rows, keys) -> dict:
    out = {}
    for row in rows:
        key = _source_of(row, keys)
        entry = out.setdefault(key, {"rows": 0, "queued": 0, "applied": 0, "interviews": 0})
        entry["rows"] += 1
        status = row.get("status")
        if status in QUEUED:
            entry["queued"] += 1
        if status in APPLIED_STATUSES:
            entry["applied"] += 1
        if status in INTERVIEWED or str(row.get("interview") or "").strip():
            entry["interviews"] += 1
    return out


def _suggested(args, ws) -> int:
    from ..config import load_config
    from ..suggested import for_config

    found = for_config(load_config(ws, strict=False))
    lines = ["Suggested job sites for your industries and places (nothing is used until you add it):"]
    for s in found:
        entry = ", ".join(f'{k}: "{v}"' for k, v in s["entry"].items())
        lines += [f"  {s['name']} ({s['kind']}): {s['why']}", f"    terms: {s['terms']}",
                  f"    add to {s['config_key']}: {{{entry}}}"]
    emit(args, found, "\n".join(lines) if found else "no suggested sites match your industries and places")
    return 0


def run(args, ws) -> int:
    from ..pipeline import load_health

    if args.suggested:
        return _suggested(args, ws)

    health = load_health(ws)
    try:
        rows = Tracker(ws).rows()
    except EnvError:
        rows = []
    # longest keys first, so "api:x" style keys and board keys match exactly
    keys = sorted(health, key=len, reverse=True)
    made = yields(rows, keys)
    table = []
    for key in sorted(set(health) | set(made)):
        h, y = health.get(key, {}), made.get(key, {"rows": 0, "queued": 0, "applied": 0, "interviews": 0})
        state = ("retired" if h.get("retired") else "failing" if h.get("consecutive_failures") else
                 "ok" if h.get("last_success") else "no sweeps" if not h else "never worked")
        table.append({"source": key, "state": state, "last_success": h.get("last_success", ""),
                      "last_count": h.get("last_count", ""), "found_total": h.get("total_found", 0),
                      "consecutive_failures": h.get("consecutive_failures", 0), "last_error": h.get("last_error", ""),
                      "retired_reason": h.get("retired_reason", ""), **y})
    table.sort(key=lambda r: (-r["interviews"], -r["applied"], -r["queued"], r["source"]))
    if args.failing:
        table = [r for r in table if r["state"] in ("failing", "retired", "never worked")]
    lines = [f"{'source':<38} {'state':<12} {'last ok':<11} {'found':>6} {'queued':>6} {'applied':>7} {'interv':>6}"]
    for r in table:
        lines.append(f"{r['source'][:38]:<38} {r['state']:<12} {str(r['last_success'])[:10]:<11} {r['found_total']:>6} "
                     f"{r['queued']:>6} {r['applied']:>7} {r['interviews']:>6}")
        if r["state"] == "retired":
            lines.append(f"    retired: {r['retired_reason']}")
        elif r["state"] == "failing":
            lines.append(f"    {r['consecutive_failures']} failures in a row: {r['last_error'][:90]}")
    emit(args, table, "\n".join(lines) if table else "no sources yet. Run ./jk sweep")
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("sources", parents=[common], help="source health and yield")
    parser.add_argument("--failing", action="store_true", help="only sources that fail or were retired")
    parser.add_argument("--suggested", action="store_true",
                        help="job sites from packs/suggested_sources.yaml that fit your industries and places")
    parser.set_defaults(func=run)
