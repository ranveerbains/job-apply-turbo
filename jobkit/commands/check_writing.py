"""jk check-writing FILE...: writing-pack rules, hidden characters, never-claim and confidential terms."""

from __future__ import annotations

from pathlib import Path

from ..cli import emit
from ..config import load_config
from ..errors import EXIT_FAIL, EXIT_OK, EXIT_USAGE
from .. import writing


def run(args, ws) -> int:
    guard = {}
    if ws.config.exists():
        guard = load_config(ws, strict=False).get("guard") or {}
    rules = writing.load_rules()
    results, lines, failed = [], [], False
    if rules.get("missing"):
        lines.append("warn packs/writing_rules.yaml not found: only hidden characters and guard terms are checked")
    for name in args.files:
        path = Path(name).expanduser()
        if not path.is_file():
            print(f"no such file: {name}")
            return EXIT_USAGE
        kind = args.kind or writing.kind_for(path)
        body = writing.read_text(path)
        if kind == "answers" or path.name == "answers_draft.md":
            body = writing.answers_only(body)
        result = writing.check_text(body, kind, rules=rules, guard=guard)
        result["file"] = str(path)
        results.append(result)
        failed |= not result["ok"]
        lines += writing.describe(result, path.name)
        lines.append(f"{path.name} ({kind}): hard {len(result['hard']) + len(result['hidden']) + len(result['guard'])}, "
                     f"soft {len(result['soft'])}/{result['soft_limit']} -> {'PASS' if result['ok'] else 'FAIL'}")
    emit(args, {"ok": not failed, "results": results}, "\n".join(lines))
    return EXIT_FAIL if failed else EXIT_OK


def register(subparsers, common):
    parser = subparsers.add_parser("check-writing", parents=[common], help="check text for AI-writing tells and guard terms")
    parser.add_argument("files", nargs="+")
    parser.add_argument("--kind", choices=writing.KINDS)
    parser.set_defaults(func=run)
