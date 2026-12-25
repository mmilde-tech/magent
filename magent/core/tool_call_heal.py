# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Fix weak native tool_calls locally — avoids a full structured repair LLM call."""

from __future__ import annotations

import json
from types import SimpleNamespace
from typing import Any

from openai.types.chat import ChatCompletionMessage
from openai.types.chat.chat_completion_message_tool_call import (
    ChatCompletionMessageToolCall,
    Function,
)

from magent.core.context_manager import repair_tool_arguments
from magent.core.edit_string_normalize import denormalize_llm_tool_string
from magent.core.tool_args_required import missing_required_tool_args
from magent.core.tool_call_parse import _allowed_names, extract_tool_calls_from_text
from magent.core.turn_repair import parse_tool_arguments

# Canonical arg ← alternate keys models often emit
_ARG_ALIASES: dict[str, tuple[str, ...]] = {
    "path": ("file", "filepath", "file_path", "filename", "directory", "dir", "folder"),
    "old_path": ("from", "source", "old", "src"),
    "new_path": ("to", "dest", "destination", "target"),
    "source_path": ("from", "source", "src"),
    "destination_path": ("to", "dest", "destination", "target"),
    "query": ("pattern", "search", "q"),
    "command": ("cmd", "shell", "script"),
    "old_string": ("old", "find", "search_string", "needle"),
    "new_string": ("new", "replace", "replacement"),
    "patch": ("diff", "hunk"),
    "message": ("msg", "commit_message"),
    "name": ("skill", "skill_name"),
    "content": (
        "text",
        "body",
        "html",
        "file_content",
        "fileContent",
        "data",
        "code",
        "contents",
        "value",
    ),
}

# Safe defaults when the model omitted optional args (not a substitute for real paths on edits)
_TOOL_DEFAULTS: dict[str, dict[str, Any]] = {
    "list_directory": {"path": "."},
    "project_tree": {"path": "."},
    "run_tests": {"path": "."},
    "find_references": {"path": "."},
    "run_edit_evals": {"mode": "plumbing"},
    "search_in_files": {"path": "."},
    "git_diff": {},
    "git_log": {},
    "git_status": {},
    "list_skills": {},
    "run_web_smoke": {},
    "ensure_runtime_verify": {},
    "verify_runtime": {"page": "index.html", "steps": []},
}


_NAME_ALIASES = {
    "copy": "copy_file",
    "copy_files": "copy_file",
    "copyfile": "copy_file",
    "cp": "copy_file",
}


def _coerce_tool_name(raw: str, allowed: set[str]) -> str:
    name = (raw or "").strip()
    if name in allowed:
        return name
    low = name.lower()
    for n in allowed:
        if n.lower() == low:
            return n
    alias = _NAME_ALIASES.get(low)
    if alias and alias in allowed:
        return alias
    return name


def _schema_props(tool_schemas: list[dict[str, Any]] | None) -> dict[str, set[str]]:
    """Tool name → its declared argument names (only tools whose schema lists them)."""
    out: dict[str, set[str]] = {}
    for schema in tool_schemas or []:
        fn = schema.get("function") if isinstance(schema, dict) else None
        if not isinstance(fn, dict):
            continue
        props = (fn.get("parameters") or {}).get("properties")
        if isinstance(props, dict) and fn.get("name"):
            out[str(fn["name"])] = set(props)
    return out


def _external_tool(name: str) -> bool:
    """MCP tools name their own arguments: never rewrite them."""
    return name.startswith("mcp__")


def _apply_aliases(args: dict[str, Any], props: set[str] | None = None) -> dict[str, Any]:
    """Rename alternate keys to canonical ones.

    With the tool's declared ``props``: only rename to a key the tool has, and never move a
    key the tool already accepts (``edit_file`` old → old_string, not old_path).
    """
    out = dict(args)
    for canonical, aliases in _ARG_ALIASES.items():
        if _non_empty(out.get(canonical)):
            continue
        if props is not None:
            if canonical not in props:
                continue
            aliases = tuple(alt for alt in aliases if alt not in props)
        if canonical == "content":
            present = [alt for alt in aliases if _non_empty(out.get(alt))]
            if len(present) != 1:
                continue
            out[canonical] = out.pop(present[0])
            continue
        for alt in aliases:
            if _non_empty(out.get(alt)):
                out[canonical] = out.pop(alt)
                break
    return out


def _non_empty(val: Any) -> bool:
    if val is None:
        return False
    if isinstance(val, str):
        return bool(val.strip())
    return True


def _apply_defaults(name: str, args: dict[str, Any]) -> dict[str, Any]:
    defaults = _TOOL_DEFAULTS.get(name)
    if not defaults:
        return args
    out = dict(args)
    for key, val in defaults.items():
        if not _non_empty(out.get(key)):
            out[key] = val
    return out


