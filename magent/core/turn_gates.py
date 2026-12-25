# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Completion gates (syntax, delivery, …) extracted from execution_loop for clarity."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any, Literal

from magent import config
from magent.config import MAX_WORK_CLAIM_RETRIES, PermissionMode, WEB_SMOKE_GATE_MAX_RETRIES
from magent.core.browser_proof import (
    NOT_PROVEN,
    BrowserProof,
    page_code_touched,
    page_problem_nudge,
    proof_nudge,
)
from magent.core.read_before_edit import (
    ReadBeforeEditGateReport,
    read_before_edit_gate_issues,
    read_before_edit_nudge,
)
from magent.core.turn_completion import DeliveryGateReport, TurnTrustReport
from magent.core.edit_file_scope import user_edit_file_scope_turn
from magent.core.intent_signals import (
    user_layout_edit_turn,
    user_ui_feature_turn,
    user_minimal_edit_scope,
    user_scoped_edit_turn,
    user_smoke_fixup_turn,
    user_wants_smoke_driven_fixes,
    user_web_repair_turn,
)
from magent.core.turn_integrity import (
    collect_target_paths,
    delivery_gate_issues,
    delivery_gate_nudge,
    failing_targets,
    smoke_should_auto_retry,
    smoke_vision_skip_blocks_turn,
    target_file_nudge,
    touched_includes_web_surface,
    user_fix_intent,
    user_visual_qa_intent,
    work_claim_nudge,
    work_claim_without_disk_edit,
)
from magent.interface.terminal_ui import AgentUI
from magent.tools.builtin_web_smoke import (
    apply_vision_review_to_smoke_report,
    builtin_web_smoke_nudge_message,
    evaluate_builtin_web_smoke,
    format_smoke_user_choice_prompt,
)
from magent.tools.project_verify import (
    evaluate_verify_gate,
    format_verify_full_access_prompt,
    verify_gate_nudge_message,
)
from magent.core.syntax_remediation import apply_syntax_autofixes
from magent.tools.verification import evaluate_syntax_gate, syntax_gate_nudge_message
from magent.tools.web_smoke_vision import review_smoke_screenshots

GateAction = Literal["proceed", "retry", "fail"]


@dataclass
class GateStepResult:
    action: GateAction
    error: str | None = None
    nudge: str | None = None
    status_line: str | None = None
    activity_line: str | None = None


@dataclass
class SyntaxGateCounters:
    retries: int = 0


@dataclass
class TypecheckGateCounters:
    retries: int = 0


@dataclass
class DeliveryGateCounters:
    retries: int = 0


@dataclass
class WorkClaimGateCounters:
    retries: int = 0


@dataclass
class TargetFileGateCounters:
    retries: int = 0


@dataclass
class ReadBeforeEditGateCounters:
    retries: int = 0


@dataclass
class WebSmokeGateCounters:
    retries: int = 0
    file_url_retries: int = 0


@dataclass
class RuntimeVerifyGateCounters:
    retries: int = 0


@dataclass
class UndefinedNamesGateCounters:
    retries: int = 0


@dataclass
class VerifyGateCounters:
    retries: int = 0


@dataclass
class TestRegressionGateCounters:
    retries: int = 0


@dataclass
class ActReportGateCounters:
    retries: int = 0


