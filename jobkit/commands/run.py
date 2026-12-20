"""jk run: the apply run.

    run start --count N [--parallel P] [--desk away|desk]
    run status
    run next [--n K]      claim the next K jobs: no two claims share a company or a serial portal
    run release ID        back to the backlog, only if it is still claimed
    run end               release every open claim and close the run
    run pause --until T   a usage limit stopped work: note every lane's state and how long to wait (once per run)
    run resume            after the wait: flag any submit whose result is unknown, list the tabs to re-check

Claims are made while both state/run.json and the tracker are locked, so two
agents asking at once never get the same job, company or portal lane.
"""

import datetime as dt

from .. import runstate
from ..cli import emit
from ..config import MAX_PARALLEL, load_config
from ..errors import CheckFailed, ConfigError, EXIT_FAIL
from ..jobfolder import folder_for
from ..portals import load_rules, lookup
from ..queueing import Context, rank, screen, only_track
from ..safety import unresolved_submit
from ..tracker import Tracker
from .inbox import UNCONFIRMED

MAX_PAUSE_HOURS = 12          # a reset further away than this ends the run instead
PAUSE_MARGIN_SECONDS = 60     # wait a little past the stated reset

ACTIVE = ("claimed", "submitting")   # statuses that occupy a working lane


def _split_claims(claims: dict, rows: list) -> tuple:
    """(ids still being worked on, ids prepared and waiting for the user)."""
    status = {r["id"]: r["status"] for r in rows}
    active = [i for i in claims if status.get(i) in ACTIVE]
    waiting = [i for i in claims if status.get(i) == "ready"]
    return active, waiting


def _remaining(run: dict, active: list, waiting: list) -> int:
    done = len(runstate.used_ids(run))       # an unconfirmed submit may have gone through: it counts
    if run.get("submit_mode") != "auto":   # in ask/never a prepared job is a finished one
        done += len(waiting)
    return max(0, int(run["count"]) - done - len(active))


def _now() -> str:
    return dt.datetime.now().isoformat(timespec="seconds")


def _start(args, ws, cfg):
    count = args.count if args.count is not None else cfg.get("run.default_count")
    parallel = args.parallel if args.parallel is not None else cfg.get("run.parallel")
    if not isinstance(count, int) or count < 1:
        raise ConfigError("--count must be a whole number of 1 or more")
    if not isinstance(parallel, int) or not 1 <= parallel <= MAX_PARALLEL:
        raise ConfigError(f"--parallel must be a whole number from 1 to {MAX_PARALLEL}")
    current = runstate.active(ws)
    if current and not args.replace:
        raise CheckFailed(f"run {current['id']} is still active ({len(current.get('claims') or {})} claims). "
                          "End it with ./jk run end, or pass --replace")
    if current:
        _end(ws)
    mode = cfg.get("run.submit")
    no_browser = cfg.get("run.browser") == "none"
    if no_browser:
        mode = "never"          # nothing can be submitted, so a prepared (ready) job is a finished one
    run = runstate.start(ws, count=count, parallel=parallel, desk=args.desk, submit_mode=mode,
                         practice=bool(args.practice))
    text = (f"run {run['id']} started: up to {count} applications, {parallel} at a time, desk={args.desk}, "
            f"submit={run['submit_mode']}")
    if args.practice:
        text += "\npractice run: only practice jobs (./jk practice seed) are claimed; real jobs are never touched."
    if no_browser:
        text += "\nrun.browser is none: prepare documents only, record each job ready; the user applies."
    elif run["submit_mode"] == "never":
        text += "\nrun.submit is never: prepare documents, fill forms, record each job ready; the user submits."
    return run, text


