# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
"""Shrink OpenAI tool schemas for context budget (descriptions only — names unchanged)."""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

import config

_MAINTAINER_ONLY_TOOLS = frozenset({"run_edit_evals"})


def estimate_tool_schema_chars(schemas: list[dict]) -> int:
    return len(json.dumps(schemas, ensure_ascii=False))


def estimate_tool_schema_tokens(schemas: list[dict]) -> int:
    """Rough token count (chars/4) for budgeting."""
    return max(1, estimate_tool_schema_chars(schemas) // 4)


def _strip_schema_descriptions(node: Any) -> None:
    """Remove description fields from JSON-schema nodes (in-place)."""
    if isinstance(node, dict):
        node.pop("description", None)
        for v in node.values():
            _strip_schema_descriptions(v)
    elif isinstance(node, list):
        for item in node:
            _strip_schema_descriptions(item)


def compact_tool_schemas(
    schemas: list[dict],
    *,
    max_desc: int | None = None,
) -> list[dict]:
    if not config.TOOL_SCHEMA_COMPACT:
        return schemas
    cap = max_desc if max_desc is not None else config.TOOL_SCHEMA_MAX_DESC
    out: list[dict] = []
    for raw in schemas:
        s = copy.deepcopy(raw)
        fn = s.get("function")
        if not isinstance(fn, dict):
            out.append(s)
            continue
        desc = str(fn.get("description") or "").strip()
        if len(desc) > cap:
            cut = desc[: cap - 1]
            if " " in cut:
                cut = cut.rsplit(" ", 1)[0]
            fn["description"] = cut + "…"
        params = fn.get("parameters")
        if isinstance(params, dict):
            _strip_schema_descriptions(params)
        out.append(s)
    return out


def filter_schemas_for_workspace(
    schemas: list[dict],
    workspace: Path | None,
) -> list[dict]:
    if workspace is None:
        return schemas
    from evals.edit_repair.discover import is_magent_source_workspace

    if is_magent_source_workspace(workspace):
        return schemas
    return [
        s
        for s in schemas
        if s.get("function", {}).get("name") not in _MAINTAINER_ONLY_TOOLS
    ]


def sanitize_eval_output(text: str, *, workspace: Path | None = None) -> str:
    """Strip machine-specific paths from eval plumbing output for committed baselines."""
    if not text:
        return text
    s = text.replace("\\", "/")
    if workspace is not None:
        variants: list[str] = []
        for raw in (str(workspace), str(workspace.resolve())):
            v = raw.replace("\\", "/").rstrip("/")
            if v and v not in variants:
                variants.append(v)
        for ws in variants:
            s = s.replace(ws, "<workspace>")
            if "/" in ws:
                s = s.replace(ws + "/", "<workspace>/")
    s = re.sub(r"[A-Za-z]:[/][^\s:]+", "<path>", s)
    s = re.sub(r"/(?:Users|home)/[^\s:]+", "<path>", s)
    return s[:500]