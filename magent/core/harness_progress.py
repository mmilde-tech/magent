# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Extend step budget while a turn makes verifiable progress."""

from __future__ import annotations

from magent import config
from magent.interface.terminal_ui import AgentUI


def maybe_extend_step_budget(
    *,
    iter_limit: int,
    ui: AgentUI,
    reason: str,
) -> int:
    if not config.HARNESS_SIMPLE_MODES:
        return iter_limit
    bonus = config.HARNESS_PROGRESS_STEP_BONUS
    if bonus <= 0:
        return iter_limit
    cap = min(config.MAX_AGENT_ITERATIONS, config.MAX_HARNESS_EDIT_ITERATIONS)
    if iter_limit >= cap:
        return iter_limit
    new_limit = min(cap, iter_limit + bonus)
    if new_limit > iter_limit and hasattr(ui, "activity_note"):
        ui.activity_note(f"Progress ({reason}) — step budget → {new_limit}.")
    return new_limit