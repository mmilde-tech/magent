# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Apply unified-diff patches to a single file (Codex/Cursor-style)."""

from __future__ import annotations

import re
from dataclasses import dataclass, field

from magent import config
from magent.core.edit_string_normalize import (
    denormalize_llm_tool_string,
    loose_match_key,
    patch_lines_equivalent,
)

@dataclass
class _Hunk:
    old_start: int
    old_count: int
    new_start: int
    new_count: int
    lines: list[str]  # include prefix ' ', +, -


_HUNK_HDR = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# When several hunks match, require a clear winner vs @@ hint (avoid wrong-file edits).
_PATCH_AMBIGUOUS_SCORE_GAP = 15
_PATCH_HINT_TIE_LINES = 3


def _normalize_line_for_match(line: str) -> str:
    """Looser than strict diff — tabs and trailing spaces should not break LLM patches."""
    return line.replace("\t", "    ").rstrip()


def _line_equal(a: str, b: str, *, allow_css_shorthand: bool = True) -> bool:
    if _normalize_line_for_match(a) == _normalize_line_for_match(b):
        return True
    if _normalize_line_for_match(loose_match_key(a)) == _normalize_line_for_match(
        loose_match_key(b)
    ):
        return True
    return patch_lines_equivalent(a, b, allow_css_shorthand=allow_css_shorthand)


def _strict_line_equal(a: str, b: str) -> bool:
    return _line_equal(a, b, allow_css_shorthand=False)


def _hunk_context_line_count(hunk: _Hunk) -> int:
    return sum(1 for raw in hunk.lines if raw.startswith(" ") and len(raw) > 1 and raw[1:].strip())


def _normalize_patch(patch: str, disk_text: str = "") -> str:
    disk_lines = {ln.strip() for ln in disk_text.splitlines() if "\\" in ln}
    quoted_as_on_disk = any(
        ln[:1] in (" ", "-") and ln[1:].strip() in disk_lines for ln in patch.splitlines()
    )
    if not quoted_as_on_disk:
        patch = denormalize_llm_tool_string(patch)
    lines = patch.replace("\r\n", "\n").strip().split("\n")
    out: list[str] = []
    for ln in lines:
        if ln.startswith(("--- ", "+++ ", "diff --git")):
            continue
        out.append(ln)
    return "\n".join(out)


def _parse_hunks(patch: str) -> list[_Hunk]:
    lines = patch.replace("\r\n", "\n").split("\n")
    hunks: list[_Hunk] = []
    i = 0
    while i < len(lines):
        m = _HUNK_HDR.match(lines[i].strip())
        if not m:
            i += 1
            continue
        old_start = int(m.group(1))
        old_count = int(m.group(2) or "1")
        new_start = int(m.group(3))
        new_count = int(m.group(4) or "1")
        i += 1
        body: list[str] = []
        while i < len(lines):
            if lines[i].startswith("@@") and _HUNK_HDR.match(lines[i].strip()):
                break
            if lines[i].startswith(("---", "+++", "\\ No newline")):
                i += 1
                continue
            if lines[i] and lines[i][0] in " +-":
                body.append(lines[i])
                i += 1
                continue
            if not lines[i].strip():
                i += 1
                continue
            break
        hunks.append(
            _Hunk(
                old_start=old_start,
                old_count=old_count,
                new_start=new_start,
                new_count=new_count,
                lines=body,
            )
        )
    return hunks


def _hunk_old_new_slices(hunk: _Hunk) -> tuple[list[str], list[str]]:
    old_slice: list[str] = []
    new_slice: list[str] = []
    for raw in hunk.lines:
        if not raw:
            continue
        prefix = raw[0]
        text = raw[1:] if len(raw) > 1 else ""
        if prefix == " ":
            old_slice.append(text)
            new_slice.append(text)
        elif prefix == "-":
            old_slice.append(text)
        elif prefix == "+":
            new_slice.append(text)
    return old_slice, new_slice


