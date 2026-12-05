# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any, Literal

import config
from config import CONTEXT_WARN_RATIO
from core.context_manager import estimate_message_chars
from core.llm_limits import effective_context_char_limit, loaded_context_tokens
from core.llm_stream_stats import chars_to_token_estimate, format_token_count
from core.turn_guidance import is_context_compact_summary

MemoryBand = Literal["low", "mid", "high", "full"]

_BAND_COLORS: dict[MemoryBand, str] = {
    "low": "#3b82f6",
    "mid": "#71717a",
    "high": "#d4a574",
    "full": "#e39494",
}
_BAR_EMPTY = "#27272a"


@dataclass(frozen=True)
class ContextMemorySnapshot:
    chars: int
    limit_chars: int
    token_est: int
    limit_token_est: int
    ratio: float
    band: MemoryBand
    compacted_recent: bool
    has_compact_summary: bool
    message_count: int
    model_ctx_tokens: int | None

    @property
    def percent(self) -> int:
        return max(0, min(100, int(round(self.ratio * 100))))


def _memory_band(ratio: float) -> MemoryBand:
    if ratio >= 0.97:
        return "full"
    if ratio >= CONTEXT_WARN_RATIO:
        return "high"
    if ratio >= 0.55:
        return "mid"
    return "low"


def snapshot_context_memory(
    messages: list[dict[str, Any]],
    model_id: str | None,
    *,
    last_compact_at: float = 0.0,
) -> ContextMemorySnapshot:
    limit = max(1, effective_context_char_limit(model_id))
    chars = estimate_message_chars(messages)
    ratio = min(1.0, chars / limit)
    token_est = chars_to_token_estimate(chars)
    limit_token_est = chars_to_token_estimate(limit)
    has_summary = any(
        is_context_compact_summary(str(m.get("content") or ""))
        for m in messages
        if m.get("role") == "user"
    )
    cooldown = config.LLM_CONTEXT_COMPACT_COOLDOWN_SEC
    compacted_recent = last_compact_at > 0 and (time.monotonic() - last_compact_at) < cooldown
    return ContextMemorySnapshot(
        chars=chars,
        limit_chars=limit,
        token_est=token_est,
        limit_token_est=limit_token_est,
        ratio=ratio,
        band=_memory_band(ratio),
        compacted_recent=compacted_recent,
        has_compact_summary=has_summary,
        message_count=len(messages),
        model_ctx_tokens=loaded_context_tokens(model_id),
    )


def context_memory_meter_markup(
    snap: ContextMemorySnapshot,
    *,
    bar_width: int = 14,
) -> str:
    """Two-line Rich markup for the Textual sidebar."""
    bar_w = max(8, min(20, bar_width))
    filled = max(0, min(bar_w, int(round(snap.ratio * bar_w))))
    color = _BAND_COLORS[snap.band]
    parts: list[str] = []
    if filled:
        parts.append(f"[{color}]{'▰' * filled}[/]")
    if bar_w - filled:
        parts.append(f"[{_BAR_EMPTY}]{'▱' * (bar_w - filled)}[/]")
    bar = "".join(parts)
    head = (
        f"[bold #a1a1aa]Session memory[/]  "
        f"[#d4d4d4]~{format_token_count(snap.token_est)}[/]"
        f"[#52525b] / ~{format_token_count(snap.limit_token_est)} tok[/]"
    )
    tail_bits: list[str] = [f"[#71717a]{snap.percent}%[/]"]
    if snap.compacted_recent:
        tail_bits.append("[dim #71717a]summarized[/]")
    elif snap.has_compact_summary:
        tail_bits.append("[dim #71717a]includes summary[/]")
    if snap.band == "high":
        tail_bits.append("[dim #d4a574]near limit[/]")
    elif snap.band == "full":
        tail_bits.append("[dim #e39494]trim soon[/]")
    if snap.model_ctx_tokens:
        tail_bits.append(f"[dim #52525b]n_ctx {format_token_count(snap.model_ctx_tokens)}[/]")
    line2 = f"{bar}  {' · '.join(tail_bits)}"
    return f"{head}\n{line2}"