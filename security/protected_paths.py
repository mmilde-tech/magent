# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import re
from pathlib import Path, PurePosixPath

PROTECTED_RELATIVE = (
    ".git",
    ".env",
    ".local-agent/verify.yaml",
    # MCP definitions start programs; approvals and sign-in tokens are the user's alone.
    ".local-agent/mcp.json",
    ".local-agent/mcp_servers.json",
    ".local-agent/mcp_trust.json",
    ".local-agent/mcp_auth.json",
)

# Shadow copies under workspace/backups/<hash>/ (confused with mAgent's real backup store).
_MAGENT_BACKUP_PREFIX = re.compile(r"^backups/[0-9a-f]{8,16}/", re.I)


def normalize_rel_path(rel_path: str) -> str:
    s = rel_path.replace("\\", "/").strip()
    if s.startswith("./"):
        s = s[2:]
    while s.startswith("/"):
        s = s[1:]
    return s


def is_magent_backup_shadow_path(rel_path: str) -> bool:
    """Paths that look like mAgent backup snapshots — not live project files."""
    norm = normalize_rel_path(rel_path)
    return bool(_MAGENT_BACKUP_PREFIX.match(norm))


def is_protected_workspace_path(rel_path: str) -> bool:
    norm = normalize_rel_path(rel_path)
    if not norm:
        return False
    if is_magent_backup_shadow_path(norm):
        return True
    low = norm.lower()
    parts = PurePosixPath(norm).parts
    if parts and parts[0].lower() == ".git":
        return True
    base = PurePosixPath(norm).name.lower()
    if base == ".env" or base.startswith(".env."):
        return True
    for pat in PROTECTED_RELATIVE:
        pl = pat.lower()
        if low == pl or low.startswith(pl + "/"):
            return True
    return False


def workspace_relative_path(workspace: Path, user_path: str) -> str:
    """Resolve user path and return a workspace-relative posix string for policy checks."""
    from security.workspace_guard import resolve_in_workspace

    try:
        resolved = resolve_in_workspace(workspace, user_path)
        return str(resolved.relative_to(workspace.resolve())).replace("\\", "/")
    except (PermissionError, ValueError, OSError):
        return normalize_rel_path(user_path)


def protected_path_reason_resolved(workspace: Path, user_path: str) -> str | None:
    return protected_path_reason(workspace_relative_path(workspace, user_path))


def protected_path_reason(rel_path: str) -> str | None:
    if is_magent_backup_shadow_path(rel_path):
        return (
            f"Path is an mAgent-style backup snapshot ({rel_path}), not the live project file. "
            "Edit the real path at the workspace root (e.g. index.html), not backups/…."
        )
    if not is_protected_workspace_path(rel_path):
        return None
    return (
        f"Path is protected ({rel_path}): use explicit user approval before editing "
        "credentials, git metadata, or verify hooks."
    )