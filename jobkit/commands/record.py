"""jk record ID EVENT: lifecycle events. submission.md is only ever appended to."""

from .. import runstate
from ..cli import emit
from ..errors import CheckFailed, EXIT_HUMAN, EXIT_OK, EXIT_USAGE
from ..jobfolder import folder_for, sha256
from ..safety import gate, unresolved_submit
from ..tracker import REASON_CODES, Tracker, now
from .gate import describe

EVENTS = ("ready", "submit-start", "submitted", "submitted-by-user", "flagged", "skipped", "closed", "outcome")
OUTCOME_STATUSES = ("interviewing", "offer", "rejected", "withdrawn")


def append_submission(folder, title: str, lines: list) -> None:
    block = "\n".join([f"## {title} {now()}"] + [f"- {line}" for line in lines if line])
    new = not folder.submission.exists()
    with open(folder.submission, "a", encoding="utf-8") as handle:  # append mode: earlier text is never touched
        handle.write(("# Submission record\n" if new else "") + "\n" + block + "\n")


def _upload_lines(folder) -> list:
    dump = folder.read_json(folder.form_dump, default={}) or {}
    lines = []
    for upload in dump.get("uploads") or []:
        name = str(upload.get("filename") or "")
        path = folder.path / name
        digest = f" sha256 {sha256(path)[:16]}" if name and path.exists() else ""
        lines.append(f"Uploaded {upload.get('label')}: {name}{digest}")
    if dump.get("url"):
        lines.insert(0, f"Form: {dump['url']}")
    return lines


def _release(ws, job_id: str, *, submitted: bool, unconfirmed: bool = False, not_clicked: bool = False) -> str:
    """Settle a job in the run. `submitted`: it counts as submitted. `unconfirmed`: the Submit click may have
    happened, so it keeps counting against the run's count. `not_clicked`: it certainly did not, so it stops."""
    run = runstate.load(ws)
    if not run or run.get("ended_at"):
        return ""
    pending = job_id in (run.get("unconfirmed") or [])
    if not submitted and job_id not in (run.get("claims") or {}) and not (not_clicked and pending):
        return ""
    with runstate.edit(ws) as run:
        claims = run.get("claims") or {}
        claimed = job_id in claims
        if not not_clicked:
            claims.pop(job_id, None)
        waiting = run.get("unconfirmed") or []
        if submitted and (claimed or job_id in waiting) and job_id not in run["submitted"]:
            run["submitted"].append(job_id)
        if (submitted or not_clicked) and job_id in waiting:
            waiting.remove(job_id)
        elif unconfirmed and claimed and job_id not in waiting and job_id not in run["submitted"]:
            waiting.append(job_id)
        if waiting or "unconfirmed" in run:
            run["unconfirmed"] = waiting
    return run.get("id", "")


