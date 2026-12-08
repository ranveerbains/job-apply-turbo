"""jk dashboard [--open]: write reports/dashboard.html from the tracker.

Self-contained (no scripts, no network). Every string from the tracker came
from a job ad on the internet, so all of it is escaped and only http(s) links
are kept.
"""

from __future__ import annotations

import datetime as dt
import html
import webbrowser
from string import Template
from urllib.parse import urlsplit

from ..cli import emit
from ..config import load_config
from ..paths import ASSETS
from ..tracker import APPLIED_STATUSES, STATUSES, Tracker

INTERVIEW_STATUSES = ("interviewing", "offer")


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def safe_link(url, label="link") -> str:
    url = str(url or "").strip()
    if urlsplit(url).scheme.lower() not in ("http", "https"):
        return ""
    return f'<a href="{esc(url)}" rel="noopener noreferrer">{esc(label)}</a>'


def _table(headers, rows) -> str:
    if not rows:
        return '<p class="muted">Nothing yet.</p>'
    head = "".join(f"<th>{esc(h)}</th>" for h in headers)
    body = "".join("<tr>" + "".join(f"<td>{cell}</td>" for cell in row) + "</tr>" for row in rows)
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _bars(pairs) -> str:
    top = max([n for _, n in pairs] or [1]) or 1
    return "".join(f'<div class="bar"><span class="label">{esc(label)}</span>'
                   f'<span class="fill" style="width:{int(320 * n / top)}px"></span>'
                   f'<span class="count">{int(n)}</span></div>' for label, n in pairs)


def _date(value):
    try:
        return dt.date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def _manual_links(manual) -> str:
    """config sources.manual: boards the user searches by hand. Escaped; only http(s) links."""
    items = []
    for board in manual or []:
        if not isinstance(board, dict):
            continue
        name = str(board.get("name") or board.get("url") or "").strip()
        link = safe_link(board.get("url"), name or "board")
        if link or name:
            items.append(f"<li>{link or esc(name)}</li>")
    if not items:
        return '<p class="muted">None listed (config sources.manual).</p>'
    return "<ul>" + "".join(items) + "</ul>"


def render(rows: list, today: dt.date | None = None, manual=None) -> str:
    today = today or dt.date.today()
    counts = {s: 0 for s in STATUSES}
    for row in rows:
        counts[row.get("status")] = counts.get(row.get("status"), 0) + 1
    applied = [r for r in rows if r.get("status") in APPLIED_STATUSES]
    tiles = [("Applied", len(applied)),
             ("In progress", sum(counts.get(s, 0) for s in ("backlog", "claimed", "ready", "submitting"))),
             ("Interviews", sum(1 for r in rows if r.get("status") in INTERVIEW_STATUSES or r.get("interview"))),
             ("Offers", counts.get("offer", 0)), ("Flagged", counts.get("flagged", 0))]
    tiles_html = "".join(f'<div class="tile"><div class="n">{n}</div><div class="l">{esc(l)}</div></div>'
                         for l, n in tiles)
    status_bars = _bars([(s, n) for s, n in counts.items() if n])

    monday = today - dt.timedelta(days=today.weekday())
    weeks = []
    for back in range(11, -1, -1):
        start = monday - dt.timedelta(weeks=back)
        n = sum(1 for r in applied if _date(r.get("applied")) and start <= _date(r.get("applied")) < start + dt.timedelta(days=7))
        weeks.append((start.strftime("%d %b"), n))

    sources = {}
    for row in rows:
        stats = sources.setdefault(str(row.get("source") or "unknown"), [0, 0, 0])
        stats[0] += 1
        stats[1] += row.get("status") in APPLIED_STATUSES
        stats[2] += row.get("status") in INTERVIEW_STATUSES or bool(row.get("interview"))
    source_rows = [[esc(name), str(found), str(app), str(intv)]
                   for name, (found, app, intv) in sorted(sources.items(), key=lambda kv: -kv[1][0])]

    recent = sorted(applied, key=lambda r: str(r.get("applied") or ""), reverse=True)[:50]
    applied_rows = [[esc(r.get("applied")), esc(r.get("company")), esc(r.get("role")), esc(r.get("location")),
                     esc(r.get("status")), esc(r.get("stage")), safe_link(r.get("apply_url"), "posting")]
                    for r in recent]
    backlog = sorted([r for r in rows if r.get("status") in ("backlog", "claimed", "ready")],
                     key=lambda r: -(float(r.get("score") or 0) if str(r.get("score") or "").replace(".", "").isdigit()
                                     else 0))[:30]
    backlog_rows = [[esc(r.get("id")), esc(r.get("score")), esc(r.get("company")), esc(r.get("role")),
                     esc(r.get("location")), esc(r.get("status")), safe_link(r.get("apply_url"), "posting")]
                    for r in backlog]

    template = Template((ASSETS / "dashboard.html").read_text(encoding="utf-8"))
    return template.safe_substitute(
        generated=esc(dt.datetime.now().strftime("%Y-%m-%d %H:%M")), total=len(rows), tiles=tiles_html,
        status_bars=status_bars, weekly_bars=_bars(weeks),
        sources_table=_table(["Source", "Found", "Applied", "Interviews"], source_rows),
        applied_table=_table(["Applied", "Company", "Role", "Location", "Status", "Stage", ""], applied_rows),
        backlog_table=_table(["ID", "Score", "Company", "Role", "Location", "Status", ""], backlog_rows),
        manual_links=_manual_links(manual))


def run(args, ws) -> int:
    rows = Tracker(ws).rows()
    manual = []
    if ws.config.exists():
        manual = load_config(ws, strict=False).get("sources.manual") or []
    ws.reports.mkdir(parents=True, exist_ok=True)
    path = ws.reports / "dashboard.html"
    path.write_text(render(rows, manual=manual), encoding="utf-8")
    if args.open:
        webbrowser.open(path.as_uri())
    emit(args, {"file": str(path), "jobs": len(rows)}, f"wrote {path}")
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("dashboard", parents=[common], help="write reports/dashboard.html")
    parser.add_argument("--open", action="store_true", help="open it in the default browser")
    parser.set_defaults(func=run)