def _status(ws):
    run = runstate.load(ws)
    if not run:
        return {"active": False}, "no run yet. Start one with ./jk run start --count N"
    live = runstate.active(ws) is not None
    claims = run.get("claims") or {}
    active, waiting = _split_claims(claims, Tracker(ws).rows())
    remaining = _remaining(run, active, waiting)
    pause = open_pause(run)
    data = dict(run, active=live, remaining=remaining, working=active, waiting=waiting, paused=bool(pause))
    text = (f"run {run['id']} {'active' if live else 'ended or expired'}: {len(run.get('submitted') or [])} of "
            f"{run['count']} submitted"
            + (f" (+{len(run.get('unconfirmed') or [])} unconfirmed, counted)" if run.get("unconfirmed") else "")
            + f", {len(active)} in progress, {len(waiting)} waiting for you, {remaining} left; "
            f"parallel {run['parallel']}, "
            f"desk={run['desk']}, submit={run['submit_mode']}")
    if pause:
        text += f"\npaused since {pause.get('at')} ({pause.get('reason')}) until {pause.get('until')}: ./jk run resume"
    for job_id, claim in claims.items():
        text += f"\n  {job_id} claimed {claim.get('at', '')} lanes {' '.join(claim.get('lane_keys') or [])}"
    return data, text


def _next(args, ws, cfg):
    if not runstate.active(ws):
        raise CheckFailed("no active run. Start one with ./jk run start --count N")
    pause = open_pause(runstate.load(ws))
    if pause:
        return ({"claimed": [], "passed": [], "reason": "paused"},
                f"nothing claimed: the run is paused until {pause.get('until')}. Run ./jk run resume after the wait")
    claimed, passed = [], []
    with runstate.edit(ws) as run:
        claims = run.setdefault("claims", {})
        with Tracker(ws).edit() as editor:
            rows = editor.rows
            active, waiting = _split_claims(claims, rows)
            by_count = _remaining(run, active, waiting)
            by_lanes = int(run["parallel"]) - len(active)
            want = min(args.n, by_count, by_lanes)
            if want <= 0:
                reason = "the run's count is used up" if by_count <= 0 else "every lane is busy"
                return {"claimed": [], "passed": [], "reason": reason}, f"nothing claimed: {reason}"
            # Jobs already prepared for the user are picked up again only when they can act on them.
            retry_ready = run.get("desk") == "desk" and run.get("submit_mode") != "never"
            statuses = ("backlog", "ready") if retry_ready else ("backlog",)
            ctx = Context(ws, cfg, rows, run)
            # A practice run works only on practice jobs, and a real run never on them.
            pool = [r for r in rows if runstate.is_practice_row(r) == bool(run.get("practice"))]
            shown, hidden = rank(ctx, pool, desk=run.get("desk"), statuses=statuses)
            shown = only_track(ctx, shown, args.track)      # --track: claim only this kind of job
            # A waiting job frees its login portal but still holds its company.
            busy = {k for i, c in claims.items() for k in c.get("lane_keys") or []
                    if i in active or (i in waiting and k.startswith("company:"))}
            for entry in shown:
                if len(claimed) >= want:
                    break
                row = entry["row"]
                keys = entry["lane_keys"]
                if busy & set(keys):
                    passed.append({"id": row["id"], "why": "lane busy: " + ", ".join(sorted(busy & set(keys)))})
                    continue
                result = screen(ctx, row, rows, run, desk=run.get("desk"))
                if result["result"] != 0:
                    why = "; ".join(f"{c['check']}: {c['detail']}" for c in result["checks"] if c["level"] in ("block", "ask"))
                    passed.append({"id": row["id"], "why": ("needs you: " if result["result"] == 4 else "blocked: ") + why})
                    continue
                editor.set_status(row["id"], "claimed")
                claims[row["id"]] = {"lane_keys": keys, "at": _now()}
                busy |= set(keys)
                claimed.append({"id": row["id"], "company": row["company"], "role": row["role"],
                                "folder": row.get("folder", ""), "apply_url": row.get("apply_url", ""),
                                "portal": entry["portal"].get("status"), "playbook": entry["portal"].get("playbook", ""),
                                "session_minutes": entry["portal"].get("session_minutes"), "lane_keys": keys,
                                "closes": entry["closes"]})
            passed += [{"id": e["row"]["id"], "why": e["hidden"]} for e in hidden]
    lines = [f"claimed {len(claimed)}:"] + [f"  {c['id']} {c['company']} | {c['role']} ({c['portal']}) {c['folder']}"
                                           + (f" closes {c['closes']}" if c["closes"] else "") for c in claimed]
    if passed:
        lines.append(f"passed over {len(passed)}:")
        lines += [f"  {p['id']}: {p['why']}" for p in passed[:20]]
    return {"claimed": claimed, "passed": passed}, "\n".join(lines)


