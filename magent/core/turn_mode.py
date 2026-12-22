# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Turn mode flags and UI hints as data (P1-4) — one place for regex-derived booleans."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from magent import config
from magent.core.intent_signals import (
    user_contrast_edit_task,
    user_has_edit_intent,
    user_layout_edit_turn,
    user_ui_feature_turn,
    user_minimal_edit_scope,
    user_pure_snapshot_copy_turn,
    user_read_only_intent,
    user_scoped_edit_turn,
    user_smoke_fixup_turn,
    user_vision_qa_intent,
    user_visual_recreate_intent,
    user_wants_smoke_driven_fixes,
    user_web_repair_turn,
)


@dataclass
class TurnModeState:
    """Derived turn flags consumed by execution_loop and eval fixtures."""

    vision_qa_turn: bool = False
    vision_fix_turn: bool = False
    visual_recreate_turn: bool = False
    read_only_turn: bool = False
    tool_free_turn: bool = False
    smoke_fixup_turn: bool = False
    web_repair_turn: bool = False
    scoped_edit_turn: bool = False
    minimal_edit_turn: bool = False
    contrast_edit_turn: bool = False
    layout_edit_turn: bool = False
    ui_feature_turn: bool = False
    file_scope_turn: bool = False
    snapshot_copy_turn: bool = False

    def as_dict(self) -> dict[str, bool]:
        return {k: bool(v) for k, v in self.__dict__.items()}


@dataclass(frozen=True)
class TurnModeHint:
    """Single row in the turn-mode activity table."""

    key: str
    activity_note: str
    matches: Callable[[TurnModeState, bool], bool]


# Higher rows win (first match drives activity note + primary_mode).
TURN_MODE_HINTS: tuple[TurnModeHint, ...] = (
    TurnModeHint(
        "ask",
        "Ask mode — read-only tools (use /act to edit)",
        lambda s, ask: ask,
    ),
    TurnModeHint(
        "vision_qa",
        "Image Q&A — answer from vision summary (no project scan)",
        lambda s, _ask: s.vision_qa_turn,
    ),
    TurnModeHint(
        "visual_recreate",
        "Visual recreate — build from the design spec, then compare to the example",
        lambda s, _ask: s.visual_recreate_turn,
    ),
    TurnModeHint(
        "vision_fix",
        "Screenshot bug reference — fix in code using the vision summary",
        lambda s, _ask: s.vision_fix_turn,
    ),
    TurnModeHint(
        "read_only",
        "Read/explain request — no file edits this turn (ask for a change to edit)",
        lambda s, _ask: s.read_only_turn,
    ),
    TurnModeHint(
        "snapshot_copy",
        "Snapshot copy — copy_file bytes to a backup folder (do not read then rewrite)",
        lambda s, _ask: s.snapshot_copy_turn,
    ),
    TurnModeHint(
        "smoke_fixup",
        "Smoke-fix pass — fix only run_web_smoke failures (contrast/theme/toggle)",
        lambda s, _ask: s.smoke_fixup_turn,
    ),
    TurnModeHint(
        "file_scope",
        "FILE SCOPE ACTIVE — writes limited",  # summary appended at runtime
        lambda s, _ask: s.file_scope_turn,
    ),
    TurnModeHint(
        "ui_feature",
        "UI feature — collapse/toggle; patch HTML/CSS/JS; bounded steps",
        lambda s, _ask: s.ui_feature_turn,
    ),
    TurnModeHint(
        "web_repair",
        "Web repair — read → patch → validate; smoke deferred unless you asked for QA",
        lambda s, _ask: s.web_repair_turn,
    ),
    TurnModeHint(
        "layout_edit",
        "Layout alignment — scoped flex/footer/header; short step budget",
        lambda s, _ask: s.layout_edit_turn,
    ),
    TurnModeHint(
        "minimal_edit",
        "Minimal change — stop after the edit succeeds; no extra fixes this turn",
        lambda s, _ask: s.minimal_edit_turn,
    ),
    TurnModeHint(
        "surgical_visual",
        "Surgical visual edit — scoped colors/contrast; mid-turn smoke off",
        lambda s, _ask: s.contrast_edit_turn,
    ),
    TurnModeHint(
        "scoped_edit",
        "Task scope — run_web_smoke off until you ask for browser/QA/contrast/theme",
        lambda s, _ask: s.scoped_edit_turn,
    ),
)


