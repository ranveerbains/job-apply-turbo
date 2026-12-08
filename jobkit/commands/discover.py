"""jk discover: turn web-search result links and job-alert leads into company job boards.

    ./jk discover --urls-file F      links from searches (any text; every http(s) link is read)
    ./jk discover --leads-file F     'Company | Role | Place' lines from job-alert emails
    ./jk discover --portfolio URL    employers named on a public investor-portfolio job page (repeatable)
    ./jk discover --portfolio-pages  every page in sources.portfolio_pages
    ./jk discover --names-file F     employer names, one per line (copied from a page that needs a browser)
    ./jk discover --status           when each kind of discovery last ran

Only applicant tracking system hosts are ever called, apart from a portfolio page itself (read once,
after its robots.txt, see jobkit/sources/portfolio.py). Boards found are run through the
normal sweep filters (a sweep run of their own); a board with a matching job joins the
watchlist so later sweeps cover it. Exit 0 ok, 1 when every board checked failed, 2 usage.
"""

from pathlib import Path

from ..cli import emit
from ..config import load_config
from ..errors import EXIT_FAIL, EXIT_OK, ConfigError

MAX_FILE_BYTES = 2_000_000
SHOW = 12
MAX_NAMES = 30            # employer names probed per call; the rest wait for the next call
REPROBE_DAYS = 30         # a name probed this recently is not probed again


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
    lines = []
    folio = report.get("portfolio")
    if folio:
        for page in folio["pages"]:
            lines.append(f"portfolio page {page['url']}: " + (f"{page['names']} employer names, {page['links']} ATS links"
                                                            if page["ok"] else f"not read: {page['error']}"))
        lines.append(f"  {folio['names']} names: probing {folio['probing']}, {folio['skipped']['watched']} already "
                     f"watched, {folio['skipped']['recent']} probed in the last {REPROBE_DAYS} days"
                     + (f", {folio['later']} left for the next call" if folio["later"] else ""))
    lines += [f"discover ({report['via']}): {report['links']} links, {len(report['leads'])} leads; "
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


def _portfolio_path(ws):
    return ws.state / "portfolio.json"


def _portfolio_state(ws) -> dict:
    import json
    path = _portfolio_path(ws)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8")) or {}
    except json.JSONDecodeError:
        return {}


def _portfolio_leads(args, ws, cfg) -> tuple:
    """(leads, ATS links, page report) from portfolio pages and a names file, newest names first."""
    import datetime as dt
    from .. import sources
    from ..errors import SourceError
    from ..pipeline import read_watchlist
    from ..sources import portfolio
    from ..text import company_key, same_company

    pages = list(args.portfolio or [])
    if args.portfolio_pages:
        pages += [str(p.get("url")) for p in cfg.get("sources.portfolio_pages") or [] if p.get("url")]
    names, links, report = [], [], []
    for url in dict.fromkeys(pages):
        try:
            page = portfolio.read_page(url, blocked=sources.blocked_site)
        except SourceError as exc:
            report.append({"url": url, "ok": False, "names": 0, "links": 0, "error": str(exc)})
            continue
        names += page["names"]
        links += page["links"]
        report.append({"url": url, "ok": True, "names": len(page["names"]), "links": len(page["links"]),
                       "robots": page["robots"], "error": ""})
    if args.names_file:
        names += portfolio.names_from_text(_read(args.names_file))
    state = _portfolio_state(ws)
    probed = state.get("probed") or {}
    today = dt.date.today()
    watched = [w.get("company", "") for w in read_watchlist(ws)]
    fresh, skipped, seen = [], {"watched": 0, "recent": 0}, set()
    for name in names:
        key = company_key(name)
        if not key or key in seen:
            continue
        seen.add(key)
        if any(same_company(name, w) for w in watched):
            skipped["watched"] += 1
            continue
        when = probed.get(key)
        if when and (today - dt.date.fromisoformat(when)).days < REPROBE_DAYS:
            skipped["recent"] += 1
            continue
        fresh.append(name)
    later = fresh[args.max_names:]
    fresh = fresh[:args.max_names]
    leads = [{"company": n, "role": "", "place": ""} for n in fresh]
    return leads, list(dict.fromkeys(links)), {"pages": report, "names": len(seen), "probing": len(fresh),
                                               "later": len(later), "skipped": skipped}


def _save_probed(ws, leads: list, pages: list) -> None:
    import datetime as dt
    import json
    from ..locking import locked
    from ..text import company_key
    ws.state.mkdir(parents=True, exist_ok=True)
    with locked(_portfolio_path(ws)):
        state = _portfolio_state(ws)
        probed = state.setdefault("probed", {})
        for lead in leads:
            probed[company_key(lead["company"])] = dt.date.today().isoformat()
        for page in pages:
            state.setdefault("pages", {})[page["url"]] = {k: v for k, v in page.items() if k != "url"} | {
                "last": dt.datetime.now().isoformat(timespec="seconds")}
        _portfolio_path(ws).write_text(json.dumps(state, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def run(args, ws) -> int:
    from ..pipeline import run_discovery
    from ..sources.discover import parse_leads, urls_in

    if not ws.exists():
        raise ConfigError(f"workspace {ws.path} not found. Run ./jk init")
    if args.status:
        return _status(ws, args)
    portfolio = bool(args.portfolio or args.portfolio_pages or args.names_file)
    if not args.urls_file and not args.leads_file and not portfolio:
        raise ConfigError("give --urls-file, --leads-file, --portfolio, --portfolio-pages, --names-file or --status")
    if args.max_names < 1:
        raise ConfigError("--max-names must be 1 or more")
    urls = urls_in(_read(args.urls_file)) if args.urls_file else []
    leads = parse_leads(_read(args.leads_file)) if args.leads_file else []
    cfg = load_config(ws)
    pages = None
    via = args.via
    if portfolio:
        extra, links, pages = _portfolio_leads(args, ws, cfg)
        leads, urls, via = leads + extra, urls + links, "portfolio"
        if args.portfolio_pages and not cfg.get("sources.portfolio_pages"):
            pages["pages"].append({"url": "(config)", "ok": False, "names": 0, "links": 0,
                                   "error": "sources.portfolio_pages is empty"})
    report = run_discovery(ws, cfg, urls=urls, leads=leads, via=via, depth=args.depth, days=args.days,
                           workers=args.workers, max_boards=args.max_boards)
    if pages is not None:
        _save_probed(ws, [lead for lead in leads if not lead.get("role")], pages["pages"])
        report["portfolio"] = pages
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
    parser.add_argument("--portfolio", action="append", metavar="URL",
                        help="a public investor-portfolio job page (read once, after its robots.txt); repeatable")
    parser.add_argument("--portfolio-pages", action="store_true", help="every page in sources.portfolio_pages")
    parser.add_argument("--names-file", help="employer names, one per line, to look up on the ATS APIs")
    parser.add_argument("--max-names", type=int, default=MAX_NAMES,
                        help="employer names probed per call; the rest wait for the next call")
    parser.set_defaults(func=run)
