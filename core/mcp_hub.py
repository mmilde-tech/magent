# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""MCP hub: connect stdio servers, expose tools as mcp__server__tool."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any

import config
from core.mcp_config import (
    McpServerConfig,
    external_tool_name,
    load_mcp_servers,
    parse_external_tool_name,
    sanitize_mcp_part,
)
from core.mcp_stdio_client import McpStdioClient

_MAX_MCP_TOOLS = 32
_MCP_RESULT_MAX = 24_000


@dataclass
class McpToolBinding:
    external_name: str
    server: str
    tool_name: str
    description: str
    input_schema: dict[str, Any]
    auto_approve: bool = False


@dataclass
class McpHub:
    workspace: Path
    servers: list[McpServerConfig] = field(default_factory=list)
    load_note: str | None = None
    tools: list[McpToolBinding] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    _sessions: dict[str, McpStdioClient] = field(default_factory=dict, repr=False)

    def load_config(self) -> None:
        """Read mcp.json only — does not spawn stdio servers."""
        self.close()
        self.servers, self.load_note = load_mcp_servers(self.workspace)
        self.tools = []
        self.errors = []

    def _connect_servers(self) -> None:
        """Spawn MCP stdio servers (first real tool call or mcp_status)."""
        if self._sessions:
            return
        if not self.servers:
            self.load_config()
        if not self.servers:
            return
        for srv in self.servers:
            try:
                session = McpStdioClient(
                    command=srv.command,
                    args=srv.args,
                    env=srv.env,
                    cwd=srv.cwd or None,
                    timeout_sec=srv.timeout_sec,
                )
                remote_tools = session.list_tools()
                self._sessions[srv.name] = session
                auto_set = {sanitize_mcp_part(t) for t in srv.auto_approve}
                for rt in remote_tools[: _MAX_MCP_TOOLS - len(self.tools)]:
                    tname = str(rt.get("name", "") or "").strip()
                    if not tname:
                        continue
                    ext = external_tool_name(srv.name, tname)
                    schema = rt.get("inputSchema") or rt.get("input_schema") or {}
                    if not isinstance(schema, dict):
                        schema = {"type": "object", "properties": {}}
                    desc = str(rt.get("description") or f"MCP tool {tname} on {srv.name}")
                    approve = (
                        tname in srv.auto_approve
                        or sanitize_mcp_part(tname) in auto_set
                    )
                    self.tools.append(
                        McpToolBinding(
                            external_name=ext,
                            server=srv.name,
                            tool_name=tname,
                            description=desc[:800],
                            input_schema=schema,
                            auto_approve=approve,
                        )
                    )
            except Exception as exc:
                self.errors.append(f"{srv.name}: {exc}")
                sess = self._sessions.pop(srv.name, None)
                if sess:
                    sess.close()
        self.tools = self.tools[:_MAX_MCP_TOOLS]

    def refresh(self) -> None:
        """Reload config and reconnect (mcp_status / explicit refresh)."""
        self.load_config()
        self._connect_servers()

    def close(self) -> None:
        for sess in self._sessions.values():
            try:
                sess.close()
            except OSError:
                pass
        self._sessions.clear()

    def binding_for(self, external_name: str) -> McpToolBinding | None:
        for t in self.tools:
            if t.external_name == external_name:
                return t
        return None

    def call_external(self, external_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        self._connect_servers()
        parsed = parse_external_tool_name(external_name)
        if not parsed:
            return {"success": False, "error": f"Invalid MCP tool name: {external_name}"}
        _, server, _ = parsed
        bind = self.binding_for(external_name)
        if not bind:
            return {"success": False, "error": f"MCP tool not registered: {external_name}"}
        session = self._sessions.get(server)
        if not session:
            return {"success": False, "error": f"MCP server not connected: {server}"}
        try:
            raw = session.call_tool(bind.tool_name, arguments)
        except Exception as exc:
            return {"success": False, "error": f"MCP call failed: {exc}"}
        text = _mcp_result_to_text(raw)
        if len(text) > _MCP_RESULT_MAX:
            text = text[: _MCP_RESULT_MAX - 40] + "\n… (truncated)"
        return {
            "success": not bool(raw.get("isError")),
            "server": server,
            "tool": bind.tool_name,
            "content": text,
            "raw": raw,
        }


def _mcp_result_to_text(raw: dict[str, Any]) -> str:
    content = raw.get("content")
    if isinstance(content, list):
        parts: list[str] = []
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text":
                parts.append(str(block.get("text", "")))
            else:
                parts.append(json.dumps(block, ensure_ascii=False)[:2000])
        return "\n".join(parts) if parts else json.dumps(raw, ensure_ascii=False)[:8000]
    return json.dumps(raw, ensure_ascii=False)[:8000]


def _openai_schema_from_binding(bind: McpToolBinding) -> dict[str, Any]:
    schema = bind.input_schema
    if schema.get("type") != "object":
        schema = {"type": "object", "properties": schema.get("properties", {})}
    props = schema.get("properties")
    if not isinstance(props, dict):
        props = {}
    parameters = {
        "type": "object",
        "properties": props,
        "required": schema.get("required") if isinstance(schema.get("required"), list) else [],
    }
    return {
        "type": "function",
        "function": {
            "name": bind.external_name,
            "description": f"[MCP:{bind.server}] {bind.description}"[:1000],
            "parameters": parameters,
        },
    }


def mcp_tool_schemas_for_workspace(workspace: Path) -> list[dict[str, Any]]:
    if not config.MCP_ENABLED:
        return []
    hub = get_mcp_hub(workspace)
    schemas = [_openai_schema_from_binding(t) for t in hub.tools]
    if config.MCP_STATUS_TOOL:
        schemas.append(
            {
                "type": "function",
                "function": {
                    "name": "mcp_status",
                    "description": (
                        "List configured MCP servers, connection errors, and tool counts. "
                        "Use before calling mcp__* tools."
                    ),
                    "parameters": {"type": "object", "properties": {}, "required": []},
                },
            }
        )
    return schemas


def get_mcp_hub(workspace: Path) -> McpHub:
    if not config.MCP_ENABLED:
        return McpHub(workspace=workspace.resolve())
    hub = _cached_mcp_hub(str(workspace.resolve()))
    return hub


@lru_cache(maxsize=8)
def _cached_mcp_hub(workspace_key: str) -> McpHub:
    ws = Path(workspace_key)
    hub = McpHub(workspace=ws)
    hub.load_config()
    return hub


def invalidate_mcp_hub_cache() -> None:
    _cached_mcp_hub.cache_clear()


def mcp_tool_auto_approved(workspace: Path, external_name: str) -> bool:
    if not config.MCP_ENABLED:
        return False
    if not config.MCP_CONFIRM:
        return True
    if external_name == "mcp_status":
        return True
    bind = get_mcp_hub(workspace).binding_for(external_name)
    if bind and bind.auto_approve:
        return True
    if config.MCP_AUTO_APPROVE_ALL:
        return True
    return False


def tool_mcp_status(workspace: Path) -> dict[str, Any]:
    if not config.MCP_ENABLED:
        return {"success": False, "error": "MCP disabled (MAGENT_MCP=0)."}
    invalidate_mcp_hub_cache()
    hub = get_mcp_hub(workspace)
    hub.refresh()
    return {
        "success": True,
        "load_note": hub.load_note,
        "servers": [
            {
                "name": s.name,
                "command": s.command,
                "tools": len([t for t in hub.tools if t.server == s.name]),
                "auto_approve": s.auto_approve,
            }
            for s in hub.servers
        ],
        "tool_count": len(hub.tools),
        "tools": [t.external_name for t in hub.tools[:40]],
        "errors": hub.errors,
    }