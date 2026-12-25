# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Stall pivot, empty-tool retry, and project-check nudge. Not part of the system prompt."""

from __future__ import annotations

from collections.abc import Collection
from pathlib import Path

from magent import config

STRATEGY_PIVOT_GUIDANCE = (
    "Still no edit. Stop re-reading the same files. "
    "find_references for the symbol or CSS class, then edit every usage in one pass. "
    "If you are blocked, ask one specific question instead of searching again."
)

NO_TOOL_RETRY_GUIDANCE = (
    "You returned no tool calls. This task needs a change on disk. "
    "Read the file named in the request and edit it now. Do not only describe the fix."
)

PROJECT_CHECK_GUIDANCE = (
    "Run run_tests or run_check on this project before you say the fix is done. "
    "If a test fails, fix that failure. Do not claim done while the project check fails."
)


_CODE_SUFFIXES = frozenset(
    {".js", ".mjs", ".ts", ".tsx", ".jsx", ".py", ".css", ".scss", ".html", ".htm", ".vue",
     ".svelte", ".go", ".rs", ".java", ".kt", ".cs", ".php", ".rb", ".swift", ".c", ".cpp", ".h"}
)
_DRAFT_MIN_LINES = 60


def unused_drafts(workspace: Path, touched_paths: Collection[str]) -> list[str]:
    """Large code the model wrote this turn under .local-agent/ that no project file contains.

    Models sometimes write half a feature there as a draft and never move it into the project,
    then finish as if the work were done.
    """
    from magent.core.block_edit import removed_lines_exist_elsewhere

    out: list[str] = []
    for rel in sorted({p.replace("\\", "/").removeprefix("./") for p in touched_paths}):
        if not rel.startswith(".local-agent/") or Path(rel).suffix.lower() not in _CODE_SUFFIXES:
            continue
        path = workspace / rel
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        lines = text.splitlines()
        if len([ln for ln in lines if ln.strip()]) < _DRAFT_MIN_LINES:
            continue
        # Scratch copies taken from the project are fine; new code found nowhere else is not.
        if not removed_lines_exist_elsewhere(workspace, path, set(lines), share=0.5):
            out.append(f"{rel} ({len(lines)} lines)")
    return out


def unused_drafts_guidance(drafts: list[str]) -> str:
    return (
        "You wrote code under .local-agent/ that the project does not use: "
        + ", ".join(drafts)
        + ". .local-agent/ is scratch space and is not part of the project. If this code is "
        "part of the task, add it to the right project file now without retyping it: "
        "write_file(path=<project file>, content_from=<draft path>, append=true). Then check "
        "it works. If it is only a test or probe, say so in one line."
    )


def strategy_pivot_due(
    *,
    iteration: int,
    pivoted: bool,
    read_only: bool,
    ask_mode: bool,
    successful_edits: int,
) -> bool:
    """One nudge when an edit turn is still only searching."""
    if pivoted or read_only or ask_mode or successful_edits > 0:
        return False
    at = config.EDIT_STRATEGY_PIVOT_AT
    return at > 0 and iteration == at


def edit_turn_should_retry_without_tools(
    *,
    iteration: int,
    ask_mode: bool,
    read_only: bool,
    already_retried: bool,
    user_text: str,
) -> bool:
    """A fix task that ends on the first reply with zero tool calls gets one retry."""
    if ask_mode or read_only or already_retried or iteration != 1:
        return False
    from magent.core.intent_signals import is_pure_question, user_fix_intent, user_has_edit_intent
    from magent.core.stability_guidance import user_needs_usage_list

    if is_pure_question(user_text):
        return False
    return (
        user_has_edit_intent(user_text)
        or user_fix_intent(user_text)
        or user_needs_usage_list(user_text)
    )


_TEXT_SUFFIXES = frozenset({".md", ".txt", ".rst", ".adoc", ".log", ".png", ".jpg", ".jpeg", ".gif", ".webp"})


def only_text_changed(paths: Collection[str]) -> bool:
    """Notes, docs, or pictures: the project's tests cannot tell anything about them."""
    return bool(paths) and all(Path(p).suffix.lower() in _TEXT_SUFFIXES for p in paths)


def project_has_runnable_tests(workspace: Path) -> bool:
    try:
        from magent.core.project_test_runner import detect_test_runner

        return detect_test_runner(workspace) is not None
    except Exception:
        return False


def project_check_before_done(
    *,
    ask_mode: bool,
    read_only: bool,
    already_nudged: bool,
    successful_edits: int,
    tests_passed: bool,
    run_check_passed: bool,
    iteration: int,
    iter_limit: int,
    workspace: Path,
    touched_paths: Collection[str] = (),
) -> bool:
    """One nudge to run the project's own tests after an edit, before claiming done."""
    if (
        ask_mode
        or read_only
        or already_nudged
        or successful_edits <= 0
        or tests_passed
        or run_check_passed
        or iteration >= iter_limit
        or only_text_changed(touched_paths)
    ):
        return False
    return project_has_runnable_tests(workspace)
