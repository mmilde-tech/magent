# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import copy
import json
import re
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import config
from config import (
    MAX_WORK_CLAIM_RETRIES,
    PermissionMode,
    TURN_BUDGET_WARN_RATIO,
)
from core.llm_chat import complete_chat
from core.openai_client import create_lm_studio_client
from core import lmstudio
from core.context_manager import estimate_message_chars, repair_tool_arguments, trim_context
from core.llm_errors import friendly_llm_error
from core.llm_retry import is_transient_llm_error
from core.turn_repair import cap_tool_result, repair_orphan_tool_calls, sanitize_tool_history
from core.llm_stream_stats import SessionTokenTotals, StreamProgress, chars_to_token_estimate
from core.conversation import (
    augment_user_text_for_read_turn,
    augment_user_text_for_vision_fix,
    augment_user_text_for_vision_qa,
    build_system_prompt_for_turn,
)
from core.persist_ui import PersistResult
from core.read_before_edit import (
    ReadBeforeEditGateReport,
    read_before_edit_block_reason,
    record_path_read,
    record_path_read_window,
)
from core.turn_completion import (
    DeliveryGateReport,
    TurnTrustReport,
    assistant_disk_path_crosscheck,
    assistant_text_after_disk_edits,
)
from core.turn_gates import (
    DeliveryGateCounters,
    ReadBeforeEditGateCounters,
    SyntaxGateCounters,
    TargetFileGateCounters,
    TypecheckGateCounters,
    VerifyGateCounters,
    WebSmokeGateCounters,
    WorkClaimGateCounters,
    emit_gate_retry,
    run_delivery_gate,
    run_read_before_edit_gate,
    run_syntax_gate,
    run_target_file_gate,
    run_typecheck_gate,
    run_verify_gate,
    run_web_smoke_gate,
    run_work_claim_gate,
)
from core.turn_guidance import push_guidance
from core.edit_file_scope import (
    edit_file_scope_user_suffix,
    edit_scope_block_message,
    parse_user_edit_file_scope,
    path_allowed_by_edit_scope,
)
from core.edit_turn_guidance import web_repair_user_suffix
from core.intent_signals import (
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
    user_web_repair_turn,
)
from core.turn_integrity import (
    snapshot_file_digests_for_delivery,
    user_explore_read_intent,
    user_fix_intent,
    work_claim_nudge,
    work_claim_without_disk_edit,
)
from core.vision import build_user_content, model_supports_vision
from core.vision_bridge import apply_vision_bridge_for_text_model, vision_bridge_configured
from core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from interface.terminal_ui import AgentUI
from memory.session_memory import SessionRecord
from security.backups import BackupStore
from security.confirm import tool_needs_confirmation
from security.permissions import can_run_shell
from tools.verification import EDIT_TOUCH_TOOLS


