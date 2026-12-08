"""Every `./jk ...` line that Claude is told to run must parse against the real CLI.

Sources: CLAUDE.md, .claude/**/*.md, docs/playbooks/*.md, docs/standards/*.md,
examples/**/README.md, and the command table in docs/contracts.md. Placeholders
(`ID`, `N`, `<file>`, `a|b|c`, `[--opt X]`) are filled in; each alternative of
an `a|b|c` token is checked on its own.
"""

from __future__ import annotations

import contextlib
import io
import re
import shlex
from pathlib import Path

import pytest

from jobkit.cli import build_parser

ROOT = Path(__file__).resolve().parents[1]
INLINE = re.compile(r"`(\./jk [^`]+)`")
WORDS = {"ID": "J0001", "N": "2", "K": "2", "P": "2", "NAME": "Acme", "URL": "https://example.com/jobs/1"}
LAUNCHER_ONLY = {"install"}


def _doc_files():
    files = [ROOT / "CLAUDE.md"]
    files += sorted((ROOT / ".claude").rglob("*.md"))
    files += sorted((ROOT / "docs" / "playbooks").glob("*.md"))
    files += sorted((ROOT / "docs" / "standards").glob("*.md"))
    files += sorted((ROOT / "examples").rglob("README.md"))
    return [f for f in files if f.is_file()]


def _invocations():
    found = []
    for path in _doc_files():
        in_block = False
        for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
            if line.strip().startswith("```"):
                in_block = not in_block
                continue
            where = f"{path.relative_to(ROOT)}:{number}"
            if in_block and line.strip().startswith("./jk "):
                found.append((where, line.strip()))
            elif not in_block:
                found += [(where, m.group(1)) for m in INLINE.finditer(line)]
    return found


def _contract_invocations():
    """The first column of the Commands table in docs/contracts.md."""
    found = []
    text = (ROOT / "docs" / "contracts.md").read_text(encoding="utf-8")
    section = text.split("## Commands", 1)[1].split("### Event rules", 1)[0]
    for number, line in enumerate(section.splitlines(), 1):
        if not line.startswith("| `"):
            continue
        first = line.split(" | ")[0][2:]
        for span in re.findall(r"`([^`]+)`", first):
            found.append((f"docs/contracts.md commands table: {span}", "./jk " + span.replace("\\|", "|")))
    return found


def _tokens(command: str) -> list:
    command = re.split(r"\s{2,}(?:#|\()", command)[0].strip()        # trailing comment
    command = re.sub(r"<[^>]+>", "X", command).replace("[", "").replace("]", "")
    tokens = []
    for token in shlex.split(command)[1:]:
        if token == "...":
            continue
        token = token[:-3] if token.endswith("...") else token
        tokens.append(WORDS.get(token, "X" if re.fullmatch(r"[A-Z][A-Z_]*", token) else token))
    return tokens


def _variants(tokens: list) -> list:
    """The first alternative everywhere, plus each other alternative of each a|b|c token in turn."""
    base = [t.split("|")[0] if "|" in t and "://" not in t else t for t in tokens]
    out = [base]
    for i, token in enumerate(tokens):
        if "|" in token and "://" not in token:
            for alt in token.split("|")[1:]:
                out.append(base[:i] + [alt] + base[i + 1:])
    return out


def _parse(parser, argv: list) -> str:
    """'' when argv parses, else argparse's error. Placeholders are retried as a valid choice or number."""
    argv = list(argv)
    for _ in range(8):
        err = io.StringIO()
        try:
            with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                parser.parse_args(argv)
            return ""
        except SystemExit as exc:
            if not exc.code:
                return ""          # --help
        message = err.getvalue().strip().splitlines()[-1]
        choice = re.search(r"invalid choice: 'X' \(choose from '?([^',)]+)", message)
        number = "invalid int value: 'X'" in message
        if not (choice or number) or "X" not in argv:
            return message
        replacement = choice.group(1) if choice else "2"
        fixed = None
        for i, token in enumerate(argv):          # the X that caused the error is the one whose swap removes it
            if token == "X":
                trial = argv[:i] + [replacement] + argv[i + 1:]
                err = io.StringIO()
                try:
                    with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
                        parser.parse_args(trial)
                    return ""
                except SystemExit:
                    if message not in err.getvalue():
                        fixed = trial
                        break
        if fixed is None:
            return message
        argv = fixed
    return message


ALL = _invocations() + _contract_invocations()


def test_docs_name_jk_commands():
    assert len(ALL) > 100, "the extractor found too few ./jk lines; did the docs move?"


@pytest.mark.parametrize("where,command", ALL, ids=[w for w, _ in ALL])
def test_documented_command_parses(where, command):
    parser = build_parser()
    commands = set(parser._subparsers._group_actions[0].choices)
    tokens = _tokens(command)
    if not tokens or tokens[0] in LAUNCHER_ONLY or tokens[0] == "X":
        return
    assert tokens[0] in commands, f"{where}: unknown command '{tokens[0]}' in `{command}`"
    if len(tokens) == 1:
        return                     # the command named in prose
    for argv in _variants(tokens):
        error = _parse(parser, argv)
        assert not error, f"{where}: `{command}` -> jk {' '.join(argv)}: {error}"


def test_contract_table_matches_registered_commands():
    parser = build_parser()
    registered = set(parser._subparsers._group_actions[0].choices)
    documented = {_tokens(c)[0] for _, c in _contract_invocations()} - LAUNCHER_ONLY
    assert registered == documented, (f"undocumented: {sorted(registered - documented)}; "
                                      f"documented but missing: {sorted(documented - registered)}")
