# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Stable public surface for external hosts (e.g. mAgent Desktop bridge).

Import from here instead of deep core modules when integrating a new UI host.
"""

from __future__ import annotations

from core.execution_loop import AgentRunResult, AgentSession
from core.startup import bootstrap
from core.turn_repair import repair_orphan_tool_calls
from core.turn_setup import setup_turn
from interface.ui_protocol import AGENT_UI_METHODS, llm_wait_start_signature_ok

__all__ = [
    "AGENT_UI_METHODS",
    "AgentRunResult",
    "AgentSession",
    "bootstrap",
    "llm_wait_start_signature_ok",
    "repair_orphan_tool_calls",
    "setup_turn",
]