def _new_slice_with_disk_context(hunk: _Hunk, segment: list[str]) -> list[str]:
    """New lines for a matched hunk; context lines are copied from the file, not the patch.

    Matching is loose (escapes, tabs), so the patch's own context text may differ slightly.
    """
    out: list[str] = []
    pos = 0
    for raw in hunk.lines:
        if not raw:
            continue
        prefix, text = raw[0], raw[1:]
        if prefix == "+":
            out.append(text)
            continue
        if prefix not in (" ", "-"):
            continue
        at = next((i for i in range(pos, len(segment)) if _line_equal(segment[i], text)), None)
        if at is not None:
            pos = at + 1
        if prefix == " ":
            out.append(text if at is None else segment[at])
    return out


def _consume_old_slice(
    lines: list[str],
    start: int,
    expected: list[str],
    *,
    gap_blanks: int,
    fuzzy_blank_context: bool,
) -> tuple[bool, int]:
    """Match old_slice at start; return (ok, number of file lines consumed)."""
    if not expected:
        return 0 <= start <= len(lines), 0
    pos = start
    begin = start
    for exp in expected:
        if pos > len(lines):
            return False, 0
        if fuzzy_blank_context and not exp.strip():
            if pos < len(lines) and not lines[pos].strip():
                pos += 1
            continue
        skipped = 0
        while pos < len(lines) and not lines[pos].strip() and skipped < gap_blanks:
            pos += 1
            skipped += 1
        if pos >= len(lines) or not _line_equal(lines[pos], exp):
            return False, 0
        pos += 1
    return True, pos - begin


def _slice_matches(
    lines: list[str],
    start: int,
    expected: list[str],
    *,
    gap_blanks: int,
    fuzzy_blank_context: bool,
) -> bool:
    ok, _ = _consume_old_slice(
        lines, start, expected, gap_blanks=gap_blanks, fuzzy_blank_context=fuzzy_blank_context
    )
    return ok


def _find_candidates(
    lines: list[str],
    old_slice: list[str],
    *,
    gap_blanks: int,
    fuzzy_blank_context: bool,
) -> list[int]:
    if not old_slice:
        return list(range(len(lines) + 1))
    limit = len(lines)
    return [
        i
        for i in range(limit + 1)
        if _slice_matches(
            lines, i, old_slice, gap_blanks=gap_blanks, fuzzy_blank_context=fuzzy_blank_context
        )
    ]


def _remove_lines_from_hunk(hunk: _Hunk) -> list[str]:
    out: list[str] = []
    for raw in hunk.lines:
        if raw.startswith("-"):
            out.append(raw[1:] if len(raw) > 1 else "")
    return out


def _removes_inside_consumed(
    lines: list[str], start: int, consumed: int, removes: list[str]
) -> bool:
    if not removes or consumed < len(removes):
        return False
    for i in range(start, start + consumed - len(removes) + 1):
        if all(_strict_line_equal(lines[i + j], removes[j]) for j in range(len(removes))):
            return True
    return False


def _find_remove_block_starts(lines: list[str], removes: list[str]) -> list[int]:
    if not removes:
        return []
    n = len(removes)
    out: list[int] = []
    for i in range(len(lines) - n + 1):
        if all(_strict_line_equal(lines[i + j], removes[j]) for j in range(n)):
            out.append(i)
    return out


@dataclass
class _HunkMatch:
    start: int
    consumed: int
    mode: str


@dataclass
class _FindHunkResult:
    match: _HunkMatch | None = None
    ambiguous_line_numbers: list[int] | None = None


def _viable_regions_identical(
    lines: list[str], viable: list[tuple[int, int, int]]
) -> bool:
    if len(viable) < 2:
        return False
    for i in range(len(viable)):
        for j in range(i + 1, len(viable)):
            s1, c1, _ = viable[i]
            s2, c2, _ = viable[j]
            if c1 == c2 and lines[s1 : s1 + c1] == lines[s2 : s2 + c2]:
                return True
    return False


def _plus_lines_from_hunk(hunk: _Hunk) -> list[str]:
    return [raw[1:] if len(raw) > 1 else "" for raw in hunk.lines if raw.startswith("+")]


