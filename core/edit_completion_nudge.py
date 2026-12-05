# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""When to suggest finishing a minimal/layout/ui turn (brief 0.5)."""

from __future__ import annotations

from core.fix_plan import FixPlanState


def should_offer_completion_nudge(
    *,
    minimal_edit_turn: bool,
    layout_edit_turn: bool,
    ui_feature_turn: bool,
    web_repair_turn: bool,
    fix_plan_state: FixPlanState | None,
    syntax_valid: bool,
    successful_edits: int,
    touched_path_count: int,
) -> bool:
    """Avoid 'reply done' after a single edit when more files/steps are likely needed."""
    if not syntax_valid:
        return False
    if web_repair_turn:
        return False
    if not (minimal_edit_turn or layout_edit_turn or ui_feature_turn):
        return False
    if fix_plan_state is not None:
        if fix_plan_state.open_issues():
            return False
        if fix_plan_state.issues:
            return fix_plan_state.all_resolved()
    if layout_edit_turn or ui_feature_turn:
        if touched_path_count >= 2 and successful_edits >= 2:
            return True
        if successful_edits < 2:
            return False
    if minimal_edit_turn and successful_edits >= 1:
        return True
    return False


def completion_nudge_message() -> str:
    return (
        "Edits on disk and validate_syntax passed for the files you touched. "
        "If this request still needs another file or hook, continue with read_block "
        "or apply_patch before you reply done — skip unrelated contrast/theme work."
    )