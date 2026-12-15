"""Summarize llm_call events from .local-agent/logs/step-events.jsonl (prompt-cache reuse, latency)."""
from __future__ import annotations

import json
import sys
from pathlib import Path

path = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(".local-agent/logs/step-events.jsonl")
rows = []
for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
    try:
        ev = json.loads(line)
    except json.JSONDecodeError:
        continue
    if ev.get("event") == "llm_call":
        rows.append(ev)
print(f"{'#':>3} {'total_s':>7} {'ttft_s':>6} {'prompt_n':>8} {'cache_n':>8} {'reuse%':>6} {'out':>5} {'tok/s':>6}")
for i, r in enumerate(rows[-int(sys.argv[2]) if len(sys.argv) > 2 else -40:], 1):
    pn, cn = r.get("prompt_n") or 0, r.get("cache_n") or 0
    reuse = 100 * cn / (pn + cn) if pn + cn else 0
    f = lambda v, d=1: "-" if v is None else f"{v:.{d}f}"
    print(f"{i:>3} {f(r.get('elapsed_sec')):>7} {f(r.get('first_token_sec')):>6} {pn:>8} {cn:>8} {reuse:>6.0f} {r.get('completion_tokens') or 0:>5} {f(r.get('tokens_per_sec')):>6}")
