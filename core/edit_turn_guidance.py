# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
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
        "Workflow: read_file the files you will touch (with line_numbers) → "
        "apply_patch or edit_file with 4–12 verbatim lines → validate_syntax.\n"
        "• Fix only what the user named; do not restyle the whole site or chase smoke/contrast "
        "unless they asked for /smoke or theme in this message.\n"
        "• Prefer apply_patch on css/js; touch index.html only when markup/DOM/script order is wrong.\n"
        "• If edit_file fails, read_file again — do not repeat the same old_string.\n"
        "• When validate_syntax fails, fix issues one at a time (replace_lines / edit_file / "
        "any fix_* tool the error suggests) — avoid one patch with many hunks.\n"
        "• After a successful disk edit, call validate_syntax on touched paths before claiming done.\n"
        "• run_web_smoke is optional mid-turn; mAgent may run browser checks at turn end only when "
        "you asked for QA — otherwise finish the user's fix first."
    )