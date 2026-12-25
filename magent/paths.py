# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Where mAgent keeps its own state (sessions, settings, MCP auth, logs) — V1_LAUNCH_PLAN.md §1.4.

Precedence for the agent state folder (``config.AGENT_STATE_DIR``):

1. ``MAGENT_AGENT_STATE_DIR`` (explicit override, used by tests and power users).
2. **Portable kit mode** (``magent-kit.json`` found) → ``<install>/.local-agent`` as before.
3. Per-user folder: Windows ``%LOCALAPPDATA%\\mAgent``, Linux ``~/.local/state/magent``,
   macOS ``~/Library/Application Support/mAgent``.

``MAGENT_STATE_DIR`` keeps its old meaning (sessions/backups/logs only) and is applied in ``config``.
Workspace data (``<workspace>/.local-agent/``) is not affected by anything here.

On first use of the per-user folder, files from the old ``<install>/.local-agent`` are **copied** (never
moved, never overwritten) and a marker file is written so this happens once.
"""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from magent import platform as _plat

MIGRATION_MARKER = ".migrated-from-install"

# Copied from <install>/.local-agent on first run of the per-user folder.
MIGRATE_DIRS = ("sessions", "backups")
MIGRATE_FILES = (
    "ui_settings.json",
    "mcp_servers.json",
    "mcp_trust.json",
    "mcp_auth.json",
    "coder_models.json",
    "active_coder_model.json",
    "global_memory.md",
    "input_history",
)


def _app_name() -> str:
    return "magent" if _plat.is_linux() else "mAgent"


def user_state_dir() -> Path:
    """Per-user state folder for this OS (not created)."""
    import platformdirs

    return Path(platformdirs.user_state_dir(_app_name(), appauthor=False, roaming=False))


def user_config_dir() -> Path:
    """Per-user config folder (``config.toml`` from Phase 3; not created)."""
    import platformdirs

    if _plat.is_windows():
        return user_state_dir()
    return Path(platformdirs.user_config_dir(_app_name(), appauthor=False))


def user_data_dir() -> Path:
    """Per-user folder for large downloads (llama.cpp builds, model files; not created).

    ``MAGENT_DATA_DIR`` overrides it. Windows: same folder as state; Linux ``~/.local/share/magent``;
    macOS ``~/Library/Application Support/mAgent``.
    """
    explicit = os.environ.get("MAGENT_DATA_DIR", "").strip().strip('"')
    if explicit:
        return Path(explicit).expanduser()
    import platformdirs

    if _plat.is_windows():
        return user_state_dir()
    return Path(platformdirs.user_data_dir(_app_name(), appauthor=False))


def user_config_file() -> Path:
    """``config.toml`` (``MAGENT_CONFIG_FILE`` overrides the location)."""
    explicit = os.environ.get("MAGENT_CONFIG_FILE", "").strip().strip('"')
    if explicit:
        return Path(explicit).expanduser()
    return user_config_dir() / "config.toml"


def install_state_dir(app_dir: Path) -> Path:
    """Pre-0.3 location: ``<install>/.local-agent``."""
    return Path(app_dir) / ".local-agent"


def resolve_agent_state_dir(app_dir: Path, *, kit_mode: bool) -> Path:
    explicit = os.environ.get("MAGENT_AGENT_STATE_DIR", "").strip().strip('"')
    if explicit:
        return Path(explicit).expanduser()
    if kit_mode:
        return install_state_dir(app_dir)
    return user_state_dir()


def migrate_install_state(old: Path, new: Path) -> list[str]:
    """Copy legacy state from ``old`` into ``new`` once. Returns the names copied.

    Runs only when ``new`` has no marker and ``old`` exists and differs from ``new``. Existing files in
    ``new`` are never overwritten. Failures on single entries are skipped (state is a convenience copy;
    the originals stay in place).
    """
    try:
        old_r, new_r = old.resolve(), new.resolve()
    except OSError:
        return []
    if old_r == new_r or not old_r.is_dir():
        return []
    marker = new_r / MIGRATION_MARKER
    if marker.exists():
        return []
    copied: list[str] = []
    try:
        new_r.mkdir(parents=True, exist_ok=True)
    except OSError:
        return []
    for name in MIGRATE_FILES:
        src, dst = old_r / name, new_r / name
        if src.is_file() and not dst.exists():
            try:
                shutil.copy2(src, dst)
                copied.append(name)
            except OSError:
                pass
    for name in MIGRATE_DIRS:
        src, dst = old_r / name, new_r / name
        if src.is_dir() and not dst.exists():
            try:
                shutil.copytree(src, dst)
                copied.append(name + "/")
            except OSError:
                pass
    try:
        marker.write_text(
            f"Copied from {old_r}\n" + "".join(f"{c}\n" for c in copied),
            encoding="utf-8",
        )
    except OSError:
        pass
    return copied
