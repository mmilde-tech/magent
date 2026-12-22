# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Avoid run_web_smoke / validate_syntax loops when the task is already green."""

from __future__ import annotations

import re
from typing import Any

VERIFY_ONLY_TOOLS = frozenset(
    {"run_web_smoke", "validate_syntax", "verify_file", "verify_runtime"}
)

_DONE_HINT = re.compile(
    r"(?i)\b("
    r"(?:task |work )?(?:is )?(?:done|complete|finished)|"
    r"successfully completed|"
    r"successfully fixed|"
    r"(?:issue|problem) (?:is )?fixed|"
    r"all set|"
    r"no further (?:action|changes)|"
    r"let me know if"
    r")\b|"
    r"here(?:'s| is) my (?:complete )?solution"
)


def assistant_claims_done(text: str) -> bool:
    t = (text or "").strip()
    return bool(t and _DONE_HINT.search(t))


def is_verify_only_tool_batch(tool_names: list[str]) -> bool:
    return bool(tool_names) and all(n in VERIFY_ONLY_TOOLS for n in tool_names)


def verify_tool_result_ok(name: str, result: dict[str, Any]) -> bool:
    if not result.get("success"):
        return False
    if name == "run_web_smoke":
        return result.get("passed") is True or bool(result.get("skipped_redundant"))
    if name == "validate_syntax":
        return result.get("valid") is not False
    if name == "verify_runtime":
        return result.get("passed") is True or bool(result.get("skipped_redundant"))
    return True


def verify_batch_all_ok(tool_names: list[str], results: list[dict[str, Any]]) -> bool:
    if len(tool_names) != len(results):
        return False
    return all(verify_tool_result_ok(n, r) for n, r in zip(tool_names, results))


def verify_batch_all_redundant(tool_results: list[dict[str, Any]]) -> bool:
    return bool(tool_results) and all(
        bool(r.get("skipped_redundant")) for r in tool_results
    )


def should_finish_after_verify_tools(
    *,
    enabled: bool,
    assistant_text: str,
    tool_names: list[str],
    tool_results: list[dict[str, Any]],
    successful_edits: int,
    smoke_passed_since_edit: bool,
    syntax_ok_since_edit: bool,
    runtime_passed_since_edit: bool,
    verify_only_steps_since_edit: int,
    max_verify_only_steps: int,
) -> bool:
    if not enabled or successful_edits < 1:
        return False
    if not is_verify_only_tool_batch(tool_names):
        return False
    if not verify_batch_all_ok(tool_names, tool_results):
        return False
    if (
        not smoke_passed_since_edit
        and not syntax_ok_since_edit
        and not runtime_passed_since_edit
    ):
        return False
    if assistant_claims_done(assistant_text):
        return True
    if verify_only_steps_since_edit >= max_verify_only_steps:
        return True
    if verify_batch_all_redundant(tool_results):
        return True
    return False


def should_stop_redundant_verify_loop(
    tool_names: list[str],
    tool_results: list[dict[str, Any]],
    *,
    successful_edits: int,
) -> bool:
    """End the tool loop when smoke/runtime was re-run after already passing.

    Only after an edit this turn: before any edit a passing check is a diagnostic probe,
    not proof of a fix, and ending there would leave the issues found unfixed.
    """
    if successful_edits < 1:
        return False
    if not is_verify_only_tool_batch(tool_names):
        return False
    return verify_batch_all_redundant(tool_results)


REDUNDANT_VALIDATE_RESULT: dict[str, Any] = {
    "success": True,
    "valid": True,
    "skipped_redundant": True,
    "message": (
        "Syntax already validated on this file since your last edit. "
        "Do not call validate_syntax again — reply with a short summary and no tools."
    ),
}


REDUNDANT_SMOKE_RESULT: dict[str, Any] = {
    "success": True,
    "passed": True,
    "skipped_redundant": True,
    "message": (
        "Browser smoke already passed this turn since your last file edit. "
        "Do not call run_web_smoke again — reply with a short summary and no tools."
    ),
}


REDUNDANT_RUNTIME_VERIFY_RESULT: dict[str, Any] = {
    "success": True,
    "passed": True,
    "skipped_redundant": True,
    "message": (
        "These exact steps already passed since your last file edit. Other steps may still be "
        "checked; if everything the user described is covered, reply done "
        "with Root cause · What changed · How verified · Not verified."
    ),
}

REDUNDANT_RUNTIME_PROBE_NO_EDIT_RESULT: dict[str, Any] = {
    "success": True,
    "skipped_redundant": True,
    "message": (
        "These exact steps already ran this turn and no file has been edited since, so the "
        "result would be the same. A probe that runs is not a fix: edit the code for the "
        "issues you found, then re-run verify_runtime."
    ),
}


def redundant_runtime_verify_result(successful_edits: int) -> dict[str, Any]:
    """Result for a verify_runtime repeated with steps that already passed."""
    if successful_edits < 1:
        return dict(REDUNDANT_RUNTIME_PROBE_NO_EDIT_RESULT)
    return dict(REDUNDANT_RUNTIME_VERIFY_RESULT)


VERIFIED_DONE_GUIDANCE = (
    "Verification passed and mAgent ended the tool loop. Do not call tools. Write the final "
    "reply now: Root cause · What changed (files) · How verified · Not verified."
)


def verified_done_fallback_summary(touched_paths: set[str]) -> str:
    """Report written by mAgent when the model gave no summary after verification passed."""
    files = sorted(touched_paths)
    shown = ", ".join(files[:8]) + (f" (+{len(files) - 8} more)" if len(files) > 8 else "")
    changed = f"Changed: {shown}." if files else "No files changed this turn."
    return (
        "Done — verification passed (the model gave no summary; this note is from mAgent).\n"
        f"- {changed}\n"
        "- How verified: mAgent's checks passed after the last edit; see the tool results above."
    )
