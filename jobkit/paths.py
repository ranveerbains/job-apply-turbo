"""Where things live. All user data is inside the workspace folder."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKS = ROOT / "packs"
TEMPLATES = ROOT / "jobkit" / "templates"
ASSETS = ROOT / "jobkit" / "assets"


class Workspace:
    def __init__(self, path):
        self.path = Path(path).expanduser().resolve()
        p = self.path
        self.config = p / "config.yaml"
        self.secrets = p / "secrets.env"
        self.facts = p / "facts.md"
        self.resume = p / "resume.yaml"
        self.stories = p / "stories.md"
        self.answers = p / "answers.yaml"
        self.rules = p / "rules.md"
        self.portals = p / "portals.yaml"
        self.setup_state = p / "setup.yaml"
        self.tracker = p / "tracker.xlsx"
        self.uploads = p / "uploads"
        self.writing_samples = p / "writing_samples"
        self.applications = p / "applications"
        self.reports = p / "reports"
        self.state = p / "state"
        self.backups = p / "state" / "backups"
        self.sweeps = p / "state" / "sweeps"

    def dirs(self):
        return [self.path, self.uploads, self.writing_samples, self.applications,
                self.reports, self.state, self.backups, self.sweeps]

    def exists(self) -> bool:
        return self.path.is_dir()


def resolve_workspace(arg: str | None = None) -> Workspace:
    return Workspace(arg or os.environ.get("JOBKIT_WORKSPACE") or ROOT / "workspace")
