# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
"""Compare project test results at turn start vs end (regression blocking)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

import config
from core.project_test_runner import (
    TestRunOutcome,
    detect_test_runner,
    run_detected_tests,
    test_baseline_cache_key,
)


@dataclass
class ProjectTestBaseline:
    cache_key: str
    runner: str
    command: str
    passed_ids: frozenset[str] = field(default_factory=frozenset)
    failed_ids: frozenset[str] = field(default_factory=frozenset)
    ran: bool = False
    skip_reason: str = ""


def capture_test_regression_baseline(
    workspace: Path,
    *,
    timeout_sec: int | None = None,
) -> ProjectTestBaseline | None:
    if not config.TEST_REGRESSION_GATE_ENABLED:
        return None
    if detect_test_runner(workspace) is None:
        return None
    timeout = timeout_sec or config.TEST_REGRESSION_TIMEOUT_SEC
    cache_key = test_baseline_cache_key(workspace)
    out = run_detected_tests(workspace, timeout_sec=timeout)
    if out.skipped:
        return ProjectTestBaseline(
            cache_key=cache_key,
            runner=out.runner,
            command=out.command,
            ran=False,
            skip_reason=out.skip_reason,
        )
    return ProjectTestBaseline(
        cache_key=cache_key,
        runner=out.runner,
        command=out.command,
        passed_ids=frozenset(out.passed_ids),
        failed_ids=frozenset(out.failed_ids),
        ran=True,
    )


def find_regressed_test_ids(
    before: ProjectTestBaseline,
    after: TestRunOutcome,
) -> list[str]:
    if not before.ran or after.skipped:
        return []
    after_passed = set(after.passed_ids)
    after_failed = set(after.failed_ids)
    regressed: list[str] = []
    for tid in before.passed_ids:
        if tid in after_failed or tid not in after_passed:
            regressed.append(tid)
    return sorted(set(regressed))


def regression_gate_user_message(regressed: list[str], after: TestRunOutcome) -> str:
    ids = ", ".join(regressed[:12])
    if len(regressed) > 12:
        ids += f" (+{len(regressed) - 12} more)"
    tail = (after.output_tail or "").strip()
    if len(tail) > 800:
        tail = tail[-800:]
    return (
        f"{len(regressed)} test(s) that passed at turn start now fail or are missing: {ids}.\n"
        f"Re-run run_tests and fix regressions before finishing.\n\n{tail}"
    )