# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Run opencode-figma plugin tools via bridge/figma_invoke.mjs (local CDP)."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any

from magent.core.figma_config import (
    figma_bridge_script,
    figma_install_issue,
    figma_root,
    figma_tools_enabled,
    find_node_executable,
)

MAX_OUTPUT_CHARS = 24_000

_TOOL_TIMEOUT: dict[str, int] = {
    "figma_connect": 200,
    "figma_render": 300,
    "figma_build": 240,
    "figma_recipe": 240,
    "figma_eval": 180,
}
_DEFAULT_TIMEOUT = 180


def _timeout_for(tool_name: str) -> int:
    return _TOOL_TIMEOUT.get(tool_name, _DEFAULT_TIMEOUT)


def invoke_figma_tool(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    if not figma_tools_enabled():
        return {
            "success": False,
            "error": (
                "Figma tools disabled. Set MAGENT_FIGMA_ROOT to your opencode-figma folder "
                "(path to your opencode-figma clone). MAGENT_FIGMA_TOOLS=0 to disable."
            ),
        }
    issue = figma_install_issue()
    if issue:
        return {"success": False, "error": issue}

    node = find_node_executable()
    bridge = figma_bridge_script()
    root = figma_root()
    assert node and bridge.is_file() and root

    fd, args_path = tempfile.mkstemp(prefix="magent-figma-", suffix=".json")
    os.close(fd)
    try:
        Path(args_path).write_text(json.dumps(args), encoding="utf-8")
        env = os.environ.copy()
        env["MAGENT_FIGMA_ROOT"] = str(root)
        proc = subprocess.run(
            [node, str(bridge), "invoke", tool_name, args_path],
            capture_output=True,
            text=True,
            timeout=_timeout_for(tool_name),
            env=env,
            cwd=str(root),
        )
    except subprocess.TimeoutExpired:
        return {
            "success": False,
            "error": f"{tool_name} timed out after {_timeout_for(tool_name)}s.",
        }
    finally:
        try:
            Path(args_path).unlink(missing_ok=True)
        except OSError:
            pass

    raw = (proc.stdout or "").strip()
    if not raw:
        err = (proc.stderr or "").strip() or f"exit {proc.returncode}"
        return {"success": False, "error": f"Figma bridge produced no output: {err}"}

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return {
            "success": False,
            "error": f"Invalid bridge JSON: {raw[:500]}",
            "stderr": (proc.stderr or "")[:2000],
        }

    if not payload.get("success"):
        return {
            "success": False,
            "error": payload.get("error") or "Figma tool failed.",
        }

    out = str(payload.get("output") or "")
    truncated = False
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS] + "\n… (truncated)"
        truncated = True

    result: dict[str, Any] = {"success": True, "output": out}
    if truncated:
        result["truncated"] = True
    return result


def tool_figma_dispatch(tool_name: str, args: dict[str, Any]) -> dict[str, Any]:
    from magent.core.figma_tool_schemas import FIGMA_TOOL_NAMES

    if tool_name not in FIGMA_TOOL_NAMES:
        return {"success": False, "error": f"Unknown Figma tool: {tool_name}"}
    return invoke_figma_tool(tool_name, args)