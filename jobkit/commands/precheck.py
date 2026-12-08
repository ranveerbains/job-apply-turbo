"""jk precheck ID: check form_dump.json against config and the job. 0 pass, 1 fail, 2 config error."""

from __future__ import annotations

from ..cli import emit
from ..errors import EXIT_FAIL, EXIT_OK
from ..safety import JobContext, precheck


def run(args, ws) -> int:
    ctx = JobContext(ws, args.id)
    findings = precheck(ctx)
    data = findings.as_dict()
    lines = [f"FAIL {m}" for m in findings.fails] + [f"ASK  {m}" for m in findings.asks]
    lines += [f"WARN {m}" for m in findings.warns]
    lines.append(f"{args.id}: precheck {'PASS' if not findings.fails else 'FAIL'} "
                 f"({len(findings.fails)} fail, {len(findings.asks)} for the user, {len(findings.warns)} warn)")
    emit(args, data, "\n".join(lines))
    return EXIT_FAIL if findings.fails else EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("precheck", parents=[common], help="check a filled form (form_dump.json)")
    parser.add_argument("id")
    parser.set_defaults(func=run)