def open_pause(run) -> dict | None:
    """The pause the run is in, or None."""
    pauses = (run or {}).get("pauses") or []
    return pauses[-1] if pauses and not pauses[-1].get("resumed_at") else None


def _parse_until(value: str, now: dt.datetime) -> dt.datetime:
    """A reset time: ISO date-time, or HH:MM (today, or tomorrow when that time has passed)."""
    value = (value or "").strip()
    try:
        if len(value) <= 5 and ":" in value:
            hour, minute = (int(x) for x in value.split(":"))
            when = now.replace(hour=hour, minute=minute, second=0, microsecond=0)
            return when if when > now else when + dt.timedelta(days=1)
        when = dt.datetime.fromisoformat(value)
    except ValueError:
        raise ConfigError(f"--until must be HH:MM or YYYY-MM-DDTHH:MM (got {value!r})")
    if when.tzinfo:
        when = when.astimezone().replace(tzinfo=None)
    return when


def _lanes(ws, run: dict, rows: list) -> list:
    """Every claimed job with its status, portal and what is on disk, for the pause note."""
    rules = load_rules(ws)
    by_id = {r["id"]: r for r in rows}
    lanes = []
    for job_id in (run.get("claims") or {}):
        row = by_id.get(job_id)
        if not row:
            continue
        rule = lookup(str(row.get("apply_url") or ""), rules)
        filled = unknown = False
        try:
            folder = folder_for(ws, row)
            filled, unknown = folder.form_dump.exists(), unresolved_submit(folder)
        except CheckFailed:
            pass
        lanes.append({"id": job_id, "company": row.get("company"), "role": row.get("role"), "status": row["status"],
                      "portal": rule.get("match") or "unknown", "needs_sign_in": rule.get("account") == "required",
                      "session_minutes": rule.get("session_minutes"), "form_filled": filled,
                      "submit_unknown": row["status"] == "submitting" or unknown})
    return lanes


