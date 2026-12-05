# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Focused instructions for fix/repair turns on existing HTML/CSS/JS (not greenfield)."""

from __future__ import annotations

WEB_REPAIR_TAG = "[mAgent web repair]"


def web_repair_user_suffix(user_text: str) -> str:
    if WEB_REPAIR_TAG in user_text:
        return ""
    return (
        "\n\n---\n"
        f"{WEB_REPAIR_TAG} Existing static pipeline (HTML/CSS/JS) — surgical fix only.\n"
        "Workflow: read_block or read_file → replace_block, apply_patch, or edit_file → validate_syntax.\n"
        "• Fix only what the user named; do not restyle the whole site or chase smoke/contrast "
        "unless they asked for /smoke or theme in this message.\n"
        "• Prefer apply_patch on css/js; touch index.html only when markup/DOM/script order is wrong.\n"
        "• Form controls (range/opacity/position sliders): never pad or border input[type=range] like "
        "text fields; style #angle separately from nested row sliders; use delegation on a stable "
        "container instead of rebinding listeners every render.\n"
        "• Do not call restore_file on a fix/repair task — patch forward with edit_file/apply_patch.\n"
        "• If edit_file fails, read_file again — do not repeat the same old_string.\n"
        "• When validate_syntax fails, fix issues one at a time (replace_lines / edit_file / "
        "any fix_* tool the error suggests) — avoid one patch with many hunks.\n"
        "• After a successful disk edit, call validate_syntax on touched paths before claiming done.\n"
        "• mAgent auto-writes .local-agent/runtime-verify.yaml when needed and runs Playwright checks "
        "at turn end — do not ask the user to create config files or run smoke/scripts.\n"
        "• Call ensure_runtime_verify only if you changed preview/slider IDs and need to refresh the managed yaml.\n"
        "• When verify_runtime passes (or end-gate runtime verify passed), reply done — no inline test "
        "harnesses, no chasing console.log (mAgent cannot read browser DevTools logs)."
    )


def runtime_verify_passed_guidance() -> str:
    return (
        "verify_runtime passed — the behavior mAgent can check (preview/sliders/button) looks correct. "
        "Reply done with a short summary and no more tools. Do not add manual test code or keep digging "
        "for console.log; the user may confirm in their own browser separately."
    )


_FORM_CONTROL_CSS = (
    "\n\n---\n"
    "[mAgent form controls] Sliders / range inputs:\n"
    "• Do not use `.parent input[type=range]` with padding, border, or width:100% — it hits "
    "every slider and breaks thumbs.\n"
    "• Scope CSS per control: main slider (often one `#id`) vs row/nested sliders (class per row).\n"
    "• JS: one delegated `input`/`change` listener on a stable parent (container id), not "
    "re-attaching inside every `render*` that sets innerHTML.\n"
    "• Row index: read `data-index` (or similar) from the row parent via "
    "`event.target.closest('.…')`, not from `event.target` (the range input).\n"
    "• After edits, each nested slider must change the preview/output — runtime-verify tests "
    "static + container sliders at turn end.\n"
)


def form_control_repair_user_suffix(user_text: str) -> str:
    """Extra discipline when the user reports broken sliders or similar controls."""
    from core.intent_signals import user_form_control_repair_turn

    if not user_form_control_repair_turn(user_text):
        return ""
    if "[mAgent form controls]" in user_text:
        return ""
    return _FORM_CONTROL_CSS