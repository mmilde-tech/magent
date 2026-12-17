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
    label = tool_name or "edit"
    result = result or {}
    _excerpt, line_ref = _excerpt_lines(result)
    loc = f" ({line_ref})" if line_ref else ""

    # The text was found, just more than once: "re-read the file" sends the model in circles.
    lines = result.get("match_lines")
    if result.get("ambiguous") or ("matches" in error and "places" in error):
        where = (
            " at lines " + ", ".join(str(n) for n in lines)
            if isinstance(lines, list) and lines
            else ""
        )
        idx = result.get("batch_failed_at")
        which = f"edits[{idx}].old_string" if isinstance(idx, int) else "old_string"
        return (
            f"{label} on {path}: {which} is on disk{where}, more than once. Do not resend the same "
            "call. Extend it with one line above or below that differs between those places, "
            "or drop that edit from the batch and make it a separate edit_file call."
        )

    # A whole-file rewrite of a large file takes a slow local model many minutes and is
    # often cut off, so after repeated misses the hint steers to a fresh read instead.
    if attempt >= 3:
        return (
            f"{label} on {path} failed {attempt} times. Do not rewrite the whole file with "
            f"write_file. Call read_file on {path} with line_numbers for the lines you need{loc}, "
            "then copy only 1–3 of those lines as old_string (for a long block, its first line as "
            "old_string and its last line as end_string). If that fails too, stop and tell "
            "the user which file and lines failed."
        )
    if attempt == 2:
        return (
            f"{label} on {path} failed again: your old_string is not what the file holds now "
            f"(an earlier edit may have changed or reverted it). The current text near your "
            f"target is in `closest_excerpt`{loc} on this tool result — use read_file on that "
            "window, then copy 2–5 exact lines into old_string."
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