def run_syntax_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    counters: SyntaxGateCounters,
    turn_trust: TurnTrustReport,
    ui: AgentUI,
    backups: object | None = None,
    turn_baseline: object | None = None,
    pre_existing_issues: list[dict] | None = None,
) -> GateStepResult:
    if not config.SYNTAX_GATE_ENABLED or not touched_paths:
        return GateStepResult("proceed")
    gate_report = evaluate_syntax_gate(
        workspace,
        touched_paths,
        strict_unknown=config.SYNTAX_GATE_STRICT_UNKNOWN,
    )
    gate_report = apply_syntax_autofixes(
        workspace,
        gate_report,
        backups=backups,
        ui=ui,
        strict_unknown=config.SYNTAX_GATE_STRICT_UNKNOWN,
    )
    if turn_baseline is not None and config.GATE_BASELINE_ENABLED:
        from magent.core.turn_baseline import filter_syntax_gate_with_baseline

        gate_report, pre = filter_syntax_gate_with_baseline(gate_report, turn_baseline)
        if pre and pre_existing_issues is not None:
            pre_existing_issues.extend(pre)
        if pre:
            ui.activity_note(
                f"Syntax baseline: {len(pre)} file(s) still have pre-existing issues (not nudging)."
            )
    ui.syntax_gate_summary(gate_report)
    if gate_report.passed:
        turn_trust.syntax = "passed"
        return GateStepResult("proceed")
    if counters.retries < config.SYNTAX_GATE_MAX_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=syntax_gate_nudge_message(gate_report),
            status_line="Edited files still have syntax errors — fixing those before done.",
            activity_line=f"Syntax retry {counters.retries}/{config.SYNTAX_GATE_MAX_RETRIES}",
        )
    return GateStepResult(
        "fail",
        error=(
            "Syntax verification still failing on edited files after "
            f"{config.SYNTAX_GATE_MAX_RETRIES} retries. Open the files or run validate_syntax."
        ),
    )


def run_undefined_names_gate(
    *,
    workspace: Path,
    undefined: dict[str, dict[str, int]],
    counters: UndefinedNamesGateCounters,
    ui: AgentUI,
) -> GateStepResult:
    """Ask once about names this turn's edits use but nothing defines; never fails the turn."""
    if not undefined:
        return GateStepResult("proceed")
    from magent.tools.undefined_names import describe, undefined_names

    left: dict[str, dict[str, int]] = {}
    for path, names in undefined.items():
        now = undefined_names(workspace, path)
        if still := {n: line for n, line in now.items() if n in names}:
            left[path] = still
    if not left:
        return GateStepResult("proceed")
    if counters.retries:
        ui.activity_note(f"Not defined anywhere: {describe(left)}")
        return GateStepResult("proceed")
    counters.retries += 1
    return GateStepResult(
        "retry",
        nudge=(
            f"Your edits use names that nothing defines: {describe(left)}. The code fails when it "
            "gets there. Correct the name, add the definition, or update the callers. If the name "
            "comes from a library loaded at run time, say so and finish."
        ),
        status_line="An edit uses a name that is not defined — fixing that before done.",
        activity_line="Undefined name check",
    )


def run_typecheck_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    counters: TypecheckGateCounters,
    ui: AgentUI,
) -> GateStepResult:
    if not config.TYPECHECK_GATE_ENABLED or not touched_paths:
        return GateStepResult("proceed")
    from magent.tools.project_diagnostics import evaluate_project_typecheck

    tc_report = evaluate_project_typecheck(workspace, touched_paths)
    if tc_report.ran and tc_report.passed:
        ui.status(f"Typecheck gate: passed ({tc_report.tsconfig or 'tsc'})")
        return GateStepResult("proceed")
    if tc_report.ran and not tc_report.passed:
        if counters.retries < config.TYPECHECK_GATE_MAX_RETRIES:
            counters.retries += 1
            return GateStepResult(
                "retry",
                nudge=tc_report.nudge_message(),
                status_line="TypeScript check failed on this project — fix errors before done.",
                activity_line=(
                    f"Typecheck retry {counters.retries}/{config.TYPECHECK_GATE_MAX_RETRIES}"
                ),
            )
        return GateStepResult(
            "fail",
            error=(
                "Project tsc --noEmit still failing after "
                f"{config.TYPECHECK_GATE_MAX_RETRIES} retries."
            ),
        )
    return GateStepResult("proceed")


