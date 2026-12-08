"""jk gate ID: may this job be submitted? 0 allow, 1 block, 4 ask the user. Prints every reason."""

from __future__ import annotations

from ..cli import emit
from ..safety import gate


def describe(result: dict) -> str:
    lines = [f"BLOCK {m}" for m in result["blocks"]] + [f"ASK   {m}" for m in result["asks"]]
    lines += [f"warn  {m}" for m in result["warns"]]
    verdict = {"allow": "ALLOW: submit", "block": "BLOCK: do not submit",
               "ask": "ASK: get the user's yes in chat, then ./jk record ID submit-start --user-approved"}
    lines.append(f"{result['job_id']}: {verdict[result['decision']]}")
    return "\n".join(lines)


def run(args, ws) -> int:
    result = gate(ws, args.id)
    emit(args, result, describe(result))
    return result["exit"]


def register(subparsers, common):
    parser = subparsers.add_parser("gate", parents=[common], help="decide whether a job may be submitted")
    parser.add_argument("id")
    parser.set_defaults(func=run)
