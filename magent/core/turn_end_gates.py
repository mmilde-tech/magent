# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
"""Run completion gates in one place (extracted from execution_loop)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from magent import config
from magent.core.act_report_gate import missing_act_report_sections
from magent.core.browser_proof import BrowserProof, files_before
from magent.core.turn_budget import only_text_changed
from magent.core.turn_completion import TurnTrustReport
from magent.core.turn_gates import (
    ActReportGateCounters,
    DeliveryGateCounters,
    GateStepResult,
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
    emit_gate_retry,
    run_act_report_gate,
    run_browser_proof_gate,
    run_delivery_gate,
    run_read_before_edit_gate,
    run_runtime_verify_gate,
    run_syntax_gate,
    run_target_file_gate,
    run_test_regression_gate,
    run_typecheck_gate,
    run_verify_gate,
    run_undefined_names_gate,
    run_web_smoke_gate,
    run_work_claim_gate,
)
from magent.interface.terminal_ui import AgentUI

TrimFn = Callable[[AgentUI | None], None]


@dataclass
class TurnEndGateContext:
    workspace: Path
    user_text: str
    assistant_text: str
    touched_paths: set[str]
    tool_free_turn: bool
    effective_perm: Any
    client: Any
    model_id: str
    messages: list[dict[str, Any]]
    ui: AgentUI
    trim_messages: TrimFn
    turn_trust: TurnTrustReport
    turn_baseline: Any
    test_regression_baseline: Any
    pre_existing_gate_issues: list[dict]
    paths_read_this_turn: set[str]
    successful_edits: int
    failed_edits: int
    file_digests_before: dict[str, str]
    syntax_gate_ct: SyntaxGateCounters
    typecheck_gate_ct: TypecheckGateCounters
    web_smoke_gate_ct: WebSmokeGateCounters
    runtime_verify_gate_ct: RuntimeVerifyGateCounters
    test_regression_gate_ct: TestRegressionGateCounters
    verify_gate_ct: VerifyGateCounters
    read_before_edit_gate_ct: ReadBeforeEditGateCounters
    delivery_gate_ct: DeliveryGateCounters
    work_claim_gate_ct: WorkClaimGateCounters
    target_file_gate_ct: TargetFileGateCounters
    act_report_gate_ct: ActReportGateCounters
    done_hint_re: Any
    set_permission: Callable[[Any], None]
    refresh_system_prompt: Callable[[], None]
    tests_passed_this_turn: bool = False
    mcp_calls_ok: int = 0
    backups: Any = None
    images_attached: bool = False
    undefined_names: dict[str, dict[str, int]] = field(default_factory=dict)
    browser_proof: BrowserProof = field(default_factory=BrowserProof)
    request_change_start: int = 0
    undefined_names_gate_ct: UndefinedNamesGateCounters = field(
        default_factory=UndefinedNamesGateCounters
    )


@dataclass
class TurnEndGateOutcome:
    continue_loop: bool = False
    fail_error: str | None = None


def _fail(step: GateStepResult, default: str) -> TurnEndGateOutcome:
    return TurnEndGateOutcome(fail_error=step.error or default)


def _retry_now(step: GateStepResult, ctx: TurnEndGateContext) -> TurnEndGateOutcome | None:
    """Stop at the first gate that asks for a retry.

    Later gates would count a retry of their own that the model never sees (only one nudge
    is sent per step), and would run browser checks / test suites on code that is about to
    change anyway. They run again after the model's next reply.
    """
    if step.action == "retry" and emit_gate_retry(step, ctx.messages, ctx.ui, ctx.trim_messages):
        return TurnEndGateOutcome(continue_loop=True)
    return None


def run_turn_end_gates(ctx: TurnEndGateContext) -> TurnEndGateOutcome:
    steps: list[tuple[GateStepResult, str]] = []

    syn_step = run_syntax_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        counters=ctx.syntax_gate_ct,
        turn_trust=ctx.turn_trust,
        ui=ctx.ui,
        backups=ctx.backups,
        turn_baseline=ctx.turn_baseline,
        pre_existing_issues=ctx.pre_existing_gate_issues,
    )
    if syn_step.action == "fail":
        return _fail(syn_step, "Syntax checks still fail on edited files.")
    steps.append((syn_step, "syntax"))
    if (out := _retry_now(syn_step, ctx)) is not None:
        return out

    un_step = run_undefined_names_gate(
        workspace=ctx.workspace,
        undefined=ctx.undefined_names,
        counters=ctx.undefined_names_gate_ct,
        ui=ctx.ui,
    )
    steps.append((un_step, "undefined_names"))
    if (out := _retry_now(un_step, ctx)) is not None:
        return out

    tc_step = run_typecheck_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        counters=ctx.typecheck_gate_ct,
        ui=ctx.ui,
    )
    if tc_step.action == "fail":
        return _fail(tc_step, "TypeScript check failed.")
    steps.append((tc_step, "typecheck"))
    if (out := _retry_now(tc_step, ctx)) is not None:
        return out

    ws_step = run_web_smoke_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        user_text=ctx.user_text,
        client=ctx.client,
        model_id=ctx.model_id,
        permission=ctx.effective_perm,
        counters=ctx.web_smoke_gate_ct,
        turn_trust=ctx.turn_trust,
        ui=ctx.ui,
        turn_baseline=ctx.turn_baseline,
        pre_existing_issues=ctx.pre_existing_gate_issues,
        images_attached=ctx.images_attached,
    )
    steps.append((ws_step, "web_smoke"))
    if (out := _retry_now(ws_step, ctx)) is not None:
        return out

    rv_step = run_runtime_verify_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        user_text=ctx.user_text,
        counters=ctx.runtime_verify_gate_ct,
        turn_trust=ctx.turn_trust,
        ui=ctx.ui,
    )
    if rv_step.action == "fail":
        return _fail(rv_step, "Runtime verification failed.")
    steps.append((rv_step, "runtime"))
    if (out := _retry_now(rv_step, ctx)) is not None:
        return out

    if all(step.action == "proceed" for step, _name in steps):
        # Only on files that already load; a syntax error would fail every check.
        bp_step = run_browser_proof_gate(
            workspace=ctx.workspace,
            touched_paths=ctx.touched_paths,
            proof=ctx.browser_proof,
            before=files_before(getattr(ctx.backups, "changes", None) or [], ctx.request_change_start),
            turn_trust=ctx.turn_trust,
            ui=ctx.ui,
        )
        steps.append((bp_step, "browser_proof"))
        if (out := _retry_now(bp_step, ctx)) is not None:
            return out

    tr_step = run_test_regression_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        baseline=None if only_text_changed(ctx.touched_paths) else ctx.test_regression_baseline,
        counters=ctx.test_regression_gate_ct,
        ui=ctx.ui,
        turn_trust=ctx.turn_trust,
    )
    if ctx.tests_passed_this_turn:
        ctx.turn_trust.project_tests = "passed"
    if tr_step.action == "fail":
        return _fail(tr_step, tr_step.error or "Project tests regressed.")
    steps.append((tr_step, "tests"))
    if (out := _retry_now(tr_step, ctx)) is not None:
        return out

    verify_step = run_verify_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        permission=ctx.effective_perm,
        set_permission=ctx.set_permission,
        refresh_system_prompt=ctx.refresh_system_prompt,
        counters=ctx.verify_gate_ct,
        turn_trust=ctx.turn_trust,
        ui=ctx.ui,
    )
    if verify_step.action == "fail":
        return _fail(verify_step, "Project verify hooks failed.")
    steps.append((verify_step, "verify"))
    if (out := _retry_now(verify_step, ctx)) is not None:
        return out

    rb_step = run_read_before_edit_gate(
        workspace=ctx.workspace,
        touched_paths=ctx.touched_paths,
        paths_read_this_turn=ctx.paths_read_this_turn,
        successful_edits=ctx.successful_edits,
        ask_mode=ctx.tool_free_turn,
        counters=ctx.read_before_edit_gate_ct,
        turn_trust=ctx.turn_trust,
        ui=ctx.ui,
    )
    if rb_step.action == "fail":
        return _fail(rb_step, "Edited files without reading them first.")
    steps.append((rb_step, "read_before_edit"))
    if (out := _retry_now(rb_step, ctx)) is not None:
        return out

    del_step = run_delivery_gate(
        user_text=ctx.user_text,
        assistant_text=ctx.assistant_text,
        touched_paths=ctx.touched_paths,
        workspace=ctx.workspace,
        file_digests_before=ctx.file_digests_before,
        successful_edits=ctx.successful_edits,
        ask_mode=ctx.tool_free_turn,
        counters=ctx.delivery_gate_ct,
        turn_trust=ctx.turn_trust,
        ui=ctx.ui,
    )
    if del_step.action == "fail":
        return _fail(del_step, "Delivery check failed.")
    steps.append((del_step, "delivery"))
    if (out := _retry_now(del_step, ctx)) is not None:
        return out

    wc_step = run_work_claim_gate(
        user_text=ctx.user_text,
        assistant_text=ctx.assistant_text,
        successful_edits=ctx.successful_edits,
        failed_edits=ctx.failed_edits,
        # "Updated the ticket" is real work without a disk edit when an MCP tool did it.
        ask_mode=ctx.tool_free_turn or ctx.mcp_calls_ok > 0,
        counters=ctx.work_claim_gate_ct,
        ui=ctx.ui,
    )
    if wc_step.action == "fail":
        return _fail(wc_step, "Described fixes but nothing changed on disk.")
    steps.append((wc_step, "work_claim"))
    if (out := _retry_now(wc_step, ctx)) is not None:
        return out

    tgt_step = run_target_file_gate(
        user_text=ctx.user_text,
        assistant_text=ctx.assistant_text,
        touched_paths=ctx.touched_paths,
        workspace=ctx.workspace,
        done_hint_re=ctx.done_hint_re,
        counters=ctx.target_file_gate_ct,
        ask_mode=ctx.tool_free_turn,
        ui=ctx.ui,
    )
    if tgt_step.action == "fail":
        return _fail(tgt_step, "Named files are still invalid.")
    steps.append((tgt_step, "target_file"))
    if (out := _retry_now(tgt_step, ctx)) is not None:
        return out

    if (
        config.ACT_REPORT_GATE_ENABLED
        and ctx.successful_edits > 0
        and not ctx.tool_free_turn
    ):
        missing = missing_act_report_sections(ctx.assistant_text)
        ar_step = run_act_report_gate(
            missing_sections=missing,
            counters=ctx.act_report_gate_ct,
            ui=ctx.ui,
        )
        if ar_step.action == "fail":
            return _fail(ar_step, "Final reply is missing required sections.")
        steps.append((ar_step, "act_report"))
        if (out := _retry_now(ar_step, ctx)) is not None:
            return out

    return TurnEndGateOutcome()