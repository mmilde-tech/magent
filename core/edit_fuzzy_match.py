# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Fuzzy location hints when edit_file old_string is missing."""

from __future__ import annotations

import difflib
import re
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class FuzzyBlockMatch:
    start_line: int
    end_line: int
    score: float


def _normalize_block_lines(text: str) -> list[str]:
    return [ln.rstrip() for ln in text.replace("\r\n", "\n").replace("\r", "\n").split("\n")]


def find_closest_blocks(
    file_text: str,
    old_string: str,
    *,
    top_n: int = 1,
    min_score: float = 0.35,
) -> list[FuzzyBlockMatch]:
    old_lines = _normalize_block_lines(old_string)
    file_lines = file_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    if not old_lines or not file_lines:
        return []
    width = len(old_lines)
    needle = "\n".join(old_lines)
    scored: list[FuzzyBlockMatch] = []
    for start in range(0, max(1, len(file_lines) - width + 1)):
        window = file_lines[start : start + width]
        block = "\n".join(ln.rstrip() for ln in window)
        ratio = difflib.SequenceMatcher(None, needle, block).ratio()
        if ratio >= min_score:
            scored.append(
                FuzzyBlockMatch(
                    start_line=start + 1,
                    end_line=start + width,
                    score=round(ratio, 4),
                )
            )
    scored.sort(key=lambda m: (-m.score, m.start_line))
    return scored[:top_n]


def numbered_excerpt(
    file_text: str,
    start_line: int,
    end_line: int,
    *,
    pad: int = 3,
    cap: int = 2400,
) -> str:
    lines = file_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    lo = max(1, start_line - pad)
    hi = min(len(lines), end_line + pad)
    out: list[str] = []
    n = 0
    for i in range(lo, hi + 1):
        row = f"{i}: {lines[i - 1]}"
        if n + len(row) + 1 > cap:
            out.append("…")
            break
        out.append(row)
        n += len(row) + 1
    return "\n".join(out)


def unified_diff_snippet(old_string: str, file_text: str, match: FuzzyBlockMatch) -> str:
    file_lines = file_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    width = len(_normalize_block_lines(old_string))
    on_disk = file_lines[match.start_line - 1 : match.start_line - 1 + width]
    diff = difflib.unified_diff(
        old_string.replace("\r\n", "\n").splitlines(keepends=True),
        "\n".join(on_disk).splitlines(keepends=True),
        fromfile="your old_string",
        tofile=f"disk lines {match.start_line}-{match.end_line}",
        n=2,
    )
    text = "".join(diff)
    return text[:1800] if text else ""


def edit_mismatch_feedback(
    file_text: str,
    old_string: str,
    *,
    path: str = "",
) -> dict[str, str]:
    matches = find_closest_blocks(file_text, old_string, top_n=1)
    if not matches:
        return {}
    best = matches[0]
    file_lines = file_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    copy_old = "\n".join(file_lines[best.start_line - 1 : best.end_line])
    out: dict[str, str] = {
        "closest_match_score": str(best.score),
        "closest_match_lines": f"{best.start_line}-{best.end_line}",
        "closest_excerpt": numbered_excerpt(file_text, best.start_line, best.end_line),
        "copy_this_old_string": copy_old,
    }
    diff = unified_diff_snippet(old_string, file_text, best)
    if diff:
        out["closest_diff"] = diff
    return out


def _indent_signature(lines: list[str]) -> list[int]:
    sig: list[int] = []
    for ln in lines:
        m = re.match(r"^(\s*)", ln)
        sig.append(len(m.group(1)) if m else 0)
    return sig


def fuzzy_auto_apply_allowed(path: str, file_text: str, old_string: str, new_string: str) -> bool:
    """Hard guard: Python/YAML need identical indentation structure in matched block."""
    ext = Path(path).suffix.lower()
    if ext not in (".py", ".yaml", ".yml", ".pyi"):
        return True
    matches = find_closest_blocks(file_text, old_string, top_n=1)
    if not matches or matches[0].score < 0.9:
        return False
    m = matches[0]
    file_lines = file_text.replace("\r\n", "\n").split("\n")
    width = len(_normalize_block_lines(old_string))
    disk = file_lines[m.start_line - 1 : m.start_line - 1 + width]
    old_lines = old_string.replace("\r\n", "\n").split("\n")
    new_lines = new_string.replace("\r\n", "\n").split("\n")
    if _indent_signature(disk) != _indent_signature(old_lines):
        return False
    return _indent_signature(old_lines) == _indent_signature(new_lines)


def try_fuzzy_auto_replace(
    file_text: str,
    old_string: str,
    new_string: str,
    *,
    path: str,
    threshold: float = 0.9,
) -> tuple[str, FuzzyBlockMatch] | None:
    matches = find_closest_blocks(file_text, old_string, top_n=1)
    if not matches or matches[0].score < threshold:
        return None
    if not fuzzy_auto_apply_allowed(path, file_text, old_string, new_string):
        return None
    m = matches[0]
    lines = file_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    width = len(_normalize_block_lines(old_string))
    start, end = m.start_line - 1, m.start_line - 1 + width
    new_lines = new_string.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    updated = lines[:start] + new_lines + lines[end:]
    return "\n".join(updated), m