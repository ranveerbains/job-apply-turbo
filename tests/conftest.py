import shutil
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from jobkit.cli import main  # noqa: E402
from jobkit.paths import Workspace  # noqa: E402

PERSONAS = ROOT / "examples" / "personas"


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    """Tests never touch the network. Replace jobkit.net.request in a test to serve fixtures."""
    from jobkit import net
    from jobkit.errors import SourceError

    def blocked(url, **kwargs):
        raise SourceError(f"network disabled in tests: {url}")

    monkeypatch.setattr(net, "request", blocked)


@pytest.fixture
def ws(tmp_path, monkeypatch):
    """An initialised, empty workspace."""
    path = tmp_path / "workspace"
    monkeypatch.setenv("JOBKIT_WORKSPACE", str(path))
    assert main(["init"]) == 0
    return Workspace(path)


@pytest.fixture
def persona(ws):
    """Call persona("developer" | "nurse" | "accountant") to fill the workspace."""
    def load(name: str) -> Workspace:
        for item in ("config.yaml", "resume.yaml", "facts.md"):
            shutil.copyfile(PERSONAS / name / item, ws.path / item)
        shutil.copyfile(PERSONAS / name / "cv.md", ws.uploads / "cv.md")
        return ws
    return load
