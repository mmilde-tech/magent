# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from typing import TYPE_CHECKING

from rich.markup import escape

from magent import config
from magent.config import (
    ACTIVITY_HEARTBEAT_LOG_SEC,
    MAX_QUEUED_PROMPTS,
    STREAM_PREVIEW_LOG_INTERVAL_SEC,
)
from magent.core.llm_stream_stats import StreamProgress, format_token_count, progress_status_suffix
from magent.interface.thinking_spinner import WAITING, stream_phase
from magent.interface.chat_palette import (
    ACCENT,
    CMD,
    ERROR,
    FG_DIM,
    FG_MUTED,
    DISPLAY_MARKUP,
    LABEL_AGENT,
    LABEL_TOOL,
    LABEL_USER,
    SUCCESS,
    log_section_break,
    timestamp,
)
from magent.security.package_install import PackageInstallRequest, format_package_install_prompt

if TYPE_CHECKING:
    from magent.interface.textual_app import MAgentApp


class TextualAgentUI:
    """AgentUI adapter that renders into a Textual RichLog (safe from worker threads)."""

    def __init__(self, app: MAgentApp) -> None:
        self.app = app
        self._llm_elapsed = 0
        self._last_heartbeat_log = 0
        self._last_live_hint = ""
        self._last_stream_hint_full = ""
        self._last_logged_hint = ""
        self._last_model_output_log_at = 0.0
        self._last_nudge_bucket = 0
        self._context_tokens_est = 0
        self._step = 0
        self._last_progress: StreamProgress | None = None
        self._stream_preview_ts: str | None = None
        self._log_section: str | None = None

    def _enter_log_section(self, name: str) -> None:
        """Start a visual block in the chat log (one thin rule between sections)."""
        if self._log_section == name:
            return
        if self._log_section is not None:
            self._write(log_section_break())
        self._log_section = name

    def _reset_log_sections(self) -> None:
        self._log_section = None

    def _call_ui(self, callback, *args, **kwargs) -> None:
        """Thread-safe UI update; no-op after Textual app has exited."""
        try:
            self.app.call_from_thread(callback, *args, **kwargs)
        except RuntimeError as exc:
            if "App is not running" in str(exc):
                return
            raise

    def _write(self, markup: str) -> None:
        main_tid = getattr(self.app, "_thread_id", None)
        if main_tid is not None and threading.get_ident() == main_tid:
            self.app.write_log(markup)
        else:
            self._call_ui(self.app.write_log, markup)

    def show_splash(self, **_kwargs) -> None:
        pass  # Textual layout shows status in sidebar

    def user_input_echo(self, text: str) -> None:
        self._enter_log_section("user")
        self._write(f"[bold {LABEL_USER}]You[/]\n[{FG_MUTED}]{escape(text)}[/]\n")

    def assistant_message(self, text: str) -> None:
        self._enter_log_section("agent")
        self._write(f"[bold]{DISPLAY_MARKUP}[/]\n[{FG_MUTED}]{escape(text)}[/]\n")

    def status(self, message: str) -> None:
        self._enter_log_section("activity")
        ts = datetime.now().strftime("%H:%M:%S")
        self._write(f"{timestamp(ts)} [{FG_DIM}]{escape(message)}[/]\n")

    def begin_turn_activity(self) -> None:
        self._reset_log_sections()
        self._step = 0
        self._last_progress = None
        self._call_ui(self.app.begin_turn_status)

    def end_turn_activity(self) -> None:
        self._call_ui(self.app.finish_activity_log)
        self._call_ui(self.app.refresh_context_memory)

    def session_tokens_updated(self) -> None:
        self._call_ui(self.app._refresh_sidebar)

    def _show_busy(self, verb: str, *, step: int | None = None, extra: str = "") -> None:
        """Status line after the spinner: ``Step N · tokens · <extra>``.

        No timer here: the spinner shows the request's time, and one timer is enough.
        """
        if step is not None:
            self._step = step
        parts = [f"[{ACCENT}]Step {self._step}[/]"] if self._step else []
        if config.LLM_SHOW_STREAM_TOKENS:
            stats = progress_status_suffix(self._last_progress, elapsed=False)
            if not stats and self._context_tokens_est and verb == WAITING:
                stats = f"ctx ~{format_token_count(self._context_tokens_est)}"
            if stats:
                parts.append(f"[{FG_DIM}]{escape(stats)}[/]")
        if extra:
            parts.append(f"[{FG_MUTED}]{escape(extra)}[/]")
        self._call_ui(self.app.set_busy_phase, verb, " · ".join(parts))

    def llm_wait_start(
        self, step: int, model_id: str, *, context_tokens_est: int = 0
    ) -> None:
        self._llm_elapsed = 0
        self._last_heartbeat_log = 0
        self._last_live_hint = ""
        self._last_stream_hint_full = ""
        self._last_logged_hint = ""
        self._last_model_output_log_at = 0.0
        self._last_nudge_bucket = 0
        self._last_progress = None
        self._stream_preview_ts = None
        self._call_ui(self.app.finalize_stream_preview_log)
        self._context_tokens_est = context_tokens_est
        self._call_ui(self.app.refresh_context_memory)
        short = model_id if len(model_id) <= 40 else "…" + model_id[-37:]
        # The model name is in the sidebar; the status line only says what is happening.
        self._show_busy(WAITING, step=step)
        ctx_note = (
            f" · context ~{format_token_count(context_tokens_est)} tok (est.)"
            if config.LLM_SHOW_STREAM_TOKENS and context_tokens_est
            else ""
        )
        self._activity_line(f"Step {step}: calling {config.MODEL_SERVER_NAME} ({short}){ctx_note}")

    def _status_bar_tail(self, hint: str, *, short: str) -> str:
        """Activity bar caption — not the full transcript (that lives in the chat log)."""
        if hint.startswith("Preparing tool(s):") or hint.startswith("Reading prompt"):
            return short
        if config.STREAM_VERBOSE:
            return "Streaming…"
        return short

    def llm_live_preview(
        self,
        hint: str,
        step: int,
        model_id: str,
        *,
        progress: StreamProgress | None = None,
    ) -> None:
        if config.STREAM_VERBOSE:
            short = hint
        else:
            cap = 100
            short = hint if len(hint) <= cap else hint[: cap - 1] + "…"
        self._last_live_hint = self._status_bar_tail(hint, short=short)
        self._last_stream_hint_full = hint
        self._last_progress = progress
        verb, extra = stream_phase(short, verbose=config.STREAM_VERBOSE)
        self._show_busy(verb, step=step, extra=extra)
        line = self._format_stream_hint(hint)
        if not line:
            return
        if line.startswith("Model output:"):
            self._maybe_log_stream_preview(short, line[13:].strip())
            return
        if short == self._last_logged_hint:
            return
        self._last_logged_hint = short
        self._activity_line(line)

    def _maybe_log_stream_preview(self, short: str, preview: str) -> None:
        """Throttle streaming assistant text into the copyable log (Cursor-style)."""
        if not preview:
            return
        verbose = config.STREAM_VERBOSE
        dedupe_key = preview if verbose else short
        if dedupe_key == self._last_logged_hint:
            return
        now = time.monotonic()
        interval = 0.25 if verbose else STREAM_PREVIEW_LOG_INTERVAL_SEC
        first = self._last_model_output_log_at == 0.0
        if not first and now - self._last_model_output_log_at < interval:
            return
        self._last_model_output_log_at = now
        self._last_logged_hint = dedupe_key
        cap = (
            config.STREAM_VERBOSE_LOG_MAX_CHARS
            if verbose
            else config.STREAM_PREVIEW_LOG_MAX_CHARS
        )
        shown = preview if len(preview) <= cap else preview[: cap - 1] + "…"
        if verbose:
            self._update_stream_preview_line(f"⋯ {shown}")
        else:
            self._activity_line(f"⋯ {shown}")

    def _update_stream_preview_line(self, message: str) -> None:
        if not self._stream_preview_ts:
            self._stream_preview_ts = datetime.now().strftime("%H:%M:%S")
        ts = self._stream_preview_ts
        markup = f"{timestamp(ts)} [{FG_MUTED}]{escape(message)}[/]"
        self._call_ui(self.app.update_stream_preview_log, markup)

    def _format_stream_hint(self, hint: str) -> str | None:
        if hint.startswith("Preparing tool(s):"):
            tools = hint.split(":", 1)[-1].strip()
            return f"Model selected tool(s): {tools}"
        if hint == "Reasoning…":
            return "Model reasoning (hidden until complete)…"
        if hint in ("waiting for first tokens…", "Composing response…"):
            return None
        if hint.startswith("Reading prompt"):
            return None
        return f"Model output: {hint}"

    def _wait_nudge_line(
        self, elapsed_sec: int, step: int, model_id: str, hint: str
    ) -> str | None:
        """Occasional chat line during long waits — not the same text every 20s."""
        bucket = elapsed_sec // 45
        if bucket <= 0 or bucket == self._last_nudge_bucket:
            return None
        self._last_nudge_bucket = bucket
        tail = model_id.split("/")[-1] if model_id else "model"
        if elapsed_sec < 90:
            return (
                f"{config.MODEL_SERVER_NAME} ({tail}) — {elapsed_sec}s on step {step}; "
                "first token often slow with big context"
            )
        if elapsed_sec < 180:
            return (
                f"Still on step {step} ({elapsed_sec}s) — "
                f"{hint[:70]}{'…' if len(hint) > 70 else ''}"
            )
        return (
            f"Long run {elapsed_sec}s on step {step} — Esc to stop, "
            "/clear trims context if needed"
        )

    def llm_wait_tick(self, elapsed_sec: int, step: int, model_id: str) -> None:
        self._llm_elapsed = elapsed_sec
        hint = self._last_live_hint or "waiting for first tokens…"
        short = hint if len(hint) <= 80 else hint[:79] + "…"
        # The status line is kept current by llm_live_preview and the spinner's own clock;
        # this heartbeat only adds an occasional note to the log during long waits.
        if elapsed_sec - self._last_heartbeat_log < ACTIVITY_HEARTBEAT_LOG_SEC:
            return
        self._last_heartbeat_log = elapsed_sec
        nudge = self._wait_nudge_line(elapsed_sec, step, model_id, short)
        if nudge:
            self._activity_line(nudge)

    def llm_wait_end(self) -> None:
        self._call_ui(self.app.finalize_stream_preview_log)
        self._stream_preview_ts = None
        if config.LLM_SHOW_STREAM_TOKENS and self._last_progress:
            p = self._last_progress
            out = p.completion_display()
            spd = p.speed_display()
            parts = []
            if out:
                label = f"{out} tok" if p.completion_tokens is not None else f"~{out} tok"
                parts.append(label)
            if p.elapsed_sec:
                parts.append(f"{p.elapsed_sec:.1f}s")
            if spd is not None:
                approx = "" if p.completion_tokens is not None else "~"
                parts.append(f"{approx}{spd:.1f} tok/s")
            if p.first_token_sec is not None:
                parts.append(f"TTFT {p.first_token_sec:.1f}s")
            if p.prompt_per_sec is not None:
                parts.append(f"prompt {p.prompt_per_sec:.0f} tok/s")
            if parts:
                self._activity_line(f"{config.MODEL_SERVER_NAME} — " + " · ".join(parts))
        if self._last_stream_hint_full and not self._last_stream_hint_full.startswith(
            "Reading prompt"
        ):
            tail = self._last_stream_hint_full
            if config.STREAM_VERBOSE:
                pass
            elif len(tail) > 120:
                tail = tail if len(tail) <= 480 else tail[:479] + "…"
                self._activity_line(f"⋯ Model step complete — {tail}")
            elif self._last_live_hint:
                self._activity_line(f"Model done — {self._last_live_hint}")
        elif self._last_live_hint:
            self._activity_line(f"Model done — {self._last_live_hint}")
        else:
            self._activity_line("Model responded — processing output…")

    def activity_note(self, message: str) -> None:
        self._activity_line(message)

    def step_timeline_event(self, event: str, label: str) -> None:
        self._call_ui(self.app.append_step_timeline, event, label)

    def fix_plan_update(self, state: object | None) -> None:
        from magent.core.fix_plan import fix_plan_sidebar_markup

        self._call_ui(
            self.app.update_fix_plan_sidebar,
            fix_plan_sidebar_markup(state),  # type: ignore[arg-type]
        )

    def _activity_line(self, message: str) -> None:
        self._enter_log_section("activity")
        ts = datetime.now().strftime("%H:%M:%S")
        self._call_ui(
            self.app.append_activity_log,
            f"{timestamp(ts)} [{FG_MUTED}]{escape(message)}[/]",
        )

    def iteration_start(self, n: int) -> None:
        # Step banner is logged once in llm_wait_start (avoid duplicate "Step N…" lines).
        pass

    def tool_call(self, name: str, args: str) -> None:
        from magent.interface.thinking_spinner import verb_for_tool

        # Model output is done: drop its token counter, keep the step and name the tool.
        self._last_progress = None
        self._show_busy(verb_for_tool(name), extra=name)
        self._enter_log_section("tool")
        try:
            pretty = json.dumps(json.loads(args), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            pretty = args
        self._write(
            f"[bold {LABEL_TOOL}]▸ {escape(name)}[/]\n[{FG_DIM}]{escape(pretty)}[/]\n"
        )

    def tool_result(self, name: str, result: dict) -> None:
        self._enter_log_section("tool")
        ok = result.get("success", False)
        mark = "✓" if ok else "✗"
        preview = json.dumps(result, indent=2, ensure_ascii=False)
        if len(preview) > 900:
            preview = preview[:900] + "…"
        color = SUCCESS if ok else ERROR
        self._write(f"[{color}]{mark} {escape(name)}[/]\n[{FG_DIM}]{escape(preview)}[/]\n")
        if name == "run_terminal" and not ok:
            hint = result.get("hint") or result.get("error")
            if isinstance(hint, str) and hint.strip():
                self._activity_line(
                    f"[yellow]Shell: {escape(hint.strip()[:220])}[/]"
                )
        check = result.get("syntax_check")
        if isinstance(check, dict) and check.get("path"):
            valid = check.get("valid")
            path = check.get("path", "")
            if valid is True:
                self._activity_line(f"syntax_check OK — {path}")
            elif valid is False:
                err = check.get("error") or "invalid"
                self._activity_line(f"syntax_check FAIL — {path}: {str(err)[:100]}")
            elif valid is None:
                self._activity_line(f"syntax_check UNKNOWN — {path} (no built-in validator)")

    def verify_gate_summary(self, report) -> None:
        if not hasattr(report, "activity_lines"):
            return
        for line in report.activity_lines():
            self._activity_line(line)

    def syntax_gate_summary(self, report) -> None:
        from magent.tools.verification import SyntaxGateReport

        if not isinstance(report, SyntaxGateReport):
            return
        for line in report.activity_lines():
            if "[MISSING FILE]" in line:
                self._activity_line(f"[yellow]{line}[/]")
            else:
                self._activity_line(line)

    def read_before_edit_summary(self, report) -> None:
        if not hasattr(report, "activity_lines"):
            return
        for line in report.activity_lines():
            if "FAIL" in line:
                self._activity_line(f"[{ERROR}]{escape(line)}[/]")
            elif "passed" in line.lower():
                self._activity_line(f"[{SUCCESS}]{escape(line)}[/]")
            else:
                self._activity_line(escape(line))

    def delivery_gate_summary(self, report) -> None:
        if not hasattr(report, "activity_lines"):
            return
        for line in report.activity_lines():
            if "FAIL" in line:
                self._activity_line(f"[{ERROR}]{escape(line)}[/]")
            elif "passed" in line.lower():
                self._activity_line(f"[{SUCCESS}]{escape(line)}[/]")
            else:
                self._activity_line(escape(line))

    def turn_completion_summary(
        self,
        *,
        modified_paths: list[str],
        trust,
        path_crosscheck: str | None = None,
        explore_read_turn: bool = False,
        mode_footer: str | None = None,
        fuzzy_edits: list[dict[str, str]] | None = None,
    ) -> None:
        from magent.core.turn_completion import format_turn_completion_block

        block = format_turn_completion_block(
            modified_paths,
            trust,
            path_crosscheck=path_crosscheck,
            explore_read_turn=explore_read_turn,
            mode_footer=mode_footer,
            fuzzy_edits=fuzzy_edits,
        )
        self._enter_log_section("completion")
        self._write(f"[bold {SUCCESS}]Completion[/]\n[{FG_MUTED}]{escape(block)}[/]\n")

    def stream_token(self, token: str) -> None:
        self._write(escape(token))

    def end_stream(self) -> None:
        self._write("\n")

    def confirm_action(self, reason: str) -> bool:
        self._enter_log_section("activity")
        return self.app.ask_confirm("Confirm", reason, allow_always=False)

    def confirm_project_test_run(self, reason: str, command: str) -> str:
        self._enter_log_section("activity")
        ok = self.app.ask_confirm(
            "Project tests", reason, allow_always=True, always_hint="run this test command without asking here"
        )
        if not ok:
            return "cancel"
        if getattr(self.app, "_confirm_allow_always", False):
            return "always"
        return "once"

    def confirm_skill_use(self, reason: str) -> str:
        self._enter_log_section("activity")
        if not self.app.ask_confirm(
            "Skill", reason, allow_always=True, always_hint="use this skill without asking (/skills to undo)"
        ):
            return "cancel"
        return "always" if getattr(self.app, "_confirm_allow_always", False) else "once"

    def confirm_full_shell(self, reason: str) -> bool:
        if self.app.session.full_shell_auto_allow:
            return True
        self._enter_log_section("activity")
        return self.app.ask_confirm("FULL access", reason, allow_always=True)

    def confirm_package_install(self, req: PackageInstallRequest, reason: str) -> bool:
        body = reason or format_package_install_prompt(req)
        if req.global_install:
            body += "\n\n⚠ GLOBAL / user-site install"
        self._enter_log_section("activity")
        return self.app.ask_confirm("Package install", body, allow_always=False)

    def error(self, message: str) -> None:
        self._enter_log_section("error")
        self._write(f"[bold {ERROR}]Error[/] [{FG_MUTED}]{escape(message)}[/]\n")

    def models_table(self, llms, current: str | None) -> None:
        lines = []
        for i, m in enumerate(llms, 1):
            tags = []
            if m.loaded:
                tags.append("loaded")
            if current and m.id == current:
                tags.append("current")
            lines.append(f"  [{i}] {m.id} ({', '.join(tags)})" if tags else f"  [{i}] {m.id}")
        self._write("[bold]Models[/]\n" + escape("\n".join(lines)))

    def sessions_table(self, rows, current_id: str | None) -> None:
        if not rows:
            self.status("No saved sessions.")
            return
        lines = []
        for r in rows:
            mark = " ◀" if current_id and r.get("id") == current_id else ""
            lines.append(f"{r.get('id')}  {r.get('title','')[:36]}  {r.get('updated_at','')[:19]}{mark}")
        self._write(
            "[bold]Sessions[/] [dim](Ctrl+Shift+A copy log, then /resume id)[/]\n"
            + escape("\n".join(lines))
            + "\n"
        )

    def show_diff(self, text: str) -> None:
        self._write(f"[bold {LABEL_AGENT}]Diff[/]\n[{FG_DIM}]{escape(text[:6000])}[/]")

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
        note = " [dim](truncated — use /diff)[/]" if truncated else ""
        self._enter_log_section("tool")
        header = (
            f"[bold {LABEL_TOOL}]{escape(path)}[/] "
            f"[{SUCCESS}]+{added}[/] [{ERROR}]-{removed}[/]{note}\n"
        )
        self._write(header + format_diff_markup(body) + "\n")
        self._activity_line(f"Diff {path} (+{added} -{removed})")

    def show_memory(self, title: str, body: str) -> None:
        preview = body if len(body) < 3500 else body[:3500] + "…"
        self._write(f"[bold]{escape(title)}[/]\n{escape(preview)}\n")

    def help_text(self) -> None:
        c = CMD
        d = FG_DIM
        self._write(
            f"\n[bold {LABEL_AGENT}]Commands[/] [{d}](type at the prompt)[/]\n\n"
            f"[{c}]/help[/]  [{c}]/doctor[/]  [{c}]/verbose[/]  [{c}]/smoke[/]  "
            f"[{c}]/verify[/]  [{c}]/status[/]  "
            f"[{c}]/settings[/]  [{c}]/mcp[/]  [{c}]/skills[/]  "
            f"[{c}]/plan[/]  [{c}]/ask[/]  [{c}]/act[/]  "
            f"[{c}]/attach[/]  [{c}]/model[/]  [{c}]/workspace[/]  [{c}]/permissions[/]\n"
            f"[{c}]/clear[/]  [{c}]/new[/]  [{c}]/sessions[/]  [{c}]/resume[/]  "
            f"[{c}]/history[/]\n"
            f"[{c}]/diff[/]  [{c}]/rollback[/]  [{c}]/undo[/]  [{c}]/memory[/]  "
            f"[{c}]/project[/]  [{c}]/project analyze[/]\n"
            f"[{c}]/exit[/]\n\n"
            f"[{d}]Copy: transcript → drag → Ctrl+C (Ctrl+Shift+A = all). "
            f"Esc stop · Ctrl+Shift+Q or /exit quit (Ctrl+Q often goes to VS Code). "
            f"F3 sidebar drag/collapse · F2 screenshot · F1 help[/]\n"
        )
