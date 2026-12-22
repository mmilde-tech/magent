# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Per-turn snapshots of syntax/smoke state before edits (gate baseline)."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from magent import config
from magent.core.syntax_error_norm import normalize_syntax_error_message
from magent.tools import verification as verify_tools


@dataclass
class TurnBaseline:
    syntax_by_path: dict[str, dict[str, Any]] = field(default_factory=dict)
    web_smoke: dict[str, Any] | None = None
    page_js_errors: list[str] = field(default_factory=list)
    page_js_probe_ok: bool = False

    def syntax_valid(self, path: str) -> bool | None:
        row = self.syntax_by_path.get(path.replace("\\", "/").lower())
        if not row:
            return None
        v = row.get("valid")
        return v if isinstance(v, bool) else None


def baseline_page_js_errors(baseline: TurnBaseline | None) -> list[str] | None:
    """None when baseline missing or console probe did not run at turn start."""
    if baseline is None or not baseline.page_js_probe_ok:
        return None
    return list(baseline.page_js_errors)


def _norm_smoke_err(msg: str) -> str:
    return " ".join(str(msg).split())[:400]


def filter_web_smoke_failures(
    report,
    baseline: TurnBaseline | None,
) -> tuple[object, list[str]]:
    """Drop smoke failures that existed at turn start."""
    if baseline is None:
        return report, []
    before: set[str] = set()
    if baseline.web_smoke:
        before |= {_norm_smoke_err(x) for x in (baseline.web_smoke.get("errors") or [])}
    if baseline.page_js_probe_ok:
        for js in baseline.page_js_errors:
            before.add(_norm_smoke_err(f"JavaScript error on load: {js}"))
            before.add(_norm_smoke_err(js))
    if not before:
        return report, []
    new_failures: list = []
    pre: list[str] = []
    for item in getattr(report, "failures", []) or []:
        err = str(item.get("error", "") if isinstance(item, dict) else item)
        norm = _norm_smoke_err(err)
        if norm in before:
            pre.append(err)
            continue
        if err.startswith("JavaScript error") and any(
            b in norm or norm.endswith(b) for b in before if b
        ):
            pre.append(err)
            continue
        new_failures.append(item)
    if not new_failures and report.failures:
        report.passed = True
        report.failures = []
    elif new_failures != report.failures:
        report.failures = new_failures
        report.passed = not new_failures
    return report, pre


def capture_turn_baseline(
    workspace: Path,
    paths: list[str],
    *,
    include_web_smoke: bool = False,
    include_page_console: bool = False,
) -> TurnBaseline | None:
    if not config.GATE_BASELINE_ENABLED:
        return None
    base = TurnBaseline()
    for raw in paths:
        norm = raw.replace("\\", "/")
        ext = Path(norm).suffix.lower()
        if ext not in verify_tools.SYNTAX_CHECK_EXTENSIONS:
            continue
        check = verify_tools.tool_validate_syntax(workspace, norm)
        base.syntax_by_path[norm.lower()] = check
    if include_web_smoke:
        try:
            from magent.tools.builtin_web_smoke import tool_run_web_smoke

            smoke = tool_run_web_smoke(workspace, skip_if_unavailable=True)
            errs = [
                str(f.get("error", f))
                for f in (smoke.get("failures") or [])
                if isinstance(f, dict)
            ]
            base.web_smoke = {"errors": errs, "raw": smoke}
        except Exception:
            base.web_smoke = None
    if include_page_console and config.EDIT_JS_PROBE_BASELINE:
        try:
            from magent.tools.web_console_probe import probe_entry_page_js_errors

            probe = probe_entry_page_js_errors(workspace)
            if probe.get("success") and not probe.get("skipped"):
                base.page_js_probe_ok = True
                base.page_js_errors = list(probe.get("errors") or [])
        except Exception:
            base.page_js_probe_ok = False
    return base


def filter_syntax_gate_with_baseline(
    report,
    baseline: TurnBaseline | None,
) -> tuple[object, list[dict]]:
    """Drop failures that only repeat baseline issues."""
    if baseline is None:
        return report, []
    from magent.tools.verification import SyntaxGateReport

    pre_existing_summary: list[dict] = []
    new_failures: list[dict] = []
    for item in report.failures:
        path = str(item.get("path") or "")
        key = path.replace("\\", "/").lower()
        before_valid = baseline.syntax_valid(path)
        before_row = baseline.syntax_by_path.get(key) or {}
        before_errs = {
            normalize_syntax_error_message(str(e))
            for e in (before_row.get("errors") or [])
        }
        if before_valid is True:
            new_failures.append({**item, "baseline_new": True})
            continue
        errs = item.get("errors")
        if not isinstance(errs, list):
            one = str(item.get("error") or "")
            errs = [one] if one else []
        new_errs = [
            e for e in errs if normalize_syntax_error_message(str(e)) not in before_errs
        ]
        old_errs = [
            e for e in errs if normalize_syntax_error_message(str(e)) in before_errs
        ]
        if new_errs:
            row = dict(item)
            row["errors"] = new_errs
            row["error"] = "; ".join(str(e) for e in new_errs[:5])
            row["baseline_new"] = True
            new_failures.append(row)
        elif key not in baseline.syntax_by_path:
            new_failures.append(item)
        if old_errs:
            pre_existing_summary.append({"path": path, "errors": old_errs})
    passed = not new_failures and report.passed
    if not new_failures and report.failures:
        passed = True
    filtered = SyntaxGateReport(
        touched=report.touched,
        failures=new_failures,
        unknowns=report.unknowns,
        passed=passed,
    )
    return filtered, pre_existing_summary


def split_syntax_failures(
    baseline: TurnBaseline | None,
    current: dict[str, Any],
    path: str,
) -> tuple[list[str], list[str]]:
    """Return (new_since_baseline, pre_existing) error strings."""
    if baseline is None:
        errs = current.get("errors") or []
        return (list(errs), [])
    key = path.replace("\\", "/").lower()
    before = baseline.syntax_by_path.get(key) or {}
    before_errs = {
        normalize_syntax_error_message(str(e)) for e in (before.get("errors") or [])
    }
    after_errs = [str(e) for e in (current.get("errors") or [])]
    new = [e for e in after_errs if normalize_syntax_error_message(e) not in before_errs]
    pre = [e for e in after_errs if normalize_syntax_error_message(e) in before_errs]
    return (new, pre)