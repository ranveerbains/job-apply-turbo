"""jk sweep: fetch every source, dedupe, filter and prescore. Writes state/sweeps/<run>/."""

from ..cli import emit
from ..config import load_config
from ..errors import EXIT_FAIL, EXIT_OK
from ..filters import REASONS


def _text(data: dict, explain: bool) -> str:
    counts = data["counts"]
    failed = {k: v for k, v in data["sources"].items() if not v.get("ok")}
    lines = [f"sweep {data['run']} ({data['depth']}): {counts['sources_ok']} of {counts['sources']} sources ok, "
             f"{counts['fetched']} postings fetched, {counts['candidates']} candidates"]
    if data["dropped"]:
        lines.append("dropped: " + ", ".join(f"{k} {v}" for k, v in sorted(data["dropped"].items(), key=lambda x: -x[1])))
    if failed:
        lines.append("failed: " + "; ".join(f"{k} ({v.get('error', '')[:80]})" for k, v in list(failed.items())[:15])
                     + (f" and {len(failed) - 15} more" if len(failed) > 15 else ""))
    for key, reason in data.get("retired", {}).items():
        lines.append(f"retired: {key} ({reason}). Fix it in config or the watchlist, or re-run with --only {key}")
    if data.get("watchlist_added"):
        lines.append("watchlist: added " + ", ".join(f"{e['company'] or '?'} ({e['ats']}:{e['slug']})"
                                                     for e in data["watchlist_added"]))
    for warning in data.get("warnings") or []:
        lines.append(f"warning: {warning}")
    if explain:
        ex = data["explain"]
        lines.append("\nkept (best first):")
        lines += [f"  + {line}" for line in ex["kept"]] or ["  (none)"]
        for reason, count in sorted(data["dropped"].items(), key=lambda x: -x[1]):
            lines.append(f"\ndropped {count}: {reason}: {REASONS.get(reason, reason)}")
            lines += [f"  - {line}" for line in ex["dropped"].get(reason, [])]
        lines.append("\nTo calibrate: add missed titles to tracks[].titles, words to seniority_exclude or "
                     "exclude_titles, places to targets.locations, then sweep again with --days.")
    lines += _coverage_lines(data.get("coverage") or {})
    lines.append(f"wrote {data['folder']}/candidates.md")
    return "\n".join(lines)


def _coverage_lines(cover: dict) -> list:
    """Where to look next. Free sources not yet switched on and missing keys are always shown;
    the rest only when results are thin."""
    lines = []
    for name in cover.get("keys_missing") or []:
        lines.append(f"key missing: sources.apis.{name} is on but its key is not in workspace/secrets.env")
    if cover.get("suggest_keyless_apis"):
        lines.append("suggest: job APIs for your fields and places that need no key: "
                     + ", ".join(cover["suggest_keyless_apis"]) + " (set sources.apis.<name>: true)")
    for feed in cover.get("suggest_rss") or []:
        company = f", company: {feed['company']}" if feed.get("company") else ""
        lines.append(f"suggest: add to sources.rss: {{name: {feed['name']}, url: \"{feed['url']}\"{company}}}")
    agents = cover.get("for_agents") or []
    own = [b for b in agents if b.get("own")]
    if own:
        lines.append("your boards for researcher agents (/find-jobs step 3, standard and deep): "
                     + "; ".join(b["name"] + (" (browser)" if b.get("browser") else "") for b in own[:15])
                     + (f" and {len(own) - 15} more" if len(own) > 15 else ""))
    if cover.get("manual"):
        names = [m["name"] for m in cover["manual"]]
        lines.append(f"not searched, links only (sources.manual, {len(names)}): " + "; ".join(names[:10])
                     + (f" and {len(names) - 10} more" if len(names) > 10 else "")
                     + ". To have agents search one, move it to sources.agent_boards")
    if not cover.get("thin"):
        return lines
    if not cover.get("scripted_sources"):
        lines.append("\ncoverage: no company board or job API in your config covers your fields and places.")
    else:
        lines.append("\ncoverage: thin. The scripted sources found few jobs for your fields and places.")
    if cover.get("suggest_apis"):
        lines.append("  free API keys that cover your countries: " + ", ".join(cover["suggest_apis"])
                     + " (setup's sources stage explains how; you paste keys into workspace/secrets.env yourself)")
    packs = [b for b in agents if not b.get("own")]
    if packs:
        lines.append("  boards for researcher agents (/find-jobs step 3): "
                     + "; ".join(f"{b['name']} ({b['country']})" for b in packs[:10]))
    lines.append("  employers: ./jk probe \"<Employer>\" --add puts an employer's own board in every later sweep")
    return lines


def run(args, ws) -> int:
    from ..pipeline import run_sweep

    cfg = load_config(ws)
    only = [o for o in (args.only or "").split(",") if o.strip()] or None
    data = run_sweep(ws, cfg, depth=args.depth, days=args.days, workers=args.workers, only=only)
    emit(args, data, _text(data, args.explain))
    counts = data["counts"]
    if counts["sources"] and counts["sources_ok"] == 0:
        return EXIT_FAIL                      # every source failed
    if not counts["sources"] and data.get("retired"):
        return EXIT_FAIL                      # every source is retired
    return EXIT_OK                            # includes "nothing scripted covers you": see the coverage lines


def register(subparsers, common):
    parser = subparsers.add_parser("sweep", parents=[common], help="find new jobs from every configured source")
    parser.add_argument("--depth", choices=["quick", "standard", "deep"], default="standard",
                        help="quick: boards and APIs, last 3 days; deep: wider window, 180-day backfill")
    parser.add_argument("--days", type=int, help="look back this many days for every source")
    parser.add_argument("--explain", action="store_true", help="show kept and dropped examples per reason")
    parser.add_argument("--workers", type=int, default=8, help="sources fetched at once")
    parser.add_argument("--only", help="comma separated source keys, e.g. greenhouse:acme,api:adzuna")
    parser.set_defaults(func=run)
