# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Required tool argument keys enforced before tool execution."""

from __future__ import annotations

from typing import Any

# Empty string counts as missing for required keys.
_REQUIRED: dict[str, tuple[str, ...]] = {
    "read_file": ("path",),
    "write_file": ("path", "content"),
    "edit_file": ("path",),
    "apply_patch": ("path", "patch"),
    "replace_lines": ("path", "start_line", "end_line", "content", "expected_old"),
    "run_terminal": ("command",),
    "search_in_files": ("query",),
    "load_skill": ("name",),
    "git_commit": ("message",),
    "rename_file": ("old_path", "new_path"),
    "move_file": ("source_path", "destination_path"),
    "copy_file": ("source_path", "destination_path"),
    "delete_file": ("path",),
    "create_directory": ("path",),
    "validate_syntax": ("path",),
    "fix_css_duplicate_selectors": ("path",),
    "inline_scripts": ("path",),
    "verify_file": ("path",),
    "verify_runtime": ("page", "steps"),
    "outline_file": ("path",),
    "read_block": ("path", "selector"),
    "replace_block": ("path", "selector", "new_content"),
    "report_issues": ("issues",),
    "remember": ("fact",),
    "figma_set": ("property", "value"),
    "figma_render": ("jsx",),
    "figma_build": ("kind",),
    "figma_recipe": ("recipe",),
    "figma_export": ("format",),
    "figma_analyze": ("type",),
    "figma_find": ("pattern",),
    "figma_variable": ("action",),
    "figma_collection": ("action",),
    "figma_canvas": ("action",),
    "figma_eval": ("code",),
    "figma_daemon": ("action",),
    "figma_validate": ("name",),
    "figma_textstyle": ("action",),
    "figma_effect": ("action",),
}


def _present(args: dict[str, Any], key: str) -> bool:
    if key not in args:
        return False
    val = args[key]
    if val is None:
        return False
    if isinstance(val, str) and not val.strip():
        return False
    return True


def missing_required_tool_args(name: str, args: dict[str, Any]) -> list[str]:
    req = _REQUIRED.get(name)
    if not req:
        return []
    missing = [k for k in req if not _present(args, k)]
    if name == "write_file" and _present(args, "content_from"):
        missing = [k for k in missing if k != "content"]
    return missing


def required_args_error(name: str, missing: list[str]) -> str:
    if name == "write_file" and "content" in missing:
        return (
            "Tool write_file refused: missing or empty content. "
            "Local models often truncate whole-file JSON — use edit_file "
            "in small hunks, or for a new file write_file a first part, then append=true per section. "
            "For large existing files: read_file first, then patch — do not repeat "
            "write_file with the same path and empty content."
        )
    return (
        f"Tool {name} refused: missing or empty required argument(s): "
        + ", ".join(missing)
        + ". read_file/list_directory before edit; pass non-empty values."
    )