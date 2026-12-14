# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Turn suffixes that reduce regressions when extending or reverting existing projects."""

from __future__ import annotations

import re

_REVERT_TAG = "[mAgent revert]"
_EXTEND_TAG = "[mAgent extend existing]"


_SNAPSHOT_TAG = "[mAgent snapshot copy]"
_USAGES_TAG = "[mAgent usages]"

_SHARED_EDIT = re.compile(
    r"(?i)\b("
    r"renam\w*|refactor\w*|import\s*error|callers?|usages?|"
    r"old\s+(?:symbol|field|name)|"
    r"without\s+changing|do\s+not\s+change|don'?t\s+change|"
    r"shared\s+class"
    r")\b"
)


def user_needs_usage_list(user_text: str) -> bool:
    """Rename and shared-selector tasks miss call sites when the model edits first."""
    return bool(_SHARED_EDIT.search(user_text or ""))


def usages_first_suffix(user_text: str) -> str:
    if not user_needs_usage_list(user_text):
        return ""
    if _USAGES_TAG in user_text:
        return ""
    return (
        "\n\n---\n"
        f"{_USAGES_TAG} List every usage before the first edit.\n"
        "• find_references or search_in_files for the symbol, import, or CSS class.\n"
        "• If one element should change and a shared class must stay, add a new "
        "selector — do not edit the shared rule.\n"
        "• Then patch every listed call site in one pass."
    )


def snapshot_copy_turn_suffix(user_text: str) -> str:
    from core.intent_signals import user_snapshot_copy_turn

    if not user_snapshot_copy_turn(user_text):
        return ""
    if _SNAPSHOT_TAG in user_text:
        return ""
    return (
        "\n\n---\n"
        f"{_SNAPSHOT_TAG} Copy files with copy_file — do not read_file then write_file.\n"
        "• create_directory for the backup folder if needed.\n"
        "• copy_file(source_path, destination_path); glob '*.html,*.css,*.js' for web files.\n"
        "• Summarize copied paths. Do not paste file contents into tool arguments."
    )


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
        "• read_block / read_file the function or rule you will change before editing.\n"
        "• Prefer replace_block or apply_patch with small hunks; avoid whole-file write_file.\n"
        "• Keep existing event listeners working — extend with delegation or add hooks, "
        "do not rip out renderColorStops/init without reading current flow.\n"
        "• After each file edit: validate_syntax; load_skill verify-work before claiming done.\n"
        "• If something regresses, read_file the file and apply_patch a small fix — "
        "restore_file only when the user asked to revert/rollback."
    )