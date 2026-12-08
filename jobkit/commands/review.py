"""jk review ID --kind docs|answers|form --verdict pass|fail: record a reviewer verdict bound to file hashes."""

from __future__ import annotations

from ..cli import emit
from ..safety import REVIEW_KINDS, JobContext, add_review


def run(args, ws) -> int:
    ctx = JobContext(ws, args.id)
    entry = add_review(ctx, args.kind, args.verdict, args.notes or "")
    emit(args, entry, f"{args.id}: {args.kind} review '{args.verdict}' recorded for {', '.join(entry['files'])}")
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("review", parents=[common], help="record a review verdict bound to file hashes")
    parser.add_argument("id")
    parser.add_argument("--kind", required=True, choices=REVIEW_KINDS)
    parser.add_argument("--verdict", required=True, choices=("pass", "fail"))
    parser.add_argument("--notes")
    parser.set_defaults(func=run)
