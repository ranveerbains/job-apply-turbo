"""jk dashboard [--open]: write reports/dashboard.html from the tracker (and the inbox scan, if on).

One self-contained file that works offline and loads nothing. The tracker rows
go into the page as JSON in a non-executing data block; a single inline script
draws the page from it with text nodes only. A Content-Security-Policy pins
that script by its hash and allows nothing else, so a job title written as
HTML or script is shown as text and can never run: every string in the
tracker and the inbox came from the internet. Only http(s) links are kept.
"""

import base64
import datetime as dt
import hashlib
import html
import json
import re
import webbrowser
from string import Template
from urllib.parse import urlsplit

from ..cli import emit
from ..config import load_config
from ..errors import CheckFailed
from ..jobfolder import folder_for
from ..paths import ASSETS
from ..tracker import APPLIED_STATUSES, Tracker

QUEUED = ("backlog", "claimed", "ready")
SET_ASIDE = ("parked", "skipped", "closed")
ENDED = ("rejected", "withdrawn") + SET_ASIDE
DONE_WORDS = ("done", "complete", "completed", "submitted", "passed", "failed")
INBOX_KINDS = ("received", "assessment", "task", "interview", "offer", "rejection", "other")
TEXT_LIMIT = 600
CSP = ("default-src 'none'; script-src '{hash}'; style-src 'unsafe-inline'; img-src data:; "
       "base-uri 'none'; form-action 'none'")


def esc(value) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def safe_url(url) -> str:
    url = str(url or "").strip()
    return url if urlsplit(url).scheme.lower() in ("http", "https") else ""


def _text(value, limit: int = TEXT_LIMIT) -> str:
    text = " ".join(str("" if value is None else value).split())
    return text[:limit]


def _iso(value) -> str:
    text = str(value or "").strip()[:10]
    try:
        return dt.date.fromisoformat(text).isoformat()
    except ValueError:
        return ""


def _score(value):
    try:
        return round(float(value), 1)
    except (TypeError, ValueError):
        return None


def role_key(company, role) -> str:
    """Same company and role, ignoring case, spaces and punctuation, in any script."""
    return re.sub(r"[\W_]+", "", f"{company}\u0001{role}".casefold())


def _company_key(company) -> str:
    return re.sub(r"[\W_]+", "", str(company or "").casefold())


def _assessment(value) -> str:
    text = str(value or "").strip().lower()
    if not text:
        return ""
    return "done" if text in DONE_WORDS else "pending"


def task_kind(row: dict) -> str:
    """What the row needs from the user now: interview, assessment, offer, action, waiting, blocked or ''."""
    status, stage = row["status"], row["stage"].lower()
    if status in ENDED:
        return ""
    if status == "flagged":
        return "blocked"
    if status == "offer":
        return "offer"
    if "wait" in stage:  # waiting, awaiting response
        return "waiting"
    if status == "interviewing" or "interview" in stage:
        return "interview"
    if row["assess"] == "pending" or re.search(r"assess|test", stage):
        return "assessment"
    if row["next"] or row["due"] or "action" in stage:
        return "action"
    return ""


def _track_names(config) -> tuple:
    tracks = (config.get("tracks") or []) if config else []
    names = {str(t.get("id")): str(t.get("name") or t.get("id")) for t in tracks if isinstance(t, dict)}
    titles = [(str(title).casefold(), names[str(t.get("id"))]) for t in tracks if isinstance(t, dict)
              for title in t.get("titles") or [] if str(title).strip()]
    titles.sort(key=lambda pair: -len(pair[0]))
    return names, titles


def _track_of(ws, row, names, titles) -> str:
    if not names:
        return ""
    if ws is not None and row.get("folder"):
        try:
            path = folder_for(ws, row).path / "score.json"
            track = str(json.loads(path.read_text(encoding="utf-8")).get("track") or "")
            if track in names:
                return names[track]
        except (CheckFailed, OSError, ValueError, AttributeError):
            pass
    role = str(row.get("role") or "").casefold()
    for title, name in titles:
        if title in role:
            return name
    return "Other"


