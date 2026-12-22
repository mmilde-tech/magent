# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Harness suffix: structured fix plan before edits (Cline-style discipline)."""

from __future__ import annotations

from magent import config
from magent.core.intent_signals import user_fix_intent
from magent.core.issue_ledger import FIXED_LINE_HINT

_TAG = "[mAgent fix plan]"


def fix_plan_turn_suffix(user_text: str, *, ask_mode: bool) -> str:
    if ask_mode or not config.FIX_PLAN_ENABLED:
        return ""
    if _TAG in user_text:
        return ""
    if not user_fix_intent(user_text):
        return ""
    return (
        "\n\n---\n"
        f"{_TAG} Before editing, call report_issues once with 1–5 items "
        "(id, file, symbol_or_lines, problem, fix). "
        "Then fix only the current open issue; validate_syntax after each change. "
        "Do not declare done while report_issues items are still open. "
        + FIXED_LINE_HINT
    )