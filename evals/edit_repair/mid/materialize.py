# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Unpack the pinned project for a mid-size task and plant its bug."""

from __future__ import annotations

import io
import json
import shutil
import subprocess
import tarfile
from pathlib import Path

MID_ROOT = Path(__file__).resolve().parent
BASE_COMMIT = "9d63bcb612dd004ce3e5b37789ced8332c8c7a79"
# The small eval tasks would distract the model. The tests fail at that commit on machines with
# their own model settings, which would send the model after unrelated failures.
_DROP = (
    "evals/edit_repair/fixtures",
    "evals/edit_repair/baselines",
    "scripts/run_edit_evals.py",
    "setup-guide-docs.js",
    "tests/test_llama_server.py",
    "tests/test_coder_model_catalog.py",
    "tests/test_context_meter.py",
    "tests/test_turn_repair.py",
    "tests/test_edit_evals_autocheck.py",
    "tests/test_run_edit_evals.py",
    "tests/test_run_edit_evals_tool.py",
)


def is_mid_fixture(fixture_dir: Path) -> bool:
    return (fixture_dir / "base.json").is_file()


def base_available() -> bool:
    r = subprocess.run(
        ["git", "cat-file", "-e", f"{BASE_COMMIT}^{{commit}}"], cwd=MID_ROOT, capture_output=True
    )
    return r.returncode == 0


def _apply(dest: Path, edits: list[dict]) -> None:
    for e in edits:
        path = dest / e["path"]
        if "old" not in e:
            path.write_text(e["new"], encoding="utf-8")
            continue
        text = path.read_text(encoding="utf-8")
        if text.count(e["old"]) != 1:
            raise ValueError(f"{e['path']}: anchor must match once: {e['old'][:60]!r}")
        path.write_text(text.replace(e["old"], e["new"]), encoding="utf-8")


def materialize(fixture_dir: Path, dest: Path, *, solved: bool = False) -> Path:
    root = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"], cwd=MID_ROOT, capture_output=True, text=True, check=True
    ).stdout.strip()
    tar = subprocess.run(
        ["git", "archive", "--format=tar", BASE_COMMIT], cwd=root, capture_output=True, check=True
    ).stdout
    dest.mkdir(parents=True, exist_ok=True)
    with tarfile.open(fileobj=io.BytesIO(tar)) as tf:
        tf.extractall(dest, filter="data")
    for rel in _DROP:
        target = dest / rel
        shutil.rmtree(target, ignore_errors=True) if target.is_dir() else target.unlink(missing_ok=True)
    spec = json.loads((fixture_dir / "base.json").read_text(encoding="utf-8"))
    if not solved:
        _apply(dest, spec.get("broken", []))
        return dest
    _apply(dest, spec.get("solution", []))
    for old, new in spec.get("solution_rename", {}).items():
        for p in dest.rglob("*.py"):
            text = p.read_text(encoding="utf-8")
            if old in text:
                p.write_text(text.replace(old, new), encoding="utf-8")
    return dest