def run_read_before_edit_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    paths_read_this_turn: set[str],
    successful_edits: int,
    ask_mode: bool,
    counters: ReadBeforeEditGateCounters,
    turn_trust: TurnTrustReport,
    ui: AgentUI,
) -> GateStepResult:
    if (
        ask_mode
        or not config.READ_BEFORE_EDIT_GATE_ON_COMPLETE
        or not config.READ_BEFORE_EDIT_ENABLED
        or successful_edits <= 0
    ):
        return GateStepResult("proceed")
    rb_issues = read_before_edit_gate_issues(workspace, touched_paths, paths_read_this_turn)
    if not rb_issues:
        turn_trust.read_before_edit = "passed"
        return GateStepResult("proceed")
    ui.read_before_edit_summary(ReadBeforeEditGateReport(passed=False, issues=rb_issues))
    if counters.retries < MAX_WORK_CLAIM_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=read_before_edit_nudge(rb_issues),
            status_line="Read each file with read_file before editing it again.",
        )
    return GateStepResult(
        "fail",
        error=(
            "Edited files were not read_file'd this turn before writing. " f"{rb_issues[0]}"
        ),
    )


def run_delivery_gate(
    *,
    user_text: str,
    assistant_text: str,
    touched_paths: set[str],
    workspace: Path,
    file_digests_before: dict[str, str],
    successful_edits: int,
    ask_mode: bool,
    counters: DeliveryGateCounters,
    turn_trust: TurnTrustReport,
    ui: AgentUI,
) -> GateStepResult:
    if ask_mode or not config.DELIVERY_GATE_ENABLED or successful_edits <= 0:
        return GateStepResult("proceed")
    delivery_issues = delivery_gate_issues(
        user_text=user_text,
        assistant_text=assistant_text,
        touched_paths=touched_paths,
        workspace=workspace,
        file_digests_before=file_digests_before,
    )
    if not delivery_issues:
        turn_trust.delivery = "passed"
        return GateStepResult("proceed")
    ui.delivery_gate_summary(DeliveryGateReport(passed=False, issues=delivery_issues))
    if counters.retries < MAX_WORK_CLAIM_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=delivery_gate_nudge(delivery_issues),
            status_line="The page on disk does not match what you described — adjusting…",
            activity_line=f"Delivery gate retry {counters.retries}/{MAX_WORK_CLAIM_RETRIES}",
        )
    return GateStepResult(
        "fail",
        error=(
            "Task claimed done but the live HTML path or file content did not match. "
            f"{delivery_issues[0]}"
        ),
    )


def run_work_claim_gate(
    *,
    user_text: str,
    assistant_text: str,
    successful_edits: int,
    failed_edits: list[dict],
    ask_mode: bool,
    counters: WorkClaimGateCounters,
    ui: AgentUI,
) -> GateStepResult:
    if (
        ask_mode
        or not config.WORK_CLAIM_GATE_ENABLED
        or not work_claim_without_disk_edit(user_text, assistant_text, successful_edits=successful_edits)
    ):
        return GateStepResult("proceed")
    if counters.retries < MAX_WORK_CLAIM_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=work_claim_nudge(user_text=user_text, failed_edits=failed_edits),
            status_line="You described a fix but no file changed — use edit_file or write_file.",
            activity_line=f"Work-claim retry {counters.retries}/{MAX_WORK_CLAIM_RETRIES}",
        )
    return GateStepResult(
        "fail",
        error=(
            "Agent described file changes without a successful edit_file/write_file. "
            "Check the file on disk and retry."
        ),
    )


def run_target_file_gate(
    *,
    user_text: str,
    assistant_text: str,
    touched_paths: set[str],
    workspace: Path,
    done_hint_re: Any,
    counters: TargetFileGateCounters,
    ask_mode: bool,
    ui: AgentUI,
) -> GateStepResult:
    if ask_mode or not config.TARGET_FILE_GATE_ENABLED:
        return GateStepResult("proceed")
    if not (user_fix_intent(user_text) or touched_paths or done_hint_re.search(assistant_text)):
        return GateStepResult("proceed")
    targets = collect_target_paths(user_text, assistant_text, workspace)
    targets |= touched_paths
    target_failures = failing_targets(workspace, targets)
    if not target_failures:
        return GateStepResult("proceed")
    if counters.retries < MAX_WORK_CLAIM_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=target_file_nudge(target_failures),
            status_line="Files you named still fail checks — fix them before done.",
            activity_line=f"Target-file gate retry {counters.retries}/{MAX_WORK_CLAIM_RETRIES}",
        )
    return GateStepResult(
        "fail",
        error="Target file(s) still fail syntax on disk after retries.",
    )