def prepare_rows(rows: list, ws=None, config=None) -> list:
    """Tracker rows -> the fields the page shows. Assessments and interviews count once per unique role."""
    names, titles = _track_names(config)
    out, seen_assess, seen_interview = [], set(), set()
    for row in rows:
        status = str(row.get("status") or "").strip().lower() or "unknown"
        item = {
            "id": _text(row.get("id"), 20), "company": _text(row.get("company"), 120),
            "role": _text(row.get("role"), 200), "location": _text(row.get("location"), 120),
            "country": _text(row.get("country"), 40), "status": status,
            "stage": _text(row.get("stage"), 80), "score": _score(row.get("score")),
            "source": _text(row.get("source"), 60) or "unknown", "added": _iso(row.get("added")),
            "applied": _iso(row.get("applied")), "next": _text(row.get("next_action"), 300),
            "due": _iso(row.get("action_due")), "closes": _iso(row.get("closes")), "reason": _text(row.get("reason"), 300),
            "link": safe_url(row.get("apply_url")), "track": _track_of(ws, row, names, titles),
            "assess": _assessment(row.get("assessment")),
            "intv": bool(str(row.get("interview") or "").strip()) or status in ("interviewing", "offer"),
        }
        item["kind"] = task_kind(item)  # before the de-duplication: a second test is still a to-do
        key = role_key(item["company"], item["role"])
        if item["assess"]:
            if key in seen_assess:
                item["assess"] = ""  # the same role counted already: two tests are one assessment
            seen_assess.add(key)
        if item["intv"]:
            if key in seen_interview:
                item["intv"] = False  # two rounds, or a duplicate row, are one interview process
            seen_interview.add(key)
        out.append(item)
    return out


def load_inbox(ws, rows: list) -> dict | None:
    """state/inbox.json items, matched to tracker rows. None when the inbox scan is off."""
    path = ws.state / "inbox.json"
    data = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            data = {}
    if isinstance(data, list):
        data = {"items": data}
    if not isinstance(data, dict):
        data = {}
    by_id = {r["id"]: r for r in rows}
    by_role = {}
    for r in rows:
        by_role.setdefault(role_key(r["company"], r["role"]), r)  # the first row of a role, as in the counts
    by_company = {}
    for r in rows:
        by_company.setdefault(_company_key(r["company"]), []).append(r)
    items = []
    raw_items = data.get("items")
    for raw in raw_items if isinstance(raw_items, list) else []:
        if not isinstance(raw, dict):
            continue
        item = {"date": _iso(raw.get("date")), "company": _text(raw.get("company"), 120),
                "role": _text(raw.get("role"), 200), "job": _text(raw.get("job"), 20),
                "kind": str(raw.get("kind") or "").strip().lower(), "summary": _text(raw.get("summary")),
                "action": _text(raw.get("action"), 300), "action_due": _iso(raw.get("action_due")),
                "open": bool(raw.get("open")), "suspicious": bool(raw.get("suspicious"))}
        if item["kind"] not in INBOX_KINDS:
            item["kind"] = "other"
        match = by_id.get(item["job"]) or by_role.get(role_key(item["company"], item["role"]))
        same = by_company.get(_company_key(item["company"]), []) if _company_key(item["company"]) else []
        if not match:
            sent = [r for r in same if r["status"] in APPLIED_STATUSES]
            match = same[0] if len(same) == 1 else sent[0] if len(sent) == 1 else None
        if match:
            item["job"] = match["id"]
            item["company"] = item["company"] or match["company"]
            item["role"] = item["role"] or match["role"]
        else:
            item["job"] = ""
        item["untracked"] = not match and not same and item["kind"] != "other"
        items.append(item)
    items.sort(key=lambda i: i["date"], reverse=True)
    return {"last_scan": _iso(data.get("last_scan")), "items": items}


def summary(rows: list, inbox: dict | None, today: dt.date) -> dict:
    """The counts the dashboard shows, for `--json` and the /track summary."""
    def n(test):
        return sum(1 for r in rows if test(r))

    todo = [r for r in rows if r["kind"] in ("interview", "assessment", "offer", "action")]
    due = [(dt.date.fromisoformat(r["due"]) - today).days for r in todo if r["due"]]
    week_ago = (today - dt.timedelta(days=6)).isoformat()
    out = {
        "jobs": len(rows),
        "sent": n(lambda r: r["status"] in APPLIED_STATUSES),
        "sent_past_7_days": n(lambda r: r["status"] in APPLIED_STATUSES and week_ago <= r["applied"] <= today.isoformat()),
        "waiting": n(lambda r: r["status"] == "applied" and r["kind"] in ("", "waiting")),
        "assessments": {"roles": n(lambda r: r["assess"]), "done": n(lambda r: r["assess"] == "done"),
                        "pending": n(lambda r: r["assess"] == "pending")},
        "interviews": {"roles": n(lambda r: r["intv"]), "active": n(lambda r: r["status"] == "interviewing")},
        "offers": n(lambda r: r["status"] == "offer"),
        "rejected": n(lambda r: r["status"] == "rejected"),
        "to_do": {"total": len(todo), "overdue": sum(1 for d in due if d < 0),
                  "next_7_days": sum(1 for d in due if 0 <= d <= 7), "no_date": len(todo) - len(due)},
        "queued": n(lambda r: r["status"] in QUEUED),
        "blocked": n(lambda r: r["status"] == "flagged"),
        "set_aside": n(lambda r: r["status"] in SET_ASIDE),
    }
    if inbox is not None:
        items = inbox["items"]
        out["inbox"] = {"items": len(items), "open": sum(i["open"] for i in items),
                        "suspicious": sum(i["suspicious"] for i in items),
                        "not_in_tracker": sum(i["untracked"] for i in items), "last_scan": inbox["last_scan"]}
    return out


