"""jk discover: turn web-search result links and job-alert leads into company job boards.

    ./jk discover --urls-file F      links from searches (any text; every http(s) link is read)
    ./jk discover --leads-file F     'Company | Role | Place' lines from job-alert emails
    ./jk discover --status           when each kind of discovery last ran

Only applicant tracking system hosts are ever called. Boards found are run through the
normal sweep filters (a sweep run of their own); a board with a matching job joins the
watchlist so later sweeps cover it. Exit 0 ok, 1 when every board checked failed, 2 usage.
"""

from __future__ import annotations

from pathlib import Path

from ..cli import emit
from ..config import load_config
from ..errors import EXIT_FAIL, EXIT_OK, ConfigError

MAX_FILE_BYTES = 2_000_000
SHOW = 12


def _read(path: str) -> str:
    file = Path(path).expanduser()
    if not file.is_file():
        raise ConfigError(f"file not found: {path}")
    if file.stat().st_size > MAX_FILE_BYTES:
        raise ConfigError(f"{path} is larger than {MAX_FILE_BYTES // 1_000_000} MB")
    return file.read_text(encoding="utf-8", errors="replace")


def _hosts(urls: list) -> str:
    from urllib.parse import urlsplit
    counts = {}
    for url in urls:
        host = (urlsplit(url).hostname or "?").lower()
        counts[host] = counts.get(host, 0) + 1
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
    return ", ".join(f"{h} ({n})" if n > 1 else h for h, n in ranked[:SHOW]) + \
        (f" and {len(ranked) - SHOW} more" if len(ranked) > SHOW else "")


def _text(report: dict) -> str:
    from .sweep import _text as sweep_text
    boards = report["boards"]
    lines = [f"discover ({report['via']}): {report['links']} links, {len(report['leads'])} leads; "
             f"{len(boards)} new boards checked, {len(report['known'])} already in your sweeps, "
             f"{len(report['unrecognised'])} other links not fetched, {len(report['blocked'])} on sites that bar automated reading"]
    if report["over_cap"]:
        lines.append(f"  {report['over_cap']} more boards over --max-boards were not checked; run again with the rest")
    for b in boards:
        state = "watched" if b["watched"] else ("failed: " + b["error"][:60] if not b["ok"] else "not watched")
        lines.append(f"  {b['key']}  {b['company'] or '?'}  fetched {b['fetched']}, matching {b['matching']}  -> {state}")
    for lead in report["leads"]:
        where = f" ({lead['place']})" if lead.get("place") else ""
        lines.append(f"  lead: {lead['company']} | {lead['role']}{where}: {lead['status']}"
                     + (f" [{lead['board']}]" if lead.get("board") else ""))
    if report["unrecognised"]:
        lines.append("other links (not fetched): " + _hosts(report["unrecognised"]))
        lines.append("  employer careers pages among them: put 'Company | Role | Place' lines in a leads file, "
                     "or ./jk probe <careers page URL>")
    if report["blocked"]:
        lines.append("sites that bar automated reading (open them yourself): " + _hosts(report["blocked"]))
    if report.get("sweep"):
        lines.append("")
        lines.append(sweep_text(report["sweep"], False))
    elif not boards:
        lines.append("no new boards to check")
    return "\n".join(lines)


def _status(ws, args) -> int:
    from ..pipeline import load_discover_state
    state = load_discover_state(ws)
    lines = [f"{via}: last {e.get('last', '?')}, {e.get('links', 0)} links, {e.get('leads', 0)} leads, "
             f"{e.get('boards_checked', 0)} boards checked, {e.get('boards_watched', 0)} watched"
             + (f", run {e['run']}" if e.get("run") else "") for via, e in sorted(state.items())]
    emit(args, state, "\n".join(lines) or "discover has not run yet")
    return EXIT_OK


def run(args, ws) -> int:
    from ..pipeline import run_discovery
    from ..sources.discover import parse_leads, urls_in

    if not ws.exists():
        raise ConfigError(f"workspace {ws.path} not found. Run ./jk init")
    if args.status:
        return _status(ws, args)
    if not args.urls_file and not args.leads_file:
        raise ConfigError("give --urls-file, --leads-file or --status")
    urls = urls_in(_read(args.urls_file)) if args.urls_file else []
    leads = parse_leads(_read(args.leads_file)) if args.leads_file else []
    cfg = load_config(ws)
    report = run_discovery(ws, cfg, urls=urls, leads=leads, via=args.via, depth=args.depth, days=args.days,
                           workers=args.workers, max_boards=args.max_boards)
    emit(args, {k: v for k, v in report.items() if k != "sweep"} | (
        {"sweep": {k: report["sweep"][k] for k in ("run", "counts", "dropped", "folder")}} if report.get("sweep") else {}),
        _text(report))
    checked = report["boards"]
    if checked and not any(b["ok"] for b in checked):
        return EXIT_FAIL
    return EXIT_OK


def register(subparsers, common):
    from ..pipeline import DISCOVER_MAX_BOARDS, DISCOVER_VIAS
    parser = subparsers.add_parser("discover", parents=[common],
                                   help="company job boards from search-result links and job-alert leads")
    parser.add_argument("--urls-file", help="text holding links from web searches, one or many per line")
    parser.add_argument("--leads-file", help="'Company | Role | Place' lines, e.g. from job-alert emails")
    parser.add_argument("--via", choices=DISCOVER_VIAS, default="search", help="where the links or leads came from")
    parser.add_argument("--depth", choices=["quick", "standard", "deep"], default="standard")
    parser.add_argument("--days", type=int, help="look back this many days on the boards found")
    parser.add_argument("--workers", type=int, default=8)
    parser.add_argument("--max-boards", type=int, default=DISCOVER_MAX_BOARDS)
    parser.add_argument("--status", action="store_true", help="when discovery last ran, by kind")
    parser.set_defaults(func=run)