def run_web_smoke_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    user_text: str,
    client: Any,
    model_id: str,
    permission: PermissionMode,
    counters: WebSmokeGateCounters,
    turn_trust: TurnTrustReport,
    ui: AgentUI,
    turn_baseline: object | None = None,
    pre_existing_issues: list[dict] | None = None,
    images_attached: bool = False,
) -> GateStepResult:
    if touched_paths and counters.file_url_retries < 1:
        from magent.tools.inline_scripts import file_url_gate_nudge

        nudge = file_url_gate_nudge(workspace, user_text)
        if nudge:
            counters.file_url_retries += 1
            return GateStepResult(
                "retry",
                nudge=nudge,
                status_line="The page still cannot run when opened from disk (file://) — fixing.",
                activity_line="Page check (file://): local module scripts are blocked",
            )
    if not config.BUILTIN_WEB_SMOKE_ENABLED or not touched_paths:
        return GateStepResult("proceed")
    if (
        user_minimal_edit_scope(user_text)
        or user_ui_feature_turn(user_text, workspace)
        or user_layout_edit_turn(user_text, workspace)
        or user_scoped_edit_turn(user_text, workspace)
        or user_web_repair_turn(user_text, workspace)
        or user_edit_file_scope_turn(user_text, workspace)
    ):
        turn_trust.web_smoke = "skipped"
        ui.activity_note(
            "Web smoke skipped — fix/scope turn (use /smoke, /smokefix, or name contrast/theme)."
        )
        return GateStepResult("proceed")
    web_smoke = evaluate_builtin_web_smoke(
        workspace,
        touched_paths,
        skip_if_unavailable=config.BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE,
        permission=permission,
        user_text=user_text,
    )
    if not web_smoke.passed and config.BUILTIN_WEB_SMOKE_AUTOFIX:
        from magent.core.smoke_autofix import apply_autofix_for_smoke_report

        patched = apply_autofix_for_smoke_report(workspace, web_smoke)
        if patched:
            ui.activity_note("Smoke autofix: " + ", ".join(patched))
            web_smoke = evaluate_builtin_web_smoke(
                workspace,
                touched_paths,
                skip_if_unavailable=config.BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE,
                permission=permission,
                user_text=user_text,
            )
    if turn_baseline is not None and config.GATE_BASELINE_ENABLED:
        from magent.core.turn_baseline import filter_web_smoke_failures

        web_smoke, pre_smoke = filter_web_smoke_failures(web_smoke, turn_baseline)
        if pre_smoke:
            ui.activity_note(
                f"Smoke baseline: {len(pre_smoke)} pre-existing browser issue(s) not nudging model."
            )
            if pre_existing_issues is not None:
                pre_existing_issues.append(
                    {"path": "(browser)", "errors": list(pre_smoke)[:12]}
                )
    if (
        web_smoke.passed
        and config.BUILTIN_WEB_SMOKE_VISION_REVIEW
        and web_smoke.artifacts
        # The separate vision model loads only for turns where the user attached an image.
        and (images_attached or not config.VISION_LLAMA_ENABLED)
        and (
            user_visual_qa_intent(user_text)
            or (
                config.BUILTIN_WEB_SMOKE_VISION_ON_WEB_EDIT
                and touched_includes_web_surface(touched_paths)
            )
        )
    ):
        ui.activity_note("Reviewing smoke screenshots (vision model)…")
        vision = review_smoke_screenshots(client, model_id, workspace, web_smoke.artifacts)
        if vision.get("skipped"):
            ui.activity_note(f"Smoke vision skipped: {vision.get('reason', 'not a VLM')}")
        apply_vision_review_to_smoke_report(web_smoke, vision)
        web_touched = touched_includes_web_surface(touched_paths)
        if smoke_vision_skip_blocks_turn(
            vision,
            skip_non_vlm=config.BUILTIN_WEB_SMOKE_VISION_SKIP_NON_VLM,
            require_vision_on_web_edit=(
                config.BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT
                and config.BUILTIN_WEB_SMOKE_VISION_ON_WEB_EDIT
            ),
            web_surface_touched=web_touched,
        ):
            hint = (
                "Set MAGENT_VISION_LLAMA_MODEL (VLM on :8081) or load a vision model for HTML/CSS work, "
                "or set config.BUILTIN_WEB_SMOKE_VISION_REQUIRED_ON_WEB_EDIT=False in mAgent config."
            )
            web_smoke.passed = False
            web_smoke.failures.append(
                {
                    "name": "web smoke vision review",
                    "error": f"{vision.get('reason', 'vision required')}. {hint}",
                }
            )
    if (
        web_smoke.hooks_run
        or web_smoke.failures
        or web_smoke.skipped
        or web_smoke.artifacts
    ):
        ui.verify_gate_summary(web_smoke)
    if not web_smoke.passed and not user_wants_smoke_driven_fixes(user_text):
        turn_trust.web_smoke = "failed"
        ui.status(
            "Browser reported issues outside this task — finishing without a smoke fix loop."
        )
        ui.activity_note(
            "Smoke/contrast not in your prompt — run /smoke or ask explicitly when you want those fixes."
        )
        return GateStepResult("proceed")
    if not web_smoke.passed:
        scoped_retry = smoke_should_auto_retry(user_text)
        confirm = getattr(ui, "confirm_action", None)
        user_fix = user_smoke_fixup_turn(user_text)
        if user_fix:
            ui.activity_note("Smoke-fix pass — auto-retry without Allow dialog.")
        elif config.SMOKE_GATE_ASK_BEFORE_FIX and confirm:
            ui.status("Browser check found issues — Allow/Deny to fix or finish.")
            ui.activity_note(
                "Smoke/contrast: click Allow to fix now, Deny to finish your task."
            )
            user_fix = bool(confirm(format_smoke_user_choice_prompt(web_smoke)))
        elif (not config.SMOKE_GATE_ASK_BEFORE_FIX and not config.SMOKE_GATE_SCOPE_STRICT) or (
            not config.SMOKE_GATE_ASK_BEFORE_FIX and scoped_retry
        ):
            user_fix = True
        if user_fix and counters.retries < WEB_SMOKE_GATE_MAX_RETRIES:
            counters.retries += 1
            return GateStepResult(
                "retry",
                nudge=builtin_web_smoke_nudge_message(
                    web_smoke, workspace=workspace, user_text=user_text
                ),
                status_line="Web smoke — asking model to fix reported issues…",
                activity_line=(
                    f"Web smoke retry {counters.retries}/{WEB_SMOKE_GATE_MAX_RETRIES}"
                ),
            )
        if user_fix and counters.retries >= WEB_SMOKE_GATE_MAX_RETRIES:
            turn_trust.web_smoke = "failed"
            ui.status(
                "Browser smoke still failing after "
                f"{WEB_SMOKE_GATE_MAX_RETRIES} fix loops — "
                "completing turn; your edits are on disk. Run /smoke or tweak CSS."
            )
            ui.activity_note("Web smoke max retries — turn will finish (not a hard stop).")
        elif not user_fix:
            ui.status("Task finished — browser issues left for later (/smoke).")
    ran = bool(
        web_smoke.hooks_run or web_smoke.failures or web_smoke.artifacts
    )
    if ran and web_smoke.passed:
        turn_trust.web_smoke = "passed"
    elif web_smoke.skipped or not ran:
        if turn_trust.web_smoke != "failed":
            turn_trust.web_smoke = "skipped"
    elif not web_smoke.passed:
        turn_trust.web_smoke = "failed"
    return GateStepResult("proceed")