def _parse_args_loose(raw: str) -> dict[str, Any]:
    fixed = repair_tool_arguments(raw or "{}")
    args, err = parse_tool_arguments(fixed)
    if not err:
        return args
    from magent.core.context_manager import _parse_tool_json

    parsed = _parse_tool_json(raw or "")
    if isinstance(parsed, dict):
        return parsed
    return {}


def _heal_one_call(
    name: str,
    raw_args: str,
    *,
    allowed: set[str],
    props_by_tool: dict[str, set[str]] | None = None,
) -> tuple[str, str, list[str]]:
    """Returns (tool_name, arguments_json, notes)."""
    notes: list[str] = []
    name = _coerce_tool_name(name, allowed)
    before = raw_args or "{}"
    args = _parse_args_loose(before)
    if not _external_tool(name):
        args = _apply_aliases(args, (props_by_tool or {}).get(name))
        args = _apply_defaults(name, args)
    if name == "update_plan":
        from magent.tools.skills_tools import normalize_update_plan_args

        action, plan_text = normalize_update_plan_args(args)
        args = {"action": action, "text": plan_text}
    # Patches and edit strings are un-escaped by their tools, which can compare with the file.
    if name in ("write_file", "replace_lines") and isinstance(args.get("content"), str):
        args["content"] = denormalize_llm_tool_string(args["content"])
    after = json.dumps(args, ensure_ascii=False)
    if after != before:
        notes.append(f"{name}: normalized arguments")
    missing = missing_required_tool_args(name, args)
    if missing:
        notes.append(f"{name}: still missing {', '.join(missing)}")
    return name, after, notes


def _entries_to_native_calls(
    entries: list[dict[str, Any]],
    template: Any,
) -> list[Any]:
    """Match harness SimpleNamespace or OpenAI tool call objects."""
    use_openai = isinstance(template, ChatCompletionMessageToolCall)
    if use_openai:
        from magent.core.tool_call_parse import _to_openai_tool_calls

        return _to_openai_tool_calls(entries)
    out: list[Any] = []
    for i, ent in enumerate(entries):
        call_id = getattr(template, "id", None) or f"call_heal_{i}"
        out.append(
            SimpleNamespace(
                id=call_id,
                type="function",
                function=SimpleNamespace(
                    name=ent["name"],
                    arguments=json.dumps(ent["arguments"], ensure_ascii=False),
                ),
            )
        )
    return out


def heal_message_tool_calls(
    message: ChatCompletionMessage | Any,
    tool_schemas: list[dict[str, Any]] | None,
    *,
    _depth: int = 0,
) -> tuple[Any, bool, list[str]]:
    """
    Repair native tool_calls in-process (JSON repair, aliases, safe defaults).
    If all calls are hollow but assistant text has parseable tool JSON, merge that in.
    """
    allowed = _allowed_names(tool_schemas)
    props_by_tool = _schema_props(tool_schemas)
    notes: list[str] = []
    healed = False
    tool_calls = getattr(message, "tool_calls", None) or []

    if tool_calls:
        for tc in tool_calls:
            fn = getattr(tc, "function", None)
            if fn is None:
                continue
            raw_name = getattr(fn, "name", "") or ""
            raw_args = getattr(fn, "arguments", "") or "{}"
            new_name, new_args, call_notes = _heal_one_call(
                raw_name, raw_args, allowed=allowed, props_by_tool=props_by_tool
            )
            notes.extend(call_notes)
            if new_name != raw_name:
                healed = True
                fn.name = new_name
            if new_args != raw_args:
                healed = True
                fn.arguments = new_args

    if tool_calls:
        all_hollow = all(
            missing_required_tool_args(
                getattr(getattr(tc, "function", None), "name", "") or "",
                _parse_args_loose(getattr(getattr(tc, "function", None), "arguments", "") or "{}"),
            )
            for tc in tool_calls
        )
        content = getattr(message, "content", "") or ""
        if all_hollow and content:
            entries = extract_tool_calls_from_text(content, allowed_names=allowed)
            if entries:
                healed = True
                notes.append("replaced empty tool_calls from assistant JSON text")
                message.tool_calls = _entries_to_native_calls(entries, tool_calls[0])
                if _depth < 1:
                    message, sub_healed, sub_notes = heal_message_tool_calls(
                        message, tool_schemas, _depth=_depth + 1
                    )
                    healed = healed or sub_healed
                    notes.extend(sub_notes)

    return message, healed, notes


def still_needs_structured_retry(message: Any) -> bool:
    tool_calls = getattr(message, "tool_calls", None) or []
    if not tool_calls:
        return False
    for tc in tool_calls:
        fn = getattr(tc, "function", None)
        name = getattr(fn, "name", "") or ""
        args, err = parse_tool_arguments(getattr(fn, "arguments", "") or "{}")
        if err:
            return True
        if missing_required_tool_args(name, args):
            return True
    return False