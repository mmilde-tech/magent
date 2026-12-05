# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from pathlib import Path


def resolve_in_workspace(workspace: Path, user_path: str) -> Path:
    """Resolve a path and ensure it stays inside the workspace (after resolve)."""
    ws = workspace.resolve()
    target = Path(user_path).expanduser()
    if not target.is_absolute():
        target = ws / target
    resolved = target.resolve()
    try:
        resolved.relative_to(ws)
    except ValueError as e:
        raise PermissionError(f"Path is outside workspace: {resolved}") from e
    return resolved
