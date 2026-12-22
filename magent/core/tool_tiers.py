# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Default slim tool surface for ACT turns (Phase 4)."""

from __future__ import annotations

from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.project_profile import ProjectKind, get_project_profile

# Slim tool set for typical bug-fix turns.
SLIM_ACT_TOOL_NAMES = frozenset(
    {
        "project_tree",
        "list_directory",
        "read_file",
        "search_in_files",
        "find_references",
        "outline_file",
        "edit_file",
        "write_file",
        "create_directory",
        "move_file",
        "copy_file",
        "rename_file",
        "delete_file",
        "run_tests",
        "run_check",
        "validate_syntax",
        "git_status",
        "git_diff",
        "update_plan",
        "report_issues",
        "remember",
        "run_terminal",
    }
)

LEGACY_PATCH_TOOL_NAMES = frozenset(
    {
        "apply_patch",
        "replace_lines",
        "replace_block",
        "read_block",
    }
)

STATIC_WEB_TOOL_NAMES = frozenset(
    {
        "run_web_smoke",
        "ensure_runtime_verify",
        "verify_runtime",
        "verify_file",
        "fix_css_duplicate_selectors",
        "inline_scripts",
    }
)

OPTIONAL_WORKSPACE_TOOL_NAMES = frozenset(
    {
        "repo_map",
        "list_skills",
        "load_skill",
        "list_file_backups",
        "restore_file",
        "git_log",
        "git_commit",
    }
)

MAINTAINER_TOOL_NAMES = frozenset({"run_edit_evals"})


def tool_tier_active() -> bool:
    if os_tool_tier := (config.TOOL_TIER or "").strip().lower():
        return os_tool_tier in ("slim", "1", "true", "yes")
    return config.HARNESS_SIMPLE_MODES


def skill_tools_offered() -> bool:
    """Whether ACT turns get list_skills / load_skill; prompts must not name missing tools."""
    return config.TOOL_SKILLS_ENABLED or not tool_tier_active()


def _include_static_web_tools(workspace: Path | None) -> bool:
    if workspace is None:
        return False
    profile = get_project_profile(workspace)
    return profile.static_http_smoke or profile.kind == ProjectKind.STATIC_WEB


def filter_schemas_by_tier(
    schemas: list[dict],
    *,
    workspace: Path | None,
    ask_only: bool,
    include_web_smoke: bool,
    permission: PermissionMode,
    include_backups: bool = False,
) -> list[dict]:
    if ask_only or not tool_tier_active():
        return schemas

    allowed = set(SLIM_ACT_TOOL_NAMES)
    if config.LEGACY_PATCH_TOOLS:
        allowed |= LEGACY_PATCH_TOOL_NAMES
    if include_web_smoke and _include_static_web_tools(workspace):
        allowed |= STATIC_WEB_TOOL_NAMES
    if config.TOOL_SKILLS_ENABLED:
        allowed |= {"list_skills", "load_skill"}
    if config.TOOL_BACKUPS_ENABLED or include_backups:
        allowed |= {"list_file_backups", "restore_file"}
    if config.TOOL_REPO_MAP_ENABLED:
        allowed.add("repo_map")
    if permission in (PermissionMode.FULL, PermissionMode.AUTONOMOUS):
        allowed |= {"run_terminal", "background_process"}
        if workspace is not None and get_project_profile(workspace).kind == ProjectKind.NODE_APP:
            # An app that needs its own server can be tested once it runs in the background.
            allowed.add("verify_runtime")
    else:
        allowed.discard("run_terminal")

    from magent.evals.edit_repair.discover import is_magent_source_workspace

    if workspace is not None and is_magent_source_workspace(workspace):
        allowed |= MAINTAINER_TOOL_NAMES

    out: list[dict] = []
    for schema in schemas:
        name = schema.get("function", {}).get("name")
        if not name:
            continue
        if name in allowed or name.startswith("mcp_") or name.startswith("figma_"):
            out.append(schema)
    return out