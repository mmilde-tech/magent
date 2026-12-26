# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from dataclasses import dataclass
from typing import Any


def chars_to_token_estimate(chars: int) -> int:
    """Rough tokenizer stand-in for UI (English + code)."""
    if chars <= 0:
        return 0
    return max(1, chars // 4)


def format_token_count(n: int) -> str:
    """Human-readable token counts (42, 2.4k, 2.9M — not ambiguous 2876k)."""
    n = max(0, int(n))
    if n < 1000:
        return str(n)
    if n < 1_000_000:
        return f"{n / 1000:.1f}k"
    if n < 1_000_000_000:
        m = n / 1_000_000
        if m >= 100:
            return f"{int(round(m))}M"
        if m >= 10:
            return f"{m:.1f}M"
        text = f"{m:.2f}M"
        if text.endswith("0M"):
            return f"{m:.1f}M"
        return text
    b = n / 1_000_000_000
    return f"{b:.2f}B".rstrip("0").rstrip(".") + "B"


@dataclass
class StreamProgress:
    prompt_tokens: int | None = None
    prompt_est: int = 0
    completion_tokens: int | None = None
    completion_est: int = 0
    total_tokens: int | None = None
    output_chars: int = 0
    elapsed_sec: float = 0.0
    tokens_per_sec: float | None = None
    first_token_sec: float | None = None
    # llama-server only: prompt reading progress and exact speeds from `timings`.
    prompt_total: int | None = None
    prompt_processed: int | None = None
    prompt_per_sec: float | None = None
    server_timings: bool = False
    # Prompt-cache diagnostics (llama-server `timings`): tokens evaluated vs reused.
    prompt_cached: int | None = None
    prompt_time_ms: float | None = None
    reasoning_chars: int = 0
    # "length" with no content/tools = output budget spent (often all on reasoning).
    finish_reason: str | None = None
    prompt_n: int | None = None
    cache_n: int | None = None
    prompt_ms: float | None = None
    # Provider-reported prompt cache (Claude cache_read/creation, OpenAI cached_tokens); part of prompt_tokens.
    cache_read_tokens: int = 0
    cache_write_tokens: int = 0

    def prompt_percent(self) -> int | None:
        if not self.prompt_total or self.prompt_processed is None:
            return None
        return min(100, int(100 * self.prompt_processed / self.prompt_total))

    def completion_display(self) -> int:
        if self.completion_tokens is not None:
            return self.completion_tokens
        return self.completion_est

    def generation_elapsed_sec(self) -> float:
        """Wall time spent after the first completion token (excludes prompt / TTFT)."""
        if self.first_token_sec is not None:
            return max(0.0, self.elapsed_sec - self.first_token_sec)
        return self.elapsed_sec

    def speed_display(self) -> float | None:
        tok = self.completion_display()
        # Pair ~out (char÷4 estimate) with average gen speed so the bar is self-consistent.
        if self.completion_tokens is None and tok > 0:
            gen_el = self.generation_elapsed_sec()
            if gen_el > 0.25:
                return tok / gen_el
        if self.tokens_per_sec is not None and self.tokens_per_sec > 0:
            return self.tokens_per_sec
        if tok > 0 and self.elapsed_sec > 0.25:
            return tok / self.elapsed_sec
        return None


def usage_fields(usage: Any) -> dict[str, int | None]:
    if usage is None:
        return {}
    out: dict[str, int | None] = {}
    for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
        val = getattr(usage, key, None)
        if val is None and isinstance(usage, dict):
            val = usage.get(key)
        if isinstance(val, int):
            out[key] = val
    return out


def _cache_fields(usage: Any) -> tuple[int | None, int | None]:
    """(cache read, cache write) tokens when the provider reports them."""

    def get(obj: Any, key: str) -> Any:
        return obj.get(key) if isinstance(obj, dict) else getattr(obj, key, None)

    read = get(usage, "cache_read_input_tokens")
    write = get(usage, "cache_creation_input_tokens")
    if read is None:
        details = get(usage, "prompt_tokens_details")
        read = get(details, "cached_tokens") if details is not None else None
    return (read if isinstance(read, int) else None, write if isinstance(write, int) else None)


def apply_usage(progress: StreamProgress, usage: Any) -> None:
    if usage is not None:
        read, write = _cache_fields(usage)
        if read is not None:
            progress.cache_read_tokens = read
        if write is not None:
            progress.cache_write_tokens = write
    fields = usage_fields(usage)
    if "prompt_tokens" in fields:
        progress.prompt_tokens = fields["prompt_tokens"]
    if "completion_tokens" in fields:
        progress.completion_tokens = fields["completion_tokens"]
    if "total_tokens" in fields:
        progress.total_tokens = fields["total_tokens"]
    if progress.completion_tokens and progress.elapsed_sec > 0 and not progress.server_timings:
        progress.tokens_per_sec = progress.completion_tokens / progress.elapsed_sec


def apply_prompt_progress(progress: StreamProgress, data: Any) -> bool:
    """llama-server `prompt_progress` chunk ({total, cache, processed, time_ms})."""
    if not isinstance(data, dict):
        return False
    total, processed = data.get("total"), data.get("processed")
    if not isinstance(total, int) or not isinstance(processed, int) or total <= 0:
        return False
    cache = data.get("cache")
    if isinstance(cache, int) and cache >= 0:
        progress.prompt_cached = cache
    tm = data.get("time_ms")
    if isinstance(tm, (int, float)) and tm >= 0:
        progress.prompt_time_ms = float(tm)
    progress.prompt_total = total
    progress.prompt_processed = processed
    progress.prompt_tokens = total
    return True


def apply_server_timings(progress: StreamProgress, data: Any) -> None:
    """llama-server `timings` (exact prompt / generation speeds, excluding wait time)."""
    if not isinstance(data, dict):
        return
    pps = data.get("prompt_per_second")
    gps = data.get("predicted_per_second")
    if isinstance(pps, (int, float)) and pps > 0:
        progress.prompt_per_sec = float(pps)
    if isinstance(gps, (int, float)) and gps > 0:
        progress.tokens_per_sec = float(gps)
        progress.server_timings = True
    for key, attr in (("prompt_n", "prompt_n"), ("cache_n", "cache_n")):
        val = data.get(key)
        if isinstance(val, int) and val >= 0:
            setattr(progress, attr, val)
    pms = data.get("prompt_ms")
    if isinstance(pms, (int, float)) and pms >= 0:
        progress.prompt_ms = float(pms)
    predicted = data.get("predicted_n")
    if isinstance(predicted, int) and predicted > 0:
        progress.completion_tokens = predicted


def prompt_progress_hint(progress: StreamProgress) -> str | None:
    pct = progress.prompt_percent()
    if pct is None:
        return None
    total = progress.prompt_total or 0
    done = progress.prompt_processed or 0
    cached = progress.prompt_cached or 0
    bits = [f"Reading prompt {pct}% ({format_token_count(done)}/{format_token_count(total)} tok"]
    if cached:
        bits[0] += f", {format_token_count(cached)} cached"
    bits[0] += ")"
    ms = progress.prompt_time_ms
    new_done = max(0, done - cached)
    if ms and ms > 500 and new_done > 0 and done < total:
        rate = new_done / (ms / 1000.0)
        eta = (total - done) / rate if rate > 0 else 0
        bits.append(f"~{int(eta)}s left")
    elif done >= total:
        bits.append("model is thinking…")
    return " · ".join(bits)


def reasoning_hint(progress: StreamProgress, elapsed_since_prompt: float) -> str:
    tok = max(1, progress.reasoning_chars // 4)
    return f"Thinking… ~{format_token_count(tok)} tok · {int(elapsed_since_prompt)}s"


@dataclass
class SessionTokenTotals:
    prompt_in: int = 0
    completion_out: int = 0
    llm_calls: int = 0
    uses_estimates: bool = False

    def add(self, progress: StreamProgress) -> None:
        self.llm_calls += 1
        pin = (
            progress.prompt_tokens
            if progress.prompt_tokens is not None
            else progress.prompt_est
        )
        pout = progress.completion_display()
        self.prompt_in += pin
        self.completion_out += pout
        if progress.prompt_tokens is None or progress.completion_tokens is None:
            self.uses_estimates = True

    def reset(self) -> None:
        self.prompt_in = 0
        self.completion_out = 0
        self.llm_calls = 0
        self.uses_estimates = False

    def sidebar_markup(self) -> str:
        """Rich markup lines for the Textual sidebar."""
        tilde = "~" if self.uses_estimates else ""
        if self.llm_calls == 0:
            return "In 0 · Out 0\n[dim]no LM calls yet[/]"
        total = self.prompt_in + self.completion_out
        est = "\n[dim](~estimates — enable stream usage in LM Studio for exact)[/]" if self.uses_estimates else ""
        return (
            f"In {tilde}{format_token_count(self.prompt_in)} · "
            f"Out {tilde}{format_token_count(self.completion_out)}\n"
            f"Total {tilde}{format_token_count(total)} · {self.llm_calls} call"
            f"{'' if self.llm_calls == 1 else 's'}"
            f"{est}"
        )


def progress_status_suffix(progress: StreamProgress | None, *, elapsed: bool = True) -> str:
    """``12s · ~340 out · 18.0 tok/s``; ``elapsed=False`` when the caller already shows a timer."""
    if progress is None:
        return ""
    parts: list[str] = []
    if elapsed and progress.elapsed_sec >= 0.5:
        parts.append(f"{progress.elapsed_sec:.0f}s")
    comp = progress.completion_display()
    if comp > 0:
        if progress.completion_tokens is not None:
            parts.append(f"{format_token_count(comp)} out")
        else:
            parts.append(f"~{format_token_count(comp)} out")
    spd = progress.speed_display()
    if spd is not None:
        prefix = "" if progress.completion_tokens is not None else "~"
        parts.append(f"{prefix}{spd:.1f} tok/s")
    ctx = progress.prompt_tokens if progress.prompt_tokens is not None else progress.prompt_est
    if ctx and not parts:
        parts.append(f"ctx ~{format_token_count(ctx)}")
    return " · ".join(parts)