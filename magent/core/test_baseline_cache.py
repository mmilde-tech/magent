# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Persist project test baselines under mAgent STATE_DIR (not the workspace)."""

from __future__ import annotations

import json
from pathlib import Path

from magent import config
from magent.core.test_regression_gate import ProjectTestBaseline

_STORE = config.STATE_DIR / "test_regression_baselines"


def _workspace_slug(workspace: Path) -> str:
    import hashlib

    key = str(workspace.resolve())
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


def _path(workspace: Path) -> Path:
    return _STORE / f"{_workspace_slug(workspace)}.json"


def _prune_legacy_files(workspace: Path) -> None:
    slug = _workspace_slug(workspace)
    if not _STORE.is_dir():
        return
    keep = _path(workspace).name
    for entry in _STORE.iterdir():
        if not entry.is_file():
            continue
        if entry.name.startswith(slug) and entry.name != keep:
            entry.unlink(missing_ok=True)


def load_cached_baseline(
    workspace: Path,
    *,
    cache_key: str,
    command: str,
) -> ProjectTestBaseline | None:
    if not config.TEST_REGRESSION_BASELINE_CACHE:
        return None
    path = _path(workspace)
    if not path.is_file():
        return None
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    if not isinstance(raw, dict):
        return None
    if raw.get("command") != command or raw.get("cache_key") != cache_key:
        return None
    return ProjectTestBaseline(
        cache_key=cache_key,
        runner=str(raw.get("runner") or ""),
        command=command,
        passed_ids=frozenset(raw.get("passed_ids") or []),
        failed_ids=frozenset(raw.get("failed_ids") or []),
        exit_code=int(raw.get("exit_code", 0)),
        success=bool(raw.get("success", False)),
        ran=bool(raw.get("ran", False)),
        skip_reason=str(raw.get("skip_reason") or ""),
    )


def save_cached_baseline(baseline: ProjectTestBaseline, workspace: Path) -> None:
    if not config.TEST_REGRESSION_BASELINE_CACHE or not baseline.ran:
        return
    _STORE.mkdir(parents=True, exist_ok=True)
    _prune_legacy_files(workspace)
    path = _path(workspace)
    payload = {
        "cache_key": baseline.cache_key,
        "command": baseline.command,
        "runner": baseline.runner,
        "passed_ids": sorted(baseline.passed_ids),
        "failed_ids": sorted(baseline.failed_ids),
        "exit_code": baseline.exit_code,
        "success": baseline.success,
        "ran": baseline.ran,
        "skip_reason": baseline.skip_reason,
    }
    path.write_text(json.dumps(payload, indent=2), encoding="utf-8")