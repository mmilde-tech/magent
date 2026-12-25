# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Stable cache keys for project test baselines (git-aware, full tree walk)."""

from __future__ import annotations

import hashlib
import os
import subprocess
from pathlib import Path

from magent.core.file_digest import file_content_digest

_SKIP_DIR_NAMES = frozenset(
    {
        ".git",
        ".venv",
        "venv",
        "node_modules",
        "__pycache__",
        ".local-agent",
        "dist",
        "build",
        ".pytest_cache",
        ".mypy_cache",
        ".ruff_cache",
        ".tox",
        "coverage",
    }
)


def _git_key(workspace: Path) -> str | None:
    ws = workspace.resolve()
    if not (ws / ".git").exists():
        return None
    try:
        head = subprocess.run(
            ["git", "-C", str(ws), "rev-parse", "HEAD"],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if head.returncode != 0:
            return None
        status = subprocess.run(
            [
                "git",
                "-C",
                str(ws),
                "status",
                "--porcelain=v1",
                "-unormal",
            ],
            capture_output=True,
            text=True,
            timeout=5,
        )
        if status.returncode != 0:
            return None
        others = subprocess.run(
            [
                "git",
                "-C",
                str(ws),
                "ls-files",
                "--others",
                "--exclude-standard",
            ],
            capture_output=True,
            text=True,
            timeout=30,
        )
        if others.returncode != 0:
            return None
    except (OSError, subprocess.TimeoutExpired):
        return None
    parts = [f"head:{head.stdout.strip()}", f"status:{status.stdout.strip()}"]
    for line in status.stdout.splitlines():
        if len(line) < 4:
            continue
        rel = line[3:].strip().replace("\\", "/")
        if " -> " in rel:
            rel = rel.split(" -> ", 1)[1].strip()
        path = ws / rel
        if path.is_file():
            digest = file_content_digest(path)
            if digest:
                parts.append(f"{rel}:{digest}")
    for rel in sorted(set(others.stdout.splitlines())):
        rel = rel.strip().replace("\\", "/")
        if not rel:
            continue
        path = ws / rel
        if path.is_file():
            digest = file_content_digest(path)
            if digest:
                parts.append(f"untracked:{rel}:{digest}")
    from magent.core.project_test_runner import test_run_consent_signature

    parts.append(f"sig:{test_run_consent_signature(ws)}")
    return "git|" + hashlib.sha256("\n".join(parts).encode("utf-8")).hexdigest()


def _walk_key(workspace: Path) -> str:
    ws = workspace.resolve()
    rows: list[str] = []
    for dirpath, dirnames, filenames in os.walk(ws, topdown=True):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIR_NAMES]
        for name in filenames:
            path = Path(dirpath) / name
            try:
                rel = path.relative_to(ws).as_posix()
            except ValueError:
                continue
            digest = file_content_digest(path)
            if digest:
                rows.append(f"{rel}:{digest}")
    rows.sort()
    from magent.core.project_test_runner import test_run_consent_signature

    rows.append(f"sig:{test_run_consent_signature(ws)}")
    body = "\n".join(rows)
    return "walk|" + hashlib.sha256(body.encode("utf-8")).hexdigest()


def test_baseline_cache_key(workspace: Path) -> str:
    ws = workspace.resolve()
    git = _git_key(ws)
    if git:
        return git
    return _walk_key(ws)