def run_runtime_verify_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    user_text: str = "",
    counters: RuntimeVerifyGateCounters,
    turn_trust: TurnTrustReport,
    ui: AgentUI,
) -> GateStepResult:
    if not config.RUNTIME_VERIFY_GATE_ENABLED or not touched_paths:
        return GateStepResult("proceed")
    from magent.tools.runtime_verify_bootstrap import (
        behavioral_verify_wanted,
        ensure_runtime_verify_yaml,
    )
    from magent.tools.runtime_verify_config import (
        evaluate_runtime_verify_gate,
        runtime_verify_gate_nudge_message,
        runtime_verify_path,
    )

    if behavioral_verify_wanted(user_text, workspace, touched_paths):
        boot = ensure_runtime_verify_yaml(
            workspace,
            user_text=user_text,
            touched_paths=touched_paths,
        )
        action = boot.get("action")
        if action in ("created", "updated"):
            disc = boot.get("discovery") or {}
            kind = disc.get("suite_kind") or "interactive"
            ui.activity_note(
                f"Runtime-verify bootstrap {action} {boot.get('path', '')} "
                f"({boot.get('steps', 0)} steps, {kind} suite)."
            )
        elif action == "skip" and boot.get("reason") == "nothing_to_test":
            ui.activity_note(
                "Runtime verify: could not infer page checks from index.html — "
                "call ensure_runtime_verify or add .local-agent/runtime-verify.yaml."
            )

    if not runtime_verify_path(workspace).is_file():
        if behavioral_verify_wanted(user_text, workspace, touched_paths):
            turn_trust.runtime_verify = "skipped"
            ui.activity_note(
                "Runtime verify skipped — no behavioral suite on disk (bootstrap found nothing)."
            )
        return GateStepResult("proceed")
    result = evaluate_runtime_verify_gate(workspace, touched_paths)
    if not result.get("ran"):
        return GateStepResult("proceed")
    if result.get("passed"):
        # "No JS errors" alone must not count as a verified fix (it would close open issues).
        checked = bool(result.get("checks_behavior"))
        turn_trust.runtime_verify = "passed" if checked else "page loads"
        ui.activity_note(
            "Runtime verify gate: passed" if checked else "Runtime verify gate: page loads without errors"
        )
        return GateStepResult("proceed")
    for f in (result.get("failures") or [])[:6]:
        ui.activity_note(f"Runtime verify: {f}")
    if counters.retries < config.RUNTIME_VERIFY_GATE_MAX_RETRIES:
        counters.retries += 1
        turn_trust.runtime_verify = "failed"
        nudge = runtime_verify_gate_nudge_message(result)
        from magent.core.intent_signals import user_form_control_repair_turn
        from magent.tools.js_delegation_audit import audit_touched_js_delegation

        if user_form_control_repair_turn(user_text, workspace) or user_web_repair_turn(
            user_text, workspace
        ):
            hints = audit_touched_js_delegation(workspace, touched_paths)
            if hints:
                nudge = nudge + "\n\nDelegation audit:\n" + "\n".join(f"• {h}" for h in hints[:3])
        return GateStepResult(
            "retry",
            nudge=nudge,
            status_line="Runtime verify blocked completion — fix behavior (DOM/CSSOM/JS)…",
            activity_line=(
                f"Runtime verify retry {counters.retries}/"
                f"{config.RUNTIME_VERIFY_GATE_MAX_RETRIES}"
            ),
        )
    return GateStepResult(
        "fail",
        error=(
            "Runtime behavioral checks still failing after "
            f"{config.RUNTIME_VERIFY_GATE_MAX_RETRIES} retries. "
            "See verify_runtime / .local-agent/runtime-verify.yaml."
        ),
    )