def _pause(args, ws):
    now = dt.datetime.now().replace(microsecond=0)
    if not args.until:
        raise ConfigError("give --until with the reset time the limit message stated (HH:MM or YYYY-MM-DDTHH:MM)")
    until = _parse_until(args.until, now)
    with runstate.edit(ws) as run:
        if runstate.active(ws) is None:
            raise CheckFailed("the run has expired. End it with ./jk run end and report")
        pauses = run.setdefault("pauses", [])
        waited = any(p.get("resumed_at") for p in pauses)
        lanes = _lanes(ws, run, Tracker(ws).rows())
        entry = {"at": now.isoformat(), "until": until.isoformat(), "reason": args.reason or "usage limit",
                 "lanes": lanes, "wait": not waited}
        if open_pause(run):
            pauses[-1] = dict(entry, wait=open_pause(run).get("wait", True))
        else:
            pauses.append(entry)
        entry = pauses[-1]
        started = dt.datetime.fromisoformat(run["started_at"])
    seconds = max(0, int((until - now).total_seconds())) + PAUSE_MARGIN_SECONDS
    expires = started + dt.timedelta(hours=runstate.MAX_AGE_HOURS)
    lines = [f"paused at {entry['at']}: {entry['reason']}; reset {entry['until']}"]
    for lane in lanes:
        lines.append(f"  {lane['id']} {lane['company']} | {lane['role']}: {lane['status']}, portal {lane['portal']}"
                     + (", form filled" if lane["form_filled"] else "")
                     + (", SUBMIT RESULT UNKNOWN: never retried" if lane["submit_unknown"] else ""))
    data = {"pause": entry, "wait_seconds": seconds, "wait": entry["wait"]}
    if not entry["wait"]:
        lines.append("this run already waited once for a limit: do not wait again. Leave the tabs open, "
                     "run ./jk run end and report where each job stands.")
        return data, "\n".join(lines), EXIT_FAIL
    if until > now + dt.timedelta(hours=MAX_PAUSE_HOURS) or until >= expires:
        data["wait"] = False
        lines.append(f"the reset is too far away for this run (it expires {expires.isoformat()}): do not wait. "
                     "Leave the tabs open, run ./jk run end and report.")
        return data, "\n".join(lines), EXIT_FAIL
    lines.append(f"wait once: about {seconds // 60} minutes ({seconds} seconds), then ./jk run resume")
    return data, "\n".join(lines), 0


def _resume(ws):
    run = runstate.load(ws)
    pause = open_pause(run)
    if not pause:
        return {"resumed": False}, "the run is not paused", 0
    now = dt.datetime.now().replace(microsecond=0)
    paused_for = (now - dt.datetime.fromisoformat(pause["at"])).total_seconds() / 60
    flagged = []
    rows = Tracker(ws).rows()
    lanes = _lanes(ws, run, rows)
    for lane in lanes:
        if lane["status"] != "submitting":
            continue
        # The Submit click may or may not have happened: never retried. An emailed receipt clears it
        # (./jk inbox log ID --kind received).
        with Tracker(ws).edit() as editor:
            editor.set_status(lane["id"], "flagged", code="other",
                              reason=f"{UNCONFIRMED}: a usage limit stopped the session after submit-start")
        flagged.append(lane["id"])
    live = runstate.active(ws) is not None
    if live:
        with runstate.edit(ws) as current:
            for job_id in flagged:
                if (current.get("claims") or {}).pop(job_id, None) is not None:
                    waiting = current.setdefault("unconfirmed", [])   # it may have gone through: still counts
                    if job_id not in waiting and job_id not in (current.get("submitted") or []):
                        waiting.append(job_id)
            open_pause(current)["resumed_at"] = now.isoformat()
    else:
        with runstate.hold(ws):
            current = runstate.load(ws)
            open_pause(current)["resumed_at"] = now.isoformat()
            runstate._write(ws, current)
    lines = [f"resumed after {int(paused_for)} minutes" + ("" if live else "; the run has expired: run ./jk run end, "
                                                           "then start a new run if the user wants more")]
    for job_id in flagged:
        lines.append(f"  {job_id}: flagged '{UNCONFIRMED}'. Never click Submit again; an emailed receipt or the "
                     "user settles it")
    checks = []
    for lane in lanes:
        if lane["id"] in flagged:
            continue
        expired = bool(lane["session_minutes"]) and paused_for >= lane["session_minutes"]
        if lane["form_filled"] and expired:
            what = "the portal session has run out: after the user signs in again, fill the form again from scratch"
        elif lane["needs_sign_in"]:
            what = "check the tab is still signed in and the form still holds its values"
        elif lane["form_filled"]:
            what = "check the tab still holds the filled form; refill it if the page reloaded"
        else:
            what = "no form open yet: carry on from the step it reached"
        checks.append({"id": lane["id"], "status": lane["status"], "check": what})
        lines.append(f"  {lane['id']} {lane['status']}: {what}")
    return {"resumed": True, "paused_minutes": int(paused_for), "flagged": flagged, "checks": checks,
            "run_active": live}, "\n".join(lines), 0


