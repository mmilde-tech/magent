import os
from pathlib import Path

from magent.core.startup import resolve_startup_workspace


def test_explicit_workspace(tmp_path: Path):
    assert resolve_startup_workspace(tmp_path) == tmp_path.resolve()


def test_magent_start_dir(monkeypatch, tmp_path: Path):
    other = tmp_path / "project"
    other.mkdir()
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("MAGENT_START_DIR", str(other))
    assert resolve_startup_workspace(None) == other.resolve()


def test_falls_back_to_cwd(monkeypatch, tmp_path: Path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("MAGENT_START_DIR", raising=False)
    assert resolve_startup_workspace(None) == tmp_path.resolve()