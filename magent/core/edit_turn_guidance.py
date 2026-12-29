# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Focused instructions for fix/repair turns on existing HTML/CSS/JS (not greenfield)."""

from __future__ import annotations

import re

WEB_REPAIR_TAG = "[mAgent web repair]"


def web_repair_user_suffix(user_text: str) -> str:
    if WEB_REPAIR_TAG in user_text:
        return ""
    return (
        "\n\n---\n"
        f"{WEB_REPAIR_TAG} Existing static pipeline (HTML/CSS/JS) — surgical fix only.\n"
        "Workflow: read_file (symbol=name) → edit_file → validate_syntax.\n"
        "• Fix only what the user named; do not restyle the whole site or chase smoke/contrast "
        "unless they asked for /smoke or theme in this message.\n"
        "• Touch index.html only when markup/DOM/script order is wrong.\n"
        "• Form controls (range/opacity/position sliders): never pad or border input[type=range] like "
        "text fields; style #angle separately from nested row sliders; use delegation on a stable "
        "container instead of rebinding listeners every render.\n"
        "• Do not roll files back on a fix/repair task — fix forward with edit_file.\n"
        "• If edit_file fails, read_file again — do not repeat the same old_string.\n"
        "• When validate_syntax fails, fix issues one at a time (edit_file / "
        "any fix_* tool the error suggests) — avoid one edit with many changes.\n"
        "• After a successful disk edit, call validate_syntax on touched paths before claiming done.\n"
        "• mAgent auto-writes .local-agent/runtime-verify.yaml when needed and runs Playwright checks "
        "at turn end — do not ask the user to create config files or run smoke/scripts.\n"
        "• Call ensure_runtime_verify only if you changed preview/slider IDs and need to refresh the managed yaml.\n"
        "• When verify_runtime passes for every step the user described, reply done — no inline test "
        "harnesses, no extra console.log (verify_runtime already returns console messages)."
    )


POINTER_HINT_TAG = "[mAgent pointer input]"

_POINTER_ACTION = re.compile(
    r"(?iu)\b(?:drag(?:s|ged|ging)?|drop(?:s|ped|ping)?|click(?:s|ed|ing)?|tap(?:s|ped|ping)?|"
    r"hover(?:s|ed|ing)?|press(?:es|ed|ing)?|grab(?:s|bed|bing)?|select(?:s|ed|ing)?|"
    r"swip(?:e|es|ed|ing)|touch(?:es|ed|ing)?)\b"
)
_POINTER_BROKEN = re.compile(
    r"(?iu)(?:\bnot\s+working\b|\bdoes(?:\s+not|n'?t)\b|\bdo(?:\s+not|n'?t)\b|\bwon'?t\b|"
    r"\bcan(?:not|'?t)\b|\bbroken\b|\bno\s+longer\b|\bnothing\s+happens\b|\bstopped\b|"
    r"\bunable\b|\bignored?\b|\bno\s+(?:effect|reaction|response)\b)"
)


def pointer_interaction_hint(user_text: str) -> str:
    """Click/drag/hover that does nothing: the cause is often what is on top, not the handler."""
    from magent.core.intent_signals import user_message_part

    part = user_message_part(user_text or "")
    if POINTER_HINT_TAG in (user_text or ""):
        return ""
    if not (_POINTER_ACTION.search(part) and _POINTER_BROKEN.search(part)):
        return ""
    return (
        f"{POINTER_HINT_TAG} When a click, drag or hover does nothing, the handler code is often "
        "fine and something else gets the pointer: an element or a ::before/::after with "
        "position:absolute drawn on top, z-index, or pointer-events. Check the CSS of the "
        "element and its parents, and recent CSS changes, before rewriting handlers. Reproduce "
        "with verify_runtime (real mouse); jsdom or synthetic dispatchEvent cannot show this."
    )


def runtime_verify_passed_guidance() -> str:
    return (
        "verify_runtime passed for these steps. If they cover everything the user described, reply "
        "done with a short summary. If not, check the missing part with other steps. Do not add "
        "manual test code to the project."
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
    from magent.core.intent_signals import user_form_control_repair_turn

    if not user_form_control_repair_turn(user_text):
        return ""
    if "[mAgent form controls]" in user_text:
        return ""
    return _FORM_CONTROL_CSS