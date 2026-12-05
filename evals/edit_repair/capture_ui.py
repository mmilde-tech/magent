# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

from dataclasses import dataclass, field

from interface.terminal_ui import AgentUI


@dataclass
class EvalCaptureUI(AgentUI):
    lines: list[str] = field(default_factory=list)
    tool_log: list[dict] = field(default_factory=list)

    def _cap(self, tag: str, message: str) -> None:
        self.lines.append(f"{tag}: {message}")

    def status(self, message: str) -> None:
        self._cap("status", message)

    def error(self, message: str) -> None:
        self._cap("error", message)

    def activity_note(self, message: str) -> None:
        self._cap("note", message)

    def assistant_message(self, text: str) -> None:
        self._cap("assistant", text[:2000])

    def tool_call(self, name: str, args: str) -> None:
        self._cap("tool", f"{name} {args[:500]}")

    def tool_result(self, name: str, result: dict) -> None:
        self.tool_log.append({"name": name, "result": dict(result)})
        ok = result.get("success")
        err = result.get("error", "")
        self._cap("result", f"{name} success={ok} {str(err)[:300]}")

    def confirm_action(self, reason: str) -> bool:
        return True

    def confirm_project_test_run(self, reason: str, command: str) -> str:
        return "once"

    def confirm_full_shell(self, reason: str) -> bool:
        return True

    def confirm_package_install(self, req, reason: str) -> bool:
        return True

    def iteration_start(self, n: int) -> None:
        self._cap("iter", str(n))

    def begin_turn_activity(self) -> None:
        pass

    def end_turn_activity(self) -> None:
        pass

    def llm_wait_start(self, step: int, model_id: str, *, context_tokens_est: int = 0) -> None:
        self._cap("llm", f"step {step} model={model_id}")

    def llm_wait_tick(self, elapsed_sec: int, step: int, model_id: str) -> None:
        pass

    def llm_wait_end(self) -> None:
        pass

    def syntax_gate_summary(self, report) -> None:
        self._cap("gate", "syntax")

    def delivery_gate_summary(self, report) -> None:
        self._cap("gate", "delivery")

    def verify_gate_summary(self, report) -> None:
        self._cap("gate", "verify")

    def read_before_edit_summary(self, report) -> None:
        pass

    def turn_completion_summary(self, **kwargs) -> None:
        pass