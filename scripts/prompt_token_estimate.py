#!/usr/bin/env python3
# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
"""Estimate tool-schema size for context budgeting."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from magent import config
from magent.core.tool_registry import openai_tool_schemas
from magent.core.tool_schema_compact import estimate_tool_schema_chars, estimate_tool_schema_tokens


def main() -> int:
    p = argparse.ArgumentParser(description="Estimate OpenAI tool schema payload size")
    p.add_argument("--workspace", type=Path, default=ROOT, help="Workspace for MCP/maintainer filter")
    p.add_argument("--ask", action="store_true", help="ASK/read-only tool set")
    p.add_argument("--no-compact", action="store_true", help="Disable MAGENT_TOOL_SCHEMA_COMPACT")
    args = p.parse_args()
    if args.no_compact:
        config.TOOL_SCHEMA_COMPACT = False
    schemas = openai_tool_schemas(
        ask_only=args.ask,
        workspace=args.workspace if not args.ask else None,
    )
    chars = estimate_tool_schema_chars(schemas)
    tokens = estimate_tool_schema_tokens(schemas)
    names = [s.get("function", {}).get("name", "?") for s in schemas]
    print(f"tools: {len(schemas)}")
    print(f"chars: {chars}")
    print(f"est_tokens: {tokens} (chars/4)")
    print(f"budget_warn: {config.TOOL_SCHEMA_TOKEN_BUDGET_WARN}")
    if tokens > config.TOOL_SCHEMA_TOKEN_BUDGET_WARN:
        print("status: OVER_BUDGET")
        return 2
    print("status: ok")
    if args.ask:
        print("mode: ask")
    else:
        print("mode: act")
    print("sample:", ", ".join(names[:12]) + ("…" if len(names) > 12 else ""))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())