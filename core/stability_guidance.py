# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Turn suffixes that reduce regressions when extending or reverting existing projects."""

from __future__ import annotations

_REVERT_TAG = "[mAgent revert]"
_EXTEND_TAG = "[mAgent extend existing]"


def revert_turn_suffix(user_text: str) -> str:
    from core.intent_signals import user_revert_turn

    if not user_revert_turn(user_text):
        return ""
    if _REVERT_TAG in user_text:
        return ""
    return (
        "\n\n---\n"
        f"{_REVERT_TAG} Restore a known-good state — do not guess a full rewrite.\n"
        "• First: list_file_backups on scripts.js, styles.css, index.html (paths you broke).\n"
        "• Prefer restore_file per path from mAgent's pre-edit backup, or tell the user /undo "
        "for the entire last turn.\n"
        "• After restore, validate_syntax on those paths; only then small targeted fixes.\n"
        "• Do not write_file an entire JS file from memory — read backup or disk first."
    )


def extend_existing_suffix(user_text: str, workspace) -> str:
    from core.intent_signals import user_extend_existing_turn

    if not user_extend_existing_turn(user_text, workspace):
        return ""
    if _EXTEND_TAG in user_text:
        return ""
    return (
        "\n\n---\n"
        f"{_EXTEND_TAG} Add features without breaking what already works.\n"
        "• read_file the full scripts.js / styles.css (or line ranges) before editing — "
        "one concern per file per batch of patches.\n"
        "• Prefer apply_patch with small hunks; avoid replacing entire files with write_file.\n"
        "• Keep existing event listeners working — extend with delegation or add hooks, "
        "do not rip out renderColorStops/init without reading current flow.\n"
        "• After each file edit: validate_syntax; load_skill verify-work before claiming done.\n"
        "• If something regresses, read_file the file and apply_patch a small fix — "
        "restore_file only when the user asked to revert/rollback."
    )