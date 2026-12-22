# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Dry-run diff for write/edit/apply_patch before disk write (optional gate)."""

from __future__ import annotations

import difflib
from pathlib import Path
from typing import Any

from magent.security.diff_format import diff_line_stats
from magent.security.workspace_guard import resolve_in_workspace
from magent.tools.patch_apply import apply_unified_patch_to_text

EDIT_PREVIEW_TOOLS = frozenset({"write_file", "edit_file", "apply_patch"})


def _unified(rel: str, before: str, after: str) -> str:
    lines = difflib.unified_diff(
        before.splitlines(keepends=True),
        after.splitlines(keepends=True),
        fromfile=f"{rel} (before)",
        tofile=f"{rel} (after)",
        n=3,
    )
    return "".join(lines) or "(no textual difference)"


def build_edit_preview(workspace: Path, name: str, args: dict[str, Any]) -> dict:
    rel = str(args.get("path", "") or "").strip().replace("\\", "/")
    if not rel:
        return {"success": False, "error": "missing path"}
    try:
        target = resolve_in_workspace(workspace, rel)
    except PermissionError as e:
        return {"success": False, "error": str(e)}
    before = ""
    if target.is_file():
        try:
            before = target.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            return {"success": False, "error": str(e)}
    after: str | None = None
    if name == "write_file":
        after = str(args.get("content", ""))
        if args.get("append") and before:
            after = before + ("" if before.endswith("\n") else "\n") + after
    elif name == "edit_file":
        old_s = str(args.get("old_string", ""))
        new_s = str(args.get("new_string", ""))
        if not target.is_file():
            return {"success": False, "error": f"Not a file: {rel}"}
        text = before.replace("\r\n", "\n").replace("\r", "\n")
        old_n = old_s.replace("\r\n", "\n").replace("\r", "\n")
        new_n = new_s.replace("\r\n", "\n").replace("\r", "\n")
        if str(args.get("end_string") or "").strip():
            from magent.core.block_edit import expand_block

            block, why = expand_block(text, old_n, str(args["end_string"]))
            if block is None:
                return {"success": False, "error": f"Cannot preview: {why}"}
            old_n = block
        if old_n not in text:
            return {
                "success": False,
                "error": "Cannot preview: old_string not found (read_file and retry).",
            }
        replace_all = bool(args.get("replace_all", False))
        if replace_all:
            after = text.replace(old_n, new_n)
        else:
            after = text.replace(old_n, new_n, 1)
    elif name == "apply_patch":
        patch = str(args.get("patch", ""))
        if not target.is_file():
            return {"success": False, "error": f"Not a file: {rel}"}
        after, perr = apply_unified_patch_to_text(before, patch)
        if perr:
            return {"success": False, "error": f"Cannot preview patch: {perr}"}
    else:
        return {"success": False, "error": f"Unsupported tool: {name}"}
    assert after is not None
    diff = _unified(rel, before, after)
    added, removed = diff_line_stats(diff) if diff.startswith("---") else (0, 0)
    if not target.is_file() and name == "write_file":
        line_count = after.count("\n") + (1 if after and not after.endswith("\n") else 0)
        summary = f"New file, ~{line_count} lines"
    else:
        summary = f"+{added} / -{removed} lines"
    return {
        "success": True,
        "path": rel,
        "diff": diff[:12000],
        "lines_added": added,
        "lines_removed": removed,
        "summary": summary,
        "tool": name,
    }


def format_preview_confirm_body(preview: dict) -> str:
    path = preview.get("path", "?")
    tool = preview.get("tool", "edit")
    summary = preview.get("summary", "")
    diff = preview.get("diff", "")
    cap = 3500
    if len(diff) > cap:
        diff = diff[:cap] + "\n… (truncated — see chat diff after Apply)"
    return (
        f"PREVIEW {tool} → {path}\n"
        f"────────────────────────\n"
        f"{summary}\n\n"
        f"Apply this change to disk?\n\n"
        f"{diff}"
    )