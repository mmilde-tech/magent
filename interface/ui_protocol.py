# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Shared surface for classic, Textual, overlay, and test capture UIs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol, runtime_checkable

from config import PermissionMode

# Methods the execution loop and gates rely on (do not rename without updating all UIs).
AGENT_UI_METHODS: tuple[str, ...] = (
    "show_splash",
    "status",
    "error",
    "activity_note",
    "assistant_message",
    "tool_call",
    "tool_result",
    "iteration_start",
    "begin_turn_activity",
    "end_turn_activity",
    "llm_wait_start",
    "llm_wait_tick",
    "llm_wait_end",
    "confirm_action",
    "confirm_full_shell",
    "confirm_package_install",
    "syntax_gate_summary",
    "delivery_gate_summary",
    "verify_gate_summary",
    "read_before_edit_summary",
    "turn_completion_summary",
    "stream_token",
    "end_stream",
)


@runtime_checkable
class AgentUiProtocol(Protocol):
    def status(self, message: str) -> None: ...
    def activity_note(self, message: str) -> None: ...
    def llm_wait_start(
        self, step: int, model_id: str, *, context_tokens_est: int = 0
    ) -> None: ...
    def llm_wait_tick(self, elapsed_sec: int, step: int, model_id: str) -> None: ...
    def llm_wait_end(self) -> None: ...
    def confirm_action(self, reason: str) -> bool: ...
    def confirm_full_shell(self, reason: str) -> bool: ...
    def syntax_gate_summary(self, report: Any) -> None: ...
    def verify_gate_summary(self, report: Any) -> None: ...
    def delivery_gate_summary(self, report: Any) -> None: ...


def llm_wait_start_signature_ok(callable_obj: Any) -> bool:
    import inspect

    sig = inspect.signature(callable_obj)
    return "context_tokens_est" in sig.parameters