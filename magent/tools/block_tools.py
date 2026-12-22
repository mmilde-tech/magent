# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from magent.config import PermissionMode
from magent.security.backups import BackupStore
from magent.security.permissions import can_write
from magent.security.protected_paths import protected_path_reason_resolved
from magent.security.workspace_guard import resolve_for_read, resolve_in_workspace
from magent.tools.block_resolve import BlockSpan, resolve_block_span
from magent.tools import filesystem as fs_tools


def tool_read_block(
    workspace: Path,
    path: str,
    selector: str,
    permission: PermissionMode = PermissionMode.EDIT,
    *,
    read_grants: Collection[Path] = (),
) -> dict:
    blocked = protected_path_reason_resolved(workspace, path)
    if blocked:
        return {"success": False, "error": blocked, "path": path}
    try:
        target = resolve_for_read(workspace, path, read_grants)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not target.is_file():
        return {"success": False, "error": f"Not a file: {path}"}
    text = target.read_text(encoding="utf-8", errors="replace")
    span = resolve_block_span(text, path, selector)
    if isinstance(span, str):
        return {"success": False, "error": span, "path": path, "selector": selector}
    lines = text.replace("\r\n", "\n").split("\n")
    chunk = lines[span.start_line - 1 : span.end_line]
    numbered = [f"{span.start_line + i}: {ln}" for i, ln in enumerate(chunk)]
    return {
        "success": True,
        "path": path,
        "selector": selector,
        "kind": span.kind,
        "start_line": span.start_line,
        "end_line": span.end_line,
        "content": "\n".join(numbered),
        "line_count": len(chunk),
    }


def tool_replace_block(
    workspace: Path,
    path: str,
    selector: str,
    new_content: str,
    permission: PermissionMode = PermissionMode.EDIT,
    backups: BackupStore | None = None,
) -> dict:
    if not can_write(permission):
        return {"success": False, "error": "Write denied: current permission mode is read-only."}
    blocked = protected_path_reason_resolved(workspace, path)
    if blocked:
        return {"success": False, "error": blocked, "path": path}
    try:
        target = resolve_in_workspace(workspace, path)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    if not target.is_file():
        return {"success": False, "error": f"Not a file: {path}"}
    text = target.read_text(encoding="utf-8", errors="replace")
    span = resolve_block_span(text, path, selector)
    if isinstance(span, str):
        return {"success": False, "error": span, "path": path, "selector": selector}
    result = fs_tools.tool_replace_lines(
        workspace,
        path,
        span.start_line,
        span.end_line,
        new_content,
        permission,
        backups,
    )
    if result.get("success"):
        result = dict(result)
        result["applied_as"] = "replace_block"
        result["selector"] = selector
        result["kind"] = span.kind
        result["replaced_span"] = f"{span.start_line}-{span.end_line}"
    return result