"""jk inbox: what the read-only inbox scan found, kept in state/inbox.json.

    inbox scanned [--date D]                      the scan ran (the first one starts tracking)
    inbox log [ID] --kind KIND [--date D] [--summary S] [--action A --due D --open] [--suspicious]
                                                  one job email (without ID: give --company)
    inbox check [--silent-days N] [--follow-up-days N] [--dry-run]

`log` with any kind but `other`, dated on or after the last submit start, proves the employer has
the application: a job flagged "submit unconfirmed" (or still `submitting`) becomes `applied`
(`rejected` for a rejection). An earlier email proves nothing. `check` lists applied jobs with
no email at all after `inbox.silent_days` (a submit that may have failed silently) and sets a
follow-up next action on applied jobs with no email for `inbox.follow_up_days`. Nothing is ever
sent: the follow-up is a task for the user.
"""

import datetime as dt
import json

from ..cli import emit
from ..config import load_config
from ..errors import CheckFailed, ConfigError, EXIT_OK
from ..jobfolder import folder_for
from ..locking import locked
from ..safety import unresolved_submit
from ..tracker import Tracker, today
from .record import _release, append_submission

KINDS = ("received", "assessment", "task", "interview", "offer", "rejection", "other")
UNCONFIRMED = "submit unconfirmed"
FOLLOW_UP = "Follow up: no reply in {days} days (you send it; Claude never does)"
SKIP_SOURCES = ("import", "practice")


def _path(ws):
    return ws.state / "inbox.json"


def load(ws) -> dict:
    path = _path(ws)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8")) or {}
        return data if isinstance(data, dict) else {"items": data}
    except json.JSONDecodeError:
        raise CheckFailed("state/inbox.json is damaged: fix or delete it, then scan again")


def _save(ws, data: dict) -> None:
    ws.state.mkdir(parents=True, exist_ok=True)
    _path(ws).write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _date(value, flag: str) -> str:
    if not value:
        return today()
    try:
        return dt.date.fromisoformat(str(value)[:10]).isoformat()
    except ValueError:
        raise ConfigError(f"{flag} must be YYYY-MM-DD (got {value!r})")


def _days_since(value: str, now: dt.date):
    try:
        return (now - dt.date.fromisoformat(str(value)[:10])).days
    except ValueError:
        return None


def _unconfirmed(ws, row: dict) -> bool:
    """A submit whose result nobody saw: still `submitting`, or flagged after a submit-start."""
    if row["status"] == "submitting":
        return True
    if row["status"] != "flagged":
        return False
    if UNCONFIRMED in str(row.get("reason") or "").lower():
        return True
    try:
        return unresolved_submit(folder_for(ws, row))
    except CheckFailed:
        return False


def _submit_started_on(ws, row: dict) -> str:
    """The date of the last 'Submit started' entry in submission.md, or ''."""
    try:
        record = folder_for(ws, row).submission
    except CheckFailed:
        return ""
    if not record.exists():
        return ""
    dates = [line.split()[3] for line in record.read_text(encoding="utf-8").splitlines()
             if line.startswith("## Submit started ") and len(line.split()) > 3]
    return dates[-1] if dates else ""


def _scanned(args, ws):
    when = _date(args.date, "--date")
    with locked(_path(ws)):
        data = load(ws)
        data["last_scan"] = when
        data.setdefault("tracking_since", when)
        _save(ws, data)
    return data, f"inbox scan recorded for {when}; receipts tracked since {data['tracking_since']}"


def _log(args, ws):
    if not args.kind:
        raise ConfigError(f"give --kind ({', '.join(KINDS)})")
    if not args.id and not args.company:
        raise ConfigError("give the job id, or --company for an email that matches no row")
    job_id, when = (args.id or "").upper(), _date(args.date, "--date")
    tracker = Tracker(ws)
    row = tracker.get(job_id) if job_id else {}
    item = {"date": when, "company": args.company or row.get("company") or "", "role": args.role or row.get("role") or "",
            "job": job_id, "kind": args.kind, "summary": args.summary or "", "action": args.action or "",
            "action_due": _date(args.due, "--due") if args.due else "", "open": bool(args.open),
            "suspicious": bool(args.suspicious)}
    same = ("date", "job", "company", "role", "kind")
    with locked(_path(ws)):
        data = load(ws)
        items = data.get("items") if isinstance(data.get("items"), list) else []
        old = next((i for i in items if all(i.get(k) == item[k] for k in same)), None)
        if old is not None:
            old.update(item)  # logged before: update it, do not count it twice
        else:
            items.insert(0, item)
        data["items"] = items
        job = {}
        if job_id and not args.suspicious:  # a suspicious email proves nothing about the application
            job = data.setdefault("jobs", {}).setdefault(job_id, {"receipt": "", "last_email": "", "kinds": {}})
            if old is None:
                job["kinds"][args.kind] = job["kinds"].get(args.kind, 0) + 1
            job["last_email"] = max(job.get("last_email") or "", when)
            if args.kind == "received" and not job.get("receipt"):
                job["receipt"] = when
        _save(ws, data)
    text = f"{job_id or item['company']}: {args.kind} email on {when} logged"
    cleared = False
    if job_id and not args.suspicious and args.kind != "other" and _unconfirmed(ws, row):
        started = _submit_started_on(ws, row)
        if started and when < started:
            # An email from before the click is about something else (an earlier application): it proves nothing.
            text += f"; dated before the submit started ({started}): proves nothing, '{UNCONFIRMED}' kept"
        else:
            # The employer has the application, so the click went through. Record it as submitted.
            started = started or when
            outcome = "rejected" if args.kind == "rejection" else "applied"
            append_submission(folder_for(ws, row), "Submitted (confirmed by email)",
                              [f"Confirmation: {args.kind} email dated {when}"])
            with tracker.edit() as editor:
                if not editor.get(job_id).get("applied"):
                    editor.update(job_id, applied=started)
                editor.set_status(job_id, "applied")
                if outcome == "rejected":
                    editor.set_status(job_id, "rejected")
            _release(ws, job_id, submitted=True)       # counts as submitted in the run, no longer unconfirmed
            cleared = True
            text += f"; '{UNCONFIRMED}' cleared: {job_id} is now {outcome} (submitted {started})"
    return {"id": job_id, "kind": args.kind, "date": when, "cleared_unconfirmed": cleared, "job": job}, text