def run_browser_proof_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    proof: BrowserProof,
    before: dict[str, Path | None],
    turn_trust: TurnTrustReport,
    ui: AgentUI,
) -> GateStepResult:
    """Ask for a browser check that shows the fix; after the retries finish, but say so."""
    if not proof.required or not page_code_touched(touched_paths):
        return GateStepResult("proceed")
    from magent.tools.runtime_assertions import _playwright_missing

    if _playwright_missing():
        turn_trust.browser_proof = NOT_PROVEN
        return GateStepResult("proceed")
    problem = proof.page_problem(workspace)
    if problem and proof.page_check is not None:
        # Also when the model's own check passes: the user still sees nothing.
        turn_trust.browser_proof = NOT_PROVEN
        limit = config.BROWSER_PROOF_GATE_MAX_RETRIES + proof.extra_retries
        if proof.retries < limit:
            proof.retries += 1
            return GateStepResult(
                "retry",
                nudge=page_problem_nudge(proof.page_check, problem),
                status_line="The page still shows nothing in the browser — fixing…",
                activity_line=f"Page check retry {proof.retries}/{limit}: {problem[:160]}",
            )
        ui.status("The page still shows nothing in the browser — this is not fixed.")
        return GateStepResult("proceed")
    verdict = proof.verdict(workspace, before)
    if verdict == "passed":
        turn_trust.browser_proof = "passed"
        ui.activity_note("Browser proof: the check fails on the old files and passes now")
        return GateStepResult("proceed")
    turn_trust.browser_proof = NOT_PROVEN
    if verdict == "unavailable":
        ui.activity_note("Browser proof: the old files could not be compared")
        return GateStepResult("proceed")
    if proof.retries < config.BROWSER_PROOF_GATE_MAX_RETRIES:
        proof.retries += 1
        return GateStepResult(
            "retry",
            nudge=proof_nudge(verdict),
            status_line="Checking the fix in the browser before finishing…",
            activity_line=(
                f"Browser proof retry {proof.retries}/{config.BROWSER_PROOF_GATE_MAX_RETRIES}: "
                + ("check also passes on the old files" if verdict == "passes_before" else "no check yet")
            ),
        )
    ui.status("The fix is not proven in the browser — please try it yourself.")
    return GateStepResult("proceed")