def _match_overlaps_read_window(
    start: int, consumed: int, read_window: tuple[int, int] | None
) -> bool:
    """True when matched hunk lines (1-based) overlap a read_file slice from this turn."""
    if read_window is None:
        return False
    win_s, win_e = read_window
    match_s = start + 1
    match_e = start + max(consumed, 1)
    return match_s <= win_e and match_e >= win_s


def _pick_unique_read_window_match(
    viable: list[tuple[int, int, int]],
    consumed_key_index: int,
    read_window: tuple[int, int] | None,
    *,
    mode: str,
) -> _FindHunkResult | None:
    if read_window is None:
        return None
    in_win = [
        v
        for v in viable
        if _match_overlaps_read_window(v[0], v[consumed_key_index], read_window)
    ]
    if len(in_win) != 1:
        return None
    s, c, _ = in_win[0]
    return _FindHunkResult(match=_HunkMatch(s, c, f"{mode}-read-window"))


def _resolve_candidate_pool(
    lines: list[str],
    pool: list[int],
    old_slice: list[str],
    hunk: _Hunk,
    hint: int,
    *,
    gap: int,
    fuzzy_blank: bool,
    mode: str,
    read_window: tuple[int, int] | None = None,
) -> _FindHunkResult:
    """Pick one match, or mark ambiguous when several equally good hits exist."""
    removes = _remove_lines_from_hunk(hunk)
    viable: list[tuple[int, int, int]] = []
    for start in pool:
        ok, consumed = _consume_old_slice(
            lines, start, old_slice, gap_blanks=gap, fuzzy_blank_context=fuzzy_blank
        )
        if not ok:
            continue
        if removes and not _removes_inside_consumed(lines, start, consumed, removes):
            continue
        viable.append((start, consumed, abs(start - hint)))

    if not viable:
        return _FindHunkResult()

    if len(viable) == 1:
        s, c, _ = viable[0]
        return _FindHunkResult(match=_HunkMatch(s, c, mode))

    if _viable_regions_identical(lines, viable):
        rw = _pick_unique_read_window_match(viable, 1, read_window, mode=mode)
        if rw and rw.match:
            return rw
        return _FindHunkResult(
            ambiguous_line_numbers=sorted({s + 1 for s, _, _ in viable[:8]})
        )

    at_hint = [v for v in viable if v[2] == 0]
    if len(at_hint) == 1:
        s, c, _ = at_hint[0]
        return _FindHunkResult(match=_HunkMatch(s, c, mode))

    viable.sort(key=lambda x: (x[2], x[0]))
    best = viable[0]
    if best[2] <= _PATCH_HINT_TIE_LINES:
        return _FindHunkResult(match=_HunkMatch(best[0], best[1], mode))

    if len(viable) > 1:
        second = viable[1]
        if second[2] - best[2] >= _PATCH_AMBIGUOUS_SCORE_GAP:
            return _FindHunkResult(match=_HunkMatch(best[0], best[1], mode))

    rw = _pick_unique_read_window_match(viable, 1, read_window, mode=mode)
    if rw and rw.match:
        return rw

    line_nums = sorted({s + 1 for s, _, _ in viable[:8]})
    return _FindHunkResult(ambiguous_line_numbers=line_nums)


def _ambiguous_patch_message(line_numbers: list[int]) -> str:
    sample = ", ".join(str(n) for n in line_numbers[:6])
    extra = f" (+{len(line_numbers) - 6} more)" if len(line_numbers) > 6 else ""
    return (
        f"ambiguous patch: hunk text matches multiple places (lines {sample}{extra}). "
        "Add 2–4 more unique context lines in the hunk, or use edit_file after read_file "
        "with line_numbers."
    )