def _check(args, ws):
    cfg = load_config(ws)
    silent_days = args.silent_days if args.silent_days is not None else cfg.get("inbox.silent_days")
    follow_days = args.follow_up_days if args.follow_up_days is not None else cfg.get("inbox.follow_up_days")
    for name, value in (("silent days", silent_days), ("follow-up days", follow_days)):
        if not isinstance(value, int) or value < 1:
            raise ConfigError(f"{name} must be a whole number of 1 or more")
    data = load(ws)
    since, jobs = data.get("tracking_since") or "", data.get("jobs") or {}
    scanning = bool(cfg.get("inbox.enabled")) and bool(since)
    now = dt.date.today()
    silent, unconfirmed, follow, set_ids = [], [], [], []
    rows = Tracker(ws).rows()
    for row in rows:
        if str(row.get("source") or "") in SKIP_SOURCES:
            continue
        job = jobs.get(row["id"]) or {}
        if _unconfirmed(ws, row):
            unconfirmed.append({"id": row["id"], "company": row["company"], "role": row["role"],
                                "status": row["status"]})
            continue
        if row["status"] != "applied":
            continue
        applied = str(row.get("applied") or "")[:10]
        age = _days_since(applied, now)
        if age is None:
            continue
        heard = {k: n for k, n in (job.get("kinds") or {}).items() if k != "other"}
        if scanning and applied >= since and not heard and age >= silent_days:
            silent.append({"id": row["id"], "company": row["company"], "role": row["role"], "applied": applied,
                           "days": age})
        last = max(applied, job.get("last_email") or "")
        quiet = _days_since(last, now)
        if quiet is not None and quiet >= follow_days and not str(row.get("next_action") or "").strip():
            follow.append({"id": row["id"], "company": row["company"], "role": row["role"], "quiet_days": quiet})
    if follow and not args.dry_run:
        with Tracker(ws).edit() as editor:
            for item in follow:
                if not str(editor.get(item["id"]).get("next_action") or "").strip():
                    editor.update(item["id"], next_action=FOLLOW_UP.format(days=item["quiet_days"]),
                                  action_due=now.isoformat())
                    set_ids.append(item["id"])
    lines = []
    if not scanning:
        lines.append("silent-failure check off: needs inbox.enabled and at least one scan (./jk inbox scanned)")
    lines.append(f"no email at all {silent_days}+ days after applying (the submit may have failed; check the "
                 f"portal's own list of applications or the spam folder): {len(silent)}")
    lines += [f"  {s['id']} {s['company']} | {s['role']}: applied {s['applied']}, {s['days']} days" for s in silent]
    lines.append(f"submits still unconfirmed (an emailed receipt clears them): {len(unconfirmed)}")
    lines += [f"  {u['id']} {u['company']} | {u['role']} ({u['status']})" for u in unconfirmed]
    verb = "would set" if args.dry_run else "set"
    lines.append(f"no reply for {follow_days}+ days, follow-up next action {verb}: {len(follow)}")
    lines += [f"  {f['id']} {f['company']} | {f['role']}: {f['quiet_days']} days quiet" for f in follow]
    return {"silent_days": silent_days, "follow_up_days": follow_days, "silent_check": scanning,
            "possible_silent_failures": silent, "unconfirmed": unconfirmed, "follow_ups": follow,
            "follow_ups_set": set_ids}, "\n".join(lines)


def run(args, ws) -> int:
    if not ws.exists():
        raise ConfigError(f"workspace {ws.path} not found. Run ./jk init")
    if args.action == "scanned":
        data, text = _scanned(args, ws)
    elif args.action == "log":
        data, text = _log(args, ws)
    else:
        data, text = _check(args, ws)
    emit(args, data, text)
    return EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("inbox", parents=[common],
                                   help="record what the read-only inbox scan found; list silent and quiet applications")
    parser.add_argument("action", choices=["scanned", "log", "check"])
    parser.add_argument("id", nargs="?", help="job id for log")
    parser.add_argument("--kind", choices=KINDS, help="with log: what the email was")
    parser.add_argument("--date", help="YYYY-MM-DD (default today): the email's date, or the scan's")
    parser.add_argument("--company", help="with log: the employer, for an email that matches no row")
    parser.add_argument("--role", help="with log: the role, if known")
    parser.add_argument("--summary", help="with log: one sentence in your own words, never email text")
    parser.add_argument("--action", help="with log: what the user has to do")
    parser.add_argument("--due", help="with log: YYYY-MM-DD the action is due")
    parser.add_argument("--open", action="store_true", help="with log: the user still has to act")
    parser.add_argument("--suspicious", action="store_true", help="with log: looks like a scam; never a receipt")
    parser.add_argument("--silent-days", type=int, help="override inbox.silent_days")
    parser.add_argument("--follow-up-days", type=int, help="override inbox.follow_up_days")
    parser.add_argument("--dry-run", action="store_true", help="with check: list follow-ups without setting them")
    parser.set_defaults(func=run)
