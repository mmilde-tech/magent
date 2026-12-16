# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path


def resolve_in_workspace(workspace: Path, user_path: str) -> Path:
    """Resolve a path and ensure it stays inside the workspace (after resolve)."""
    resolved = _resolve(workspace, user_path)
    try:
        resolved.relative_to(workspace.resolve())
    except ValueError as e:
        raise PermissionError(f"Path is outside workspace: {resolved}") from e
    return resolved


def _resolve(workspace: Path, user_path: str) -> Path:
    target = Path(user_path).expanduser()
    if not target.is_absolute():
        target = workspace.resolve() / target
    return target.resolve()


def is_readable_path(
    workspace: Path, resolved: Path, read_grants: Collection[Path] = ()
) -> bool:
    """True for a resolved path in the workspace or under a path the user approved."""
    return any(resolved.is_relative_to(r) for r in (workspace.resolve(), *read_grants))


def resolve_for_read(
    workspace: Path, user_path: str, read_grants: Collection[Path] = ()
) -> Path:
    """Like resolve_in_workspace, but also accepts user-approved outside paths. Reads only."""
    resolved = _resolve(workspace, user_path)
    if not is_readable_path(workspace, resolved, read_grants):
        raise PermissionError(f"Path is outside workspace: {resolved}")
    return resolved


def outside_read_target(
    workspace: Path, user_path: str, read_grants: Collection[Path] = ()
) -> Path | None:
    """Existing outside path that needs the user's approval before a read, else None."""
    try:
        resolved = _resolve(workspace, user_path)
        if is_readable_path(workspace, resolved, read_grants) or not resolved.exists():
            return None
    except (OSError, ValueError, RuntimeError):
        return None
    return resolved


def read_path_label(workspace: Path, resolved: Path) -> str:
    """Path to show the model: workspace-relative inside, absolute outside."""
    ws = workspace.resolve()
    if resolved.is_relative_to(ws):
        return resolved.relative_to(ws).as_posix()
    return resolved.as_posix()
