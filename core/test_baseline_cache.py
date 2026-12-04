# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
"""Persist project test baselines under mAgent STATE_DIR (not the workspace)."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import config
from core.test_regression_gate import ProjectTestBaseline

_STORE = config.STATE_DIR / "test_regression_baselines"


def _workspace_slug(workspace: Path) -> str:
    key = str(workspace.resolve())
    return str(abs(hash(key)))


def _path(workspace: Path, cache_key: str) -> Path:
    digest = hashlib.sha256(cache_key.encode("utf-8")).hexdigest()[:32]
    return _STORE / f"{_workspace_slug(workspace)}_{digest}.json"


def load_cached_baseline(
    workspace: Path,
    *,
    cache_key: str,
    command: str,
) -> ProjectTestBaseline | None:
    if not config.TEST_REGRESSION_BASELINE_CACHE:
        return None
    path = _path(workspace, cache_key)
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
    path = _path(workspace, baseline.cache_key)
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