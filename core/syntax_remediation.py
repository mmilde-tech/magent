# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Map validator output to general remediation workflows (not one-off hacks)."""

from __future__ import annotations

from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from interface.ui_protocol import AgentUI
    from security.backups import BackupStore
    from tools.verification import SyntaxGateReport


def _err_texts(errors: list[str]) -> str:
    return "\n".join(str(e) for e in errors if e)


def patch_failure_extra_hint(error: str) -> str:
    """Extra apply_patch guidance for common local-LLM failure modes."""
    err = error or ""
    bits: list[str] = []
    if '\\\\' in err or ('expected' in err and '\\"' in err):
        bits.append(
            "Context lines in the patch must match read_file output literally — "
            "do not double-escape quotes inside tool JSON."
        )
    if "hunks" in err.lower() and "limit" in err.lower():
        bits.append("Split the change into several smaller apply_patch or replace_lines calls.")
    if not bits:
        return ""
    return " " + " ".join(bits)


def runtime_behavior_hint(user_text: str) -> str | None:
    """Suggest verify_runtime when the user reports broken preview/UI despite clean syntax."""
    t = (user_text or "").lower()
    if not any(
        k in t
        for k in (
            "preview",
            "not working",
            "doesn't work",
            "doesnt work",
            "broken",
            "gradient",
            "not updating",
            "still shows",
        )
    ):
        return None
    return (
        "Behavior may fail while syntax passes — call verify_runtime with assert_computed_style "
        "or assert_style_changed on the preview element, or add suites in "
        ".local-agent/runtime-verify.yaml (see docs/RUNTIME_VERIFY.md)."
    )


def remediation_hints(path: str, errors: list[str] | None) -> list[str]:
    """
    Optional tool/workflow hints when validate_syntax (or gate) lists known patterns.
    Extend here for new deterministic fix tools — keep execution_loop agnostic.
    """
    if not errors:
        return []
    text = _err_texts(errors)
    ext = PurePosixPath(path.replace("\\", "/")).suffix.lower()
    hints: list[str] = []

    if "Duplicate selector" in text and ext in (".css", ".scss"):
        hints.append(
            f"Call fix_css_duplicate_selectors on {path}, then validate_syntax again. "
            "If issues remain, delete one rule block at a time with replace_lines "
            "(line numbers from the error text)."
        )
    elif errors:
        hints.append(
            f"Fix {path} one issue at a time: read_file with line_numbers on the reported "
            "lines, then replace_lines or edit_file (4–12 verbatim lines) per error — "
            "not one multi-hunk apply_patch."
        )
    return hints


def errors_are_css_duplicates_only(errors: list[str]) -> bool:
    if not errors:
        return False
    return all("Duplicate selector" in str(e) for e in errors)


def failure_errors(item: dict[str, Any]) -> list[str]:
    errs = item.get("errors")
    if isinstance(errs, list) and errs:
        return [str(e) for e in errs]
    err = item.get("error")
    return [str(err)] if err else []


def apply_syntax_autofixes(
    workspace: Path,
    gate_report: SyntaxGateReport,
    *,
    backups: BackupStore | None = None,
    ui: AgentUI | None = None,
    strict_unknown: bool = False,
) -> SyntaxGateReport:
    """Deterministic fixes for known lint classes before asking the model to retry."""
    import config
    from tools.verification import (
        evaluate_syntax_gate,
        tool_fix_css_duplicate_selectors,
    )

    if gate_report.passed or not config.SYNTAX_GATE_AUTO_FIX_CSS_DUPLICATES:
        return gate_report
    fixed = False
    for item in gate_report.failures:
        path = str(item.get("path") or "").strip()
        if not path:
            continue
        errs = failure_errors(item)
        if not errors_are_css_duplicates_only(errs):
            continue
        ext = PurePosixPath(path.replace("\\", "/")).suffix.lower()
        if ext not in (".css", ".scss"):
            continue
        res = tool_fix_css_duplicate_selectors(workspace, path, backups=backups)
        removed = int(res.get("removed_rules") or 0)
        if removed > 0:
            fixed = True
            if ui is not None:
                ui.activity_note(
                    f"Auto-fix: removed {removed} duplicate CSS rule block(s) in {path}"
                )
    if not fixed:
        return gate_report
    return evaluate_syntax_gate(
        workspace,
        gate_report.touched,
        strict_unknown=strict_unknown,
    )


def maybe_autofix_syntax_after_edit(
    workspace: Path,
    path: str,
    check: dict[str, Any],
    *,
    backups: BackupStore | None = None,
) -> dict[str, Any]:
    """Refresh syntax_check after edit when only duplicate-selector noise is reported."""
    import config
    from tools.verification import tool_fix_css_duplicate_selectors

    if check.get("valid") is not False or not config.SYNTAX_GATE_AUTO_FIX_CSS_DUPLICATES:
        return check
    errs = check.get("errors") or []
    if not errors_are_css_duplicates_only(errs):
        return check
    ext = PurePosixPath(path.replace("\\", "/")).suffix.lower()
    if ext not in (".css", ".scss"):
        return check
    fix = tool_fix_css_duplicate_selectors(workspace, path, backups=backups)
    if int(fix.get("removed_rules") or 0) <= 0:
        return check
    return fix.get("syntax_check") or check


def syntax_gate_remediation_lines(failures: list[dict]) -> list[str]:
    """Extra syntax-gate nudge lines derived from failure payloads."""
    lines: list[str] = []
    seen: set[str] = set()
    for item in failures:
        path = str(item.get("path") or "").strip()
        errs = item.get("errors")
        if not isinstance(errs, list):
            err = item.get("error")
            errs = [err] if err else []
        for hint in remediation_hints(path, errs):
            if hint not in seen:
                seen.add(hint)
                lines.append(hint)
    if not lines:
        lines.append(
            "Prefer one small verified edit per step (replace_lines, edit_file, or a "
            "targeted fix_* tool when suggested) — local models often fail on mega-patches."
        )
    return lines