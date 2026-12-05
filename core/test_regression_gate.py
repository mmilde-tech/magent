# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
"""Compare project test results at turn start vs end (regression blocking)."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from pathlib import Path

import config
from core.project_test_runner import (
    TestRunOutcome,
    detect_test_runner,
    run_detected_tests,
    test_baseline_cache_key,
)

_EXIT_CODE_REGRESSION = "__exit_code_regression__"


@dataclass
class ProjectTestBaseline:
    cache_key: str
    runner: str
    command: str
    passed_ids: frozenset[str] = field(default_factory=frozenset)
    failed_ids: frozenset[str] = field(default_factory=frozenset)
    exit_code: int = 0
    success: bool = True
    ran: bool = False
    skip_reason: str = ""
    from_disk_cache: bool = False


def capture_test_regression_baseline(
    workspace: Path,
    *,
    timeout_sec: int | None = None,
) -> ProjectTestBaseline | None:
    if not config.TEST_REGRESSION_GATE_ENABLED:
        return None
    spec = detect_test_runner(workspace)
    if spec is None:
        return None
    timeout = timeout_sec or config.TEST_REGRESSION_TIMEOUT_SEC
    cache_key = test_baseline_cache_key(workspace)
    command = " ".join(spec.argv)
    from core.test_baseline_cache import load_cached_baseline, save_cached_baseline

    cached = load_cached_baseline(workspace, cache_key=cache_key, command=command)
    if cached is not None and cached.ran:
        return replace(cached, from_disk_cache=True)
    out = run_detected_tests(workspace, timeout_sec=timeout)
    if out.skipped:
        return ProjectTestBaseline(
            cache_key=cache_key,
            runner=out.runner,
            command=out.command,
            ran=False,
            skip_reason=out.skip_reason,
        )
    baseline = ProjectTestBaseline(
        cache_key=cache_key,
        runner=out.runner,
        command=out.command,
        passed_ids=frozenset(out.passed_ids),
        failed_ids=frozenset(out.failed_ids),
        exit_code=out.exit_code,
        success=out.success,
        ran=True,
    )
    save_cached_baseline(baseline, workspace)
    return baseline


def find_regressed_test_ids(
    before: ProjectTestBaseline,
    after: TestRunOutcome,
) -> list[str]:
    if not before.ran or after.skipped:
        return []
    before_failed = set(before.failed_ids)
    after_failed = set(after.failed_ids)
    regressed = sorted(after_failed - before_failed)
    for tid in before.passed_ids:
        if tid in after_failed and tid not in regressed:
            regressed.append(tid)
    regressed = sorted(set(regressed))
    if before.exit_code == 0 and after.exit_code != 0:
        if not regressed:
            regressed = [_EXIT_CODE_REGRESSION]
        elif _EXIT_CODE_REGRESSION not in regressed:
            regressed.append(_EXIT_CODE_REGRESSION)
    return regressed


def regression_gate_user_message(regressed: list[str], after: TestRunOutcome) -> str:
    display = [r for r in regressed if r != _EXIT_CODE_REGRESSION]
    if _EXIT_CODE_REGRESSION in regressed and not display:
        ids = "test suite (exit code regressed)"
    else:
        ids = ", ".join(display[:12])
        if len(display) > 12:
            ids += f" (+{len(display) - 12} more)"
        if _EXIT_CODE_REGRESSION in regressed:
            ids += "; whole suite now fails"
    tail = (after.output_tail or "").strip()
    if len(tail) > 800:
        tail = tail[-800:]
    return (
        f"{len(regressed)} test regression(s) since turn start: {ids}.\n"
        f"Re-run run_tests and fix regressions before finishing.\n\n{tail}"
    )


def baseline_from_test_outcome(
    workspace: Path,
    out: TestRunOutcome,
    *,
    cache_key: str | None = None,
) -> ProjectTestBaseline:
    key = cache_key if cache_key is not None else test_baseline_cache_key(workspace)
    return ProjectTestBaseline(
        cache_key=key,
        runner=out.runner,
        command=out.command,
        passed_ids=frozenset(out.passed_ids),
        failed_ids=frozenset(out.failed_ids),
        exit_code=out.exit_code,
        success=out.success,
        ran=True,
        from_disk_cache=False,
    )


def format_regression_plain(regressed: list[str]) -> str:
    display = [r for r in regressed if r != _EXIT_CODE_REGRESSION]
    if display:
        return (
            f"{len(regressed)} test(s) that passed before now fail: "
            + ", ".join(display[:8])
        )
    return "The project's test suite passed at turn start but fails now."