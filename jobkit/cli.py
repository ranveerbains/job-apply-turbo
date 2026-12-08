"""Command line entry point.

Every module in jobkit/commands/ is a plugin: it defines
`register(subparsers, common)`, and each subparser sets `func=run` where
`run(args, workspace) -> int`. Adding a command never means editing this file.
"""

from __future__ import annotations

import argparse
import importlib
import json
import pkgutil
import sys

from . import commands
from .errors import EXIT_USAGE, JobkitError
from .paths import resolve_workspace


def build_parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    common.add_argument("--workspace", help="workspace folder (default: ./workspace, or $JOBKIT_WORKSPACE)")
    common.add_argument("--json", action="store_true", help="machine-readable output")

    parser = argparse.ArgumentParser(prog="jk", description="Job search and application toolkit.", allow_abbrev=False)
    subparsers = parser.add_subparsers(dest="command", metavar="<command>")
    # Flags are spelled out in full (no "--user" for "--user-approved"), so permission rules in
    # .claude/settings.json that name a flag cannot be dodged with an abbreviation.
    add_parser = subparsers.add_parser
    subparsers.add_parser = lambda name, **kw: add_parser(name, **{"allow_abbrev": False, **kw})
    for info in sorted(pkgutil.iter_modules(commands.__path__), key=lambda i: i.name):
        if info.name.startswith("_"):
            continue
        try:
            module = importlib.import_module(f"jobkit.commands.{info.name}")
        except ImportError as exc:  # usually a missing dependency: say so, keep the rest working
            print(f"warning: command module '{info.name}' unavailable ({exc}). Run ./jk install", file=sys.stderr)
            continue
        module.register(subparsers, common)
    return parser


def emit(args, data, text: str) -> None:
    """Print `data` as JSON when --json was given, otherwise print `text`."""
    if getattr(args, "json", False):
        print(json.dumps(data, indent=2, ensure_ascii=False, default=str))
    elif text:
        print(text)


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return EXIT_USAGE
    try:
        return int(args.func(args, resolve_workspace(args.workspace)) or 0)
    except JobkitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return exc.exit_code
