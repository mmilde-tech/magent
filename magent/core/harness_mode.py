# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Phase 3: collapse harness behavior to EDIT vs EXPLORE."""

from __future__ import annotations

from magent import config
from magent.core.fix_plan import FixPlanState
from magent.core.turn_mode import TurnModeState

HARNESS_EXPLORE = "explore"
HARNESS_EDIT = "edit"


def derive_harness_mode(state: TurnModeState, *, ask_mode: bool) -> str:
    if ask_mode or state.read_only_turn or state.vision_qa_turn or state.tool_free_turn:
        return HARNESS_EXPLORE
    return HARNESS_EDIT


def harness_activity_note(mode: str, *, max_iterations: int) -> str:
    if mode == HARNESS_EXPLORE:
        return f"Harness EXPLORE — inspect/explain (step budget {max_iterations})"
    return f"Harness EDIT — patch + validate (step budget {max_iterations})"


def max_iterations_harness(
    state: TurnModeState,
    *,
    ask_mode: bool,
    fix_plan: FixPlanState | None = None,
) -> int:
    mode = derive_harness_mode(state, ask_mode=ask_mode)
    if mode == HARNESS_EXPLORE:
        if state.vision_qa_turn:
            return min(6, config.MAX_READ_TURN_ITERATIONS)
        return config.MAX_READ_TURN_ITERATIONS
    base = config.MAX_HARNESS_EDIT_ITERATIONS
    if fix_plan is not None:
        open_n = len(fix_plan.open_issues())
        if open_n > 0:
            base = min(
                config.MAX_AGENT_ITERATIONS,
                base + min(24, open_n * config.HARNESS_EDIT_STEPS_PER_ISSUE),
            )
    return base


def max_iterations_with_fix_plan(
    report_max: int,
    fix_plan: FixPlanState | None,
) -> int:
    if not config.HARNESS_SIMPLE_MODES or fix_plan is None:
        return report_max
    open_n = len(fix_plan.open_issues())
    if open_n <= 0:
        return report_max
    extra = min(24, open_n * config.HARNESS_EDIT_STEPS_PER_ISSUE)
    ceiling = min(config.MAX_AGENT_ITERATIONS, config.MAX_HARNESS_EDIT_ITERATIONS)
    return min(ceiling, report_max + extra)