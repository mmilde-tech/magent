# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""opencode-figma (Figma Desktop CDP) integration paths."""

from __future__ import annotations

import os
import shutil
from pathlib import Path

from magent.config import PACKAGE_DIR

_BRIDGE = PACKAGE_DIR / "bridge" / "figma_invoke.mjs"


def _env_root() -> str:
    return os.environ.get("MAGENT_FIGMA_ROOT", "").strip().strip('"')


def figma_root() -> Path | None:
    """Resolved opencode-figma install, or None if not configured."""
    raw = _env_root()
    if not raw:
        return None
    root = Path(raw).expanduser().resolve()
    if not (root / "src" / "index.js").is_file():
        return None
    return root


def figma_tools_enabled() -> bool:
    if os.environ.get("MAGENT_FIGMA_TOOLS", "1").lower() in ("0", "false", "no", "off"):
        return False
    return figma_root() is not None and _BRIDGE.is_file()


def figma_bridge_script() -> Path:
    return _BRIDGE


def find_node_executable() -> str | None:
    return shutil.which("node")


def figma_install_issue() -> str | None:
    """Human-readable blocker when tools are enabled but broken."""
    if not _BRIDGE.is_file():
        return "mAgent bridge script missing (bridge/figma_invoke.mjs)."
    root = figma_root()
    if root is None:
        return (
            "Set MAGENT_FIGMA_ROOT to your opencode-figma folder "
            "(path to your opencode-figma clone) and run npm install there."
        )
    if not (root / "node_modules").is_dir():
        return f"Run npm install in {root}"
    if find_node_executable() is None:
        return "Node.js 18+ not found on PATH (required for Figma tools)."
    return None