from core.text_sanitize import is_reasoning_only_reply, strip_think_blocks  # noqa: E402
from core.verify_loop_guard import (
    REDUNDANT_SMOKE_RESULT,
    REDUNDANT_VALIDATE_RESULT,
    is_verify_only_tool_batch,
    should_finish_after_verify_tools,
    verify_batch_all_ok,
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

def tool_call_signature(name: str, arguments: str) -> str:
    try:
        parsed = json.loads(arguments) if arguments else {}
    except json.JSONDecodeError:
        parsed = arguments
    return json.dumps({"name": name, "arguments": parsed}, sort_keys=True, ensure_ascii=False)


def _log_shell_output(ui: AgentUI, result: dict[str, Any]) -> None:
    cmd = str(result.get("command", ""))[:120]
    code = result.get("exit_code")
    out = (result.get("stdout") or "").strip().splitlines()
    err = (result.get("stderr") or "").strip().splitlines()
    preview: list[str] = []
    preview.extend(out[:4])
    if err:
        preview.append(f"stderr: {err[0][:120]}")
    if preview:
        ui.activity_note(
            f"shell exit {code} · {cmd} → " + " | ".join(preview)[:350]
        )


def identical_tool_call_should_stop(seen_count: int) -> bool:
    return seen_count > MAX_IDENTICAL_TOOL_CALLS


def _last_assistant_raw(messages: list[dict[str, Any]]) -> str:
    for m in reversed(messages):
        if m.get("role") == "assistant":
            c = m.get("content")
            if isinstance(c, str):
                return c
    return ""


def _sanitize_messages_for_persist(messages: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Drop reasoning blocks from stored assistant text (smaller sessions, less re-sent noise)."""
    out: list[dict[str, Any]] = []
    for m in messages:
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


@dataclass
class AgentRunResult:
    finished: bool
    assistant_text: str = ""
    iterations: int = 0
    error: str | None = None


@dataclass
class AgentSession:
    workspace: Path
    model_id: str
    permission: PermissionMode
    streaming: bool = True
    planning_mode: bool = False
    ask_mode: bool = False
    permission_stash: PermissionMode | None = None
    pending_images: list[Path] = field(default_factory=list)
    allowed_shell_commands: set[str] = field(default_factory=set)
    messages: list[dict[str, Any]] = field(default_factory=list)
    session_record: SessionRecord | None = None
    token_totals: SessionTokenTotals = field(default_factory=SessionTokenTotals)
    backups: BackupStore = field(init=False)
    client: OpenAI = field(init=False)
    cancel_event: threading.Event = field(init=False)
    _client_closed: bool = field(default=False, repr=False)
    _turn_messages_backup: list[dict[str, Any]] | None = field(default=None, repr=False)
    startup_notices: list[str] = field(default_factory=list)
    last_turn_trust: TurnTrustReport | None = None
    last_turn_touched: set[str] = field(default_factory=set)
    _turn_undo_marks: list[int] = field(default_factory=list)

    def __post_init__(self) -> None:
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

    def trim_messages(self, ui: AgentUI | None = None) -> None:
        def _warn(msg: str) -> None:
            if ui is not None:
                ui.status(msg)

        self.messages = trim_context(
            self.messages,
            model_id=self.model_id,
            on_warn=_warn,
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
    ) -> AgentRunResult:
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
        ui.turn_completion_summary(
            modified_paths=modified,
            trust=turn_trust,
            path_crosscheck=cross,
            explore_read_turn=explore,
        )
        self.last_turn_trust = turn_trust
        self.persist(last_user_preview=user_text)
        return AgentRunResult(True, assistant_text=out_text, iterations=iteration)

    def record_turn_to_project_memory(
        self, user_text: str, result: AgentRunResult
    ) -> None:
        from memory.project_history import TurnMemoryRecord, append_turn_memory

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
            from core.agent_log import log_event

            log_event(f"session persist failed: {exc}", level=40)
            return PersistResult(
                rolled_back=rolled_back, save_ok=False, save_error=str(exc)
            )
        if run is not None and (run.error is not None or not run.finished):
            from core.agent_log import log_event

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
        image_paths = list(image_paths or [])
        from core.image_ref_paths import (
            augment_user_text_with_image_markers,
            resolve_user_image_paths,
        )

        inline_paths, path_errors = resolve_user_image_paths(
            self.workspace, user_text, linked_paths=image_paths
        )
        for msg in path_errors:
            ui.error(f"Image path: {msg}")
        if inline_paths:
            seen = {p.resolve() for p in image_paths}
            for p in inline_paths:
                if p.resolve() not in seen:
                    image_paths.append(p)
                    seen.add(p.resolve())
            user_text = augment_user_text_with_image_markers(user_text, inline_paths)
            ui.status(
                f"Loaded {len(inline_paths)} image(s) from your message "
                f"(vision bridge → VLM on :8081)."
            )
        self.cancel_event.clear()
        self._ensure_client()
        if self.planning_mode:
            return self._run_plan_turn(user_text, ui, image_paths=image_paths)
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
        vision_bridged = False
        if image_paths and not use_vision:
            if vision_bridge_configured():
                ui.activity_note("Describing image(s) with vision model for the coder…")
            user_text, image_paths, v_status, v_err = apply_vision_bridge_for_text_model(
                user_text, image_paths
            )
            if v_err:
                ui.error(f"Vision bridge: {v_err[:220]}")
            if v_status:
                ui.status(v_status)
                vision_bridged = True
                self.trim_messages(ui)
                ui.activity_note(
                    "Vision summary added — context trimmed before coder step "
                    "(use /clear if the next LLM call still fails)."
                )

        vision_qa_turn = vision_bridged and user_vision_qa_intent(
            user_text,
            vision_summary_in_message=vision_bridged,
            workspace=self.workspace,
        )
        vision_fix_turn = (
            vision_bridged
            and not vision_qa_turn
            and user_has_edit_intent(user_text, self.workspace)
        )
        read_only_turn = (
            self.ask_mode or user_read_only_intent(user_text, self.workspace)
        ) and not vision_qa_turn
        tool_free_turn = self.ask_mode or read_only_turn or vision_qa_turn
        smoke_fixup_turn = user_smoke_fixup_turn(user_text)
        web_repair_turn = user_web_repair_turn(user_text, self.workspace)
        scoped_edit_turn = (
            user_scoped_edit_turn(user_text, self.workspace)
            and not smoke_fixup_turn
            and not web_repair_turn
        )
        minimal_edit_turn = user_minimal_edit_scope(user_text, self.workspace)
        contrast_edit_turn = user_contrast_edit_task(user_text, self.workspace)
        edit_file_scope = parse_user_edit_file_scope(user_text, self.workspace)
        file_scope_turn = edit_file_scope.active
        user_content: str | list[dict[str, Any]] = (
            build_user_content(user_text, image_paths) if image_paths else user_text
        )
        if vision_qa_turn and isinstance(user_content, str):
            user_content = augment_user_text_for_vision_qa(user_content)
        elif vision_fix_turn and isinstance(user_content, str):
            user_content = augment_user_text_for_vision_fix(user_content)
            if file_scope_turn:
                fs_suf = edit_file_scope_user_suffix(edit_file_scope, user_content)
                if fs_suf:
                    user_content = user_content.rstrip() + fs_suf
            else:
                scope = turn_scope_user_suffix(user_text, self.workspace)
                if scope and scope.strip() not in user_content:
                    user_content = user_content.rstrip() + scope
        elif file_scope_turn and isinstance(user_content, str):
            fs_suf = edit_file_scope_user_suffix(edit_file_scope, user_content)
            if fs_suf:
                user_content = user_content.rstrip() + fs_suf
        elif read_only_turn and not self.ask_mode and isinstance(user_content, str):
            user_content = augment_user_text_for_read_turn(user_content)
        elif web_repair_turn and isinstance(user_content, str):
            suffix = web_repair_user_suffix(user_content)
            if suffix:
                user_content = user_content.rstrip() + suffix
        elif scoped_edit_turn and isinstance(user_content, str):
            scope = turn_scope_user_suffix(user_text, self.workspace)
            if scope and scope.strip() not in user_content:
                user_content = user_content.rstrip() + scope
        self.messages.append({"role": "user", "content": user_content})
        self._turn_messages_backup = copy.deepcopy(self.messages)
        if image_paths:
            ui.status(f"Sent {len(image_paths)} image(s) with your message.")
        self.trim_messages(ui)
        include_smoke = (
            user_wants_smoke_driven_fixes(user_text)
            and not vision_fix_turn
            and not file_scope_turn
            and not contrast_edit_turn
        )
        tools = (
            None
            if vision_qa_turn
            else openai_tool_schemas(
                ask_only=read_only_turn,
                include_web_smoke=include_smoke,
            )
        )
        effective_perm = (
            PermissionMode.READ_ONLY if read_only_turn else self.permission
        )
        ctx = ToolContext(
            workspace=self.workspace,
            permission=effective_perm,
            backups=self.backups,
            ask_only=read_only_turn,
        )
        if self.ask_mode:
            ui.activity_note("Ask mode — read-only tools (use /act to edit)")
        elif vision_qa_turn:
            ui.activity_note("Image Q&A — answer from vision summary (no project scan)")
        elif vision_fix_turn:
            ui.activity_note(
                "Screenshot bug reference — fix in code using the vision summary"
            )
        elif read_only_turn:
            ui.activity_note(
                "Read/explain request — no file edits this turn (ask for a change to edit)"
            )
        elif smoke_fixup_turn:
            ui.activity_note(
                "Smoke-fix pass — fix only run_web_smoke failures (contrast/theme/toggle)"
            )
        elif file_scope_turn:
            ui.activity_note(
                f"File scope — writes limited ({edit_file_scope.summary})"
            )
        elif web_repair_turn:
            ui.activity_note(
                "Web repair — read → patch → validate; smoke deferred unless you asked for QA"
            )
        elif minimal_edit_turn:
            ui.activity_note(
                "Minimal change — stop after the edit succeeds; no extra fixes this turn"
            )
        elif contrast_edit_turn:
            ui.activity_note(
                "Surgical visual edit — scoped colors/contrast; mid-turn smoke off"
            )
        elif scoped_edit_turn:
            ui.activity_note(
                "Task scope — run_web_smoke off until you ask for browser/QA/contrast/theme"
            )
        final_text = ""
        auto_continues = 0
        syntax_gate_ct = SyntaxGateCounters()
        typecheck_gate_ct = TypecheckGateCounters()
        delivery_gate_ct = DeliveryGateCounters()
        work_claim_gate_ct = WorkClaimGateCounters()
        target_file_gate_ct = TargetFileGateCounters()
        read_before_edit_gate_ct = ReadBeforeEditGateCounters()
        web_smoke_gate_ct = WebSmokeGateCounters()
        verify_gate_ct = VerifyGateCounters()
        paths_read_this_turn: set[str] = set()
        touched_paths: set[str] = set()
        successful_edits = 0
        failed_edits: list[dict[str, str]] = []
        file_digests_before = snapshot_file_digests_for_delivery(self.workspace, user_text)
        turn_trust = TurnTrustReport()
        last_tool_signature = ""
        repeat_streak = 0
        repeat_nudge_sent = False
        minimal_edit_nudge_sent = False
        read_path_counts: dict[str, int] = {}
        read_repeat_nudge: set[str] = set()
        smoke_passed_since_edit = False
        syntax_valid_since_edit = False
        last_syntax_valid_path = ""
        verify_only_steps_since_edit = 0
        turn_change_start = len(self.backups.changes)
        if smoke_fixup_turn:
            max_iters = config.MAX_SMOKE_FIX_ITERATIONS
        elif web_repair_turn:
            max_iters = config.MAX_WEB_REPAIR_ITERATIONS
        elif contrast_edit_turn:
            max_iters = config.MAX_CONTRAST_EDIT_ITERATIONS
        elif minimal_edit_turn:
            max_iters = config.MAX_MINIMAL_EDIT_ITERATIONS
        elif vision_qa_turn:
            max_iters = min(6, config.MAX_READ_TURN_ITERATIONS)
        elif read_only_turn:
            max_iters = config.MAX_READ_TURN_ITERATIONS
        else:
            max_iters = config.MAX_AGENT_ITERATIONS

        ui.begin_turn_activity()
        try:
            warn_at = max(1, int(max_iters * TURN_BUDGET_WARN_RATIO))
            iteration = 0
            iter_limit = max_iters
            cap_smoke_ran = False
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
                        last_raw_cap = _last_assistant_raw(self.messages)
                        detail = (
                            "reasoning-only (hidden tags)"
                            if is_reasoning_only_reply(last_raw_cap)
                            else "empty"
                        )
                        wrap = assistant_text_after_disk_edits(
                            final_text,
                            turn_trust,
                            last_reply_detail=detail,
                        )
                        return self.finish_successful_turn(
                            ui,
                            user_text=user_text,
                            assistant_text=wrap,
                            touched_paths=touched_paths,
                            turn_trust=turn_trust,
                            iteration=iteration,
                        )
                    break
                iteration += 1
                ui.iteration_start(iteration)
                if read_only_turn and iteration == max_iters - 1:
                    ui.activity_note(
                        "Read turn — next step should be your summary (no more tools)."
                    )
                if iteration >= warn_at:
                    budget = (
                        "wrap up your summary"
                        if read_only_turn
                        else "finish or use smaller apply_patch/edit steps"
                    )
                    ui.activity_note(
                        f"Turn budget {iteration}/{max_iters} — {budget}."
                    )
                ctx_est = chars_to_token_estimate(estimate_message_chars(self.messages))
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

                    message, llm_err, llm_progress = complete_chat(
                        self.client,
                        model=self.model_id,
                        messages=self.messages,
                        tools=tools,
                        stream=use_stream,
                        on_live=_on_live,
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
                    if llm_err and use_stream:
                        ui.activity_note(
                            f"Streaming unavailable ({llm_err[:120]}) — using single response"
                        )
                        if is_transient_llm_error(llm_err):
                            time.sleep(2.0)
                        message, llm_err, llm_progress = complete_chat(
                            self.client,
                            model=self.model_id,
                            messages=self.messages,
                            tools=tools,
                            stream=False,
                            on_live=_on_live,
                            should_cancel=self.cancel_event.is_set,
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
                    if llm_err:
                        self.messages = sanitize_tool_history(self.messages)
                        self.messages = repair_orphan_tool_calls(self.messages)
                        return AgentRunResult(
                            False,
                            error=friendly_llm_error(llm_err),
                            iterations=iteration,
                        )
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
                            )
                    if assistant_content:
                        ui.assistant_message(assistant_content)
                    ui.activity_note(f"Model returned {len(tool_calls)} tool call(s)")
                    repeated_name = ""
                    verify_tool_results: list[dict[str, Any]] = []
                    for i, tc in enumerate(tool_calls):
                        name = tc.function.name
                        args = repaired_args[i]
                        ui.tool_call(name, args)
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
                            push_guidance(
                                self.messages,
                                "You called the same tool with the same arguments again. "
                                "Use a different tool, change arguments after read_file, "
                                "or finish the task.",
                            )
                            self.trim_messages(ui)
                        if identical_tool_call_should_stop(repeat_streak):
                            if name == "validate_syntax" and syntax_valid_since_edit:
                                result = {**REDUNDANT_VALIDATE_RESULT}
                                try:
                                    vp = str(json.loads(args).get("path", "") or "")
                                    if vp:
                                        result["path"] = vp
                                except json.JSONDecodeError:
                                    pass
                                ui.activity_note(
                                    "Skipped redundant validate_syntax (already valid this turn)."
                                )
                            elif name == "run_web_smoke" and smoke_passed_since_edit:
                                result = dict(REDUNDANT_SMOKE_RESULT)
                                ui.activity_note(
                                    "Skipped redundant run_web_smoke (already passed this turn)."
                                )
                            else:
                                repeated_name = name
                                result = {
                                    "success": False,
                                    "error": (
                                        f"Stopped: {name} already ran with these same arguments. "
                                        "Change the call or finish the task."
                                    ),
                                }
                                ui.activity_note(f"Stopped repeating {name}.")
                                ui.tool_result(name, result)
                                self.messages.append(
                                    {
                                        "role": "tool",
                                        "tool_call_id": tc.id,
                                        "content": json.dumps(result, ensure_ascii=False),
                                    }
                                )
                                continue
                            ui.tool_result(name, result)
                            if name in ("run_web_smoke", "validate_syntax", "verify_file"):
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
                            permission=ctx.permission,
                            allowed_shell_commands=self.allowed_shell_commands,
                        )
                        if needs:
                            if pkg_req is not None and hasattr(ui, "confirm_package_install"):
                                allowed = ui.confirm_package_install(pkg_req, reason)
                            else:
                                allowed = ui.confirm_action(reason)
                        else:
                            allowed = True
                        if needs and not allowed:
                            result = {"success": False, "error": "Cancelled by user."}
                        else:
                            if allowed and name == "run_terminal":
                                try:
                                    cmd_ok = str(json.loads(args).get("command", "")).strip()
                                    if cmd_ok:
                                        self.allowed_shell_commands.add(cmd_ok)
                                except json.JSONDecodeError:
                                    pass
                            tool_path = ""
                            try:
                                tool_path = str(json.loads(args).get("path", "") or "").strip()
                            except json.JSONDecodeError:
                                pass
                            if name == "write_file":
                                from tools.write_file_guard import write_file_arguments_unsafe

                                raw_args = tc.function.arguments or "{}"
                                unsafe = write_file_arguments_unsafe(raw_args, args)
                                if unsafe:
                                    ui.activity_note("Blocked write_file — truncated tool JSON.")
                                    result = {"success": False, "error": unsafe}
                                    ui.tool_result(name, result)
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
                                and name in ("edit_file", "write_file", "apply_patch")
                                and tool_path
                            ):
                                blocked = read_before_edit_block_reason(
                                    self.workspace,
                                    tool_path,
                                    paths_read_this_turn,
                                    tool=name,
                                    allow_create_without_read=config.READ_BEFORE_EDIT_ALLOW_CREATE,
                                )
                            if (
                                file_scope_turn
                                and name in ("edit_file", "write_file", "apply_patch")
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
                                if config.READ_BEFORE_EDIT_AUTO_PEEK and tool_path:
                                    from tools.filesystem import tool_read_file

                                    peek = tool_read_file(
                                        self.workspace,
                                        tool_path,
                                        effective_perm,
                                        start_line=1,
                                        end_line=45,
                                        line_numbers=True,
                                    )
                                    if peek.get("success") and peek.get("content"):
                                        peek_note = (
                                            "\n\n--- Disk preview (read before edit) ---\n"
                                            + str(peek["content"])[:2800]
                                        )
                                        ui.activity_note(
                                            f"Auto-peeked {tool_path} (lines 1–45) after read-before-edit block"
                                        )
                                result = {
                                    "success": False,
                                    "error": blocked + peek_note,
                                    "read_before_edit": True,
                                    "path": tool_path,
                                }
                            else:
                                preview_ok = True
                                if (
                                    config.EDIT_PREVIEW_ENABLED
                                    and name in ("write_file", "edit_file", "apply_patch")
                                    and tool_path
                                    and hasattr(ui, "confirm_action")
                                ):
                                    from tools.edit_preview import (
                                        build_edit_preview,
                                        format_preview_confirm_body,
                                    )

                                    try:
                                        arg_dict = json.loads(args)
                                    except json.JSONDecodeError:
                                        arg_dict = {}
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
                                    vpath = ""
                                    try:
                                        vpath = str(
                                            json.loads(args).get("path", "") or ""
                                        ).strip()
                                    except json.JSONDecodeError:
                                        pass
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
                                        result = cap_tool_result(
                                            name, execute_tool(name, args, ctx)
                                        )
                                else:
                                    result = cap_tool_result(
                                        name, execute_tool(name, args, ctx)
                                    )
                            if name == "read_file" and result.get("success"):
                                record_path_read(paths_read_this_turn, tool_path)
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
                                        try:
                                            ra = json.loads(args)
                                            sl = ra.get("start_line")
                                            el = ra.get("end_line")
                                            slice_key = f"{norm}@{sl}:{el}"
                                        except json.JSONDecodeError:
                                            slice_key = norm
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
                                            f"Re-read {tool_path} ({n}×) — apply_patch/edit_file next."
                                        )
                                        push_guidance(
                                            self.messages,
                                            f"You read {tool_path!r} {n} times. "
                                            "Edit with apply_patch or edit_file now, or finish.",
                                        )
                                        self.trim_messages(ui)
                            if (
                                name == "run_terminal"
                                and config.PROMPT_FOR_FULL_SHELL
                                and not result.get("success")
                                and not can_run_shell(ctx.permission)
                                and "FULL ACCESS" in str(result.get("error", ""))
                                and hasattr(ui, "confirm_action")
                            ):
                                cmd = ""
                                try:
                                    cmd = str(json.loads(args).get("command", "") or "")
                                except json.JSONDecodeError:
                                    pass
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
                                        )
                                        ui.activity_note(f"Shell running (FULL): {cmd[:200]}")
                                        result = cap_tool_result(
                                            name, execute_tool(name, args, full_ctx)
                                        )
                                        ui.activity_note(
                                            "Shell command finished (permission restored)."
                                        )
                                        _log_shell_output(ui, result)
                                    else:
                                        result = {
                                            "success": False,
                                            "error": "Shell denied — FULL access not approved.",
                                        }
                                finally:
                                    self.permission = saved_perm
                                    self.refresh_system_prompt()
                            elif name == "run_terminal" and result.get("success"):
                                _log_shell_output(ui, result)
                        if name in EDIT_TOUCH_TOOLS:
                            rel_path = None
                            try:
                                rel_path = json.loads(args).get("path")
                            except json.JSONDecodeError:
                                pass
                            if isinstance(rel_path, str) and rel_path.strip():
                                if result.get("success"):
                                    touched_paths.add(rel_path.strip())
                                    successful_edits += 1
                                    smoke_passed_since_edit = False
                                    syntax_valid_since_edit = False
                                    last_syntax_valid_path = ""
                                    verify_only_steps_since_edit = 0
                                    if (
                                        minimal_edit_turn
                                        and not minimal_edit_nudge_sent
                                    ):
                                        minimal_edit_nudge_sent = True
                                        push_guidance(
                                            self.messages,
                                            "Minimal-change task: the edit succeeded on disk. "
                                            "Reply done in chat and do not call more tools — "
                                            "no contrast, theme, or other fixes this turn.",
                                        )
                                        self.trim_messages(ui)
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
                                            push_guidance(
                                                self.messages,
                                                f"edit_file no_op on {rel}: that block is already on disk. "
                                                "Do not repeat the same old_string/new_string."
                                                f"{extra}",
                                            )
                                        elif "old_string not found" in err:
                                            push_guidance(
                                                self.messages,
                                                f"edit_file on {rel}: old_string did not match the file. "
                                                "Call read_file on that path with line_numbers true, copy "
                                                "4–10 contiguous lines into old_string (no literal \\n in "
                                                "JSON). Earlier reads may have been trimmed from context.",
                                            )
                                    elif name == "apply_patch":
                                        err = str(result.get("error") or "")
                                        rel = rel_path.strip() if rel_path else tool_path
                                        if "context mismatch" in err or "did not match" in err:
                                            push_guidance(
                                                self.messages,
                                                f"apply_patch on {rel} failed: hunk context must match "
                                                "the file exactly (spaces, comments, blank lines). "
                                                "read_file with line_numbers true on that path, then "
                                                "use edit_file with a 4–10 line old_string copied verbatim "
                                                "— often more reliable than apply_patch with local models.",
                                            )
                                        elif result.get("no_op"):
                                            push_guidance(
                                                self.messages,
                                                f"apply_patch on {rel}: patch matched file but changed "
                                                "nothing — read_file and try a different hunk or edit_file.",
                                            )
                                    if name in ("edit_file", "apply_patch"):
                                        self.trim_messages(ui)
                        if name in ("run_web_smoke", "validate_syntax", "verify_file"):
                            verify_tool_results.append(result)
                        if (
                            name == "validate_syntax"
                            and result.get("success")
                            and result.get("valid") is not False
                        ):
                            syntax_valid_since_edit = True
                            try:
                                last_syntax_valid_path = str(
                                    json.loads(args).get("path", "") or ""
                                ).strip()
                            except json.JSONDecodeError:
                                pass
                        if (
                            name == "run_web_smoke"
                            and result.get("success")
                            and result.get("passed") is True
                        ):
                            smoke_passed_since_edit = True
                        if (
                            name == "run_web_smoke"
                            and result.get("success")
                            and result.get("passed") is False
                        ):
                            turn_trust.web_smoke = "failed"
                            smoke_in_scope = include_smoke and not vision_fix_turn
                            if smoke_in_scope:
                                ui.status(
                                    "Browser smoke: issues found — fix before claiming done."
                                )
                                err_blob = json.dumps(result, ensure_ascii=False).lower()
                                if user_wants_smoke_driven_fixes(user_text) and "contrast" in err_blob:
                                    from core.smoke_guidance import smoke_midturn_guidance

                                    push_guidance(
                                        self.messages,
                                        smoke_midturn_guidance(
                                            user_text, contrast_in_report=True
                                        ),
                                    )
                                    self.trim_messages(ui)
                            else:
                                ui.status(
                                    "Browser smoke noted issues — out of scope for this task."
                                )
                                push_guidance(
                                    self.messages,
                                    "[mAgent] Smoke/contrast is not part of this prompt "
                                    "(screenshot fix or scoped edit). Ignore contrast/theme "
                                    "failures and finish what the user asked. Run /smoke "
                                    "later if they want QA.",
                                )
                                self.trim_messages(ui)
                        ui.tool_result(name, result)
                        if (
                            config.SHOW_EDIT_DIFF_ON_SAVE
                            and name in EDIT_TOUCH_TOOLS
                            and result.get("success")
                        ):
                            rel = None
                            try:
                                rel = json.loads(args).get("path")
                            except json.JSONDecodeError:
                                pass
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
                    batch_names = [tc.function.name for tc in tool_calls]
                    if is_verify_only_tool_batch(batch_names) and verify_batch_all_ok(
                        batch_names, verify_tool_results
                    ):
                        verify_only_steps_since_edit += len(batch_names)
                    self.trim_messages(ui)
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
                    if should_finish_after_verify_tools(
                        enabled=config.VERIFY_DONE_SHORT_CIRCUIT,
                        assistant_text=assistant_content,
                        tool_names=batch_names,
                        tool_results=verify_tool_results
                        if is_verify_only_tool_batch(batch_names)
                        else [],
                        successful_edits=successful_edits,
                        smoke_passed_since_edit=smoke_passed_since_edit,
                        syntax_ok_since_edit=syntax_valid_since_edit,
                        verify_only_steps_since_edit=verify_only_steps_since_edit,
                        max_verify_only_steps=(
                            2
                            if contrast_edit_turn
                            else config.MAX_VERIFY_ONLY_TOOL_STEPS
                        ),
                    ):
                        final_text = assistant_content or final_text
                        ui.activity_note(
                            "Verification green — ending turn (no more smoke/validate loop)."
                        )
                    else:
                        continue

                if assistant_content:
                    ui.assistant_message(assistant_content)
                final_text = assistant_content

                syn_step = run_syntax_gate(
                    workspace=self.workspace,
                    touched_paths=touched_paths,
                    counters=syntax_gate_ct,
                    turn_trust=turn_trust,
                    ui=ui,
                )
                if syn_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=syn_step.error or "Syntax gate failed.",
                    )
                if emit_gate_retry(syn_step, self.messages, ui, self.trim_messages):
                    continue

                tc_step = run_typecheck_gate(
                    workspace=self.workspace,
                    touched_paths=touched_paths,
                    counters=typecheck_gate_ct,
                    ui=ui,
                )
                if tc_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=tc_step.error or "Typecheck gate failed.",
                    )
                if emit_gate_retry(tc_step, self.messages, ui, self.trim_messages):
                    continue

                ws_step = run_web_smoke_gate(
                    workspace=self.workspace,
                    touched_paths=touched_paths,
                    user_text=user_text,
                    client=self.client,
                    model_id=self.model_id,
                    permission=effective_perm,
                    counters=web_smoke_gate_ct,
                    turn_trust=turn_trust,
                    ui=ui,
                )
                if emit_gate_retry(ws_step, self.messages, ui, self.trim_messages):
                    continue

                verify_step = run_verify_gate(
                    workspace=self.workspace,
                    touched_paths=touched_paths,
                    permission=self.permission,
                    set_permission=lambda mode: setattr(self, "permission", mode),
                    refresh_system_prompt=self.refresh_system_prompt,
                    counters=verify_gate_ct,
                    turn_trust=turn_trust,
                    ui=ui,
                )
                if verify_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=verify_step.error or "Verify gate failed.",
                    )
                if emit_gate_retry(verify_step, self.messages, ui, self.trim_messages):
                    continue

                rb_step = run_read_before_edit_gate(
                    workspace=self.workspace,
                    touched_paths=touched_paths,
                    paths_read_this_turn=paths_read_this_turn,
                    successful_edits=successful_edits,
                    ask_mode=tool_free_turn,
                    counters=read_before_edit_gate_ct,
                    turn_trust=turn_trust,
                    ui=ui,
                )
                if rb_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=rb_step.error or "Read-before-edit gate failed.",
                    )
                if emit_gate_retry(rb_step, self.messages, ui, self.trim_messages):
                    continue

                del_step = run_delivery_gate(
                    user_text=user_text,
                    assistant_text=final_text,
                    touched_paths=touched_paths,
                    workspace=self.workspace,
                    file_digests_before=file_digests_before,
                    successful_edits=successful_edits,
                    ask_mode=tool_free_turn,
                    counters=delivery_gate_ct,
                    turn_trust=turn_trust,
                    ui=ui,
                )
                if del_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=del_step.error or "Delivery gate failed.",
                    )
                if emit_gate_retry(del_step, self.messages, ui, self.trim_messages):
                    continue

                wc_step = run_work_claim_gate(
                    user_text=user_text,
                    assistant_text=final_text,
                    successful_edits=successful_edits,
                    failed_edits=failed_edits,
                    ask_mode=tool_free_turn,
                    counters=work_claim_gate_ct,
                    ui=ui,
                )
                if wc_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=wc_step.error or "Work-claim gate failed.",
                    )
                if emit_gate_retry(wc_step, self.messages, ui, self.trim_messages):
                    continue

                tgt_step = run_target_file_gate(
                    user_text=user_text,
                    assistant_text=final_text,
                    touched_paths=touched_paths,
                    workspace=self.workspace,
                    done_hint_re=_DONE_HINT,
                    counters=target_file_gate_ct,
                    ask_mode=tool_free_turn,
                    ui=ui,
                )
                if tgt_step.action == "fail":
                    self.persist(last_user_preview=user_text)
                    return AgentRunResult(
                        False,
                        assistant_text=final_text,
                        iterations=iteration,
                        error=tgt_step.error or "Target-file gate failed.",
                    )
                if emit_gate_retry(tgt_step, self.messages, ui, self.trim_messages):
                    continue

                empty_no_tools = not tool_calls and not assistant_content.strip()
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

                return self.finish_successful_turn(
                    ui,
                    user_text=user_text,
                    assistant_text=final_text,
                    touched_paths=touched_paths,
                    turn_trust=turn_trust,
                    iteration=iteration,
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
                    )
                if final_text.strip():
                    return self.finish_successful_turn(
                        ui,
                        user_text=user_text,
                        assistant_text=final_text,
                        touched_paths=touched_paths,
                        turn_trust=turn_trust,
                        iteration=max_iters,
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
            return AgentRunResult(
                False,
                assistant_text=final_text,
                iterations=max_iters,
                error=f"Stopped after {max_iters} tool steps (safety limit).",
            )
        finally:
            ui.end_turn_activity()
            self.last_turn_touched = {p.replace("\\", "/") for p in touched_paths}
            if len(self.backups.changes) > turn_change_start:
                self._turn_undo_marks.append(turn_change_start)

    def _run_plan_turn(
        self,
        user_text: str,
        ui: AgentUI,
        *,
        image_paths: list[Path] | None = None,
    ) -> AgentRunResult:
        image_paths = list(image_paths or [])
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
                user_text, image_paths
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
        try:
            ctx_est = chars_to_token_estimate(estimate_message_chars(plan_messages))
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
            ui.llm_wait_end()
            ui.end_turn_activity()

        assistant_content = strip_think_blocks(message.content or "")
        self.messages.append({"role": "assistant", "content": message.content or ""})
        if assistant_content:
            ui.assistant_message(assistant_content)
        self.persist(last_user_preview=user_text)
        ui.status("Plan ready. Use `/act` then ask to execute the plan (with tools).")
        return AgentRunResult(True, assistant_text=assistant_content, iterations=1)
