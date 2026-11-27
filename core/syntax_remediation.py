# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Map validator output to general remediation workflows (not one-off hacks)."""

from __future__ import annotations

from pathlib import PurePosixPath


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