def _find_hunk_start(
    lines: list[str],
    old_slice: list[str],
    hint_line_1based: int,
    *,
    hunk: _Hunk,
    read_window: tuple[int, int] | None = None,
) -> _FindHunkResult:
    """Locate hunk in file — flexible blanks, but refuse ambiguous duplicate matches."""
    hint = hint_line_1based - 1
    strategies: list[tuple[int, bool, str]] = [
        (0, False, "exact"),
        (0, True, "fuzzy-blank"),
        (2, True, "relaxed-gap2"),
        (5, True, "relaxed-gap5"),
    ]
    last_ambiguous: list[int] | None = None
    min_ctx = 2 if config.PATCH_STRICT_ANCHOR else 0
    for gap, fuzzy_blank, mode in strategies:
        if (
            config.PATCH_STRICT_ANCHOR
            and mode != "exact"
            and _hunk_context_line_count(hunk) < min_ctx
            and old_slice
        ):
            continue
        pool = _find_candidates(
            lines, old_slice, gap_blanks=gap, fuzzy_blank_context=fuzzy_blank
        )
        resolved = _resolve_candidate_pool(
            lines,
            pool,
            old_slice,
            hunk,
            hint,
            gap=gap,
            fuzzy_blank=fuzzy_blank,
            mode=mode,
            read_window=read_window,
        )
        if resolved.match is not None:
            return resolved
        if resolved.ambiguous_line_numbers:
            last_ambiguous = resolved.ambiguous_line_numbers

    removes = _remove_lines_from_hunk(hunk)
    if removes:
        anchors = _find_remove_block_starts(lines, removes)
        if len(anchors) == 1:
            anchor = anchors[0]
            for gap in (2, 5):
                ok, span = _consume_old_slice(
                    lines, anchor, old_slice, gap_blanks=gap, fuzzy_blank_context=True
                )
                if ok and span >= len(removes):
                    return _FindHunkResult(
                        match=_HunkMatch(anchor, span, "remove-anchor")
                    )
            if not config.PATCH_STRICT_ANCHOR:
                return _FindHunkResult(
                    match=_HunkMatch(
                        anchor, len(removes), "remove-anchor-minimal"
                    )
                )
        elif len(anchors) > 1:
            if read_window:
                n = len(removes)
                in_win = [
                    a
                    for a in anchors
                    if _match_overlaps_read_window(a, n, read_window)
                ]
                if len(in_win) == 1:
                    anchor = in_win[0]
                    for gap in (2, 5):
                        ok, span = _consume_old_slice(
                            lines, anchor, old_slice, gap_blanks=gap, fuzzy_blank_context=True
                        )
                        if ok and span >= len(removes):
                            return _FindHunkResult(
                                match=_HunkMatch(anchor, span, "remove-anchor-read-window")
                            )
            dist = sorted((abs(a - hint), a) for a in anchors)
            if dist[0][0] <= _PATCH_HINT_TIE_LINES:
                anchor = dist[0][1]
                for gap in (2, 5):
                    ok, span = _consume_old_slice(
                        lines, anchor, old_slice, gap_blanks=gap, fuzzy_blank_context=True
                    )
                    if ok and span >= len(removes):
                        return _FindHunkResult(
                            match=_HunkMatch(anchor, span, "remove-anchor")
                        )
            if dist[1][0] - dist[0][0] < _PATCH_AMBIGUOUS_SCORE_GAP:
                return _FindHunkResult(
                    ambiguous_line_numbers=[a + 1 for a in anchors[:8]]
                )

    if last_ambiguous:
        return _FindHunkResult(ambiguous_line_numbers=last_ambiguous)
    return _FindHunkResult()


def _mismatch_detail(lines: list[str], start: int, old_slice: list[str]) -> str:
    if not old_slice:
        return "empty context in hunk"
    for gap, fuzzy in ((0, False), (5, True)):
        ok, _ = _consume_old_slice(
            lines, start, old_slice, gap_blanks=gap, fuzzy_blank_context=fuzzy
        )
        if ok:
            return "hunk did not match file content"
    pos = start
    for expected in old_slice:
        if not expected.strip():
            continue
        while pos < len(lines) and not lines[pos].strip():
            pos += 1
        if pos >= len(lines):
            return (
                f"hunk context ends past EOF at file line {pos + 1}; "
                f"expected: {expected[:120]!r}"
            )
        actual = lines[pos]
        if not _line_equal(actual, expected):
            return (
                f"context mismatch near line {pos + 1}: patch expected "
                f"{expected[:120]!r} but file has {actual[:120]!r}. "
                "Use read_file (line_numbers true) and match exact text, or use edit_file."
            )
        pos += 1
    return "hunk did not match file content"


