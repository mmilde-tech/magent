# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Collect slash-command output for a modal overlay (does not write to the live chat log)."""

from __future__ import annotations

from rich.markup import escape

from magent.interface.chat_palette import CMD, DISPLAY_NAME, ERROR, FG_DIM, LABEL_AGENT, LABEL_TOOL, SUCCESS
from magent.interface.terminal_ui import AgentUI
from magent.security.package_install import PackageInstallRequest


class OverlayCollectUI(AgentUI):
    """Minimal AgentUI that accumulates Rich markup for PassiveCommandScreen."""

    def __init__(self) -> None:
        self._chunks: list[str] = []

    def _add(self, markup: str) -> None:
        if markup:
            self._chunks.append(markup)

    def as_markup(self) -> str:
        return "\n".join(self._chunks)

    def show_splash(self, **_kwargs) -> None:
        pass

    def user_input_echo(self, text: str) -> None:
        pass

    def assistant_message(self, text: str) -> None:
        self._add(f"[bold {LABEL_AGENT}]{DISPLAY_NAME}[/]\n{escape(text)}\n")

    def status(self, message: str) -> None:
        self._add(f"[{FG_DIM}]{escape(message)}[/]")

    def error(self, message: str) -> None:
        self._add(f"[bold {ERROR}]{escape(message)}[/]")

    def help_text(self) -> None:
        c = CMD
        d = FG_DIM
        self._add(
            f"[bold {LABEL_AGENT}]Commands[/] [{d}](type at the prompt)[/]\n\n"
            f"[{c}]/help[/]  [{c}]/doctor[/]  [{c}]/server[/]  [{c}]/mcp[/]  [{c}]/smoke[/]  [{c}]/smokefix[/]  [{c}]/verify[/]  [{c}]/status[/]  "
            f"[{c}]/plan[/]  [{c}]/ask[/]  [{c}]/act[/]  "
            f"[{c}]/attach[/]  [{c}]/model[/]  [{c}]/workspace[/]  [{c}]/permissions[/]\n"
            f"[{c}]/clear[/]  [{c}]/new[/]  [{c}]/sessions[/]  [{c}]/resume[/]  "
            f"[{c}]/history[/]\n"
            f"[{c}]/diff[/]  [{c}]/rollback[/]  [{c}]/undo[/]  [{c}]/memory[/]  "
            f"[{c}]/project[/]  [{c}]/project analyze[/]\n"
            f"[{c}]/exit[/]\n\n"
            f"[{d}]While a task runs, read-only commands (/help, /status, …) open this "
            f"overlay — Esc closes it without stopping the task.[/]\n"
        )

    def models_table(self, llms, current: str | None) -> None:
        lines = []
        for i, m in enumerate(llms, 1):
            tags = []
            if m.loaded:
                tags.append("loaded")
            if current and m.id == current:
                tags.append("current")
            lines.append(f"  [{i}] {m.id} ({', '.join(tags)})" if tags else f"  [{i}] {m.id}")
        self._add("[bold]Models[/]\n" + escape("\n".join(lines)))

    def sessions_table(self, rows, current_id: str | None) -> None:
        if not rows:
            self.status("No saved sessions.")
            return
        lines = []
        for r in rows:
            mark = " ◀" if current_id and r.get("id") == current_id else ""
            lines.append(f"{r.get('id')}  {r.get('title', '')[:36]}  {r.get('updated_at', '')[:19]}{mark}")
        self._add(
            "[bold]Sessions[/]\n" + escape("\n".join(lines)) + "\n"
        )

    def show_diff(self, text: str) -> None:
        self._add(f"[bold {LABEL_AGENT}]Diff[/]\n[{FG_DIM}]{escape(text[:6000])}[/]")

    def show_edit_diff(self, info: dict) -> None:
        from magent.config import MAX_EDIT_DIFF_LINES
        from magent.security.diff_format import format_diff_markup, truncate_unified_diff

        path = info.get("path", "?")
        raw = info.get("diff", "")
        if raw in ("(no textual difference)", "(no backup — file was not modified via agent yet)"):
            self.status(f"{path} — {raw}")
            return
        added = int(info.get("lines_added", 0))
        removed = int(info.get("lines_removed", 0))
        body, truncated = truncate_unified_diff(raw, MAX_EDIT_DIFF_LINES, path=path)
        note = " [dim](truncated)[/]" if truncated else ""
        header = (
            f"[bold {LABEL_TOOL}]{escape(path)}[/] "
            f"[{SUCCESS}]+{added}[/] [{ERROR}]-{removed}[/]{note}\n"
        )
        self._add(header + format_diff_markup(body) + "\n")

    def show_memory(self, title: str, body: str) -> None:
        preview = body if len(body) < 3500 else body[:3500] + "…"
        self._add(f"[bold]{escape(title)}[/]\n{escape(preview)}\n")

    def confirm_project_test_run(self, reason: str, command: str) -> str:
        return "once" if self.confirm_action(reason) else "cancel"

    def confirm_action(self, reason: str) -> bool:
        self.error("Cannot confirm actions from overlay — wait for the task or use Esc.")
        return False

    def confirm_full_shell(self, reason: str) -> bool:
        return self.confirm_action(reason)

    def confirm_skill_use(self, reason: str) -> str:
        return "once" if self.confirm_action(reason) else "cancel"

    def confirm_package_install(self, req: PackageInstallRequest, reason: str) -> bool:
        return self.confirm_action(reason)

    def begin_turn_activity(self) -> None:
        pass

    def end_turn_activity(self) -> None:
        pass

    def session_tokens_updated(self) -> None:
        pass

    def llm_wait_start(self, step: int, model_id: str, *, context_tokens_est: int = 0) -> None:
        pass

    def llm_wait_tick(self, elapsed: int, step: int, model_id: str) -> None:
        pass

    def llm_wait_done(self, step: int, model_id: str, *, progress=None) -> None:
        pass

    def llm_wait_end(self) -> None:
        """Execution loop uses llm_wait_end after streaming."""
        pass

    def llm_live_preview(self, hint: str, step: int, model_id: str, *, progress=None) -> None:
        pass

    def iteration_start(self, n: int) -> None:
        pass

    def tool_call(self, name: str, args: str) -> None:
        pass

    def tool_result(self, name: str, result: dict) -> None:
        pass

    def verify_gate_summary(self, report) -> None:
        if hasattr(report, "activity_lines"):
            for line in report.activity_lines():
                self.status(line)

    def syntax_gate_summary(self, report) -> None:
        from magent.tools.verification import SyntaxGateReport

        if not isinstance(report, SyntaxGateReport):
            return
        for line in report.activity_lines():
            self.status(line)

    def read_before_edit_summary(self, report) -> None:
        if hasattr(report, "activity_lines"):
            for line in report.activity_lines():
                self.status(line)

    def delivery_gate_summary(self, report) -> None:
        if hasattr(report, "activity_lines"):
            for line in report.activity_lines():
                self.status(line)

    def turn_completion_summary(
        self,
        *,
        modified_paths: list[str],
        trust,
        path_crosscheck: str | None = None,
        explore_read_turn: bool = False,
    ) -> None:
        from magent.core.turn_completion import format_turn_completion_block

        self.status(
            format_turn_completion_block(
                modified_paths,
                trust,
                path_crosscheck=path_crosscheck,
                explore_read_turn=explore_read_turn,
            )[:500]
        )

    def stream_token(self, token: str) -> None:
        pass

    def end_stream(self) -> None:
        pass

    def activity_note(self, text: str) -> None:
        self.status(text)

    def step_timeline_event(self, event: str, label: str) -> None:
        self.status(f"│ {label}")