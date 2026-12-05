# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Deterministic next-step hints after failed edits."""

from __future__ import annotations


def _excerpt_lines(result: dict) -> tuple[str, str]:
    excerpt = (
        str(result.get("closest_excerpt") or result.get("attempted_excerpt") or "").strip()
    )
    start = result.get("closest_excerpt_start_line") or result.get("start_line")
    end = result.get("closest_excerpt_end_line") or result.get("end_line")
    if isinstance(start, int) and isinstance(end, int):
        return excerpt, f"lines {start}–{end}"
    if isinstance(start, int):
        return excerpt, f"line {start}"
    return excerpt, ""


def ladder_nudge(
    *,
    path: str,
    tool_name: str,
    attempt: int,
    error: str,
    has_excerpt: bool,
    result: dict | None = None,
) -> str | None:
    _ = error
    label = tool_name or "edit"
    result = result or {}
    _excerpt, line_ref = _excerpt_lines(result)
    loc = f" ({line_ref})" if line_ref else ""

    if attempt >= 3:
        return (
            f"{label} on {path} failed {attempt} times. Stop retrying the same call — "
            f"tell the user which file and snippet failed{loc}."
        )
    if attempt == 2:
        return (
            f"{label} on {path} failed again. The current text near your target is in "
            f"`closest_excerpt`{loc} on this tool result — use read_file on that window, "
            "then copy 3–8 exact lines into old_string."
        )
    if attempt == 1:
        if has_excerpt and _excerpt:
            return (
                f"{label} on {path} did not apply. Copy 3–8 exact lines from "
                f"closest_excerpt{loc} into old_string (no literal \\n in JSON)."
            )
        return (
            f"{label} on {path} did not apply. read_file with line_numbers on the "
            "target span, then retry with an exact old_string match."
        )
    return None


def record_attempt(bucket: dict[str, int], path: str) -> int:
    key = path.replace("\\", "/").lower()
    bucket[key] = bucket.get(key, 0) + 1
    return bucket[key]