def _apply_hunks(
    lines: list[str],
    hunks: list[_Hunk],
    *,
    read_window: tuple[int, int] | None = None,
) -> tuple[list[str] | None, str | None, list[dict]]:
    out = list(lines)
    offset = 0
    hunk_matches: list[dict] = []
    for hunk in hunks:
        old_slice, _ = _hunk_old_new_slices(hunk)
        hint = hunk.old_start + offset
        found = _find_hunk_start(
            out, old_slice, hint, hunk=hunk, read_window=read_window
        )
        if found.ambiguous_line_numbers:
            return None, _ambiguous_patch_message(found.ambiguous_line_numbers), []
        if found.match is None:
            diag_start = max(0, min(hunk.old_start - 1 + offset, len(out) - 1))
            detail = _mismatch_detail(out, diag_start, old_slice)
            return None, detail, []
        match = found.match
        start = match.start
        if match.mode == "remove-anchor-minimal":
            removes = _remove_lines_from_hunk(hunk)
            plus = _plus_lines_from_hunk(hunk)
            del out[start : start + len(removes)]
            for j, inserted in enumerate(plus):
                out.insert(start + j, inserted)
            offset += len(plus) - len(removes)
            hunk_matches.append(
                {
                    "start_line": start + 1,
                    "end_line": start + len(removes),
                    "mode": match.mode,
                }
            )
            continue
        consumed = match.consumed if match.consumed > 0 else len(old_slice)
        hunk_matches.append(
            {
                "start_line": start + 1,
                "end_line": start + consumed,
                "mode": match.mode,
            }
        )
        new_slice = _new_slice_with_disk_context(hunk, out[start : start + consumed])
        del out[start : start + consumed]
        delta = len(new_slice) - consumed
        for j, inserted in enumerate(new_slice):
            out.insert(start + j, inserted)
        offset += delta
    return out, None, hunk_matches


@dataclass
class PatchApplyOutcome:
    text: str | None = None
    error: str | None = None
    hunk_matches: list[dict] = field(default_factory=list)

    def __iter__(self):
        yield self.text
        yield self.error


def apply_unified_patch_to_text(
    original: str,
    patch: str,
    *,
    read_window: tuple[int, int] | None = None,
) -> PatchApplyOutcome:
    """
    Returns (new_text, error). Supports one-file unified diff hunks (@@ headers).
    Locates hunks by context lines when @@ line numbers are wrong (common with local LLMs).
    Flexible blank lines and wrong @@ lines; refuses ambiguous multi-match hunks unless
    read_window (prior read_file slice, same turn) overlaps exactly one match.
    """
    patch = _normalize_patch(patch, original).strip()
    if not patch:
        return PatchApplyOutcome(error="empty patch")
    hunks = _parse_hunks(patch)
    if not hunks:
        return PatchApplyOutcome(
            error=(
                "no @@ hunks found — patch must include @@ -l,s +l,s @@ headers and "
                "lines starting with space, -, or + (not only ---/+++ file headers)."
            )
        )
    lines = original.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    applied, perr, hunk_matches = _apply_hunks(lines, hunks, read_window=read_window)
    if applied is None:
        return PatchApplyOutcome(
            error=perr or "patch hunk did not match file content (read_file and retry)",
            hunk_matches=hunk_matches,
        )
    new_text = "\n".join(applied)
    had_trailing_nl = original.endswith("\n")
    new_text = new_text.rstrip("\n")
    if had_trailing_nl or not original:
        new_text += "\n"
    return PatchApplyOutcome(text=new_text, hunk_matches=hunk_matches)