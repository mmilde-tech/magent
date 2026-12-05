# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""Load workspace MCP server definitions (Cline-compatible shape)."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path

_SAFE = re.compile(r"[^a-zA-Z0-9]+")


def sanitize_mcp_part(name: str) -> str:
    s = _SAFE.sub("_", (name or "").strip()).strip("_").lower()
    return s or "server"


@dataclass
class McpServerConfig:
    name: str
    command: str
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    disabled: bool = False
    auto_approve: list[str] = field(default_factory=list)
    timeout_sec: int = 60


def mcp_config_paths(workspace: Path) -> list[Path]:
    ws = workspace.resolve()
    return [
        ws / ".local-agent" / "mcp.json",
        ws / "mcp.json",
    ]


def load_mcp_servers(workspace: Path) -> tuple[list[McpServerConfig], str | None]:
    """Return enabled server configs and optional load note."""
    raw_path: Path | None = None
    data: dict | None = None
    for p in mcp_config_paths(workspace):
        if p.is_file():
            raw_path = p
            try:
                data = json.loads(p.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                return [], f"MCP config unreadable ({p.name}): {exc}"
            break
    if not data:
        return [], None
    servers_raw = data.get("mcpServers") or data.get("servers") or {}
    if not isinstance(servers_raw, dict):
        return [], f"MCP config invalid: mcpServers must be an object ({raw_path})"
    out: list[McpServerConfig] = []
    for name, spec in servers_raw.items():
        if not isinstance(spec, dict):
            continue
        if spec.get("disabled") is True:
            continue
        cmd = str(spec.get("command", "") or "").strip()
        if not cmd:
            continue
        args = spec.get("args") or []
        if not isinstance(args, list):
            args = []
        env = spec.get("env") or {}
        if not isinstance(env, dict):
            env = {}
        env_s = {str(k): str(v) for k, v in env.items()}
        auto = spec.get("autoApprove") or spec.get("auto_approve") or []
        if not isinstance(auto, list):
            auto = []
        timeout = int(spec.get("timeoutSec") or spec.get("timeout_sec") or 60)
        timeout = max(10, min(timeout, 300))
        cwd = spec.get("cwd")
        cwd_s = str(cwd).strip() if cwd else None
        out.append(
            McpServerConfig(
                name=sanitize_mcp_part(name),
                command=cmd,
                args=[str(a) for a in args],
                env=env_s,
                cwd=cwd_s,
                auto_approve=[str(t) for t in auto],
                timeout_sec=timeout,
            )
        )
    note = None
    if raw_path is not None:
        try:
            rel = raw_path.resolve().relative_to(workspace.resolve())
            note = f"Loaded MCP config from {rel.as_posix()}"
        except ValueError:
            note = f"Loaded MCP config from {raw_path.name}"
    return out, note


def external_tool_name(server: str, tool: str) -> str:
    return f"mcp__{sanitize_mcp_part(server)}__{sanitize_mcp_part(tool)}"


def parse_external_tool_name(full: str) -> tuple[str, str, str] | None:
    if not full.startswith("mcp__"):
        return None
    parts = full.split("__")
    if len(parts) < 3:
        return None
    server = parts[1]
    tool = "__".join(parts[2:])
    return full, server, tool