def _manual(manual) -> list:
    out = []
    for board in manual or []:
        if isinstance(board, dict):
            name = _text(board.get("name") or board.get("url"), 120)
            url = safe_url(board.get("url"))
            if name or url:
                out.append({"name": name or url, "url": url})
    return out


def _fallback(rows: list, counts: dict) -> str:
    """Plain summary for viewers that do not run scripts (file previews). Every value escaped."""
    tiles = [("Applications sent", counts["sent"]), ("Waiting to hear", counts["waiting"]),
             ("Assessments (unique roles)", counts["assessments"]["roles"]),
             ("Interviews (unique roles)", counts["interviews"]["roles"]), ("Offers", counts["offers"]),
             ("To do", counts["to_do"]["total"]), ("Blocked on you", counts["blocked"]), ("Queued", counts["queued"])]
    tiles_html = "".join(f'<div class="kpi"><b>{int(n)}</b><span>{esc(label)}</span></div>' for label, n in tiles)
    todo = sorted((r for r in rows if r["kind"] in ("interview", "assessment", "offer", "action")),
                  key=lambda r: r["due"] or "9999")
    items = "".join(f"<li>{esc(r['due'] or 'no date')}: <b>{esc(r['company'])}</b>, {esc(r['role'])}. "
                    f"{esc(r['next'] or r['stage'] or r['status'])}</li>" for r in todo[:15])
    return (f'<div class="fallback"><p class="hint">Scripts are off in this viewer, so this is the short version. '
            f'Open the file in a browser for the full dashboard.</p><div class="kpis">{tiles_html}</div>'
            f'<h2>To do</h2>{f"<ul>{items}</ul>" if items else "<p class=hint>Nothing to do right now.</p>"}</div>')


def _json_for_html(data) -> str:
    """JSON that cannot close its <script> block or open a comment: <, > and & become \\u escapes."""
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    for char, code in (("<", "\\u003c"), (">", "\\u003e"), ("&", "\\u0026"),
                       (" ", "\\u2028"), (" ", "\\u2029")):
        text = text.replace(char, code)
    return text


def render(rows: list, today: dt.date | None = None, manual=None, *, ws=None, config=None,
           inbox: dict | None = None, prepared: bool = False) -> str:
    today = today or dt.date.today()
    items = rows if prepared else prepare_rows(rows, ws, config)
    script = (ASSETS / "dashboard.js").read_text(encoding="utf-8")
    digest = base64.b64encode(hashlib.sha256(script.encode("utf-8")).digest()).decode("ascii")
    tracks = list(_track_names(config)[0].values())
    data = {"generated": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "built_on": today.isoformat(),
            "rows": items, "inbox": inbox, "manual": _manual(manual),
            "tracks": tracks + ["Other"] if tracks else []}
    template = Template((ASSETS / "dashboard.html").read_text(encoding="utf-8"))
    # the policy is constant text plus a base64 hash, so it needs no escaping
    return template.substitute(csp=CSP.format(hash=f"sha256-{digest}"), data=_json_for_html(data),
                               script=script, fallback=_fallback(items, summary(items, inbox, today)))


def run(args, ws) -> int:
    raw = Tracker(ws).rows()
    config = load_config(ws, strict=False) if ws.config.exists() else None
    manual = (config.get("sources.manual") or []) if config else []
    rows = prepare_rows(raw, ws, config)
    inbox = load_inbox(ws, rows) if config and config.get("inbox.enabled") else None
    today = dt.date.today()
    ws.reports.mkdir(parents=True, exist_ok=True)
    path = ws.reports / "dashboard.html"
    path.write_text(render(rows, today, manual, config=config, inbox=inbox, prepared=True), encoding="utf-8")
    if args.open:
        webbrowser.open(path.as_uri())
    counts = summary(rows, inbox, today)
    text = (f"wrote {path}\n{counts['sent']} sent ({counts['sent_past_7_days']} in the past 7 days), "
            f"{counts['waiting']} waiting, {counts['assessments']['roles']} assessments and "
            f"{counts['interviews']['roles']} interviews (unique roles), {counts['to_do']['total']} to do "
            f"({counts['to_do']['overdue']} overdue), {counts['blocked']} blocked")
    emit(args, {"file": str(path), "jobs": len(rows), "summary": counts}, text)
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("dashboard", parents=[common], help="write reports/dashboard.html")
    parser.add_argument("--open", action="store_true", help="open it in the default browser")
    parser.set_defaults(func=run)
