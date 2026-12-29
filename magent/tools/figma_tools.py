# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Run opencode-figma plugin tools via bridge/figma_invoke.mjs (local CDP)."""

from __future__ import annotations

import json
import os
import re
import subprocess
import tempfile
import time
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


_SETUP_TOOLS = frozenset({"figma_connect", "figma_preflight", "figma_daemon", "figma_context"})
# Connection / install trouble, as opposed to a bad tool argument the model can fix itself.
_SETUP_ERROR = re.compile(
    r"(?i)\bcdp\b|debug(ging)?\s+port|not\s+connected|could\s+not\s+(connect|find\s+figma)|daemon|"
    r"figma\s+desktop|design\s+(file|tab)|timed\s+out|bridge|ECONNREFUSED|is\s+not\s+defined|"
    r"cannot\s+find\s+module|SyntaxError|ERR_MODULE_NOT_FOUND"
)
SETUP_FAILURE_HINT = (
    "This is a Figma connection or setup problem, not a bug in the user's project. Do not read, debug "
    "or edit the opencode-figma source. Retry figma_connect once; if it fails again, stop and tell the "
    "user the exact error and what to check: Figma Desktop running with a design file open (not only "
    "the home screen); a just-restarted Figma may need a few seconds before figma_connect works."
)


def _failure(tool_name: str, error: str, **extra: Any) -> dict[str, Any]:
    result: dict[str, Any] = {"success": False, "error": error, **extra}
    if tool_name in _SETUP_TOOLS or _SETUP_ERROR.search(error):
        result["hint"] = SETUP_FAILURE_HINT
    return result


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
            # Node writes UTF-8; the Windows default code page would garble "—", "✔" and non-Latin names.
            encoding="utf-8",
            errors="replace",
            timeout=_timeout_for(tool_name),
            env=env,
            cwd=str(root),
        )
    except subprocess.TimeoutExpired:
        return _failure(tool_name, f"{tool_name} timed out after {_timeout_for(tool_name)}s.")
    finally:
        try:
            Path(args_path).unlink(missing_ok=True)
        except OSError:
            pass

    raw = (proc.stdout or "").strip()
    if not raw:
        err = (proc.stderr or "").strip() or f"exit {proc.returncode}"
        return _failure(tool_name, f"Figma bridge produced no output: {err}")

    try:
        payload = json.loads(raw)
    except json.JSONDecodeError:
        return _failure(
            tool_name, f"Invalid bridge JSON: {raw[:500]}", stderr=(proc.stderr or "")[:2000]
        )

    if not payload.get("success"):
        return _failure(tool_name, str(payload.get("error") or "Figma tool failed."))

    out = str(payload.get("output") or "")
    truncated = False
    if len(out) > MAX_OUTPUT_CHARS:
        out = out[:MAX_OUTPUT_CHARS] + "\n… (truncated)"
        truncated = True

    result: dict[str, Any] = {"success": True, "output": out}
    if truncated:
        result["truncated"] = True
    return result


_last_use: dict[str, float] = {}


def note_figma_use(workspace: Path | None) -> None:
    if workspace is not None:
        _last_use[str(Path(workspace).resolve())] = time.monotonic()


def figma_used_recently(workspace: Path | None, within_sec: float = 1800.0) -> bool:
    """A figma_* tool ran in this workspace lately: a follow-up ("make it bigger") is still Figma work."""
    if workspace is None:
        return False
    at = _last_use.get(str(Path(workspace).resolve()))
    return at is not None and time.monotonic() - at < within_sec


def tool_figma_dispatch(tool_name: str, args: dict[str, Any], workspace: Path | None = None) -> dict[str, Any]:
    from magent.core.figma_catalog import all_tool_names, tool_info

    if tool_name == "figma_tool_info":
        return tool_info(str(args.get("name") or ""))
    if tool_name == "figma_call":
        target = str(args.get("name") or "").strip()
        inner = args.get("args")
        if isinstance(inner, str):
            try:
                inner = json.loads(inner) if inner.strip() else {}
            except json.JSONDecodeError:
                return {"success": False, "error": "figma_call: args must be a JSON object."}
        if target in ("figma_call", "figma_tool_info") or not target.startswith("figma_"):
            return {"success": False, "error": "figma_call: name must be a Figma plugin tool (figma_tool_info lists them)."}
        return tool_figma_dispatch(target, inner if isinstance(inner, dict) else {}, workspace)
    known = all_tool_names()
    if not known:
        return invoke_figma_tool(tool_name, args)  # off: its own error says how to turn it on
    if tool_name not in known:
        return {
            "success": False,
            "error": f"Unknown Figma tool: {tool_name}. figma_tool_info lists the plugin's tools.",
        }
    result = invoke_figma_tool(tool_name, args)
    note_figma_use(workspace)
    return result