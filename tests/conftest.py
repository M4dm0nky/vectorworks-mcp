import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "vw-plugin" / "vwmcp"))


@pytest.fixture
def fake_vs():
    """A stand-in for Vectorworks' built-in `vs` module."""
    vs = types.ModuleType("vs")
    vs.GetFName = lambda: "Plot.vwx"
    vs.calls = []
    return vs


@pytest.fixture(autouse=True)
def no_real_cable_style_library(monkeypatch):
    """The cable tools look for Vectorworks' Cable.vwx on disk; tests never see the real one
    (a test that needs a library path sets its own)."""
    from vwmcp.tools import spotlight
    monkeypatch.setattr(spotlight, "cable_style_library", lambda: None)


@pytest.fixture
def root(tmp_path):
    return tmp_path / "vwmcp"
