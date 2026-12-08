"""jk probe: find a company's job board from its name, careers page or a job link.

`--add` appends the best board for each input to state/watchlist.csv.
Exit 0 when every input found a board, 4 when one did not (the user can give a link).
"""

from __future__ import annotations

from ..cli import emit
from ..errors import ConfigError, EXIT_HUMAN
from ..pipeline import append_watchlist
from ..sources import probe
from ..tracker import today


def add_to_watchlist(ws, candidates) -> list:
    """Append boards not already listed; returns the ones added."""
    if not ws.exists():
        raise ConfigError(f"workspace {ws.path} not found. Run ./jk init")
    entries = [{"company": c.company, "ats": c.ats, "slug": c.slug,
                "added": today(), "via": "probe"} for c in candidates]
    added = {(e["ats"], e["slug"]) for e in append_watchlist(ws, entries)}
    return [c for c in candidates if (c.ats, c.slug) in added]


def run(args, ws) -> int:
    results, missing, best = {}, [], []
    for value in args.targets:
        found = probe(value)
        results[value] = [c.__dict__ for c in found]
        if found:
            best.append(found[0])
        else:
            missing.append(value)
    added = add_to_watchlist(ws, best) if args.add and best else []
    lines = []
    for value, found in results.items():
        if not found:
            lines.append(f"{value}: no job board found. Give a careers page or job link instead.")
            continue
        lines.append(f"{value}:")
        for c in found:
            lines.append(f"  {c['ats']}:{c['slug']}  {c['company']}  ({c['jobs_count']} open)  {c['url']}")
            lines.append("      where: " + ("; ".join(c.get("locations") or []) or "no locations given"))
            lines.append("      e.g.:  " + (" | ".join(c.get("samples") or []) or "no open jobs"))
    if any(found for found in results.values()):
        lines.append("Check each board is the company you meant: a board whose places and titles look wrong "
                     "is a different firm with the same name.")
    if args.add:
        lines.append(f"added to watchlist: {', '.join(f'{c.ats}:{c.slug}' for c in added) or 'nothing new'}")
    emit(args, {"results": results, "missing": missing,
                "added": [f"{c.ats}:{c.slug}" for c in added]}, "\n".join(lines))
    return EXIT_HUMAN if missing else 0


def register(subparsers, common):
    parser = subparsers.add_parser("probe", parents=[common],
                                   help="find company job boards (Greenhouse, Lever, Ashby, Workday ...)")
    parser.add_argument("targets", nargs="+", metavar="NAME|URL", help="company name, careers page or job link")
    parser.add_argument("--add", action="store_true", help="append the best board for each to state/watchlist.csv")
    parser.set_defaults(func=run)