def _release_row(ws, job_id: str) -> bool:
    with Tracker(ws).edit() as editor:
        row = editor.get(job_id)
        if row["status"] == "claimed":
            editor.set_status(job_id, "backlog")
            return True
    return False


def _release(ws, job_id: str):
    job_id = job_id.upper()
    run = runstate.load(ws)
    if Tracker(ws).get(job_id)["status"] == "ready":
        # A prepared job waiting for the user keeps its place: in ask and never modes it is one of
        # the run's applications, and its company stays taken until the user acts on it.
        return ({"id": job_id, "claim_removed": False, "status_reset": False, "kept": "ready"},
                f"{job_id}: ready and waiting for the user, so it keeps its place in the run. "
                f"To drop it, ./jk tracker status {job_id} backlog first")
    if run and not run.get("ended_at"):
        with runstate.edit(ws) as live:
            had = live.setdefault("claims", {}).pop(job_id, None) is not None
            back = _release_row(ws, job_id)
    else:
        had, back = False, _release_row(ws, job_id)
    text = f"{job_id}: " + ("back in the backlog" if back else "not claimed in the tracker, status left as it is")
    if not had:
        text += " (it held no claim in the run)"
    return {"id": job_id, "claim_removed": had, "status_reset": back}, text


def _end(ws):
    released = []
    with runstate.edit(ws) as run:
        for job_id in list((run.get("claims") or {}).keys()):
            try:
                if _release_row(ws, job_id):
                    released.append(job_id)
            except CheckFailed:
                pass
        run["claims"] = {}
        run["ended_at"] = _now()
        data = dict(run, released=released)
    return data, f"run {data['id']} ended: {len(data.get('submitted') or [])} submitted" + (
        f", released {', '.join(released)}" if released else "")


def run(args, ws) -> int:
    if args.action == "start":
        cfg = load_config(ws)
        data, text = _start(args, ws, cfg)
    elif args.action == "status":
        data, text = _status(ws)
    elif args.action == "next":
        if args.n < 1:
            raise ConfigError("--n must be 1 or more")
        data, text = _next(args, ws, load_config(ws))
        emit(args, data, text)
        return 0 if data["claimed"] else EXIT_FAIL
    elif args.action == "pause":
        data, text, code = _pause(args, ws)
        emit(args, data, text)
        return code
    elif args.action == "resume":
        data, text, code = _resume(ws)
        emit(args, data, text)
        return code
    elif args.action == "release":
        if not args.id:
            raise ConfigError("give the job id to release")
        data, text = _release(ws, args.id)
    else:
        data, text = _end(ws)
    emit(args, data, text)
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("run", parents=[common], help="start, claim from and end an apply run")
    parser.add_argument("action", choices=["start", "status", "next", "release", "end", "pause", "resume"])
    parser.add_argument("id", nargs="?", help="job id for release")
    parser.add_argument("--count", type=int, help="applications this run may submit (default run.default_count)")
    parser.add_argument("--parallel", type=int, help=f"agents at once, 1 to {MAX_PARALLEL} (default run.parallel)")
    parser.add_argument("--desk", choices=["away", "desk"], default="away",
                        help="desk: the user is present for portals that need them")
    parser.add_argument("--replace", action="store_true", help="end the active run and start a new one")
    parser.add_argument("--practice", action="store_true",
                        help="with start: a practice run that claims only jobs from ./jk practice seed")
    parser.add_argument("--n", type=int, default=1, help="jobs to claim with next")
    parser.add_argument("--track", help="with next: claim only jobs on this track id (e.g. a trader-only pass)")
    parser.add_argument("--until", help="with pause: the reset time the limit message gave, HH:MM or YYYY-MM-DDTHH:MM")
    parser.add_argument("--reason", help="with pause: what stopped the run (default: usage limit)")
    parser.set_defaults(func=run)
