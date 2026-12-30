# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import copy
import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from magent import config
from magent.config import (
    MAX_WORK_CLAIM_RETRIES,
    PermissionMode,
    TURN_BUDGET_WARN_RATIO,
)
from magent.core.llm_chat import complete_chat
from magent.core.openai_client import create_lm_studio_client
from magent.core import lmstudio
from magent.core.context_manager import estimate_message_chars, repair_tool_arguments, trim_context
from magent.core.llm_errors import friendly_llm_error, is_context_size_llm_error
from magent.core.llm_retry import is_transient_llm_error
from magent.core.tool_batch_guidance import ToolBatchGuidance
from magent.core.turn_repair import (
    cap_tool_result,
    parse_tool_arguments,
    repair_orphan_tool_calls,
    sanitize_tool_history,
)
from magent.core.llm_stream_stats import SessionTokenTotals, StreamProgress, chars_to_token_estimate
from magent.core.conversation import (
    augment_user_text_for_read_turn,
    augment_user_text_for_vision_fix,
    augment_user_text_for_vision_qa,
    build_system_prompt_for_turn,
)
from magent.core.persist_ui import PersistResult
from magent.core.file_digest import record_path_read_digest
from magent.core.llm_structured_tools import apply_llama_tool_hardening
from magent.core.structured_tool_policy import StructuredToolTurnState
from magent.core.step_trace import StepRecorder, active_recorder, loop_reflection_message
from magent.core.turn_trace import log_turn_begin, log_turn_end, new_turn_trace_id
from magent.core.read_before_edit import (
    ReadBeforeEditGateReport,
    auto_satisfy_read_before_edit,
    read_before_edit_auto_satisfy_allowed,
    read_before_edit_block_reason,
    record_path_read,
    record_path_read_window,
    wrote_whole_file,
)
from magent.core.turn_completion import (
    DeliveryGateReport,
    TurnTrustReport,
    assistant_disk_path_crosscheck,
)
from magent.core.turn_mode import TurnModeReport
from magent.core.turn_setup import setup_turn
from magent.core.turn_gates import (
    ActReportGateCounters,
    DeliveryGateCounters,
    ReadBeforeEditGateCounters,
    RuntimeVerifyGateCounters,
    SyntaxGateCounters,
    TargetFileGateCounters,
    TestRegressionGateCounters,
    TypecheckGateCounters,
    UndefinedNamesGateCounters,
    VerifyGateCounters,
    WebSmokeGateCounters,
    WorkClaimGateCounters,
    run_web_smoke_gate,
)
from magent.core.turn_end_gates import TurnEndGateContext, run_turn_end_gates
from magent.core.turn_guidance import push_guidance
from magent.core.syntax_remediation import (
    apply_syntax_autofixes,
    patch_failure_extra_hint,
    remediation_hints,
)
from magent.tools.verification import evaluate_syntax_gate
from magent.core.edit_file_scope import (
    edit_file_scope_user_suffix,
    edit_scope_block_message,
    parse_user_edit_file_scope,
    path_allowed_by_edit_scope,
)
from magent.core.browser_proof import NOT_PROVEN, NOT_PROVEN_NOTE, BrowserProof
from magent.core.edit_turn_guidance import web_repair_user_suffix
from magent.core.intent_signals import (
    turn_scope_user_suffix,
    user_contrast_edit_task,
    user_minimal_edit_scope,
    user_read_only_intent,
    user_has_edit_intent,
    user_vision_qa_intent,
    user_scoped_edit_turn,
    user_smoke_fixup_turn,
    user_visual_qa_intent,
    user_wants_smoke_driven_fixes,
    user_revert_turn,
    user_web_repair_turn,
)
from magent.core.turn_integrity import (
    snapshot_file_digests_for_delivery,
    user_explore_read_intent,
    user_fix_intent,
    work_claim_nudge,
    work_claim_without_disk_edit,
)
from magent.core.vision import build_user_content, model_supports_vision
from magent.core.vision_bridge import apply_vision_bridge_for_text_model, vision_bridge_configured
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.interface.terminal_ui import AgentUI
from magent.memory.session_memory import SessionRecord
from magent.security.backups import BackupStore
from magent.security.autonomous import AutonomousDecision, autonomous_tool_decision, is_autonomous
from magent.security.confirm import outside_read_request, tool_needs_confirmation
from magent.security import internet
from magent.core.internet_gate import network_decision
from magent.security.permissions import can_run_shell
from magent.tools.verification import EDIT_TOUCH_TOOLS


from magent.core.text_sanitize import strip_think_blocks  # noqa: E402
from magent.core.verify_loop_guard import (
    REDUNDANT_SMOKE_RESULT,
    REDUNDANT_VALIDATE_RESULT,
    redundant_runtime_verify_result,
    VERIFIED_DONE_GUIDANCE,
    is_verify_only_tool_batch,
    should_finish_after_verify_tools,
    should_stop_redundant_verify_loop,
    verify_batch_all_ok,
    verified_done_fallback_summary,
)


# Model promised work in prose but returned no tool_calls — common with some local LLMs.
_PROMISED_ACTION = re.compile(
    r"(?i)\b("
    r"i(?:'| a)?m (?:now )?(?:execut|attempt|trying|appl|updat|fix|remov|chang|work)|"
    r"i will (?:now )?(?:execut|attempt|try|appl|updat|fix|remov|chang|continu)|"
    r"(?:please )?stand by|"
    r"let me (?:try|fix|update|apply|remov)|"
    r"executing (?:this|the|that)|"
    r"attempting (?:to|one)|"
    r"proceeding (?:to|with)|"
    r"next,? i(?:'ll| will)|"
    r"one (?:more|last) (?:time|try|attempt)"
    r")\b"
)

_DONE_HINT = re.compile(
    r"(?i)\b("
    r"(?:task |work )?(?:is )?(?:done|complete|finished)|"
    r"all set|"
    r"no further (?:action|changes)|"
    r"let me know if"
    r")\b"
)

MAX_AUTO_CONTINUE = 4
# Third identical tool call in one turn is a loop, not progress.
MAX_IDENTICAL_TOOL_CALLS = 3
_IDENTICAL_TOOL_NUDGE_AT = 2
_MAX_INVALID_TOOL_JSON_PER_TURN = 3

def tool_call_signature(name: str, arguments: str) -> str:
    try:
        parsed = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError:
        parsed = arguments
    return json.dumps({"name": name, "arguments": parsed}, sort_keys=True, ensure_ascii=False)


def _log_shell_output(
    ui: AgentUI,
    result: dict[str, Any],
    *,
    after_allow: bool = False,
) -> None:
    err_text = str(result.get("error", "") or "")
    if not result.get("success") and (
        "denied" in err_text.lower() or "cancelled by user" in err_text.lower()
    ):
        ui.activity_note(f"Shell not executed — {err_text[:160]}")
        return
    cmd = str(result.get("command", ""))[:120]
    code = result.get("exit_code")
    out = (result.get("stdout") or "").strip().splitlines()
    err = (result.get("stderr") or "").strip().splitlines()
    preview: list[str] = []
    preview.extend(out[:4])
    if err:
        preview.append(f"stderr: {err[0][:120]}")
    hint = str(result.get("hint", "") or "").strip()
    if hint:
        preview.insert(0, hint[:160])
    if not preview and not result.get("success"):
        preview.append(err_text[:120] if err_text else "no output")
    if preview:
        if result.get("success"):
            head = "Shell OK"
        elif after_allow:
            head = "Shell ran (Allow) but failed"
        else:
            head = "Shell ran but failed"
        ui.activity_note(
            f"{head} · exit {code} · {cmd} → " + " | ".join(preview)[:400]
        )


def identical_tool_call_should_stop(seen_count: int, tool_name: str = "") -> bool:
    # A repeated edit meets the same file and the same checks, so it fails the same way.
    if tool_name in ("restore_file", "write_file", "edit_file", "apply_patch", "replace_lines", "replace_block"):
        return seen_count >= 2
    return seen_count > MAX_IDENTICAL_TOOL_CALLS