def run_verify_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    permission: PermissionMode,
    set_permission: Callable[[PermissionMode], None],
    refresh_system_prompt: Callable[[], None],
    counters: VerifyGateCounters,
    turn_trust: TurnTrustReport,
    ui: AgentUI,
) -> GateStepResult:
    if not config.VERIFY_GATE_ENABLED or not touched_paths:
        return GateStepResult("proceed")
    verify_perm = permission
    saved_perm = permission
    verify_elevated = False
    if config.PROMPT_FOR_FULL_SHELL:
        from magent.security.permissions import can_run_shell

        if not can_run_shell(permission):
            prompt_body = format_verify_full_access_prompt(workspace, touched_paths)
            confirm = getattr(ui, "confirm_full_shell", None) or getattr(
                ui, "confirm_action", None
            )
            if prompt_body and confirm:
                ui.status("verify.yaml needs shell — Allow/Deny to run project hooks…")
                ui.activity_note(
                    "verify.yaml: click Allow or Deny in the dialog (center of screen)."
                )
                if confirm(prompt_body):
                    verify_perm = PermissionMode.FULL
                    set_permission(PermissionMode.FULL)
                    verify_elevated = True
                    refresh_system_prompt()
                    ui.activity_note("FULL approved — running verify.yaml hooks.")
                else:
                    ui.activity_note("verify.yaml skipped — FULL not approved.")
    try:
        verify_report = evaluate_verify_gate(
            workspace,
            touched_paths,
            permission=verify_perm,
            skip_without_full=config.VERIFY_GATE_SKIP_WITHOUT_FULL,
        )
    finally:
        if verify_elevated:
            set_permission(saved_perm)
            refresh_system_prompt()
    if verify_report.config_path and (
        verify_report.hooks_run or verify_report.failures or verify_report.skipped
    ):
        ui.verify_gate_summary(verify_report)
    if not verify_report.passed:
        if counters.retries < config.VERIFY_GATE_MAX_RETRIES:
            counters.retries += 1
            return GateStepResult(
                "retry",
                nudge=verify_gate_nudge_message(verify_report),
                status_line="Verify gate blocked completion — asking model to fix or explain…",
                activity_line=(
                    f"Verify gate retry {counters.retries}/{config.VERIFY_GATE_MAX_RETRIES}"
                ),
            )
        return GateStepResult(
            "fail",
            error=(
                "Project verify.yaml hooks still failing after "
                f"{config.VERIFY_GATE_MAX_RETRIES} retries. See /verify or fix commands."
            ),
        )
    if verify_report.hooks_run and verify_report.passed:
        turn_trust.verify = "passed"
    elif verify_report.skipped or not verify_report.hooks_run:
        turn_trust.verify = "skipped"
    elif not verify_report.passed:
        turn_trust.verify = "failed"
    return GateStepResult("proceed")