def run(args, ws) -> int:
    tracker = Tracker(ws)
    row = tracker.get(args.id)
    event = args.event
    # Only events that write submission.md need the job folder. Jobs added by import-history have none,
    # and their outcomes, closes and skips must still be recordable.
    folder = None
    if event in ("submit-start", "submitted", "ready") or (event == "submitted-by-user" and row.get("folder")):
        folder = folder_for(ws, row)

    if event == "submit-start":
        # Held from the gate until the row is 'submitting', so parallel lanes cannot both pass the
        # run's count or start the same job twice. Lock order: run.json, then the tracker.
        with runstate.hold(ws):
            result = gate(ws, args.id)
            if result["exit"] == 4 and not args.user_approved:
                emit(args, result, describe(result) + "\nnot started: the user must say yes first")
                return EXIT_HUMAN
            if result["exit"] not in (0, 4):
                emit(args, result, describe(result) + "\nnot started")
                return result["exit"]
            with tracker.edit() as editor:
                if editor.get(args.id)["status"] not in ("claimed", "ready"):
                    raise CheckFailed(f"{args.id} changed while the gate ran: run ./jk gate {args.id} again")
                row = editor.set_status(args.id, "submitting")
        append_submission(folder, "Submit started", [
            f"Gate: {result['decision']}" + (" (user approved in chat)" if result["exit"] == 4 else ""),
            *[f"Asked: {m}" for m in result["asks"]]])
        emit(args, {"job_id": args.id, "status": "submitting", "gate": result}, f"{args.id}: submitting")
        return EXIT_OK

    if event in ("submitted", "submitted-by-user"):
        confirmation = (args.confirmation or "").strip()
        if event == "submitted" and not confirmation:
            raise CheckFailed("give --confirmation with the confirmation text or number the site showed")
        if event == "submitted" and row["status"] not in ("submitting", "flagged"):
            raise CheckFailed(f"{args.id} is '{row['status']}': run ./jk record {args.id} submit-start first")
        if event == "submitted-by-user" and row["status"] not in ("backlog", "claimed", "ready", "submitting",
                                                                  "flagged", "parked"):
            raise CheckFailed(f"{args.id} is '{row['status']}'")
        title = "Submitted" if event == "submitted" else "Submitted by the user"
        if folder is not None:
            append_submission(folder, title, [f"Confirmation: {confirmation or '(none given)'}",
                                              *_upload_lines(folder), f"Note: {args.note}" if args.note else ""])
        with tracker.edit() as editor:
            row = editor.set_status(args.id, "applied", force=(event == "submitted-by-user"))
        run_id = _release(ws, args.id, submitted=True)
        emit(args, {"job_id": args.id, "status": "applied", "run": run_id}, f"{args.id}: applied")
        return EXIT_OK

    if event == "ready":
        if row["status"] == "submitting":
            if not args.not_clicked:
                raise CheckFailed(f"{args.id} is 'submitting'. Use --not-clicked only if the Submit click certainly "
                                  "did not happen; otherwise flag it and check the employer's confirmation")
            append_submission(folder, "Submit not clicked", [f"Note: {args.note}" if args.note else ""])
        elif args.not_clicked and row["status"] == "flagged" and unresolved_submit(folder):
            # a flagged submit-start, now known not to have been clicked
            append_submission(folder, "Submit not clicked", [f"Note: {args.note}" if args.note else ""])
        with tracker.edit() as editor:
            row = editor.set_status(args.id, "ready")
        if args.not_clicked:
            _release(ws, args.id, submitted=False, not_clicked=True)
        emit(args, row, f"{args.id}: ready")
        return EXIT_OK

    if event in ("flagged", "skipped", "closed"):
        if event in ("flagged", "skipped") and not args.reason:
            raise CheckFailed(f"give --reason for {event}")
        was_submitting = row["status"] == "submitting"
        with tracker.edit() as editor:
            row = editor.set_status(args.id, event, code=args.code or "", reason=args.reason or "")
        _release(ws, args.id, submitted=False, unconfirmed=was_submitting)   # a click that may have happened counts
        emit(args, row, f"{args.id}: {event}" + (f" ({args.reason})" if args.reason else ""))
        return EXIT_OK

    # outcome
    if not (args.status or args.stage or args.note):
        print("outcome needs --status, --stage or --note")
        return EXIT_USAGE
    with tracker.edit() as editor:
        if args.status:
            editor.set_status(args.id, args.status, reason=args.reason or "")
        changes = {}
        if args.stage:
            changes["stage"] = args.stage
        if args.next_action:
            changes["next_action"] = args.next_action
        if args.due:
            changes["action_due"] = args.due
        if args.note:
            current = str(editor.get(args.id).get("notes") or "")
            changes["notes"] = (current + " | " if current else "") + f"{now()[:10]} {args.note}"
        row = editor.update(args.id, **changes) if changes else editor.get(args.id)
    emit(args, row, f"{args.id}: {row['status']}" + (f", {row['stage']}" if row.get("stage") else ""))
    return EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("record", parents=[common], help="record a lifecycle event for a job")
    parser.add_argument("id")
    parser.add_argument("event", choices=EVENTS)
    parser.add_argument("--confirmation", help="confirmation text or number shown after submitting")
    parser.add_argument("--user-approved", action="store_true", help="the user said yes in chat (gate returned 4)")
    parser.add_argument("--not-clicked", action="store_true",
                        help="with ready: the Submit click certainly did not happen")
    parser.add_argument("--code", choices=REASON_CODES)
    parser.add_argument("--reason")
    parser.add_argument("--status", choices=OUTCOME_STATUSES, help="for outcome")
    parser.add_argument("--stage", help="for outcome, e.g. 'phone screen'")
    parser.add_argument("--next-action")
    parser.add_argument("--due", help="YYYY-MM-DD")
    parser.add_argument("--note")
    parser.set_defaults(func=run)
