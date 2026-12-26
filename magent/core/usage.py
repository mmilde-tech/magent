# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Token usage per session and an estimated cost for cloud providers.

Local providers cost nothing. Cloud prices come from ``[prices."<model id>"]`` in config.toml (USD per
million tokens: input, output, cache_read, cache_write); a small built-in table covers current Claude API
models. Cloud platforms (Bedrock, Vertex) and resellers bill their own prices, so every figure is an
estimate. An optional budget (``[usage] session_budget_usd`` or ``MAGENT_SESSION_BUDGET_USD``) makes the
agent stop and ask before it spends more.
"""

from __future__ import annotations

import os
import threading
from dataclasses import dataclass
from typing import Any

# USD per million tokens, Claude API list prices (Dec 2026). cache_write = 5-minute cache writes.
BUILTIN_PRICES: dict[str, dict[str, float]] = {
    "claude-fable-5-2": {"input": 8.0, "output": 40.0, "cache_read": 0.20},
    "claude-opus-5-6": {"input": 4.0, "output": 20.0, "cache_read": 0.20},
    "claude-opus-5-5": {"input": 4.0, "output": 20.0, "cache_read": 0.20},
    "claude-sonnet-5-6": {"input": 2.0, "output": 10.0, "cache_read": 0.10},
    "claude-sonnet-5-5": {"input": 2.0, "output": 10.0, "cache_read": 0.10},
    "claude-haiku-5-5": {"input": 0.10, "output": 0.50},
}


@dataclass
class Totals:
    calls: int = 0
    input: int = 0  # all prompt tokens, cached included
    output: int = 0
    cache_read: int = 0
    cache_write: int = 0

    def add(self, other: "Totals") -> None:
        self.calls += other.calls
        self.input += other.input
        self.output += other.output
        self.cache_read += other.cache_read
        self.cache_write += other.cache_write


def _price_key(model: str) -> str:
    model = model.strip()
    return model.split(".", 1)[1] if model.startswith("anthropic.") else model  # Bedrock ids


def price_for(model: str) -> dict[str, float] | None:
    """Prices for a model id: config.toml [prices] first, then the built-in table."""
    from magent.providers.registry import _config_data

    table = _config_data().get("prices")
    entry = None
    if isinstance(table, dict):
        entry = table.get(model) or table.get(_price_key(model))
    if not isinstance(entry, dict):
        entry = BUILTIN_PRICES.get(_price_key(model))
    if not isinstance(entry, dict):
        return None
    out: dict[str, float] = {}
    for key in ("input", "output", "cache_read", "cache_write"):
        try:
            if entry.get(key) is not None:
                out[key] = float(entry[key])
        except (TypeError, ValueError):
            continue
    if "input" not in out or "output" not in out:
        return None
    out.setdefault("cache_read", out["input"] * 0.1)
    out.setdefault("cache_write", out["input"] * 1.25)
    return out


def cost_usd(model: str, t: Totals) -> float | None:
    price = price_for(model)
    if price is None:
        return None
    uncached = max(0, t.input - t.cache_read - t.cache_write)
    return (
        uncached * price["input"]
        + t.cache_read * price["cache_read"]
        + t.cache_write * price["cache_write"]
        + t.output * price["output"]
    ) / 1_000_000


def session_budget_usd() -> float | None:
    raw = os.environ.get("MAGENT_SESSION_BUDGET_USD", "").strip()
    if not raw:
        from magent.providers.registry import _config_data

        section = _config_data().get("usage")
        raw = str(section.get("session_budget_usd") or "") if isinstance(section, dict) else ""
    try:
        val = float(raw)
    except ValueError:
        return None
    return val if val > 0 else None


class UsageTracker:
    """Usage of one agent session, keyed by (provider name, local?, model)."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._rows: dict[tuple[str, bool, str], Totals] = {}
        self.budget_ok_until: float = 0.0  # user said "continue" up to this cost

    def reset(self) -> None:
        with self._lock:
            self._rows.clear()
            self.budget_ok_until = 0.0

    def record(self, provider: Any, model: str, progress: Any) -> None:
        prompt = getattr(progress, "prompt_tokens", None)
        completion = getattr(progress, "completion_tokens", None)
        if prompt is None and completion is None:
            return
        row = Totals(
            calls=1,
            input=int(prompt or 0),
            output=int(completion or 0),
            cache_read=int(getattr(progress, "cache_read_tokens", 0) or 0),
            cache_write=int(getattr(progress, "cache_write_tokens", 0) or 0),
        )
        key = (str(getattr(provider, "name", "local")), bool(getattr(provider, "is_local", True)), model)
        with self._lock:
            self._rows.setdefault(key, Totals()).add(row)

    def rows(self) -> list[tuple[str, bool, str, Totals]]:
        with self._lock:
            return [(p, local, m, Totals(**vars(t))) for (p, local, m), t in self._rows.items()]

    def total_cost(self) -> tuple[float, bool]:
        """(estimated USD for cloud use, True when some cloud model has no price)."""
        cost, unknown = 0.0, False
        for _p, local, model, t in self.rows():
            if local:
                continue
            c = cost_usd(model, t)
            if c is None:
                unknown = True
            else:
                cost += c
        return cost, unknown

    def over_budget(self) -> tuple[float, float] | None:
        """(cost, budget) when the estimated cost passed the budget and the user has not allowed more."""
        budget = session_budget_usd()
        if budget is None:
            return None
        cost, _ = self.total_cost()
        limit = max(budget, self.budget_ok_until)
        return (cost, budget) if cost >= limit else None

    def allow_more(self, extra_usd: float | None = None) -> None:
        """User chose to continue: allow another budget's worth before asking again."""
        cost, _ = self.total_cost()
        step = extra_usd or session_budget_usd() or 0.0
        self.budget_ok_until = cost + step

    def lines(self) -> list[str]:
        rows = self.rows()
        if not rows:
            return ["Usage: no model calls yet in this session."]
        out = ["Usage this session:"]
        for provider, local, model, t in rows:
            cache = f", cache read {t.cache_read:,}" if t.cache_read else ""
            cache += f", cache write {t.cache_write:,}" if t.cache_write else ""
            if local:
                money = "local, $0"
            else:
                c = cost_usd(model, t)
                money = f"~${c:.4f}" if c is not None else "price unknown - add [prices] in config.toml"
            out.append(
                f"  {provider} / {model}: {t.calls} call(s), in {t.input:,}, out {t.output:,}{cache} - {money}"
            )
        cost, unknown = self.total_cost()
        if any(not local for _p, local, _m, _t in rows):
            note = " (some models unpriced)" if unknown else ""
            out.append(f"  Estimated cloud cost: ~${cost:.4f}{note}. Estimate only; your provider's bill counts.")
        budget = session_budget_usd()
        if budget is not None:
            out.append(f"  Session budget: ${budget:.2f} (MAGENT_SESSION_BUDGET_USD / [usage] session_budget_usd)")
        return out


SESSION = UsageTracker()