def compute_turn_mode_state(
    user_text: str,
    workspace: Path,
    *,
    ask_mode: bool,
    vision_bridged: bool,
    file_scope_active: bool,
    reference_attached: bool = False,
) -> TurnModeState:
    vision_qa_turn = vision_bridged and user_vision_qa_intent(
        user_text,
        vision_summary_in_message=vision_bridged,
        workspace=workspace,
    )
    visual_recreate_turn = user_visual_recreate_intent(user_text) and (
        vision_bridged or reference_attached
    )
    vision_fix_turn = (
        vision_bridged
        and not vision_qa_turn
        and user_has_edit_intent(user_text, workspace)
    )
    if config.HARNESS_SIMPLE_MODES:
        read_only_turn = ask_mode and not vision_qa_turn
    else:
        keyword_read_only = (
            not config.TRUST_MODEL_INTENT
            and user_read_only_intent(user_text, workspace)
        )
        read_only_turn = (ask_mode or keyword_read_only) and not vision_qa_turn
    snapshot_copy_turn = (not ask_mode) and user_pure_snapshot_copy_turn(user_text)
    if snapshot_copy_turn:
        read_only_turn = False
    tool_free_turn = ask_mode or read_only_turn or vision_qa_turn
    smoke_fixup_turn = user_smoke_fixup_turn(user_text)
    ui_feature_turn = user_ui_feature_turn(user_text, workspace)
    layout_edit_turn = user_layout_edit_turn(user_text, workspace)
    web_repair_turn = user_web_repair_turn(user_text, workspace)
    scoped_edit_turn = (
        user_scoped_edit_turn(user_text, workspace)
        and not smoke_fixup_turn
        and not web_repair_turn
    )
    return TurnModeState(
        vision_qa_turn=vision_qa_turn,
        vision_fix_turn=vision_fix_turn,
        visual_recreate_turn=visual_recreate_turn,
        read_only_turn=read_only_turn,
        tool_free_turn=tool_free_turn,
        smoke_fixup_turn=smoke_fixup_turn,
        web_repair_turn=web_repair_turn,
        layout_edit_turn=layout_edit_turn,
        ui_feature_turn=ui_feature_turn,
        scoped_edit_turn=scoped_edit_turn,
        minimal_edit_turn=user_minimal_edit_scope(user_text, workspace),
        contrast_edit_turn=user_contrast_edit_task(user_text, workspace)
        and not web_repair_turn,
        file_scope_turn=file_scope_active,
        snapshot_copy_turn=snapshot_copy_turn,
    )


def primary_mode_key(state: TurnModeState, *, ask_mode: bool) -> str:
    for hint in TURN_MODE_HINTS:
        if hint.matches(state, ask_mode):
            return hint.key
    return "default"


def turn_activity_note(
    state: TurnModeState,
    *,
    ask_mode: bool,
    file_scope_summary: str = "",
    max_iterations: int | None = None,
) -> str | None:
    if config.HARNESS_SIMPLE_MODES:
        from magent.core.harness_mode import derive_harness_mode, harness_activity_note

        mode = derive_harness_mode(state, ask_mode=ask_mode)
        budget = max_iterations if max_iterations is not None else max_iterations_for_mode(state)
        note = harness_activity_note(mode, max_iterations=budget)
        if state.visual_recreate_turn and mode != "explore":
            note += " · visual recreate"
        if state.snapshot_copy_turn and mode != "explore":
            note += " · copy_file snapshot"
        if state.file_scope_turn and file_scope_summary:
            return f"FILE SCOPE ACTIVE — {file_scope_summary} (this turn only)"
        return note
    for hint in TURN_MODE_HINTS:
        if not hint.matches(state, ask_mode):
            continue
        note = hint.activity_note
        if hint.key == "file_scope" and file_scope_summary:
            return f"FILE SCOPE ACTIVE — {file_scope_summary} (this turn only)"
        return note
    return None


