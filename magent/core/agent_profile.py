# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Optional workspace profile: .local-agent/magent.profile.yaml (env MAGENT_* wins)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

from magent import config

_PROFILE_NAMES = ("magent.profile.yaml", "magent.profile.yml")


def _env_locked(suffix: str) -> bool:
    return f"MAGENT_{suffix}" in os.environ


def apply_agent_profile(workspace: Path) -> str | None:
    """Merge profile into config when corresponding env vars are unset."""
    path: Path | None = None
    for name in _PROFILE_NAMES:
        cand = workspace / ".local-agent" / name
        if cand.is_file():
            path = cand
            break
    if not path:
        return None
    try:
        import yaml
    except ImportError:
        return f"Profile skipped — PyYAML missing ({path.name})"
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
    except OSError as exc:
        return f"Profile unreadable: {exc}"
    if not isinstance(data, dict):
        return f"Profile ignored — root must be a mapping ({path.name})"
    applied: list[str] = []

    mcp = data.get("mcp")
    if isinstance(mcp, dict):
        if not _env_locked("MCP") and "enabled" in mcp:
            config.MCP_ENABLED = bool(mcp["enabled"])
            applied.append("mcp.enabled")
        if not _env_locked("MCP_CONFIRM") and "confirm" in mcp:
            config.MCP_CONFIRM = bool(mcp["confirm"])

    repo = data.get("repo_map")
    if isinstance(repo, dict):
        if not _env_locked("REPO_MAP") and "enabled" in repo:
            config.REPO_MAP_ENABLED = bool(repo["enabled"])
            applied.append("repo_map.enabled")
        from magent.core.capabilities import lock

        if not _env_locked("REPO_MAP_MAX_FILES") and "max_files" in repo:
            config.REPO_MAP_MAX_FILES = int(repo["max_files"])
            lock("REPO_MAP_MAX_FILES", "workspace profile")
            applied.append("repo_map.max_files")
        if not _env_locked("REPO_MAP_MAX_CHARS") and "max_chars" in repo:
            config.REPO_MAP_MAX_CHARS = int(repo["max_chars"])
            lock("REPO_MAP_MAX_CHARS", "workspace profile")
            applied.append("repo_map.max_chars")

    git = data.get("git")
    if isinstance(git, dict):
        if not _env_locked("GIT_AUTO_SNAPSHOT") and "auto_snapshot" in git:
            config.GIT_AUTO_SNAPSHOT = bool(git["auto_snapshot"])
            applied.append("git.auto_snapshot")

    gates = data.get("gates")
    if isinstance(gates, dict):
        if not _env_locked("GATE_BASELINE") and "baseline" in gates:
            config.GATE_BASELINE_ENABLED = bool(gates["baseline"])
            applied.append("gates.baseline")

    harness = data.get("harness")
    if isinstance(harness, dict):
        if not _env_locked("HARNESS_SIMPLE_MODES") and "simple_modes" in harness:
            config.HARNESS_SIMPLE_MODES = bool(harness["simple_modes"])
            applied.append("harness.simple_modes")
        if not _env_locked("COMPACT_SYSTEM_PROMPT") and "compact_prompt" in harness:
            from magent.core.capabilities import lock

            config.COMPACT_SYSTEM_PROMPT = bool(harness["compact_prompt"])
            lock("COMPACT_SYSTEM_PROMPT", "workspace profile")
            applied.append("harness.compact_prompt")

    if not applied:
        return f"Profile loaded ({path.name}) — no overrides (env may already be set)"
    return f"Profile applied {path.name}: {', '.join(applied)}"