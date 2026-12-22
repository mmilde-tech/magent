# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
from pathlib import Path

from magent import config
from magent.core.tool_registry import openai_tool_schemas
from magent.core.tool_schema_compact import (
    compact_tool_schemas,
    estimate_tool_schema_tokens,
    filter_schemas_for_workspace,
    sanitize_eval_output,
)


def test_compact_shortens_long_descriptions():
    raw = [
        {
            "type": "function",
            "function": {
                "name": "demo",
                "description": " ".join(["word"] * 80),
                "parameters": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "strip nested too"},
                        "extra": {"type": "string", "description": "strip me"},
                    },
                },
            },
        }
    ]
    out = compact_tool_schemas(raw, max_desc=40)
    desc = out[0]["function"]["description"]
    assert len(desc) <= 42
    assert desc.endswith("…")
    props = out[0]["function"]["parameters"]["properties"]
    assert "description" not in props["query"]
    assert "description" not in props["extra"]


def test_filter_drops_maintainer_tools_outside_install(tmp_path: Path):
    schemas = [
        {"type": "function", "function": {"name": "read_file", "description": "x"}},
        {"type": "function", "function": {"name": "run_edit_evals", "description": "x"}},
    ]
    out = filter_schemas_for_workspace(schemas, tmp_path)
    names = {s["function"]["name"] for s in out}
    assert "run_edit_evals" not in names
    assert "read_file" in names


def test_act_tool_schema_under_token_budget():
    root = Path(__file__).resolve().parents[1]
    from magent.core.tool_registry import _build_tool_schemas

    config.TOOL_SCHEMA_COMPACT = False
    raw_tokens = estimate_tool_schema_tokens(_build_tool_schemas())
    config.TOOL_SCHEMA_COMPACT = True
    schemas = openai_tool_schemas(ask_only=False, workspace=root)
    tokens = estimate_tool_schema_tokens(schemas)
    assert tokens <= config.TOOL_SCHEMA_TOKEN_BUDGET_WARN, (
        f"est_tokens={tokens} budget={config.TOOL_SCHEMA_TOKEN_BUDGET_WARN} "
        f"chars={len(json.dumps(schemas))}"
    )
    assert tokens < raw_tokens * 0.92, (tokens, raw_tokens)


def test_sanitize_eval_output_strips_abs_paths():
    ws = Path("C:/work/demo/project")
    raw = "Error at C:/work/demo/project/app.js:7\nE:/other/foo.py:1"
    out = sanitize_eval_output(raw, workspace=ws)
    assert "C:/work" not in out
    assert "E:/other" not in out
    assert "<workspace>" in out
    assert "<path>" in out