def include_web_smoke_tools(
    user_text: str,
    state: TurnModeState,
    workspace: Path | None = None,
) -> bool:
    if state.vision_fix_turn or state.file_scope_turn:
        return False
    if config.HARNESS_SIMPLE_MODES and workspace is not None:
        from magent.core.project_profile import get_project_profile

        return get_project_profile(workspace).static_http_smoke
    return (
        user_wants_smoke_driven_fixes(user_text)
        and not state.contrast_edit_turn
    )


def max_iterations_for_mode(state: TurnModeState, *, ask_mode: bool = False) -> int:
    if config.HARNESS_SIMPLE_MODES:
        from magent.core.harness_mode import max_iterations_harness

        return max_iterations_harness(state, ask_mode=ask_mode)
    if state.smoke_fixup_turn:
        return config.MAX_SMOKE_FIX_ITERATIONS
    if state.web_repair_turn:
        return config.MAX_WEB_REPAIR_ITERATIONS
    if state.contrast_edit_turn:
        return config.MAX_CONTRAST_EDIT_ITERATIONS
    if state.minimal_edit_turn:
        return config.MAX_MINIMAL_EDIT_ITERATIONS
    if state.ui_feature_turn:
        return config.MAX_UI_FEATURE_ITERATIONS
    if state.layout_edit_turn:
        return config.MAX_LAYOUT_EDIT_ITERATIONS
    if state.vision_qa_turn:
        return min(6, config.MAX_READ_TURN_ITERATIONS)
    if state.read_only_turn:
        return config.MAX_READ_TURN_ITERATIONS
    return config.MAX_AGENT_ITERATIONS


@dataclass
class TurnModeReport:
    """Serializable turn-mode summary for /status and evals."""

    primary_mode: str
    activity_note: str | None
    include_web_smoke_tools: bool
    smoke_driven_fixes: bool
    max_iterations: int
    flags: dict[str, bool]
    harness_mode: str = "edit"

    def status_lines(self) -> list[str]:
        lines = [f"Turn mode: {self.primary_mode}"]
        if config.HARNESS_SIMPLE_MODES:
            lines.append(f"  Harness: {self.harness_mode.upper()}")
        if self.activity_note:
            lines.append(f"  {self.activity_note}")
        lines.append(
            f"  Mid-turn smoke tool: {'on' if self.include_web_smoke_tools else 'off'}"
        )
        lines.append(f"  Step budget: {self.max_iterations}")
        return lines


def build_turn_mode_report(
    user_text: str,
    state: TurnModeState,
    *,
    ask_mode: bool,
    file_scope_summary: str = "",
    workspace: Path | None = None,
) -> TurnModeReport:
    max_it = max_iterations_for_mode(state, ask_mode=ask_mode)
    from magent.core.harness_mode import derive_harness_mode

    return TurnModeReport(
        primary_mode=primary_mode_key(state, ask_mode=ask_mode),
        activity_note=turn_activity_note(
            state,
            ask_mode=ask_mode,
            file_scope_summary=file_scope_summary,
            max_iterations=max_it,
        ),
        include_web_smoke_tools=include_web_smoke_tools(
            user_text, state, workspace=workspace
        ),
        smoke_driven_fixes=user_wants_smoke_driven_fixes(user_text),
        max_iterations=max_it,
        flags=state.as_dict(),
        harness_mode=derive_harness_mode(state, ask_mode=ask_mode),
    )


def eval_expectation_errors(
    report: TurnModeReport,
    expect: dict[str, Any],
) -> list[str]:
    """Compare fixture expect{} to a built report; return human-readable failures."""
    errors: list[str] = []
    if "primary_mode" in expect and report.primary_mode != expect["primary_mode"]:
        errors.append(
            f"primary_mode: got {report.primary_mode!r}, want {expect['primary_mode']!r}"
        )
    for key in ("include_web_smoke_tools", "smoke_driven_fixes"):
        if key not in expect:
            continue
        got = getattr(report, key)
        if got != expect[key]:
            errors.append(f"{key}: got {got!r}, want {expect[key]!r}")
    for flag, want in (expect.get("flags") or {}).items():
        got = report.flags.get(flag)
        if got != want:
            errors.append(f"flags.{flag}: got {got!r}, want {want!r}")
    if "harness_mode" in expect and report.harness_mode != expect["harness_mode"]:
        errors.append(
            f"harness_mode: got {report.harness_mode!r}, want {expect['harness_mode']!r}"
        )
    return errors