"""jk init: create the workspace and an empty tracker. Never overwrites."""

from __future__ import annotations

import shutil

from ..cli import emit
from ..paths import TEMPLATES
from ..tracker import Tracker

SKELETONS = {"config.skeleton.yaml": "config", "facts.md": "facts", "rules.md": "rules",
             "stories.md": "stories", "answers.yaml": "answers", "setup.yaml": "setup_state"}


def run(args, ws) -> int:
    created = []
    for folder in ws.dirs():
        if not folder.exists():
            folder.mkdir(parents=True)
            created.append(folder.name)
    for template, attribute in SKELETONS.items():
        target = getattr(ws, attribute)
        if not target.exists():
            shutil.copyfile(TEMPLATES / template, target)
            created.append(target.name)
    if Tracker(ws).create():
        created.append(ws.tracker.name)
    emit(args, {"workspace": str(ws.path), "created": created},
         f"workspace: {ws.path}\ncreated: {', '.join(created) or 'nothing (already set up)'}")
    return 0


def register(subparsers, common):
    parser = subparsers.add_parser("init", parents=[common], help="create the workspace (safe to re-run)")
    parser.set_defaults(func=run)
