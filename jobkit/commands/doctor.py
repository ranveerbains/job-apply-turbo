"""jk doctor: report Python, dependency, workspace and config problems. 0 ok, 2 config, 3 environment."""

import importlib
import sys

from ..cli import emit
from ..config import load_config
from ..errors import EXIT_ENV, EXIT_OK, EXIT_USAGE, JobkitError
from ..paths import PACKS

PACKAGES = [("openpyxl", "openpyxl"), ("yaml", "PyYAML"), ("docx", "python-docx"), ("reportlab", "reportlab"),
            ("pypdf", "pypdf")]
CHROME_NOTE = ("Browser steps need Claude in Chrome: start Claude Code with `claude --chrome` or run /chrome. "
               "A script cannot check this.")


def run(args, ws) -> int:
    env, config_errors, warns, ok = [], [], [], []
    if sys.version_info < (3, 12):
        env.append(f"Python {sys.version.split()[0]} is too old: 3.12 or newer is needed")
    else:
        ok.append(f"Python {sys.version.split()[0]}")
    for module, name in PACKAGES:
        try:
            importlib.import_module(module)
            ok.append(name)
        except ModuleNotFoundError:
            env.append(f"{name} is not installed. Run ./jk install")
        except ImportError as exc:
            # Installed but refuses to load, usually a release built for a newer Python.
            detail = " ".join(str(exc).split())[:160]
            env.append(f"{name} is installed but does not load on Python {sys.version.split()[0]} ({detail}). "
                       f"Run ./jk install again to get a compatible release")

    if not ws.exists():
        config_errors.append(f"no workspace at {ws.path}. Run ./jk init, then /setup")
    else:
        missing = [p.name for p in (ws.config, ws.facts, ws.tracker) if not p.exists()]
        if missing:
            config_errors.append(f"workspace is missing {', '.join(missing)}. Run ./jk init")
        if ws.config.exists() and not env:
            try:
                config = load_config(ws)
                ok.append("config.yaml is valid")
                if not config.full_name or not config.get("person.email"):
                    warns.append("config.yaml has no name or email yet (run /setup)")
                if not config.data.get("tracks"):
                    warns.append("config.yaml has no resume tracks yet (run /setup)")
                if config.get("documents.resume") == "fixed":
                    path = config.get("documents.fixed_resume")
                    if not path or not (ws.path / str(path)).is_file():
                        config_errors.append(f"documents.fixed_resume ({path}) is not a file in the workspace")
                elif config.get("documents.resume") == "own_docx":
                    from .. import docx_pdf
                    found = docx_pdf.describe()
                    (ok if found else env).append(f"PDF converter for your Word resume: {found}" if found
                                                  else docx_pdf.NO_CONVERTER)
                    path = config.get("documents.own_docx")
                    if not path or not (ws.path / str(path)).is_file():
                        config_errors.append(f"documents.own_docx ({path}) is not a file in the workspace")
                elif ws.resume.exists():
                    from ..resume import load_resume
                    load_resume(ws)
                    ok.append("resume.yaml is valid")
                if ws.tracker.exists():
                    from ..tracker import Tracker
                    Tracker(ws).rows()
                    ok.append("tracker.xlsx opens")
            except JobkitError as exc:
                (env if exc.exit_code == EXIT_ENV else config_errors).append(str(exc))
    if not (PACKS / "writing_rules.yaml").exists():
        warns.append("packs/writing_rules.yaml is missing: writing checks are limited to hidden characters and guard terms")

    code = EXIT_ENV if env else EXIT_USAGE if config_errors else EXIT_OK
    data = {"ok": ok, "environment": env, "config": config_errors, "warnings": warns, "note": CHROME_NOTE}
    lines = [f"ok    {m}" for m in ok] + [f"ENV   {m}" for m in env] + [f"CONF  {m}" for m in config_errors]
    lines += [f"warn  {m}" for m in warns] + [f"note  {CHROME_NOTE}"]
    emit(args, data, "\n".join(lines))
    return code


def register(subparsers, common):
    parser = subparsers.add_parser("doctor", parents=[common], help="check Python, packages, workspace and config")
    parser.set_defaults(func=run)