def run_test_regression_gate(
    *,
    workspace: Path,
    touched_paths: set[str],
    baseline: object | None,
    counters: TestRegressionGateCounters,
    ui: AgentUI,
    turn_trust: TurnTrustReport | None = None,
) -> GateStepResult:
    if not config.TEST_REGRESSION_GATE_ENABLED or not touched_paths:
        return GateStepResult("proceed")
    from magent.core.project_test_runner import run_detected_tests
    from magent.core.test_regression_gate import (
        ProjectTestBaseline,
        find_regressed_test_ids,
        regression_gate_user_message,
    )

    if not isinstance(baseline, ProjectTestBaseline) or not baseline.ran:
        return GateStepResult("proceed")
    from magent.core.test_baseline_cache import save_cached_baseline

    after = run_detected_tests(
        workspace,
        timeout_sec=config.TEST_REGRESSION_TIMEOUT_SEC,
    )
    from magent.core.test_regression_gate import format_regression_plain

    regressed = find_regressed_test_ids(baseline, after)
    if not regressed and baseline.ran:
        from magent.core.project_test_runner import test_baseline_cache_key

        updated = replace(
            baseline,
            cache_key=test_baseline_cache_key(workspace),
            passed_ids=frozenset(after.passed_ids),
            failed_ids=frozenset(after.failed_ids),
            exit_code=after.exit_code,
            success=after.success,
        )
        save_cached_baseline(updated, workspace)
    if not regressed:
        ui.activity_note("Project tests: no new regressions since turn start.")
        if turn_trust is not None:
            turn_trust.project_tests = "passed" if after.success else "failed"
        return GateStepResult("proceed")
    plain = format_regression_plain(regressed)
    ui.activity_note(plain)
    if counters.retries < config.TEST_REGRESSION_GATE_MAX_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=regression_gate_user_message(regressed, after),
            status_line=plain,
            activity_line=(
                f"Test regression retry {counters.retries}/"
                f"{config.TEST_REGRESSION_GATE_MAX_RETRIES}"
            ),
        )
    return GateStepResult(
        "fail",
        error=plain + ". Fix regressions before finishing.",
    )


def run_act_report_gate(
    *,
    missing_sections: list[str],
    counters: ActReportGateCounters,
    ui: AgentUI,
) -> GateStepResult:
    if not missing_sections:
        return GateStepResult("proceed")
    from magent.core.act_report_gate import act_report_nudge

    plain = (
        "Final reply needs Root cause · What changed · How verified · Not verified."
    )
    ui.activity_note(plain)
    if counters.retries < config.ACT_REPORT_GATE_MAX_RETRIES:
        counters.retries += 1
        return GateStepResult(
            "retry",
            nudge=act_report_nudge(missing_sections),
            status_line=plain,
            activity_line=(
                f"Reply template retry {counters.retries}/"
                f"{config.ACT_REPORT_GATE_MAX_RETRIES}"
            ),
        )
    return GateStepResult(
        "fail",
        error=plain,
    )


def emit_gate_retry(
    step: GateStepResult,
    messages: list[dict[str, Any]],
    ui: AgentUI,
    trim_messages: Any,
) -> bool:
    """UI + guidance for a retry step. Returns True when the turn loop should continue."""
    if step.action != "retry":
        return False
    try:
        from magent.core.step_trace import active_recorder

        rec = active_recorder()
        if rec:
            rec.gate_blocked(
                step.status_line or "gate",
                detail=(step.activity_line or step.nudge or "")[:200],
            )
    except Exception:
        pass
    if step.status_line:
        ui.status(step.status_line)
    if step.activity_line:
        ui.activity_note(step.activity_line)
    if step.nudge:
        from magent.core.turn_guidance import push_guidance

        push_guidance(messages, step.nudge)
    trim_messages(ui)
    return True