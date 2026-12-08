"""jk check-writing FILE...: writing-pack rules, hidden characters, never-claim and confidential terms."""

from pathlib import Path

from ..cli import emit
from ..config import load_config
from ..errors import EXIT_FAIL, EXIT_OK, EXIT_USAGE
from .. import own_docx, writing


def _own_template_text(ws, config) -> str | None:
    """The user's own resume template wording, when they use one: build and gate treat its style as theirs."""
    if config is None or config.get("documents.resume") != "own_docx":
        return None
    template = own_docx.template_path(ws, config)
    try:
        return own_docx.docx_text(template.read_bytes()) if template.is_file() else None
    except Exception:           # an unreadable template: check the text without the allowance
        return None


def run(args, ws) -> int:
    guard, config = {}, None
    if ws.config.exists():
        config = load_config(ws, strict=False)
        guard = config.get("guard") or {}
    own_text = _own_template_text(ws, config)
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
        result = writing.check_text(body, kind, rules=rules, guard=guard,
                                    own_text=own_text if kind == "resume" else None)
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