def _sanitize_messages_for_persist(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop reasoning blocks from stored assistant text (smaller sessions, less re-sent noise)."""
    from magent.core.harness_user_suffix import strip_harness_suffixes_from_all_user_messages

    out: list[dict[str, Any]] = []
    for m in strip_harness_suffixes_from_all_user_messages(messages):
        if not isinstance(m, dict):
            continue
        m2 = dict(m)
        role = m2.get("role")
        content = m2.get("content")
        if role == "assistant" and isinstance(content, str) and content.strip():
            cleaned = strip_think_blocks(content)
            if cleaned.strip():
                m2["content"] = cleaned
        out.append(m2)
    return out


def assistant_promised_action_without_tools(text: str) -> bool:
    t = text.strip()
    if not t or len(t) < 12:
        return False
    if _DONE_HINT.search(t):
        return False
    return bool(_PROMISED_ACTION.search(t))


def empty_reply_should_auto_continue(
    *,
    iteration: int,
    user_text: str,
    ask_mode: bool,
) -> bool:
    """Local models sometimes return no tool_calls and no visible text after a tool step."""
    if ask_mode:
        return False
    if iteration > 1:
        return True
    return user_fix_intent(user_text)


def reply_hit_length_limit(progress: object) -> bool:
    """True when the model hit max_tokens (finish_reason=length)."""
    return getattr(progress, "finish_reason", None) == "length"


def reply_truncated_while_thinking(progress: object) -> bool:
    """Length limit on a reply without tools or text - typically all reasoning."""
    return reply_hit_length_limit(progress)


@dataclass
class AgentRunResult:
    finished: bool
    assistant_text: str = ""
    iterations: int = 0
    error: str | None = None


@dataclass
class _PassOutcome:
    """What one pass over the task left behind (see AgentSession.run_turn)."""

    plan: Any = None
    edits: int = 0
    step_limit: bool = False
    edit_turn: bool = False
    touched: set[str] = field(default_factory=set)
    issues_closed: int = 0
    resumed: bool = False


@dataclass
class AgentSession:
    workspace: Path
    model_id: str
    permission: PermissionMode
    streaming: bool = True
    stream_verbose: bool = True
    planning_mode: bool = False
    ask_mode: bool = False
    permission_stash: PermissionMode | None = None
    pending_images: list[Path] = field(default_factory=list)
    allowed_shell_commands: set[str] = field(default_factory=set)
    # User chose "Allow always" on a FULL-shell prompt — skip further shell confirms this session.
    full_shell_auto_allow: bool = False
    # Paths outside the workspace the user approved for reading this session.
    read_grants: set[Path] = field(default_factory=set)
    # (kind, exact detail) of online actions the user approved this session (internet switch).
    internet_approved: set[tuple[str, str]] = field(default_factory=set)
    messages: list[dict[str, Any]] = field(default_factory=list)
    session_record: SessionRecord | None = None
    token_totals: SessionTokenTotals = field(default_factory=SessionTokenTotals)
    backups: BackupStore = field(init=False)
    client: Any = field(init=False)
    cancel_event: threading.Event = field(init=False)
    _client_closed: bool = field(default=False, repr=False)
    _turn_messages_backup: list[dict[str, Any]] | None = field(default=None, repr=False)
    startup_notices: list[str] = field(default_factory=list)
    last_turn_trust: TurnTrustReport | None = None
    last_turn_mode: TurnModeReport | None = None
    last_turn_touched: set[str] = field(default_factory=set)
    paths_read_session: set[str] = field(default_factory=set)
    path_read_digests_session: dict[str, str] = field(default_factory=dict)
    _turn_undo_marks: list[int] = field(default_factory=list)
    _last_context_compact_at: float = 0.0
    _last_prompt_token_est: int = 0
    _turn_tool_schemas: list[dict] | None = None
    active_turns: int = field(default=0, repr=False)
    _pass: _PassOutcome = field(default_factory=_PassOutcome, repr=False)

    @property
    def turn_running(self) -> bool:
        return self.active_turns > 0

    def __post_init__(self) -> None:
        self.workspace = self.workspace.expanduser().resolve()
        self.client = create_lm_studio_client()
        self.cancel_event = threading.Event()
        self.backups = BackupStore(self.workspace)
        self._hydrate_token_totals()

    def _hydrate_token_totals(self) -> None:
        rec = self.session_record
        if not rec:
            return
        self.token_totals = SessionTokenTotals(
            prompt_in=rec.token_prompt_in,
            completion_out=rec.token_completion_out,
            llm_calls=rec.token_llm_calls,
            uses_estimates=rec.token_uses_estimates,
        )

    def record_llm_usage(self, progress: StreamProgress) -> None:
        self.token_totals.add(progress)
        if self.session_record:
            self.session_record.token_prompt_in = self.token_totals.prompt_in
            self.session_record.token_completion_out = self.token_totals.completion_out
            self.session_record.token_llm_calls = self.token_totals.llm_calls
            self.session_record.token_uses_estimates = self.token_totals.uses_estimates

    def _note_llm_usage(self, ui: AgentUI, progress: StreamProgress) -> None:
        self.record_llm_usage(progress)
        if hasattr(ui, "session_tokens_updated"):
            ui.session_tokens_updated()

    def signal_cancel(self) -> None:
        """Abort in-flight LM Studio HTTP stream (server stops when client disconnects)."""
        self.cancel_event.set()
        try:
            self.client.close()
        except Exception:
            pass
        self._client_closed = True

    def _ensure_client(self) -> None:
        if self._client_closed:
            self.client = create_lm_studio_client()
            self._client_closed = False
        if not self.messages:
            self.refresh_system_prompt()

    def refresh_system_prompt(self) -> None:
        prompt = build_system_prompt_for_turn(
            self.workspace,
            self.permission,
            planning=self.planning_mode,
            asking=self.ask_mode,
            model_id=self.model_id,
        )
        if self.messages and self.messages[0].get("role") == "system":
            self.messages[0] = {"role": "system", "content": prompt}
        else:
            self.messages.insert(0, {"role": "system", "content": prompt})

    def trim_messages(self, ui: AgentUI | None = None, *, force_shrink: bool = False) -> None:
        def _warn(msg: str) -> None:
            if ui is not None:
                ui.status(msg)

        def _activity(msg: str) -> None:
            if ui is not None and hasattr(ui, "activity_note"):
                ui.activity_note(msg)

        def _compact(msgs, target: int):
            from magent import config
            from magent.core.context_compact import try_llm_compact_context

            if not config.LLM_CONTEXT_COMPACT_ENABLED or self.cancel_event.is_set():
                return msgs, False
            self._ensure_client()

            def _done() -> None:
                self._last_context_compact_at = time.monotonic()

            return try_llm_compact_context(
                self.client,
                self.model_id,
                msgs,
                target,
                last_compact_at=self._last_context_compact_at,
                force=force_shrink,
                on_compact_done=_done,
                on_activity=_activity,
                on_warn=_warn,
                record_usage=self.record_llm_usage,
            )

        def _unpin_read(path: str) -> None:
            norm = path.replace("\\", "/")
            turn_reads = getattr(self, "_turn_paths_read", None)
            if turn_reads is not None:
                turn_reads.discard(norm)

        self.messages = trim_context(
            self.messages,
            model_id=self.model_id,
            tool_schemas=self._turn_tool_schemas,
            force_shrink=force_shrink,
            on_warn=_warn,
            compact=_compact if config.LLM_CONTEXT_COMPACT_ENABLED else None,
            preserve_tool_call_ids=getattr(self, "_pinned_read_tool_ids", None),
            on_read_unpinned=_unpin_read,
        )

    def _complete_read_turn_summary(self, ui: AgentUI, *, step: int) -> tuple[str, int]:
        """One text-only model call after the read-turn tool budget — no error to the user."""
        push_guidance(
            self.messages,
            "Read-turn tool budget reached. Do not call any tools. "
            "Reply now with a clear summary from the files you already read: "
            "structure, main entry points, and how the pieces fit together. "
            "Note anything you did not open if the user may want a follow-up.",
        )
        self.trim_messages(ui)
        ui.activity_note("Writing read-turn summary (no more tools)…")
        ctx_est = chars_to_token_estimate(estimate_message_chars(self.messages))
        self._last_prompt_token_est = ctx_est
        ui.llm_wait_start(step, self.model_id, context_tokens_est=ctx_est)
        summary = ""
        extra_iters = 0
        try:
            use_stream = bool(self.streaming and config.LLM_STREAM_RESPONSE)

            def _on_live(hint: str, progress) -> None:
                if hasattr(ui, "llm_live_preview"):
                    ui.llm_live_preview(hint, step, self.model_id, progress=progress)

            message, llm_err, llm_progress = complete_chat(
                self.client,
                model=self.model_id,
                messages=self.messages,
                tools=None,
                stream=use_stream,
                on_live=_on_live,
                should_cancel=self.cancel_event.is_set,
            )
            extra_iters = 1
            if llm_err and use_stream:
                message, llm_err, llm_progress = complete_chat(
                    self.client,
                    model=self.model_id,
                    messages=self.messages,
                    tools=None,
                    stream=False,
                    on_live=_on_live,
                    should_cancel=self.cancel_event.is_set,
                )
            if self.cancel_event.is_set() or llm_err == "Cancelled":
                return "", extra_iters
            if llm_err or message is None:
                return "", extra_iters
            self._note_llm_usage(ui, llm_progress)
            raw = message.content or ""
            summary = strip_think_blocks(raw)
            if raw:
                self.messages.append({"role": "assistant", "content": raw})
            if summary:
                ui.assistant_message(summary)
        finally:
            ui.llm_wait_end()
        return summary, extra_iters

    def finish_successful_turn(
        self,
        ui: AgentUI,
        *,
        user_text: str,
        assistant_text: str,
        touched_paths: set[str],
        turn_trust: TurnTrustReport,
        iteration: int,
        fix_plan_state: object | None = None,
        run_check_passed: bool = False,
        fuzzy_edits: list[dict[str, str]] | None = None,
    ) -> AgentRunResult:
        from magent.core.edit_evals_autocheck import post_turn_auto_plumbing
        from magent.core.fix_plan import resolve_open_issues_on_turn_success
        from magent.core.issue_ledger import parse_fixed_ids

        open_before = len(fix_plan_state.open_issues()) if fix_plan_state else 0
        resolve_open_issues_on_turn_success(
            fix_plan_state,
            syntax_gate=turn_trust.syntax,
            runtime_verify=(
                "passed"
                if turn_trust.browser_proof == "passed" and turn_trust.runtime_verify != "failed"
                else "skipped"
                if turn_trust.browser_proof == NOT_PROVEN and turn_trust.runtime_verify == "passed"
                else turn_trust.runtime_verify
            ),
            touched_paths=touched_paths,
            project_tests=turn_trust.project_tests,
            verify_hooks=turn_trust.verify,
            run_check_passed=run_check_passed,
            fixed_ids=parse_fixed_ids(assistant_text),
        )
        if fix_plan_state:
            self._pass.issues_closed += open_before - len(fix_plan_state.open_issues())
        auto_failed, auto_note = post_turn_auto_plumbing(
            self.workspace, touched_paths, ui, self.permission
        )
        if auto_note:
            assistant_text = (
                f"{assistant_text.rstrip()}\n\n{auto_note}"
                if assistant_text.strip()
                else auto_note
            )
        if auto_failed:
            self.persist(last_user_preview=user_text)
            return AgentRunResult(
                False,
                assistant_text=assistant_text,
                iterations=iteration,
                error="Automatic post-edit verification failed — fix syntax or harness checks.",
            )
        from magent.core.git_snapshot import maybe_git_snapshot_after_turn

        snap_note = maybe_git_snapshot_after_turn(
            self.workspace,
            touched_paths,
            permission=self.permission,
            user_preview=user_text[:200],
        )
        if snap_note:
            assistant_text = (
                f"{assistant_text.rstrip()}\n\n{snap_note}"
                if assistant_text.strip()
                else snap_note
            )
        explore = self.ask_mode or user_explore_read_intent(user_text)
        cross = assistant_disk_path_crosscheck(
            assistant_text,
            touched_paths,
            self.workspace,
            explore_read_turn=explore,
        )
        out_text = assistant_text
        if cross:
            out_text = (
                f"{assistant_text.rstrip()}\n\n{cross}"
                if assistant_text.strip()
                else cross
            )
        if turn_trust.read_before_edit == "passed":
            ui.read_before_edit_summary(ReadBeforeEditGateReport(passed=True))
        if turn_trust.delivery == "passed":
            ui.delivery_gate_summary(DeliveryGateReport(passed=True))
        modified = sorted({p.replace("\\", "/") for p in touched_paths})
        from magent.core.turn_completion import mode_completion_footer

        mode_footer = mode_completion_footer(
            ask_mode=self.ask_mode,
            planning_mode=self.planning_mode,
            permission=self.permission,
            edited_this_turn=bool(modified),
        )
        if mode_footer:
            out_text = (
                f"{out_text.rstrip()}\n\n---\n\n{mode_footer}"
                if out_text.strip()
                else mode_footer
            )
        ui.turn_completion_summary(
            modified_paths=modified,
            trust=turn_trust,
            path_crosscheck=cross,
            explore_read_turn=explore,
            mode_footer=mode_footer,
            fuzzy_edits=fuzzy_edits or [],
        )
        self.last_turn_trust = turn_trust
        self._trace_turn_ok = True
        self._trace_turn_iters = iteration
        self.persist(last_user_preview=user_text)
        return AgentRunResult(True, assistant_text=out_text, iterations=iteration)

    def record_turn_to_project_memory(
        self, user_text: str, result: AgentRunResult
    ) -> None:
        from magent.memory.project_history import TurnMemoryRecord, append_turn_memory

        sid = self.session_record.id if self.session_record else "local"
        if self.planning_mode:
            mode_label = "PLAN"
        elif self.ask_mode:
            mode_label = "ASK"
        else:
            mode_label = "ACT"
        paths = sorted({p.replace("\\", "/") for p in self.last_turn_touched if p})
        preview = (result.assistant_text or "").strip()
        if result.error and not preview:
            preview = result.error
        append_turn_memory(
            self.workspace,
            TurnMemoryRecord(
                session_id=sid,
                user_text=user_text,
                mode_label=mode_label,
                finished=result.finished,
                error=result.error,
                assistant_preview=preview,
                iterations=result.iterations,
                files_modified=paths,
            ),
        )

    @staticmethod
    def _non_system_message_count(messages: list[dict[str, Any]]) -> int:
        return sum(1 for m in messages if m.get("role") != "system")

    def _transcript_regressed(
        self, backup: list[dict[str, Any]], current: list[dict[str, Any]]
    ) -> bool:
        """True when failed-turn context shrank enough to risk wiping session history."""
        if len(backup) <= 1:
            return False
        if len(current) >= len(backup):
            return False
        b_ns = self._non_system_message_count(backup)
        c_ns = self._non_system_message_count(current)
        if b_ns > 0 and c_ns == 0:
            return True
        if len(backup) >= 6 and len(current) < len(backup) // 2:
            return True
        return len(current) < len(backup) - 2

    def persist(
        self,
        last_user_preview: str | None = None,
        *,
        run: AgentRunResult | None = None,
    ) -> PersistResult:
        """Save session; report via ``report_persist_to_ui`` when save or rollback matters."""
        if not self.session_record:
            return PersistResult()
        if last_user_preview:
            self.session_record.touch(last_user_preview)

        rolled_back = False
        backup = self._turn_messages_backup
        turn_failed = run is not None and (run.error is not None or not run.finished)
        if (
            turn_failed
            and backup
            and self._transcript_regressed(backup, self.messages)
        ):
            self.messages = copy.deepcopy(backup)
            rolled_back = True

        self.session_record.messages = _sanitize_messages_for_persist(self.messages)
        self.session_record.workspace = str(self.workspace.resolve())
        self.session_record.model_id = self.model_id
        self.session_record.permission = self.permission.value
        self.session_record.modified_files = [
            c.relative_path for c in self.backups.changes[-50:]
        ]
        self.session_record.token_prompt_in = self.token_totals.prompt_in
        self.session_record.token_completion_out = self.token_totals.completion_out
        self.session_record.token_llm_calls = self.token_totals.llm_calls
        self.session_record.token_uses_estimates = self.token_totals.uses_estimates
        try:
            self.session_record.save()
        except OSError as exc:
            from magent.core.agent_log import log_event

            log_event(f"session persist failed: {exc}", level=40)
            return PersistResult(
                rolled_back=rolled_back, save_ok=False, save_error=str(exc)
            )
        if run is not None and (run.error is not None or not run.finished):
            from magent.core.agent_log import log_event

            log_event(
                f"turn ended error={run.error!r} finished={run.finished} "
                f"session={self.session_record.id}"
            )
        self._turn_messages_backup = None
        return PersistResult(rolled_back=rolled_back)

    def run_turn(
        self,
        user_text: str,
        ui: AgentUI,
        *,
        image_paths: list[Path] | None = None,
    ) -> AgentRunResult:
        """Run the request; while saved issues stay open, go on in passes with a fresh context.

        A pass that fills the context re-reads the project. Starting the next issue from the
        saved ledger costs a few thousand tokens instead.
        """
        from magent.core.background_processes import end_of_request
        from magent.core.issue_ledger import load_ledger

        undo_marks = len(self._turn_undo_marks)
        self._request_change_start = len(self.backups.changes)
        touched: set[str] = set()
        iterations = 0
        self.active_turns += 1
        try:
            # Passes hand over through the saved ledger, which a private session never writes.
            passes = 1 if self._is_private() else max(1, config.FIX_PASSES)
            for number in range(1, passes + 1):
                self._pass = _PassOutcome()
                result = self._run_pass(
                    user_text,
                    ui,
                    image_paths=image_paths if number == 1 else None,
                    next_pass=number > 1,
                )
                done = self._pass
                iterations += result.iterations
                touched |= done.touched
                # Only a ledger this request wrote may start another pass: an open one left by an
                # older, unrelated request must not take over this one.
                saved = self._save_task_state(user_text, result, resumed=number > 1)
                ledger = load_ledger(self.workspace) if done.edit_turn and saved else None
                if (
                    number >= passes
                    or self.cancel_event.is_set()
                    or ledger is None
                    or not (done.step_limit or (result.finished and ledger.open_issues()))
                    or not (done.edits or done.issues_closed)
                ):
                    break
                left = len(ledger.open_issues())
                ui.activity_note(
                    f"Pass {number} done — going on with a fresh context"
                    + (f" ({left} open issue(s))." if left else ".")
                )
        finally:
            self.active_turns = max(0, self.active_turns - 1)
            for note in end_of_request(self.workspace):
                ui.activity_note(note)
            # One request is one /undo step, however many passes it took.
            del self._turn_undo_marks[undo_marks + 1 :]
        if iterations != result.iterations:
            self.last_turn_touched = touched
            result.iterations = iterations
        return result

    def _is_private(self) -> bool:
        """Desktop incognito sessions leave nothing in the project."""
        return self.session_record is not None and self.session_record.id.startswith("priv-")

    def _save_note_from_message(self, user_text: str, ui: AgentUI) -> AgentRunResult | None:
        """A "remember: ..." message needs no model: save it and answer at once."""
        from magent.memory.project_notes import note_in_message, save_note

        fact = note_in_message(user_text)
        if not fact:
            return None
        if self._is_private():
            text = "This is a private session, so I did not save it."
        else:
            res = save_note(self.workspace, fact, by_user=True)
            text = f"Saved for this project: {fact}" if res["success"] else res["error"]
        ui.assistant_message(text)
        self.refresh_system_prompt()
        self.messages.append({"role": "user", "content": user_text})
        self.messages.append({"role": "assistant", "content": text})
        self.last_turn_touched = set()
        self.persist(last_user_preview=user_text)
        return AgentRunResult(True, assistant_text=text)

    def _save_task_state(
        self, user_text: str, result: AgentRunResult, *, resumed: bool, final: bool = True
    ) -> bool:
        """Save what is done and what is left, so the next pass or session need not start over.

        Returns True when this request wrote the ledger.
        """
        from magent.core.issue_ledger import (
            TaskLedger,
            close_issues,
            load_ledger,
            parse_fixed_ids,
            resumable,
            save_ledger,
        )

        done = self._pass
        if not done.edit_turn or self._is_private():
            return False
        if final:
            done.issues_closed += close_issues(
                done.plan,
                finished=result.finished,
                edited=done.edits > 0,
                touched=done.touched,
                fixed_ids=parse_fixed_ids(result.assistant_text),
            )
        previous = load_ledger(self.workspace)
        goes_on = previous is not None and (
            resumed or done.resumed or resumable(self.workspace, user_text) is not None
        )
        if not goes_on and done.plan is None and result.finished:
            return False  # a small task that ended normally leaves nothing to resume
        issues = list(done.plan.issues) if done.plan is not None else []
        ledger = TaskLedger(task=user_text, issues=issues)
        if goes_on:
            ids = {i.id for i in issues}
            ledger.task = previous.task
            ledger.files = previous.files
            # A new report replaces open issues; finished ones stay on record.
            ledger.issues = [
                i for i in previous.issues if i.id not in ids and (i.status != "open" or not issues)
            ] + issues
        project_files = {p for p in done.touched if not p.startswith(".local-agent/")}
        ledger.files = sorted(set(ledger.files) | project_files)
        ledger.handoff = result.assistant_text.strip() or (previous.handoff if goes_on else "")
        ledger.finished = result.finished
        save_ledger(self.workspace, ledger)
        return True

    def _handoff_note(self, ui: AgentUI, *, step: int, tools: list[dict[str, Any]] | None) -> str:
        """At the step limit: one short reply that says what is fixed and what comes next."""
        if self.cancel_event.is_set():
            return ""
        push_guidance(
            self.messages,
            "The step limit is reached. Do not call tools. In at most 150 words write: what is "
            "fixed, what you found (file, function, cause), and the exact next step. Last line: "
            "`Fixed: <issue ids>` or `Fixed: none`.",
        )
        ui.activity_note("Step limit — writing a hand-off note…")
        ui.llm_wait_start(
            step,
            self.model_id,
            context_tokens_est=chars_to_token_estimate(estimate_message_chars(self.messages)),
        )
        try:
            # Same tool list as before: another one would make the server read everything again.
            message, err, progress = complete_chat(
                self.client,
                model=self.model_id,
                messages=self.messages,
                tools=tools,
                stream=False,
                should_cancel=self.cancel_event.is_set,
                thinking=False,
            )
        finally:
            ui.llm_wait_end()
        if err or message is None:
            return ""
        self._note_llm_usage(ui, progress)
        note = strip_think_blocks(message.content or "").strip()
        if note:
            self.messages.append({"role": "assistant", "content": note})
            ui.assistant_message(note)
        return note

    def _verified_done_summary(
        self,
        ui: AgentUI,
        *,
        step: int,
        tools: list[dict[str, Any]] | None,
        touched_paths: set[str],
    ) -> str:
        """Final reply when mAgent ends the loop after verification passed.

        The model's last step was only verify tool calls, so it wrote no text yet. Ask once
        for the summary; if that is empty too, report from turn state instead of failing a
        turn whose work is on disk and verified.
        """
        note = ""
        if not self.cancel_event.is_set():
            push_guidance(
                self.messages,
                VERIFIED_DONE_GUIDANCE,
                trigger="verified_done_summary",
            )
            ui.activity_note("Verification passed — writing the summary…")
            ui.llm_wait_start(
                step,
                self.model_id,
                context_tokens_est=chars_to_token_estimate(estimate_message_chars(self.messages)),
            )
            try:
                # Same tool list as before: another one would make the server read everything again.
                message, err, progress = complete_chat(
                    self.client,
                    model=self.model_id,
                    messages=self.messages,
                    tools=tools,
                    stream=False,
                    should_cancel=self.cancel_event.is_set,
                    thinking=False,
                )
            finally:
                ui.llm_wait_end()
            if not err and message is not None:
                self._note_llm_usage(ui, progress)
                note = strip_think_blocks(message.content or "").strip()
        if not note:
            note = verified_done_fallback_summary(touched_paths)
        self.messages.append({"role": "assistant", "content": note})
        ui.assistant_message(note)
        return note

    def _stopped_at_step_limit(
        self,
        ui: AgentUI,
        *,
        user_text: str,
        tools: list[dict[str, Any]] | None,
        iteration: int,
        touched_paths: set[str],
        final_text: str,
    ) -> AgentRunResult:
        self._pass.step_limit = True
        note = self._handoff_note(ui, step=iteration, tools=tools) or final_text
        self.persist(last_user_preview=user_text)
        files = ", ".join(sorted(touched_paths)[:6])
        return AgentRunResult(
            False,
            assistant_text=note,
            iterations=iteration,
            error=(
                f"Not finished: stopped at the {iteration}-step limit. "
                + (f"Changed so far: {files}. " if files else "No file was changed. ")
                + (
                    'Send "continue" to go on.'
                    if self._is_private()
                    else 'Progress is saved — send "continue" to go on from there.'
                )
            ),
        )

    def _run_pass(
        self,
        user_text: str,
        ui: AgentUI,
        *,
        image_paths: list[Path] | None = None,
        next_pass: bool = False,
    ) -> AgentRunResult:
        image_paths = list(image_paths or [])
        self.cancel_event.clear()
        config.STREAM_VERBOSE = self.stream_verbose
        self._ensure_client()
        from magent.security.autonomous import wrap_ui_for_permission

        # AUTONOMOUS: every Allow/Deny dialog this turn is answered without a human.
        ui = wrap_ui_for_permission(ui, self.permission)
        if not next_pass and not image_paths and (saved := self._save_note_from_message(user_text, ui)):
            return saved
        if self.planning_mode:
            return self._run_plan_turn(user_text, ui, image_paths=image_paths)

        turn = setup_turn(
            workspace=self.workspace,
            user_text=user_text,
            image_paths=image_paths,
            model_id=self.model_id,
            permission=self.permission,
            ask_mode=self.ask_mode,
            planning_mode=self.planning_mode,
            backups=self.backups,
            ui=ui,
            trim_messages_cb=self.trim_messages,
            read_grants=self.read_grants,
            next_pass=next_pass,
        )
        if turn.model_error:
            return AgentRunResult(False, error=turn.model_error)
        from magent.core.edit_evals_autocheck import try_immediate_edit_eval_turn

        immediate = try_immediate_edit_eval_turn(
            self.workspace, user_text, ui, self.permission
        )
        if immediate is not None:
            from magent.core.harness_user_suffix import strip_harness_suffixes_from_prior_user_messages

            strip_harness_suffixes_from_prior_user_messages(self.messages)
            self.messages.append({"role": "user", "content": turn.user_content})
            if immediate.assistant_text:
                self.messages.append(
                    {"role": "assistant", "content": immediate.assistant_text}
                )
            self.record_turn_to_project_memory(user_text, immediate)
            return immediate
        self.model_id = turn.model_id
        self.last_turn_mode = turn.mode_report
        user_text = turn.user_text
        image_paths = turn.image_paths
        user_content = turn.user_content
        edit_file_scope = turn.edit_file_scope
        modes = turn.modes
        vision_qa_turn = modes.vision_qa_turn
        vision_fix_turn = modes.vision_fix_turn
        reference_images = [
            p for p in (turn.reference_image_paths or []) if isinstance(p, Path) and p.is_file()
        ]
        recreate_passes = 0
        read_only_turn = modes.read_only_turn
        tool_free_turn = modes.tool_free_turn
        smoke_fixup_turn = modes.smoke_fixup_turn
        web_repair_turn = modes.web_repair_turn
        scoped_edit_turn = modes.scoped_edit_turn
        minimal_edit_turn = modes.minimal_edit_turn
        layout_edit_turn = modes.layout_edit_turn
        ui_feature_turn = modes.ui_feature_turn
        contrast_edit_turn = modes.contrast_edit_turn
        file_scope_turn = modes.file_scope_turn
        tools = turn.tools
        self._turn_tool_schemas = tools
        effective_perm = turn.effective_perm
        ctx = turn.tool_context
        ctx.should_cancel = self.cancel_event.is_set
        ctx.private = self._is_private()
        edit_turn_temp = turn.edit_turn_temperature
        fix_plan_state = turn.resumed_plan
        self._pass.plan = fix_plan_state
        self._pass.resumed = turn.resumed
        self._pass.edit_turn = not (
            read_only_turn or tool_free_turn or vision_qa_turn or self.ask_mode
        )
        pinned_read_ids: set[str] = set()
        pins_by_path: dict[str, str] = {}
        edit_failures_by_path: dict[str, int] = {}
        from magent.core.harness_user_suffix import strip_harness_suffixes_from_prior_user_messages

        from magent.core.turn_history import collapse_finished_turns

        strip_harness_suffixes_from_prior_user_messages(self.messages)
        self.messages, collapsed = collapse_finished_turns(self.messages, force=next_pass)
        if collapsed:
            # The old file text is gone from the conversation, so it no longer counts as read.
            self.paths_read_session.clear()
            self.path_read_digests_session.clear()
        self.messages.append({"role": "user", "content": user_content})
        self._turn_messages_backup = copy.deepcopy(self.messages)
        if image_paths:
            ui.status(f"Sent {len(image_paths)} image(s) with your message.")
        self.trim_messages(ui)
        final_text = ""
        auto_continues = 0
        # After a reply truncated mid-reasoning, run the next call with thinking off.
        thinking_off_next = False
        no_tool_retry_used = False
        project_check_nudge_sent = False
        unused_draft_nudge_sent = False
        strategy_pivoted = False
        syntax_gate_ct = SyntaxGateCounters()
        undefined_names_gate_ct = UndefinedNamesGateCounters()
        typecheck_gate_ct = TypecheckGateCounters()
        delivery_gate_ct = DeliveryGateCounters()
        work_claim_gate_ct = WorkClaimGateCounters()
        target_file_gate_ct = TargetFileGateCounters()
        read_before_edit_gate_ct = ReadBeforeEditGateCounters()
        web_smoke_gate_ct = WebSmokeGateCounters()
        runtime_verify_gate_ct = RuntimeVerifyGateCounters()
        verify_gate_ct = VerifyGateCounters()
        test_regression_gate_ct = TestRegressionGateCounters()
        act_report_gate_ct = ActReportGateCounters()
        paths_read_this_turn = self.paths_read_session
        self._turn_paths_read = paths_read_this_turn
        if config.READ_STALE_GUARD_ENABLED:
            ctx.path_read_digests.clear()
            ctx.path_read_digests.update(self.path_read_digests_session)
        non_exact_edits: list[dict[str, str]] = []
        if (
            config.READ_BEFORE_EDIT_ENABLED
            and config.READ_BEFORE_EDIT_PREFETCH_NAMED
            and not read_only_turn
            and not self.ask_mode
        ):
            from magent.core.intent_signals import paths_in_message, user_has_edit_intent
            from magent.security.protected_paths import workspace_relative_path

            if user_has_edit_intent(user_text):
                prefetch: list[str] = []
                for rel in sorted(paths_in_message(user_text, workspace=self.workspace)):
                    try:
                        norm = workspace_relative_path(self.workspace, rel)
                    except Exception:
                        continue
                    if not norm or not (self.workspace / norm).is_file():
                        continue
                    suf = (self.workspace / norm).suffix.lower()
                    if suf not in (".js", ".mjs", ".cjs", ".ts", ".tsx", ".css", ".scss", ".html", ".htm", ".py"):
                        continue
                    prefetch.append(norm)
                if prefetch:
                    ui.activity_note(
                        "Named in message (not read yet — call read_file): "
                        + ", ".join(prefetch[:6])
                        + ("…" if len(prefetch) > 6 else "")
                    )
        self._pinned_read_tool_ids = pinned_read_ids
        touched_paths: set[str] = set()
        successful_edits = 0
        failed_edits: list[dict[str, str]] = []
        file_digests_before = snapshot_file_digests_for_delivery(self.workspace, user_text)
        turn_trust = TurnTrustReport()
        last_tool_signature = ""
        repeat_streak = 0
        repeat_nudge_sent = False
        invalid_tool_json_streak = 0
        abort_invalid_tool_json = False
        from magent.core.turn_economy import ReadLedger, ShellRepeatGuard

        read_ledger = ReadLedger(self.workspace)
        shell_repeats = ShellRepeatGuard()
        from magent.core.intent_signals import user_message_part
        from magent.core.probe_files import (
            ProbeLoopGuard,
            is_probe_path,
            no_layout_dom_hint,
            probe_loop_guidance,
            probe_loop_stop_note,
        )

        probe_guard = ProbeLoopGuard()
        probe_loop_stopped = False
        read_path_counts: dict[str, int] = {}
        read_repeat_nudge: set[str] = set()
        no_progress_by_path: dict[str, int] = {}
        smoke_passed_since_edit = False
        runtime_passed_since_edit = False
        browser_proof = BrowserProof(required=turn.browser_proof, page_check=turn.page_check)
        syntax_valid_since_edit = False
        last_syntax_valid_path = ""
        verify_only_steps_since_edit = 0
        turn_change_start = len(self.backups.changes)
        from magent.core.turn_baseline import TurnBaseline, capture_turn_baseline
        from magent.core.turn_integrity import collect_target_paths, paths_mentioned

        _baseline_paths = sorted(
            paths_mentioned(user_text, workspace=self.workspace)
            | collect_target_paths(user_text, "", self.workspace)
        )
        _include_smoke = any(
            p.lower().endswith((".html", ".htm")) for p in _baseline_paths
        )
        from magent.core.project_profile import ProjectKind, get_project_profile
        from magent.tools.builtin_web_smoke import _entry_html

        _prof = get_project_profile(self.workspace)
        _include_console = (
            _prof.kind == ProjectKind.STATIC_WEB and _entry_html(self.workspace) is not None
        )
        turn_baseline: TurnBaseline | None = capture_turn_baseline(
            self.workspace,
            _baseline_paths,
            include_web_smoke=_include_smoke,
            include_page_console=_include_console,
        )
        ctx.turn_baseline = turn_baseline
        test_regression_baseline = None
        if not read_only_turn and not tool_free_turn:
            from magent.core.project_test_consent import ensure_project_test_consent
            from magent.core.test_regression_gate import capture_test_regression_baseline

            if ensure_project_test_consent(
                ui,
                self.workspace,
                session_allowed=self.allowed_shell_commands,
            ):
                test_regression_baseline = capture_test_regression_baseline(self.workspace)
            if (
                test_regression_baseline
                and test_regression_baseline.ran
                and hasattr(ui, "activity_note")
            ):
                src = (
                    "cached"
                    if getattr(test_regression_baseline, "from_disk_cache", False)
                    else "fresh run"
                )
                ui.activity_note(
                    f"Project test baseline ({src}): "
                    f"{len(test_regression_baseline.passed_ids)} passing, "
                    f"{len(test_regression_baseline.failed_ids)} failing "
                    f"({test_regression_baseline.runner})."
                )
        pre_existing_gate_issues: list[dict] = []
        batch_guidance = ToolBatchGuidance(
            self.messages,
            lambda: self.trim_messages(ui),
        )
        struct_tool_state = StructuredToolTurnState()

        max_iters = turn.mode_report.max_iterations
        trace_id = new_turn_trace_id()
        trace_t0 = log_turn_begin(
            trace_id,
            user_preview=user_text,
            primary_mode=turn.mode_report.primary_mode,
            workspace=self.workspace,
            model_id=self.model_id,
        )
        tools_invoked: list[str] = []
        self._trace_turn_ok = False
        self._trace_turn_iters = 0
        self._trace_turn_err: str | None = None
        ui.begin_turn_activity()

        def _timeline(event: str, label: str) -> None:
            if hasattr(ui, "step_timeline_event"):
                ui.step_timeline_event(event, label)

        _step_rec = StepRecorder(trace_id, workspace=self.workspace, on_timeline=_timeline)
        _step_rec.__enter__()
        self.active_turns += 1
        try:
            warn_at = max(1, int(max_iters * TURN_BUDGET_WARN_RATIO))
            iteration = 0
            iter_limit = max_iters
            cap_smoke_ran = False
            syntax_cap_bonus_applied = False
            while True:
                if iteration >= iter_limit:
                    if successful_edits > 0 and not cap_smoke_ran:
                        cap_smoke_ran = True
                        ui.activity_note(
                            "Step limit with disk edits — running browser smoke gate before wrap-up…"
                        )
                        ws_cap = run_web_smoke_gate(
                            workspace=self.workspace,
                            touched_paths=touched_paths,
                            user_text=user_text,
                            client=self.client,
                            model_id=self.model_id,
                            permission=effective_perm,
                            counters=web_smoke_gate_ct,
                            turn_trust=turn_trust,
                            ui=ui,
                            turn_baseline=turn_baseline,
                            pre_existing_issues=pre_existing_gate_issues,
                            images_attached=bool(reference_images),
                        )
                        if ws_cap.action == "retry":
                            bonus = config.WEB_SMOKE_STEP_BONUS_ITERATIONS
                            if bonus > 0:
                                if ws_cap.nudge:
                                    push_guidance(self.messages, ws_cap.nudge)
                                iter_limit += bonus
                                ui.activity_note(
                                    f"Smoke fix pass — up to {bonus} extra tool steps "
                                    f"({iteration}/{iter_limit})."
                                )
                                continue
                            if ws_cap.nudge:
                                push_guidance(self.messages, ws_cap.nudge)
                            self.persist(last_user_preview=user_text)
                            return AgentRunResult(
                                False,
                                assistant_text=final_text,
                                iterations=iteration,
                                error=(
                                    "Turn used all tool steps while browser smoke still reports issues "
                                    "(see run_web_smoke output). "
                                    "Try /clear, then a short prompt naming the smoke selectors."
                                ),
                            )
                        gate_cap = evaluate_syntax_gate(
                            self.workspace,
                            touched_paths,
                            strict_unknown=config.SYNTAX_GATE_STRICT_UNKNOWN,
                        )
                        gate_cap = apply_syntax_autofixes(
                            self.workspace,
                            gate_cap,
                            backups=self.backups,
                            ui=ui,
                            strict_unknown=config.SYNTAX_GATE_STRICT_UNKNOWN,
                        )
                        if not gate_cap.passed:
                            from magent.tools.verification import syntax_gate_nudge_message

                            bonus = config.SYNTAX_STEP_BONUS_ITERATIONS
                            if (
                                bonus > 0
                                and not syntax_cap_bonus_applied
                                and successful_edits > 0
                            ):
                                syntax_cap_bonus_applied = True
                                iter_limit += bonus
                                nudge = syntax_gate_nudge_message(gate_cap)
                                push_guidance(self.messages, nudge)
                                self.trim_messages(ui)
                                ui.activity_note(
                                    f"Syntax still failing at step cap — up to {bonus} extra "
                                    f"tool steps ({iteration}/{iter_limit}) to fix errors."
                                )
                                continue
                            err = (
                                f"Turn hit the {iter_limit}-step limit with edits on disk, "
                                "but syntax checks still fail. "
                            )
                            err += syntax_gate_nudge_message(gate_cap)[:900]
                            self._trace_turn_err = err[:500]
                            self.persist(last_user_preview=user_text)
                            return AgentRunResult(
                                False,
                                assistant_text=final_text,
                                iterations=iteration,
                                error=err,
                            )
                        turn_trust.syntax = "passed"
                        ui.syntax_gate_summary(gate_cap)
                        return self._stopped_at_step_limit(
                            ui,
                            user_text=user_text,
                            tools=tools,
                            iteration=iteration,
                            touched_paths=touched_paths,
                            final_text=final_text,
                        )
                    break
                iteration += 1
                ui.iteration_start(iteration)
                _rec = active_recorder()
                if _rec is not None:
                    _rec.step_started(iteration)
                iter_tool_count = 0
                verified_done = False
                if read_only_turn and iteration == max_iters - 1:
                    ui.activity_note(
                        "Read turn — next step should be your summary (no more tools)."
                    )
                if iteration >= warn_at:
                    budget = (
                        "wrap up your summary"
                        if read_only_turn
                        else "finish or use smaller edit_file steps"
                    )
                    ui.activity_note(
                        f"Turn budget {iteration}/{max_iters} — {budget}."
                    )
                from magent.core.turn_budget import STRATEGY_PIVOT_GUIDANCE, strategy_pivot_due

                if strategy_pivot_due(
                    iteration=iteration,
                    pivoted=strategy_pivoted,
                    read_only=read_only_turn,
                    ask_mode=tool_free_turn,
                    successful_edits=successful_edits,
                ):
                    strategy_pivoted = True
                    ui.activity_note(
                        f"Step {iteration} — no edit yet; switch strategy or ask."
                    )
                    push_guidance(self.messages, STRATEGY_PIVOT_GUIDANCE)
                    self.trim_messages(ui)
                from magent.core.usage import SESSION as _usage

                over_budget = _usage.over_budget()
                if over_budget is not None:
                    spent, budget = over_budget
                    if ui.confirm_action(
                        f"Estimated cloud cost this session: ~${spent:.2f} (budget ${budget:.2f}). "
                        "Continue and allow another budget's worth?"
                    ):
                        _usage.allow_more()
                    else:
                        self.messages = sanitize_tool_history(self.messages)
                        self.messages = repair_orphan_tool_calls(self.messages)
                        return AgentRunResult(
                            False,
                            assistant_text=final_text,
                            iterations=iteration,
                            error=f"Stopped: session budget of ${budget:.2f} reached (/usage).",
                        )
                ctx_est = chars_to_token_estimate(estimate_message_chars(self.messages))
                self._last_prompt_token_est = ctx_est
                ui.llm_wait_start(iteration, self.model_id, context_tokens_est=ctx_est)
                stop_heartbeat = threading.Event()

                def _heartbeat(step: int = iteration) -> None:
                    elapsed = 0
                    while not stop_heartbeat.wait(4.0):
                        if stop_heartbeat.is_set() or self.cancel_event.is_set():
                            break
                        elapsed += 4
                        ui.llm_wait_tick(elapsed, step, self.model_id)

                pulse = threading.Thread(target=_heartbeat, daemon=True)
                pulse.start()
                try:
                    use_stream = bool(self.streaming and config.LLM_STREAM_RESPONSE)

                    def _on_live(hint: str, progress) -> None:
                        if hasattr(ui, "llm_live_preview"):
                            ui.llm_live_preview(
                                hint, iteration, self.model_id, progress=progress
                            )

                    from magent.core.thinking_policy import step_thinking

                    # After a truncated reasoning reply, thinking stays off for one step.
                    step_think = (
                        False
                        if thinking_off_next
                        else step_thinking(
                            self.model_id, self.messages, iteration=iteration
                        )
                    )
                    message, llm_err, llm_progress = complete_chat(
                        self.client,
                        model=self.model_id,
                        messages=self.messages,
                        tools=tools,
                        stream=use_stream,
                        on_live=_on_live,
                        should_cancel=self.cancel_event.is_set,
                        temperature=edit_turn_temp,
                        workspace=self.workspace,
                        thinking=step_think,
                    )
                    thinking_off_next = False
                    if self.cancel_event.is_set():
                        self.messages = sanitize_tool_history(self.messages)
                        self.messages = repair_orphan_tool_calls(self.messages)
                        return AgentRunResult(
                            False,
                            assistant_text=final_text,
                            iterations=iteration,
                            error="Turn cancelled.",
                        )
                    if llm_err and use_stream:
                        if self.cancel_event.is_set():
                            self.messages = sanitize_tool_history(self.messages)
                            self.messages = repair_orphan_tool_calls(self.messages)
                            return AgentRunResult(
                                False,
                                assistant_text=final_text,
                                iterations=iteration,
                                error="Turn cancelled.",
                            )
                        ui.activity_note(
                            f"Streaming unavailable ({llm_err[:120]}) — using single response"
                        )
                        if is_transient_llm_error(llm_err) and not self.cancel_event.is_set():
                            time.sleep(2.0)
                        message, llm_err, llm_progress = complete_chat(
                            self.client,
                            model=self.model_id,
                            messages=self.messages,
                            tools=tools,
                            stream=False,
                            on_live=_on_live,
                            should_cancel=self.cancel_event.is_set,
                            temperature=edit_turn_temp,
                            workspace=self.workspace,
                            thinking=step_think,
                        )
                    if (
                        llm_err
                        and config.LLAMA_SERVER_ENABLED
                        and "connection" in llm_err.lower()
                        and not lmstudio.is_reachable()
                    ):
                        if self.cancel_event.is_set():
                            self.messages = sanitize_tool_history(self.messages)
                            self.messages = repair_orphan_tool_calls(self.messages)
                            return AgentRunResult(
                                False,
                                assistant_text=final_text,
                                iterations=iteration,
                                error="Turn cancelled.",
                            )
                        from magent.core import llama_server

                        ui.activity_note(
                            "Coder server offline — auto-recovering once (/server)…"
                        )
                        rec_err = llama_server.recover_all_running(
                            lambda m: ui.activity_note(m),
                            should_cancel=self.cancel_event.is_set,
                        )
                        if self.cancel_event.is_set():
                            self.messages = sanitize_tool_history(self.messages)
                            self.messages = repair_orphan_tool_calls(self.messages)
                            return AgentRunResult(
                                False,
                                assistant_text=final_text,
                                iterations=iteration,
                                error="Turn cancelled.",
                            )
                        if rec_err and not lmstudio.is_reachable():
                            ui.activity_note(rec_err[:280])
                        if lmstudio.is_reachable():
                            message, llm_err, llm_progress = complete_chat(
                                self.client,
                                model=self.model_id,
                                messages=self.messages,
                                tools=tools,
                                stream=False,
                                on_live=_on_live,
                                should_cancel=self.cancel_event.is_set,
                                temperature=edit_turn_temp,
                                workspace=self.workspace,
                                thinking=step_think,
                            )
                    if not llm_err and message is not None:
                        self._note_llm_usage(ui, llm_progress)
                    if self.cancel_event.is_set() or llm_err == "Cancelled":
                        self.messages = sanitize_tool_history(self.messages)
                        self.messages = repair_orphan_tool_calls(self.messages)
                        return AgentRunResult(
                            False,
                            assistant_text=final_text,
                            iterations=iteration,
                            error="Turn cancelled.",
                        )
                    if llm_err and is_context_size_llm_error(llm_err):
                        ui.activity_note(
                            "Context full on server — summarizing older turns and retrying…"
                        )
                        self.trim_messages(ui, force_shrink=True)
                        ctx_est = chars_to_token_estimate(
                            estimate_message_chars(self.messages)
                        )
                        self._last_prompt_token_est = ctx_est
                        message, llm_err, llm_progress = complete_chat(
                            self.client,
                            model=self.model_id,
                            messages=self.messages,
                            tools=tools,
                            stream=False,
                            on_live=_on_live,
                            should_cancel=self.cancel_event.is_set,
                            temperature=edit_turn_temp,
                            workspace=self.workspace,
                            thinking=step_think,
                        )
                        if not llm_err and message is not None:
                            self._note_llm_usage(ui, llm_progress)
                    if llm_err:
                        self.messages = sanitize_tool_history(self.messages)
                        self.messages = repair_orphan_tool_calls(self.messages)
                        return AgentRunResult(
                            False,
                            error=friendly_llm_error(llm_err),
                            iterations=iteration,
                        )
                    ctx.write_cut_off = False
                    salvaged_write = None
                    if message is not None and reply_hit_length_limit(llm_progress):
                        from magent.tools.write_file_guard import salvage_truncated_write_call

                        # Before JSON repair, which keeps only the path of a cut-off call.
                        salvaged_write = salvage_truncated_write_call(
                            self.workspace, message, ctx.incomplete_paths
                        )
                        if salvaged_write:
                            ui.activity_note(
                                "Reply hit the length limit — keeping the part of "
                                f"{salvaged_write[1].path} already written."
                            )
                    if tools and message is not None:
                        hardened, outcome, nudge, hprog = apply_llama_tool_hardening(
                            message,
                            tools,
                            client=self.client,
                            model=self.model_id,
                            messages=self.messages,
                            stream=False,
                            on_live=_on_live,
                            should_cancel=self.cancel_event.is_set,
                            state=struct_tool_state,
                        )
                        if hardened is not None:
                            had_tools = bool(message.tool_calls)
                            message = hardened
                            if outcome == "parsed_content":
                                ui.activity_note(
                                    "Recovered tool call(s) from assistant text (parse)."
                                )
                            elif outcome == "healed_inline":
                                ui.activity_note(
                                    "Fixed tool JSON locally (aliases/defaults — no extra model call)."
                                )
                            elif outcome == "structured_retry":
                                method = struct_tool_state.last_method or "structured"
                                ui.activity_note(
                                    f"Repaired tool JSON via llama {method} "
                                    f"({struct_tool_state.retries_used}/"
                                    f"{config.LLAMA_STRUCTURED_RETRY_MAX_PER_TURN} repair budget)."
                                )
                                _rec = active_recorder()
                                if _rec is not None:
                                    _rec.structured_tool_retry(ok=True, method=method)
                            elif outcome == "retry_exhausted":
                                ui.activity_note(
                                    "Structured tool repair could not fix JSON — "
                                    "see guidance (next step uses normal tool API)."
                                )
                                _rec = active_recorder()
                                if _rec is not None:
                                    _rec.structured_tool_retry(ok=False)
                                if nudge:
                                    batch_guidance.queue(nudge)
                        if hprog is not None:
                            self._note_llm_usage(ui, hprog)
                finally:
                    stop_heartbeat.set()
                    ui.llm_wait_end()

                raw_assistant = message.content or ""
                assistant_content = strip_think_blocks(raw_assistant)
                tool_calls = message.tool_calls or []
                if raw_assistant.strip() and not assistant_content and not tool_calls:
                    ui.activity_note(
                        "Model reply was reasoning-only (no tools, no visible text)."
                    )

                assistant_msg: dict[str, Any] = {"role": "assistant", "content": message.content or ""}
                repaired_args: list[str] = []
                if tool_calls:
                    for tc in tool_calls:
                        raw_args = tc.function.arguments or "{}"
                        fixed = repair_tool_arguments(raw_args)
                        repaired_args.append(fixed)
                        if fixed != raw_args:
                            from magent.core.turn_repair import tool_arguments_json_is_repair_placeholder

                            if tool_arguments_json_is_repair_placeholder(fixed):
                                ui.activity_note(
                                    "Tool arguments were truncated or unparseable — "
                                    "not retrying whole-file JSON."
                                )
                            else:
                                ui.activity_note(
                                    "Repaired tool arguments so the next request stays valid JSON."
                                )
                    assistant_msg["tool_calls"] = [
                        {
                            "id": tc.id,
                            "type": "function",
                            "function": {
                                "name": tc.function.name,
                                "arguments": repaired_args[i],
                            },
                        }
                        for i, tc in enumerate(tool_calls)
                    ]
                self.messages.append(assistant_msg)

                if tool_calls:
                    if read_only_turn and iteration >= max_iters:
                        if assistant_content:
                            ui.assistant_message(assistant_content)
                        summary, extra = self._complete_read_turn_summary(ui, step=iteration)
                        if summary.strip():
                            foot = (
                                f"\n\n_(Read turn used {max_iters} inspect steps; "
                                "this summary wraps up automatically.)_"
                            )
                            return self.finish_successful_turn(
                                ui,
                                user_text=user_text,
                                assistant_text=summary + foot,
                                touched_paths=touched_paths,
                                turn_trust=turn_trust,
                                iteration=iteration + extra,
                                fix_plan_state=fix_plan_state,
                                run_check_passed=ctx.run_check_passed_this_turn,
                                fuzzy_edits=non_exact_edits,
                            )
                    if assistant_content:
                        ui.assistant_message(assistant_content)
                    ui.activity_note(f"Model returned {len(tool_calls)} tool call(s)")
                    repeated_name = ""
                    verify_tool_results: list[dict[str, Any]] = []

                    def _note_tool(name: str, path: str, result: dict[str, Any]) -> None:
                        nonlocal iter_tool_count
                        iter_tool_count += 1
                        tr = active_recorder()
                        if tr is not None:
                            ok = result.get("success")
                            if not isinstance(ok, bool):
                                ok = None
                            tr.tool_invocation(name, path=path, ok=ok)

                    for i, tc in enumerate(tool_calls):
                        loop_hint_for_result: str | None = None
                        name = tc.function.name
                        args = repaired_args[i]
                        arg_dict, arg_err = parse_tool_arguments(args)
                        if arg_err:
                            invalid_tool_json_streak += 1
                            result = {"success": False, "error": arg_err}
                            if name in (
                                "edit_file",
                                "apply_patch",
                                "write_file",
                                "replace_block",
                                "replace_lines",
                            ):
                                from magent.tools.write_file_guard import (
                                    peek_write_file_path,
                                    write_file_truncated_recovery_hint,
                                )

                                peek_path = peek_write_file_path(
                                    tc.function.arguments or args
                                )
                                batch_guidance.attach_hint(
                                    result,
                                    write_file_truncated_recovery_hint(
                                        peek_path or None, self.workspace
                                    ),
                                )
                            if invalid_tool_json_streak >= _MAX_INVALID_TOOL_JSON_PER_TURN:
                                ui.activity_note(
                                    "Stopped: tool JSON failed to parse repeatedly this turn "
                                    "(truncated model output)."
                                )
                                abort_invalid_tool_json = True
                            ui.tool_result(name, result)
                            _note_tool(name, "", result)
                            self.messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": tc.id,
                                    "content": json.dumps(result, ensure_ascii=False),
                                }
                            )
                            continue
                        invalid_tool_json_streak = 0
                        tool_path = str(arg_dict.get("path", "") or "").strip()
                        ui.tool_call(name, args)
                        tools_invoked.append(name)
                        if name == "write_file" and arg_dict.get("content_from"):
                            from magent.tools.write_file_guard import load_content_from

                            # Resolved here so every later check sees the real content.
                            cf_err = load_content_from(self.workspace, arg_dict)
                            if cf_err:
                                result = {"success": False, "error": cf_err}
                                ui.tool_result(name, result)
                                _note_tool(name, tool_path, result)
                                self.messages.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": tc.id,
                                        "content": json.dumps(result, ensure_ascii=False),
                                    }
                                )
                                continue
                            args = json.dumps(arg_dict, ensure_ascii=False)
                        if name == "write_file":
                            from magent.core.tool_args_required import (
                                missing_required_tool_args,
                                required_args_error,
                            )
                            from magent.tools.write_file_guard import (
                                write_file_arguments_unsafe,
                                write_file_truncated_recovery_hint,
                            )

                            missing_req = missing_required_tool_args(name, arg_dict)
                            if missing_req:
                                raw_args = tc.function.arguments or "{}"
                                unsafe = write_file_arguments_unsafe(raw_args, args)
                                err = unsafe or required_args_error(name, missing_req)
                                result = {"success": False, "error": err}
                                batch_guidance.attach_hint(
                                    result,
                                    write_file_truncated_recovery_hint(
                                        tool_path or None, self.workspace
                                    ),
                                )
                                ui.tool_result(name, result)
                                _note_tool(name, tool_path, result)
                                self.messages.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": tc.id,
                                        "content": json.dumps(
                                            result, ensure_ascii=False
                                        ),
                                    }
                                )
                                last_tool_signature = ""
                                repeat_streak = 0
                                repeat_nudge_sent = False
                                continue
                        signature = tool_call_signature(name, args)
                        if signature == last_tool_signature:
                            repeat_streak += 1
                        else:
                            last_tool_signature = signature
                            repeat_streak = 1
                            repeat_nudge_sent = False
                        if repeat_streak == _IDENTICAL_TOOL_NUDGE_AT and not repeat_nudge_sent:
                            repeat_nudge_sent = True
                            ui.activity_note(
                                "Identical tool call repeated — change arguments or finish."
                            )
                            if _rec is not None:
                                _rec.loop_detected(name, repeat_streak)
                            loop_hint_for_result = loop_reflection_message(
                                name, repeat_streak
                            )
                        if identical_tool_call_should_stop(repeat_streak, name):
                            if name == "validate_syntax" and syntax_valid_since_edit:
                                result = {**REDUNDANT_VALIDATE_RESULT}
                                vp = str(arg_dict.get("path", "") or "")
                                if vp:
                                    result["path"] = vp
                                ui.activity_note(
                                    "Skipped redundant validate_syntax (already valid this turn)."
                                )
                            elif name == "run_web_smoke" and smoke_passed_since_edit:
                                result = dict(REDUNDANT_SMOKE_RESULT)
                                ui.activity_note(
                                    "Skipped redundant run_web_smoke (already passed this turn)."
                                )
                            elif name == "verify_runtime" and runtime_passed_since_edit:
                                result = redundant_runtime_verify_result(successful_edits)
                                ui.activity_note(
                                    "Skipped redundant verify_runtime (already passed this turn)."
                                )
                            else:
                                repeated_name = name
                                if name == "update_plan":
                                    err = (
                                        "Stopped: update_plan repeated with the same arguments. "
                                        "If the checklist is saved, use read_file + edit_file on "
                                        "the target files. If writes failed earlier, user needs "
                                        "/act (Agent → ACT), not permission EDIT alone."
                                    )
                                elif name in ("edit_file", "apply_patch", "replace_lines", "replace_block", "write_file"):
                                    err = (
                                        f"Stopped: {name} already ran with exactly these arguments "
                                        "and the result would be the same. Do not send the same "
                                        "content again. Fix the cause named in the previous error "
                                        "first. If the code already exists in another file, use "
                                        "write_file with content_from instead of retyping it."
                                    )
                                else:
                                    err = (
                                        f"Stopped: {name} already ran with these same arguments. "
                                        "Change the call or finish the task."
                                    )
                                result = {
                                    "success": False,
                                    "error": err,
                                }
                                ui.activity_note(f"Stopped repeating {name}.")
                                ui.tool_result(name, result)
                                _note_tool(name, tool_path, result)
                                self.messages.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": tc.id,
                                        "content": json.dumps(result, ensure_ascii=False),
                                    }
                                )
                                continue
                            ui.tool_result(name, result)
                            _note_tool(name, tool_path, result)
                            if name in (
                                "run_web_smoke",
                                "validate_syntax",
                                "verify_file",
                                "verify_runtime",
                            ):
                                verify_tool_results.append(result)
                            self.messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": tc.id,
                                    "content": json.dumps(result, ensure_ascii=False),
                                }
                            )
                            continue
                        needs, reason, pkg_req = tool_needs_confirmation(
                            name,
                            args,
                            workspace=self.workspace,
                            permission=ctx.permission,
                            allowed_shell_commands=self.allowed_shell_commands,
                            relax_shell_confirm=self.full_shell_auto_allow,
                            read_grants=self.read_grants,
                        )
                        outside_read = (
                            outside_read_request(
                                name, arg_dict, self.workspace, self.read_grants
                            )
                            if needs
                            else None
                        )
                        autonomous_denied: AutonomousDecision | None = None
                        # Internet switch (security/internet.py): off blocks, ask/taint/push confirm.
                        net = network_decision(name, arg_dict, ctx, self.workspace)
                        net_key = (net.kind, net.detail) if net is not None else None
                        net_confirm = (
                            net is not None
                            and net.action == "confirm"
                            and not (net.session_ok and net_key in self.internet_approved)
                        )
                        if net is not None and net.action == "block":
                            internet.log_event(net.kind, net.detail, "blocked")
                            ui.activity_note(f"Internet off — blocked {name}.")
                            result = {"success": False, "error": net.reason, "internet_blocked": True}
                            ui.tool_result(name, result)
                            _note_tool(name, tool_path, result)
                            self.messages.append(
                                {
                                    "role": "tool",
                                    "tool_call_id": tc.id,
                                    "content": json.dumps(result, ensure_ascii=False),
                                }
                            )
                            continue
                        if net_confirm:
                            if is_autonomous(ctx.permission):
                                if not internet.autonomous_allows(net):
                                    autonomous_denied = AutonomousDecision(
                                        False, f"online action needs the user ({net.label.lower()})"
                                    )
                                    internet.log_event(net.kind, net.detail, "refused")
                                net_confirm = False
                            else:
                                reason = net.reason if not needs else f"{net.reason}\n\n{reason}"
                                needs = True
                                pkg_req = None
                        if needs and autonomous_denied is None and is_autonomous(ctx.permission):
                            decision = autonomous_tool_decision(
                                name,
                                args,
                                workspace=self.workspace,
                                reason=reason,
                                pkg_req=pkg_req,
                                read_grants=self.read_grants,
                            )
                            if decision.allow:
                                ui.activity_note(
                                    f"Autonomous — auto-allowed {name}"
                                    + (f" → {tool_path}" if tool_path else "")
                                )
                                needs = False
                                outside_read = None
                            else:
                                autonomous_denied = decision
                                ui.activity_note(f"Autonomous — refused {name}: {decision.why}")
                        if autonomous_denied is not None:
                            allowed = False
                        elif needs:
                            if pkg_req is not None and hasattr(ui, "confirm_package_install"):
                                allowed = ui.confirm_package_install(pkg_req, reason)
                            else:
                                allowed = ui.confirm_action(reason)
                        else:
                            allowed = True
                        if net is not None and autonomous_denied is None:
                            if net_confirm:
                                internet.log_event(net.kind, net.detail, "approved" if allowed else "declined")
                                if allowed and net.session_ok:
                                    self.internet_approved.add(net_key)
                            elif allowed:
                                internet.log_event(net.kind, net.detail, "allowed")
                                ui.activity_note(f"Online — {net.detail.splitlines()[0][:160]}")
                        if autonomous_denied is not None:
                            result = autonomous_denied.error_result()
                        elif needs and not allowed:
                            result = {"success": False, "error": "Cancelled by user."}
                            if outside_read is not None:
                                result["error"] = (
                                    f"User declined read access to {outside_read}. "
                                    "Do not retry; continue without it or ask the user."
                                )
                        else:
                            if outside_read is not None:
                                self.read_grants.add(outside_read)
                            if allowed and name == "run_terminal":
                                cmd_ok = str(arg_dict.get("command", "") or "").strip()
                                if cmd_ok:
                                    from magent.security.shell_exfil import shell_exfil_never_allowlist

                                    if not shell_exfil_never_allowlist(cmd_ok):
                                        self.allowed_shell_commands.add(cmd_ok)
                            if allowed and name == "run_check":
                                from magent.tools.run_check import run_check_command_label

                                cmd_ok = run_check_command_label(
                                    self.workspace,
                                    str(arg_dict.get("kind", "")),
                                    str(arg_dict.get("path", "")),
                                )
                                if cmd_ok:
                                    self.allowed_shell_commands.add(cmd_ok)
                            if allowed and name == "run_tests":
                                from magent.core.project_test_runner import detected_test_command

                                cmd_ok = detected_test_command(self.workspace)
                                if cmd_ok:
                                    self.allowed_shell_commands.add(cmd_ok)
                            if name == "write_file":
                                from magent.tools.write_file_guard import (
                                    write_file_arguments_unsafe,
                                    write_file_truncated_recovery_hint,
                                    write_file_whole_file_risk,
                                )

                                raw_args = tc.function.arguments or "{}"
                                unsafe = write_file_arguments_unsafe(raw_args, args)
                                if not unsafe and tool_path and not arg_dict.get("append"):
                                    content_val = str(arg_dict.get("content") or "")
                                    unsafe = write_file_whole_file_risk(
                                        self.workspace, tool_path, content_val
                                    )
                                    if unsafe:
                                        ui.activity_note(
                                            "Blocked write_file — large file; use patches."
                                        )
                                if unsafe:
                                    if "truncat" in unsafe.lower() or "_invalid" in raw_args:
                                        ui.activity_note(
                                            "Blocked write_file — truncated tool JSON."
                                        )
                                    result = {"success": False, "error": unsafe}
                                    batch_guidance.attach_hint(
                                        result,
                                        write_file_truncated_recovery_hint(
                                            tool_path, self.workspace
                                        ),
                                    )
                                    ui.tool_result(name, result)
                                    _note_tool(name, tool_path, result)
                                    self.messages.append(
                                        {
                                            "role": "tool",
                                            "tool_call_id": tc.id,
                                            "content": json.dumps(result, ensure_ascii=False),
                                        }
                                    )
                                    continue
                            run_label = f"Running {name}"
                            if tool_path:
                                run_label += f" → {tool_path}"
                            ui.activity_note(f"{run_label}…")
                            result: dict[str, Any]
                            blocked: str | None = None
                            if (
                                config.READ_BEFORE_EDIT_ENABLED
                                and name
                                in (
                                    "edit_file",
                                    "write_file",
                                    "apply_patch",
                                    "replace_lines",
                                    "replace_block",
                                )
                                and tool_path
                                and not (name == "write_file" and arg_dict.get("append"))
                            ):
                                digests = (
                                    ctx.path_read_digests
                                    if config.READ_STALE_GUARD_ENABLED
                                    else None
                                )
                                blocked = read_before_edit_block_reason(
                                    self.workspace,
                                    tool_path,
                                    paths_read_this_turn,
                                    tool=name,
                                    allow_create_without_read=config.READ_BEFORE_EDIT_ALLOW_CREATE,
                                    path_digests=digests,
                                )
                                if (
                                    blocked
                                    and config.READ_BEFORE_EDIT_AUTO_SATISFY
                                    and read_before_edit_auto_satisfy_allowed(name, blocked)
                                ):
                                    auto_satisfy_read_before_edit(
                                        self.workspace,
                                        tool_path,
                                        paths_read_this_turn,
                                        digests,
                                    )
                                    blocked = read_before_edit_block_reason(
                                        self.workspace,
                                        tool_path,
                                        paths_read_this_turn,
                                        tool=name,
                                        allow_create_without_read=config.READ_BEFORE_EDIT_ALLOW_CREATE,
                                        path_digests=digests,
                                    )
                                    if blocked is None:
                                        ui.activity_note(
                                            f"Read-before-edit: auto-satisfied for "
                                            f"{tool_path} — running {name}"
                                        )
                            if (
                                file_scope_turn
                                and name
                                in (
                                    "edit_file",
                                    "write_file",
                                    "apply_patch",
                                    "replace_lines",
                                    "replace_block",
                                )
                                and tool_path
                                and not path_allowed_by_edit_scope(tool_path, edit_file_scope)
                            ):
                                ui.activity_note(
                                    f"File scope: blocked {name} → {tool_path}"
                                )
                                result = {
                                    "success": False,
                                    "error": edit_scope_block_message(
                                        name, tool_path, edit_file_scope
                                    ),
                                    "edit_file_scope": True,
                                    "path": tool_path,
                                }
                            elif blocked:
                                ui.activity_note(
                                    f"Read-before-edit: blocked {name} → {tool_path}"
                                )
                                peek_note = ""
                                peek_note_ready = False
                                if config.READ_BEFORE_EDIT_AUTO_PEEK and tool_path:
                                    from magent.tools.filesystem import tool_read_file

                                    peek_start, peek_end = 1, 45
                                    outline_note = ""
                                    try:
                                        raw_peek = tool_read_file(
                                            self.workspace,
                                            tool_path,
                                            effective_perm,
                                        )
                                        if raw_peek.get("success") and raw_peek.get(
                                            "content"
                                        ):
                                            from magent.core.edit_peek import resolve_peek_window

                                            window = resolve_peek_window(
                                                name,
                                                str(raw_peek["content"]),
                                                arg_dict,
                                                path=tool_path,
                                            )
                                            if window:
                                                peek_start, peek_end = window
                                            else:
                                                from magent.core.edit_peek import format_outline_peek

                                                outline_note = format_outline_peek(
                                                    self.workspace, tool_path
                                                )
                                    except Exception:
                                        window = None
                                    if outline_note:
                                        peek_note = (
                                            "\n\n--- File outline (read before edit) ---\n"
                                            + outline_note[:2800]
                                        )
                                        peek_note_ready = True
                                        ui.activity_note(
                                            f"Auto-outline for {tool_path} after read-before-edit block"
                                        )
                                    else:
                                        peek = tool_read_file(
                                            self.workspace,
                                            tool_path,
                                            effective_perm,
                                            start_line=peek_start,
                                            end_line=peek_end,
                                            line_numbers=True,
                                        )
                                        if peek.get("success") and peek.get("content"):
                                            peek_note = (
                                                "\n\n--- Disk preview (read before edit) ---\n"
                                                + str(peek["content"])[:2800]
                                            )
                                            peek_note_ready = True
                                            ui.activity_note(
                                                f"Auto-peeked {tool_path} (lines {peek_start}–{peek_end}) "
                                                "after read-before-edit block"
                                            )
                                result = {
                                    "success": False,
                                    "error": blocked
                                    + (peek_note if peek_note_ready else ""),
                                    "read_before_edit": True,
                                    "path": tool_path,
                                }
                            elif (
                                name == "restore_file"
                                and user_fix_intent(user_text)
                                and not user_revert_turn(user_text)
                            ):
                                ui.activity_note(
                                    "Fix turn: blocked restore_file (patch forward)."
                                )
                                result = {
                                    "success": False,
                                    "error": (
                                        "restore_file is for explicit revert/rollback only. "
                                        "On fix/repair turns use read_file, then edit_file on the "
                                        "workspace path."
                                    ),
                                    "restore_blocked": True,
                                    "path": tool_path,
                                }
                            else:
                                preview_ok = True
                                if (
                                    config.EDIT_PREVIEW_ENABLED
                                    and name
                                    in ("write_file", "edit_file", "apply_patch", "replace_lines")
                                    and tool_path
                                    and hasattr(ui, "confirm_action")
                                ):
                                    from magent.tools.edit_preview import (
                                        build_edit_preview,
                                        format_preview_confirm_body,
                                    )

                                    preview = build_edit_preview(
                                        self.workspace, name, arg_dict
                                    )
                                    if preview.get("success"):
                                        ui.show_edit_diff(preview)
                                        ui.activity_note(
                                            f"Edit preview {name} → {tool_path} "
                                            f"({preview.get('summary', '')})"
                                        )
                                        preview_ok = ui.confirm_action(
                                            format_preview_confirm_body(preview)
                                        )
                                    elif blocked is None:
                                        ui.activity_note(
                                            f"Edit preview skipped: {preview.get('error', '?')}"
                                        )
                                if not preview_ok:
                                    result = {
                                        "success": False,
                                        "error": "Edit preview rejected by user.",
                                        "preview_rejected": True,
                                        "path": tool_path,
                                    }
                                elif (
                                    name == "run_web_smoke"
                                    and config.REDUNDANT_WEB_SMOKE_BLOCK
                                    and smoke_passed_since_edit
                                ):
                                    result = dict(REDUNDANT_SMOKE_RESULT)
                                    ui.activity_note(
                                        "Skipped redundant run_web_smoke (already passed this turn)."
                                    )
                                elif name == "validate_syntax" and syntax_valid_since_edit:
                                    vpath = str(arg_dict.get("path", "") or "").strip()
                                    if (
                                        not vpath
                                        or not last_syntax_valid_path
                                        or vpath.replace("\\", "/").lower()
                                        == last_syntax_valid_path.replace("\\", "/").lower()
                                    ):
                                        result = {**REDUNDANT_VALIDATE_RESULT}
                                        if vpath:
                                            result["path"] = vpath
                                        ui.activity_note(
                                            "Skipped redundant validate_syntax "
                                            "(already valid since last edit)."
                                        )
                                    else:
                                        ctx.fix_plan = fix_plan_state
                                        ctx.turn_tool_step += 1
                                        result = cap_tool_result(
                                            name, execute_tool(name, args, ctx)
                                        )
                                elif name == "read_file" and (
                                    known := read_ledger.answer_without_reading(
                                        arg_dict, self.messages
                                    )
                                ):
                                    result = known
                                    ui.activity_note(
                                        f"{tool_path}: outline first (long file)."
                                        if known.get("outline_only")
                                        else f"{tool_path}: already in context, not read again."
                                    )
                                elif name == "run_terminal" and (
                                    shell_stop := shell_repeats.check(
                                        str(arg_dict.get("command") or "")
                                    )
                                ):
                                    result = {"success": False, "error": shell_stop}
                                    ui.activity_note(
                                        "Stopped repeating almost the same shell command."
                                    )
                                elif name == "verify_runtime" and browser_proof.already_passed(arg_dict):
                                    result = redundant_runtime_verify_result(successful_edits)
                                    ui.activity_note(
                                        "Skipped redundant verify_runtime "
                                        "(already passed this turn)."
                                    )
                                else:
                                    ctx.fix_plan = fix_plan_state
                                    ctx.turn_tool_step += 1
                                    cut_off = (
                                        salvaged_write[1]
                                        if salvaged_write and salvaged_write[0] == tc.id
                                        else None
                                    )
                                    ctx.write_cut_off = bool(cut_off and not cut_off.complete)
                                    result = cap_tool_result(
                                        name, execute_tool(name, args, ctx)
                                    )
                                    if ctx.write_cut_off and result.get("success"):
                                        from magent.tools.write_file_guard import (
                                            write_file_continue_hint,
                                        )

                                        result["incomplete"] = True
                                        batch_guidance.attach_hint(
                                            result,
                                            write_file_continue_hint(
                                                tool_path, cut_off.content
                                            ),
                                        )
                                    ctx.write_cut_off = False
                                    if name == "run_terminal" and shell_repeats.hint:
                                        batch_guidance.attach_hint(result, shell_repeats.hint)
                            if name == "update_plan":
                                act = str(arg_dict.get("action", "read") or "read").lower()
                                if result.get("success") and act in ("set", "append", "clear"):
                                    batch_guidance.attach_hint(
                                        result,
                                        "Plan updated. Next: read_file files you will change, "
                                        "then edit — do not call update_plan again with the same list.",
                                    )
                                    if hasattr(ui, "plan_update"):
                                        from magent.core.plan_checklist import parse_plan_checklist
                                        from magent.tools.skills_tools import tool_update_plan

                                        saved = tool_update_plan(self.workspace, "read")
                                        ui.plan_update(
                                            parse_plan_checklist(str(saved.get("content", "")))
                                        )
                                elif not result.get("success"):
                                    err = str(result.get("error", ""))
                                    if "text is required" in err.lower():
                                        batch_guidance.attach_hint(
                                            result,
                                            "update_plan set/append needs a markdown checklist in "
                                            'the text argument, e.g. '
                                            '{"action":"set","text":"- [ ] scaffold\\n- [ ] UI"}. '
                                            "Use content/body only if text is missing — mAgent maps "
                                            "those too. Do not repeat the same empty call.",
                                        )
                                    elif "ACT" in err or "PLAN mode" in err:
                                        batch_guidance.attach_hint(
                                            result,
                                            "update_plan write blocked by mode. User should send "
                                            "/act. Explain that, then use read_file when ACT.",
                                        )
                            if (
                                name in EDIT_TOUCH_TOOLS
                                and result.get("success")
                                and tool_path
                                and config.READ_STALE_GUARD_ENABLED
                            ):
                                from magent.core.file_digest import refresh_path_digest_after_write

                                refresh_path_digest_after_write(
                                    ctx.path_read_digests,
                                    ctx.read_line_windows,
                                    self.workspace,
                                    tool_path,
                                )
                                self.path_read_digests_session.update(ctx.path_read_digests)
                                from magent.core.context_pins import invalidate_pin_for_path

                                invalidate_pin_for_path(
                                    pins_by_path,
                                    pinned_read_ids,
                                    path=tool_path,
                                )
                                ctx.last_edit_tool_step_by_path[
                                    tool_path.replace("\\", "/").lower()
                                ] = ctx.turn_tool_step
                            if name == "report_issues" and result.get("success"):
                                fix_plan_state = ctx.fix_plan
                                self._pass.plan = fix_plan_state
                                # Saved now: a cancelled turn must not lose the diagnosis.
                                self._save_task_state(
                                    user_text,
                                    AgentRunResult(False),
                                    resumed=next_pass,
                                    final=False,
                                )
                                if fix_plan_state:
                                    hint = fix_plan_state.focus_nudge()
                                    if hint:
                                        batch_guidance.attach_hint(result, hint)
                                    if config.HARNESS_SIMPLE_MODES:
                                        from magent.core.harness_mode import (
                                            max_iterations_with_fix_plan,
                                        )

                                        bumped = max_iterations_with_fix_plan(
                                            iter_limit, fix_plan_state
                                        )
                                        if bumped > iter_limit:
                                            iter_limit = bumped
                                            ui.activity_note(
                                                f"Fix plan: step budget → {iter_limit} "
                                                f"({len(fix_plan_state.open_issues())} open issue(s))."
                                            )
                                    if hasattr(ui, "fix_plan_update"):
                                        ui.fix_plan_update(fix_plan_state)
                            if name == "run_tests" and result.get("success"):
                                from magent.core.harness_progress import maybe_extend_step_budget

                                iter_limit = maybe_extend_step_budget(
                                    iter_limit=iter_limit,
                                    ui=ui,
                                    reason="tests passed",
                                )
                            if name == "inline_scripts" and result.get("success"):
                                # It read the page itself; do not ask the model to read it again.
                                record_path_read(paths_read_this_turn, tool_path)
                            if (
                                name == "write_file"
                                and tool_path
                                and wrote_whole_file(arg_dict, result)
                            ):
                                # It sent every line itself, so it knows the file: a later
                                # rewrite needs no read_file (the stale guard still applies).
                                record_path_read(paths_read_this_turn, tool_path)
                            if result.get("already_read"):
                                record_path_read(paths_read_this_turn, tool_path)
                            elif (
                                name in ("read_file", "read_block")
                                and result.get("success")
                                and not result.get("outline_only")
                            ):
                                read_ledger.record(tool_path, tc.id, result)
                                record_path_read(paths_read_this_turn, tool_path)
                                from magent.core.context_pins import register_pin, tool_result_path

                                pin_path = tool_result_path(name, result) or tool_path
                                if pin_path:
                                    register_pin(
                                        pins_by_path,
                                        pinned_read_ids,
                                        path=pin_path,
                                        tool_call_id=tc.id,
                                    )
                                if tool_path and config.READ_STALE_GUARD_ENABLED:
                                    record_path_read_digest(
                                        ctx.path_read_digests, self.workspace, tool_path
                                    )
                                    self.path_read_digests_session.update(
                                        ctx.path_read_digests
                                    )
                                if tool_path:
                                    sl = result.get("start_line")
                                    el = result.get("end_line")
                                    if isinstance(sl, int) and isinstance(el, int):
                                        record_path_read_window(
                                            ctx.read_line_windows, tool_path, sl, el
                                        )
                                if file_scope_turn and tool_path:
                                    if not path_allowed_by_edit_scope(tool_path, edit_file_scope):
                                        ui.activity_note(
                                            f"File scope — this read is outside allowed writes "
                                            f"({edit_file_scope.summary})."
                                        )
                                if tool_path:
                                    norm = tool_path.replace("\\", "/").lower()
                                    slice_key = norm
                                    if name == "read_file":
                                        sl = arg_dict.get("start_line")
                                        el = arg_dict.get("end_line")
                                        slice_key = f"{norm}@{sl}:{el}"
                                    read_path_counts[slice_key] = (
                                        read_path_counts.get(slice_key, 0) + 1
                                    )
                                    n = read_path_counts[slice_key]
                                    if (
                                        n >= config.READ_SAME_PATH_WARN
                                        and slice_key not in read_repeat_nudge
                                    ):
                                        read_repeat_nudge.add(slice_key)
                                        ui.activity_note(
                                            f"Re-read {tool_path} ({n}×)."
                                        )
                            if (
                                name == "run_terminal"
                                and config.PROMPT_FOR_FULL_SHELL
                                and not result.get("success")
                                and not can_run_shell(ctx.permission)
                                and "FULL ACCESS" in str(result.get("error", ""))
                                and hasattr(ui, "confirm_action")
                            ):
                                cmd = str(arg_dict.get("command", "") or "")
                                body = (
                                    "SHELL COMMAND (needs FULL ACCESS)\n"
                                    "────────────────────────────\n"
                                    f"{cmd[:500]}\n\n"
                                    "Allow to run once in your workspace?"
                                )
                                ui.activity_note(f"Shell needs FULL: {cmd[:120]}")
                                confirm_shell = getattr(ui, "confirm_full_shell", None)
                                saved_perm = self.permission
                                try:
                                    approved = (
                                        confirm_shell(body)
                                        if confirm_shell
                                        else ui.confirm_action(body)
                                    )
                                    if approved:
                                        self.permission = PermissionMode.FULL
                                        self.refresh_system_prompt()
                                        full_ctx = ToolContext(
                                            workspace=self.workspace,
                                            permission=PermissionMode.FULL,
                                            backups=self.backups,
                                            ask_only=read_only_turn,
                                            read_line_windows=ctx.read_line_windows,
                                            edit_line_budget=ctx.edit_line_budget,
                                            should_cancel=ctx.should_cancel,
                                        )
                                        ui.activity_note(f"Shell running (FULL): {cmd[:200]}")
                                        result = cap_tool_result(
                                            name, execute_tool(name, args, full_ctx)
                                        )
                                        if result.get("success"):
                                            ui.activity_note(
                                                "Shell finished OK (permission restored)."
                                            )
                                        else:
                                            ui.activity_note(
                                                "Shell ran after Allow (permission restored) — "
                                                "failed exit≠0; not the same as Deny."
                                            )
                                        _log_shell_output(ui, result, after_allow=True)
                                    else:
                                        result = {
                                            "success": False,
                                            "error": "Shell denied — FULL access not approved.",
                                        }
                                finally:
                                    self.permission = saved_perm
                                    self.refresh_system_prompt()
                            elif name == "run_terminal":
                                _log_shell_output(ui, result)
                        if name in EDIT_TOUCH_TOOLS:
                            rel_path = arg_dict.get("path")
                            if isinstance(rel_path, str) and rel_path.strip():
                                if result.get("success"):
                                    touched_paths.add(rel_path.strip())
                                    shell_repeats.file_changed()
                                    rel_norm = rel_path.strip()
                                    if result.get("no_progress"):
                                        no_progress_by_path[rel_norm] = (
                                            no_progress_by_path.get(rel_norm, 0) + 1
                                        )
                                        from magent.core.edit_no_progress import no_progress_guidance

                                        batch_guidance.attach_hint(
                                            result,
                                            no_progress_guidance(
                                                path=rel_norm,
                                                tool_name=name,
                                                streak=no_progress_by_path[rel_norm],
                                            ),
                                        )
                                    elif is_probe_path(
                                        rel_norm,
                                        created_this_turn=rel_norm.replace("\\", "/")
                                        in {
                                            r.relative_path.replace("\\", "/")
                                            for r in self.backups.changes[turn_change_start:]
                                            if r.operation == "created_file"
                                        },
                                        user_text=user_message_part(user_text),
                                    ):
                                        # A debug/repro script: not progress on the fix, so it
                                        # neither counts as an edit nor extends the step budget.
                                        if config.READ_STALE_GUARD_ENABLED:
                                            record_path_read_digest(
                                                ctx.path_read_digests,
                                                self.workspace,
                                                rel_norm,
                                            )
                                        verdict = probe_guard.probe_edit(rel_norm)
                                        if probe_guard.edits == 1:
                                            try:
                                                probe_text = (self.workspace / rel_norm).read_text(
                                                    encoding="utf-8", errors="replace"
                                                )
                                            except OSError:
                                                probe_text = ""
                                            dom_hint = no_layout_dom_hint(probe_text)
                                            if dom_hint:
                                                batch_guidance.attach_hint(result, dom_hint)
                                        if verdict == "nudge":
                                            ui.activity_note(
                                                "Only a debug script changed for several steps — "
                                                "nudging back to the project code."
                                            )
                                            batch_guidance.attach_hint(
                                                result,
                                                probe_loop_guidance(
                                                    probe_guard.paths, probe_guard.edits
                                                ),
                                            )
                                        elif verdict == "stop":
                                            probe_loop_stopped = True
                                    else:
                                        successful_edits += 1
                                        probe_guard.project_edit()
                                        if config.READ_STALE_GUARD_ENABLED:
                                            record_path_read_digest(
                                                ctx.path_read_digests,
                                                self.workspace,
                                                rel_norm,
                                            )
                                            self.path_read_digests_session.update(
                                                ctx.path_read_digests
                                            )
                                        match_mode = str(result.get("match_mode") or "")
                                        if match_mode and match_mode != "exact":
                                            non_exact_edits.append(
                                                {
                                                    "path": rel_norm.replace("\\", "/"),
                                                    "match_mode": match_mode,
                                                }
                                            )
                                        from magent.core.harness_progress import maybe_extend_step_budget

                                        iter_limit = maybe_extend_step_budget(
                                            iter_limit=iter_limit,
                                            ui=ui,
                                            reason="file edited",
                                        )
                                    smoke_passed_since_edit = False
                                    runtime_passed_since_edit = False
                                    browser_proof.files_changed()
                                    syntax_valid_since_edit = False
                                    last_syntax_valid_path = ""
                                    verify_only_steps_since_edit = 0
                                    sc = result.get("syntax_check") or {}
                                    syntax_still_bad = sc.get("valid") is False
                                    if web_repair_turn and not (
                                        config.HARNESS_QUIET_NUDGES
                                        and config.HARNESS_SIMPLE_MODES
                                    ):
                                        suf = Path(rel_path.strip()).suffix.lower()
                                        if suf in (
                                            ".js",
                                            ".mjs",
                                            ".cjs",
                                            ".html",
                                            ".htm",
                                            ".css",
                                            ".scss",
                                        ):
                                            if syntax_still_bad:
                                                batch_guidance.attach_hint(
                                                    result,
                                                    f"Edit on {rel_path.strip()} left syntax "
                                                    "errors — read_file with line_numbers, fix with "
                                                    "edit_file, then validate_syntax.",
                                                )
                                            else:
                                                batch_guidance.attach_hint(
                                                    result,
                                                    f"Call validate_syntax on {rel_path.strip()} "
                                                    "before more edits or claiming done.",
                                                )
                                else:
                                    failed_edits.append(
                                        {
                                            "path": rel_path.strip(),
                                            "error": str(
                                                result.get("error")
                                                or result.get("context_excerpt", "edit failed")
                                            )[:500],
                                        }
                                    )
                                    if name == "edit_file":
                                        err = str(result.get("error") or "")
                                        rel = rel_path.strip() if rel_path else tool_path
                                        if result.get("no_op"):
                                            extra = (
                                                ""
                                                if user_scoped_edit_turn(user_text, self.workspace)
                                                or vision_fix_turn
                                                else (
                                                    " If browser smoke still fails, edit different lines — "
                                                    "e.g. :root CSS variables (--color-*), or the selector "
                                                    "named in run_web_smoke output. Then run_web_smoke."
                                                )
                                            )
                                            batch_guidance.attach_hint(
                                                result,
                                                f"edit_file no_op on {rel}: that block is already on disk. "
                                                "Do not repeat the same old_string/new_string."
                                                f"{extra}",
                                            )
                                        elif "old_string not found" in err:
                                            batch_guidance.attach_hint(
                                                result,
                                                f"edit_file on {rel}: old_string did not match the file. "
                                                "Call read_file with line_numbers true, copy 4–10 contiguous "
                                                "lines into old_string (no literal \\n in JSON).",
                                            )
                                    if rel_path and name in EDIT_TOUCH_TOOLS:
                                        from magent.core.edit_failure_ladder import (
                                            ladder_nudge,
                                            record_attempt,
                                        )

                                        att = record_attempt(
                                            edit_failures_by_path, rel_path.strip()
                                        )
                                        ladder = ladder_nudge(
                                            path=rel_path.strip(),
                                            tool_name=name,
                                            attempt=att,
                                            error=str(result.get("error") or ""),
                                            has_excerpt=bool(
                                                result.get("attempted_excerpt")
                                                or result.get("closest_excerpt")
                                            ),
                                            result=result,
                                        )
                                        if ladder:
                                            batch_guidance.attach_hint(result, ladder)
                                    if name == "apply_patch":
                                        err = str(result.get("error") or "")
                                        rel = rel_path.strip() if rel_path else tool_path
                                        if "context mismatch" in err or "did not match" in err:
                                            extra = patch_failure_extra_hint(err)
                                            batch_guidance.attach_hint(
                                                result,
                                                f"apply_patch on {rel} failed: hunk context must match "
                                                "the file exactly (spaces, comments, blank lines)."
                                                f"{extra} "
                                                "read_file with line_numbers true, then edit_file.",
                                            )
                                        elif result.get("no_op"):
                                            batch_guidance.attach_hint(
                                                result,
                                                f"apply_patch on {rel}: patch matched file but changed "
                                                "nothing — read_file and try a different hunk or edit_file.",
                                            )
                        if (
                            name == "validate_syntax"
                            and result.get("success")
                            and result.get("valid") is False
                        ):
                            rel = str(arg_dict.get("path", "")).strip()
                            errs = result.get("errors") or []
                            for hint in remediation_hints(rel, errs):
                                batch_guidance.attach_hint(
                                    result, f"validate_syntax on {rel}: {hint}"
                                )
                        if name in (
                            "run_web_smoke",
                            "validate_syntax",
                            "verify_file",
                            "verify_runtime",
                        ):
                            verify_tool_results.append(result)
                        if (
                            name == "validate_syntax"
                            and result.get("success")
                            and result.get("valid") is not False
                        ):
                            syntax_valid_since_edit = True
                            last_syntax_valid_path = str(
                                arg_dict.get("path", "") or ""
                            ).strip()
                        if (
                            name == "run_web_smoke"
                            and result.get("success")
                            and result.get("passed") is True
                        ):
                            smoke_passed_since_edit = True
                        if name == "verify_runtime":
                            browser_proof.record(arg_dict, result)
                        if (
                            name == "verify_runtime"
                            and result.get("success")
                            and result.get("passed") is True
                        ):
                            runtime_passed_since_edit = True
                            if web_repair_turn:
                                from magent.core.edit_turn_guidance import (
                                    runtime_verify_passed_guidance,
                                )

                                batch_guidance.attach_hint(
                                    result, runtime_verify_passed_guidance()
                                )
                        if (
                            name == "run_web_smoke"
                            and result.get("success")
                            and result.get("passed") is False
                        ):
                            turn_trust.web_smoke = "failed"
                            smoke_in_scope = (
                                turn.mode_report.include_web_smoke_tools
                                and not vision_fix_turn
                            )
                            if smoke_in_scope:
                                ui.status(
                                    "Browser smoke: issues found — fix before claiming done."
                                )
                                err_blob = json.dumps(result, ensure_ascii=False).lower()
                                if user_wants_smoke_driven_fixes(user_text) and "contrast" in err_blob:
                                    from magent.core.smoke_guidance import smoke_midturn_guidance

                                    batch_guidance.attach_hint(
                                        result,
                                        smoke_midturn_guidance(
                                            user_text, contrast_in_report=True
                                        ),
                                    )
                            else:
                                ui.status(
                                    "Browser smoke noted issues — out of scope for this task."
                                )
                                batch_guidance.attach_hint(
                                    result,
                                    "Smoke/contrast is not part of this prompt. Ignore "
                                    "contrast/theme failures and finish what the user asked.",
                                )
                        if loop_hint_for_result:
                            batch_guidance.attach_hint(result, loop_hint_for_result)
                        if result.get("edit_line_budget"):
                            ui.activity_note(
                                f"Edit line budget: blocked {name} → "
                                f"{tool_path or result.get('path', '')}"
                            )
                        ui.tool_result(name, result)
                        _note_tool(name, tool_path, result)
                        if (
                            config.SHOW_EDIT_DIFF_ON_SAVE
                            and name in EDIT_TOUCH_TOOLS
                            and result.get("success")
                        ):
                            rel = arg_dict.get("path")
                            if isinstance(rel, str) and rel.strip() and ctx.backups:
                                diff_info = ctx.backups.diff_against_backup(
                                    rel.strip(),
                                    compare_empty_if_no_backup=not result.get("backup"),
                                )
                                if diff_info.get("success"):
                                    ui.show_edit_diff(diff_info)
                        self.messages.append(
                            {
                                "role": "tool",
                                "tool_call_id": tc.id,
                                "content": json.dumps(result, ensure_ascii=False),
                            }
                        )
                    batch_guidance.flush()
                    if _rec is not None:
                        _rec.step_finished(iteration, tool_count=iter_tool_count)
                    batch_names = [tc.function.name for tc in tool_calls]
                    if is_verify_only_tool_batch(batch_names) and verify_batch_all_ok(
                        batch_names, verify_tool_results
                    ):
                        verify_only_steps_since_edit += len(batch_names)
                    self.trim_messages(ui)
                    if abort_invalid_tool_json:
                        self.persist(last_user_preview=user_text)
                        return AgentRunResult(
                            False,
                            assistant_text=final_text,
                            iterations=iteration,
                            error=(
                                "Stopped after repeated unparseable tool JSON "
                                "(local model output was likely truncated). "
                                "Retry with smaller edits or raise max_tokens."
                            ),
                        )
                    if probe_loop_stopped and iter_limit > iteration:
                        # Next loop pass hits the step limit and writes the hand-off note.
                        ui.activity_note(probe_loop_stop_note(probe_guard.paths))
                        iter_limit = iteration
                        cap_smoke_ran = True
                    if repeated_name:
                        self.persist(last_user_preview=user_text)
                        return AgentRunResult(
                            False,
                            assistant_text=final_text,
                            iterations=iteration,
                            error=(
                                f"Stopped because {repeated_name} was called again with the same arguments. "
                                "That loop was burning steps without new work."
                            ),
                        )
                    verify_results_batch = (
                        verify_tool_results
                        if is_verify_only_tool_batch(batch_names)
                        else []
                    )
                    if should_stop_redundant_verify_loop(
                        batch_names, verify_results_batch, successful_edits=successful_edits
                    ):
                        verified_done = True
                        final_text = assistant_content or final_text
                        ui.activity_note(
                            "Verification already passed — ending tool loop (reply done, "
                            "no more smoke/validate calls)."
                        )
                    elif should_finish_after_verify_tools(
                        enabled=config.VERIFY_DONE_SHORT_CIRCUIT,
                        assistant_text=assistant_content,
                        tool_names=batch_names,
                        tool_results=verify_results_batch,
                        successful_edits=successful_edits,
                        smoke_passed_since_edit=smoke_passed_since_edit,
                        syntax_ok_since_edit=syntax_valid_since_edit,
                        runtime_passed_since_edit=runtime_passed_since_edit,
                        verify_only_steps_since_edit=verify_only_steps_since_edit,
                        max_verify_only_steps=(
                            2
                            if contrast_edit_turn
                            else config.MAX_VERIFY_ONLY_TOOL_STEPS
                        ),
                    ):
                        verified_done = True
                        final_text = assistant_content or final_text
                        ui.activity_note(
                            "Verification green — ending turn (no more smoke/validate loop)."
                        )
                    else:
                        continue

                if assistant_content:
                    ui.assistant_message(assistant_content)
                final_text = assistant_content
                if verified_done and not final_text.strip():
                    # mAgent ended the loop after a verify-only step: that step has no text.
                    final_text = self._verified_done_summary(
                        ui, step=iteration, tools=tools, touched_paths=touched_paths
                    )
                if _rec is not None and not tool_calls:
                    _rec.step_finished(iteration, tool_count=0)

                # Before the turn-end gates: an empty or cut-off reply is not a finished turn,
                # and the gates (browser checks, test suite) would run for nothing.
                empty_no_tools = not tool_calls and not assistant_content.strip()
                if (
                    empty_no_tools
                    and reply_truncated_while_thinking(llm_progress)
                    and auto_continues < MAX_AUTO_CONTINUE
                    and not tool_free_turn
                ):
                    auto_continues += 1
                    thinking_off_next = True
                    ui.status(
                        "Model used its whole output budget thinking and produced no action — "
                        "retrying with thinking off…"
                    )
                    ui.activity_note("Auto-continue (reasoning hit max_tokens)")
                    push_guidance(
                        self.messages,
                        "Your last reply ran out of output tokens while still reasoning, so no "
                        "tool call was made. Do not re-plan from scratch. Reply now with the "
                        "single next tool call (e.g. read_file or edit_file); keep any text "
                        "to one short sentence.",
                    )
                    self.trim_messages(ui)
                    continue
                if (
                    empty_no_tools
                    and auto_continues < MAX_AUTO_CONTINUE
                    and empty_reply_should_auto_continue(
                        iteration=iteration,
                        user_text=user_text,
                        ask_mode=tool_free_turn,
                    )
                ):
                    auto_continues += 1
                    ui.status(
                        "Model returned no tools and no usable text — continuing automatically…"
                    )
                    ui.activity_note("Auto-continue (empty model reply)")
                    push_guidance(
                        self.messages,
                        (
                            "Your last assistant message was empty (no tool calls). "
                            + (
                                "Summarize what you learned from the files you read and end the turn."
                                if read_only_turn
                                else (
                                    "Continue the same user task now: call the tools you need "
                                    "(e.g. edit_file after read_file), or say clearly that you are done."
                                )
                            )
                        ),
                    )
                    self.trim_messages(ui)
                    continue

                from magent.core.turn_budget import (
                    NO_TOOL_RETRY_GUIDANCE,
                    PROJECT_CHECK_GUIDANCE,
                    edit_turn_should_retry_without_tools,
                    project_check_before_done,
                    unused_drafts,
                    unused_drafts_guidance,
                )

                if not tool_calls and edit_turn_should_retry_without_tools(
                    iteration=iteration,
                    ask_mode=tool_free_turn,
                    read_only=read_only_turn,
                    already_retried=no_tool_retry_used,
                    user_text=user_text,
                ):
                    no_tool_retry_used = True
                    ui.activity_note(
                        "No tool calls on the first reply — retrying once."
                    )
                    push_guidance(self.messages, NO_TOOL_RETRY_GUIDANCE)
                    self.trim_messages(ui)
                    continue

                if project_check_before_done(
                    ask_mode=tool_free_turn,
                    read_only=read_only_turn,
                    already_nudged=project_check_nudge_sent,
                    successful_edits=successful_edits,
                    tests_passed=ctx.tests_passed_this_turn,
                    run_check_passed=ctx.run_check_passed_this_turn,
                    iteration=iteration,
                    iter_limit=iter_limit,
                    workspace=self.workspace,
                    touched_paths=touched_paths,
                ):
                    project_check_nudge_sent = True
                    ui.activity_note(
                        "Edits are on disk — run the project check before finishing."
                    )
                    push_guidance(self.messages, PROJECT_CHECK_GUIDANCE)
                    self.trim_messages(ui)
                    continue

                drafts = (
                    []
                    if unused_draft_nudge_sent or read_only_turn or iteration >= iter_limit
                    else unused_drafts(self.workspace, touched_paths)
                )
                if drafts:
                    unused_draft_nudge_sent = True
                    ui.activity_note("Code drafted in .local-agent is not used by the project yet.")
                    push_guidance(self.messages, unused_drafts_guidance(drafts))
                    self.trim_messages(ui)
                    continue

                gates_out = run_turn_end_gates(
                    TurnEndGateContext(
                        workspace=self.workspace,
                        user_text=user_text,
                        assistant_text=final_text,
                        touched_paths=touched_paths,
                        tool_free_turn=tool_free_turn,
                        effective_perm=effective_perm,
                        client=self.client,
                        model_id=self.model_id,
                        messages=self.messages,
                        ui=ui,
                        trim_messages=self.trim_messages,
                        turn_trust=turn_trust,
                        turn_baseline=turn_baseline,
                        test_regression_baseline=test_regression_baseline,
                        pre_existing_gate_issues=pre_existing_gate_issues,
                        paths_read_this_turn=paths_read_this_turn,
                        successful_edits=successful_edits,
                        failed_edits=failed_edits,
                        file_digests_before=file_digests_before,
                        syntax_gate_ct=syntax_gate_ct,
                        typecheck_gate_ct=typecheck_gate_ct,
                        web_smoke_gate_ct=web_smoke_gate_ct,
                        runtime_verify_gate_ct=runtime_verify_gate_ct,
                        test_regression_gate_ct=test_regression_gate_ct,
                        verify_gate_ct=verify_gate_ct,
                        read_before_edit_gate_ct=read_before_edit_gate_ct,
                        delivery_gate_ct=delivery_gate_ct,
                        work_claim_gate_ct=work_claim_gate_ct,
                        target_file_gate_ct=target_file_gate_ct,
                        act_report_gate_ct=act_report_gate_ct,
                        done_hint_re=_DONE_HINT,
                        set_permission=lambda mode: setattr(self, "permission", mode),
                        refresh_system_prompt=self.refresh_system_prompt,
                        tests_passed_this_turn=ctx.tests_passed_this_turn,
                        mcp_calls_ok=ctx.mcp_calls_ok,
                        backups=self.backups,
                        images_attached=bool(reference_images),
                        undefined_names=ctx.undefined_names,
                        undefined_names_gate_ct=undefined_names_gate_ct,
                        browser_proof=browser_proof,
                        request_change_start=self._request_change_start,
                    )
                )
                if gates_out.fail_error:
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=gates_out.fail_error,
                    )
                if gates_out.continue_loop:
                    if browser_proof.retries:
                        # Late in the turn the model still needs steps to reproduce and check.
                        iter_limit = max(
                            iter_limit,
                            min(
                                iteration + config.BROWSER_PROOF_STEP_BONUS,
                                max_iters + 2 * config.BROWSER_PROOF_STEP_BONUS,
                            ),
                        )
                    continue
                if turn_trust.browser_proof == NOT_PROVEN and final_text.strip():
                    final_text = final_text.rstrip() + "\n\n" + NOT_PROVEN_NOTE
                    ui.activity_note("The fix is not proven in the browser.")

                if (
                    not tool_free_turn
                    and assistant_promised_action_without_tools(assistant_content)
                    and auto_continues < MAX_AUTO_CONTINUE
                ):
                    auto_continues += 1
                    ui.status(
                        "Model replied without tools but described more work — "
                        "continuing automatically…"
                    )
                    ui.activity_note("Auto-continue (no tool_calls in last reply)")
                    push_guidance(
                        self.messages,
                        (
                            "Continue the same task now: use the appropriate tools "
                            "immediately to do what you just described. Do not only "
                            "describe — call tools in this turn, or say clearly that "
                            "the task is finished."
                        ),
                    )
                    self.trim_messages(ui)
                    continue

                if (
                    not tool_free_turn
                    and not final_text.strip()
                    and empty_reply_should_auto_continue(
                        iteration=iteration,
                        user_text=user_text,
                        ask_mode=tool_free_turn,
                    )
                ):
                    extra = ""
                    if successful_edits > 0:
                        extra = (
                            f" This turn changed {successful_edits} file(s) on disk"
                            f" ({', '.join(sorted(touched_paths)[:6])}). "
                            "Use /undo to roll back, or resend a short fix-only prompt. "
                        )
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=(
                            "Model stopped with an empty reply before finishing the task. "
                            "Resend your instruction, try /clear if context is huge, or switch model."
                            + extra
                        ),
                    )

                if ctx.tests_passed_this_turn:
                    turn_trust.project_tests = "passed"
                from magent.core.visual_recreate import next_recreate_step

                recreate_step = next_recreate_step(
                    enabled=bool(modes.visual_recreate_turn)
                    and bool(reference_images)
                    and not self.ask_mode,
                    passes_done=recreate_passes,
                    workspace=self.workspace,
                    reference_images=reference_images,
                    touched_paths=touched_paths,
                    successful_edits=successful_edits,
                    on_activity=ui.activity_note if hasattr(ui, "activity_note") else None,
                )
                if recreate_step.activity and recreate_step.status != "continue":
                    ui.activity_note(recreate_step.activity)
                if (
                    recreate_step.status == "continue"
                    and recreate_step.guidance
                    and iteration < iter_limit
                ):
                    recreate_passes += 1
                    if recreate_step.activity:
                        ui.activity_note(recreate_step.activity)
                    push_guidance(self.messages, recreate_step.guidance)
                    self.trim_messages(ui)
                    continue
                if recreate_step.status == "continue" and recreate_step.guidance:
                    final_text = (
                        final_text.rstrip()
                        + "\n\nVisual compare ran out of tool steps before the next patch:\n"
                        + recreate_step.guidance
                    )
                elif recreate_step.footnote:
                    final_text = final_text.rstrip() + "\n\n" + recreate_step.footnote
                return self.finish_successful_turn(
                    ui,
                    user_text=user_text,
                    assistant_text=final_text,
                    touched_paths=touched_paths,
                    turn_trust=turn_trust,
                    iteration=iteration,
                    fix_plan_state=fix_plan_state,
                    run_check_passed=ctx.run_check_passed_this_turn,
                    fuzzy_edits=non_exact_edits,
                )

            self.persist(last_user_preview=user_text)
            if read_only_turn:
                summary, extra = self._complete_read_turn_summary(ui, step=max_iters)
                if summary.strip():
                    foot = (
                        f"\n\n_(Read turn used {max_iters} inspect steps; "
                        "this summary wraps up automatically.)_"
                    )
                    return self.finish_successful_turn(
                        ui,
                        user_text=user_text,
                        assistant_text=summary + foot,
                        touched_paths=touched_paths,
                        turn_trust=turn_trust,
                        iteration=max_iters + extra,
                        fuzzy_edits=non_exact_edits,
                    )
                if final_text.strip():
                    return self.finish_successful_turn(
                        ui,
                        user_text=user_text,
                        assistant_text=final_text,
                        touched_paths=touched_paths,
                        turn_trust=turn_trust,
                        iteration=max_iters,
                        fuzzy_edits=non_exact_edits,
                    )
                return AgentRunResult(
                    False,
                    assistant_text=final_text,
                    iterations=max_iters,
                    error=(
                        "Read turn could not produce a summary (model or context issue). "
                        "Try /clear, a shorter question, or /ask."
                    ),
                )
            return self._stopped_at_step_limit(
                ui,
                user_text=user_text,
                tools=tools,
                iteration=iteration,
                touched_paths=touched_paths,
                final_text=final_text,
            )
        finally:
            self.active_turns = max(0, self.active_turns - 1)
            if not self._trace_turn_ok and "iteration" in locals():
                self._trace_turn_iters = iteration
            _step_rec.__exit__(None, None, None)
            if pre_existing_gate_issues:
                ui.activity_note(
                    "Pre-existing issues (unchanged this turn): "
                    + ", ".join(
                        f"{row.get('path')}" for row in pre_existing_gate_issues[:6]
                    )
                )
            ui.end_turn_activity()
            self.last_turn_touched = {p.replace("\\", "/") for p in touched_paths}
            self._pass.plan = fix_plan_state
            self._pass.edits = successful_edits
            self._pass.touched = set(self.last_turn_touched)
            if len(self.backups.changes) > turn_change_start:
                self._turn_undo_marks.append(turn_change_start)
            trust_fields = (
                turn_trust.as_completion_lines() if "turn_trust" in locals() else []
            )
            trust_map = {}
            for ln in trust_fields:
                if ": " in ln:
                    k, v = ln.split(": ", 1)
                    trust_map[k.strip()] = v.strip()
            log_turn_end(
                trace_id,
                t0=trace_t0,
                success=bool(self._trace_turn_ok),
                iterations=int(getattr(self, "_trace_turn_iters", 0)),
                tools=tools_invoked,
                trust=trust_map,
                error=self._trace_turn_err,
            )

    def _run_plan_turn(
        self,
        user_text: str,
        ui: AgentUI,
        *,
        image_paths: list[Path] | None = None,
    ) -> AgentRunResult:
        image_paths = list(image_paths or [])
        config.STREAM_VERBOSE = self.stream_verbose
        resolved_id, sync_note = lmstudio.reconcile_model_choice(self.model_id)
        if resolved_id != self.model_id:
            self.model_id = resolved_id
        if sync_note:
            ui.status(sync_note)
        try:
            lmstudio.ensure_model_loaded(self.model_id)
        except Exception as exc:
            return AgentRunResult(False, error=str(exc))

        vision_meta = lmstudio.llm_detail(self.model_id)
        use_vision = bool(image_paths) and model_supports_vision(
            self.model_id,
            kind=vision_meta.kind if vision_meta else None,
            capabilities=list(vision_meta.capabilities) if vision_meta else None,
        )
        if image_paths and not use_vision:
            if vision_bridge_configured():
                ui.activity_note("Describing image(s) with vision model for the coder…")
            user_text, image_paths, v_status, v_err = apply_vision_bridge_for_text_model(
                user_text, image_paths, on_status=ui.activity_note
            )
            if v_err:
                ui.error(f"Vision bridge: {v_err[:220]}")
            if v_status:
                ui.status(v_status)

        user_content: str | list[dict[str, Any]] = (
            build_user_content(user_text, image_paths) if image_paths else user_text
        )
        self.messages.append({"role": "user", "content": user_content})
        self._turn_messages_backup = copy.deepcopy(self.messages)
        self.trim_messages(ui)

        plan_messages = list(self.messages)
        sys_prompt = build_system_prompt_for_turn(
            self.workspace, self.permission, planning=True, model_id=self.model_id
        )
        if plan_messages and plan_messages[0].get("role") == "system":
            plan_messages[0] = {"role": "system", "content": sys_prompt}
        else:
            plan_messages.insert(0, {"role": "system", "content": sys_prompt})

        ui.begin_turn_activity()
        ui.activity_note("Plan mode — no tools, waiting for model…")
        self.active_turns += 1
        try:
            ctx_est = chars_to_token_estimate(estimate_message_chars(plan_messages))
            self._last_prompt_token_est = ctx_est
            ui.llm_wait_start(1, self.model_id, context_tokens_est=ctx_est)
            use_stream = bool(self.streaming and config.LLM_STREAM_RESPONSE)

            def _plan_live(hint: str, progress) -> None:
                if hasattr(ui, "llm_live_preview"):
                    ui.llm_live_preview(hint, 1, self.model_id, progress=progress)

            message, llm_err, llm_progress = complete_chat(
                self.client,
                model=self.model_id,
                messages=plan_messages,
                tools=None,
                stream=use_stream,
                on_live=_plan_live,
                should_cancel=self.cancel_event.is_set,
            )
            if llm_err and use_stream:
                message, llm_err, llm_progress = complete_chat(
                    self.client,
                    model=self.model_id,
                    messages=plan_messages,
                    tools=None,
                    stream=False,
                    on_live=_plan_live,
                    should_cancel=self.cancel_event.is_set,
                )
            if not llm_err and message is not None:
                self._note_llm_usage(ui, llm_progress)
            if self.cancel_event.is_set() or llm_err == "Cancelled":
                return AgentRunResult(False, error="Turn cancelled.", iterations=1)
            if llm_err:
                self.messages = repair_orphan_tool_calls(self.messages)
                return AgentRunResult(
                    False, error=friendly_llm_error(llm_err), iterations=1
                )
        finally:
            self.active_turns = max(0, self.active_turns - 1)
            ui.llm_wait_end()
            ui.end_turn_activity()

        assistant_content = strip_think_blocks(message.content or "")
        self.messages.append({"role": "assistant", "content": message.content or ""})
        if assistant_content:
            ui.assistant_message(assistant_content)
        self.persist(last_user_preview=user_text)
        ui.status("Plan ready. Use `/act` then ask to execute the plan (with tools).")
        return AgentRunResult(True, assistant_text=assistant_content, iterations=1)
