# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local LM Studio coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Deterministic next-step hints after failed edits."""

from __future__ import annotations


def ladder_nudge(
    *,
    path: str,
    tool_name: str,
    attempt: int,
    error: str,
    has_excerpt: bool,
) -> str | None:
    if attempt >= 4:
        return (
            f"Edit ladder stop: {path} failed {attempt} times. "
            "Report the failing snippet to the user and move on — do not repeat the same call."
        )
    if attempt == 1:
        return (
            f"edit_file failed on {path}. Try read_block/replace_block for the function/rule, "
            "or replace_lines using after_excerpt line numbers from the tool result."
        )
    if attempt == 2:
        return (
            f"Second failure on {path}. Use replace_block(selector, new_content) or replace_lines "
            "on the span shown in attempted_excerpt/closest_excerpt."
        )
    if attempt == 3:
        return (
            f"Third failure on {path}. Paste the corrected block text only and call replace_block, "
            "or write_file a single scratch file and ask the user — do not loop the same edit_file."
        )
    return None


def record_attempt(bucket: dict[str, int], path: str) -> int:
    key = path.replace("\\", "/").lower()
    bucket[key] = bucket.get(key, 0) + 1
    return bucket[key]