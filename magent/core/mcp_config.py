# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""MCP server definitions: user + project config files, approval, and edits.

Files (``mcpServers`` JSON, same shape as Cursor / Claude Code):

- user:    ``<magent>/.local-agent/mcp_servers.json`` — every workspace
- project: ``<workspace>/.local-agent/mcp.json``, ``mcp.json``, ``.mcp.json``, ``.cursor/mcp.json``

A project file can come from a cloned repository and starts programs, so a project server
only runs after the user approved that exact definition (see ``trust_server``).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from magent import config

_SAFE = re.compile(r"[^a-zA-Z0-9]+")
_VAR = re.compile(r"\$\{([^}]+)\}")
_LOCK = threading.RLock()

SCOPE_USER = "user"
SCOPE_PROJECT = "project"
# Flags that do not change what runs — switching them keeps an approval valid.
_TRUST_NEUTRAL_KEYS = frozenset({"disabled", "enabled", "disabledTools", "disabled_tools"})
_HTTP_TYPES = frozenset({"http", "streamable-http", "streamable_http", "streamablehttp"})


class McpConfigError(ValueError):
    """User-facing configuration problem."""


def sanitize_mcp_part(name: str) -> str:
    s = _SAFE.sub("_", (name or "").strip()).strip("_").lower()
    return s or "server"


@dataclass
class McpServerConfig:
    name: str
    command: str = ""
    args: list[str] = field(default_factory=list)
    env: dict[str, str] = field(default_factory=dict)
    cwd: str | None = None
    disabled: bool = False
    auto_approve: list[str] = field(default_factory=list)
    timeout_sec: int = 60
    label: str = ""
    # "stdio", "http" (streamable), "sse" (legacy), "auto" (url without type: http, then sse)
    transport: str = "stdio"
    url: str = ""
    headers: dict[str, str] = field(default_factory=dict)
    oauth: dict[str, Any] = field(default_factory=dict)
    disabled_tools: list[str] = field(default_factory=list)
    scope: str = SCOPE_PROJECT
    source: Path | None = None
    editable: bool = True
    trusted: bool = True
    raw: dict[str, Any] = field(default_factory=dict)

    @property
    def is_remote(self) -> bool:
        return self.transport != "stdio"

    @property
    def target(self) -> str:
        """Command line or URL for display (never env / headers, which may hold secrets)."""
        return self.url if self.is_remote else " ".join([self.command, *self.args])

    def connection_key(self) -> str:
        """Changes when the server must be restarted (not for tool flags)."""
        return json.dumps(
            [
                self.transport, self.command, self.args, self.env, self.cwd,
                self.url, self.headers, self.oauth, self.timeout_sec,
            ],
            sort_keys=True,
        )


# --- Files -----------------------------------------------------------------


def user_config_path() -> Path:
    return config.AGENT_STATE_DIR / "mcp_servers.json"


def project_config_path(workspace: Path) -> Path:
    return workspace.resolve() / ".local-agent" / "mcp.json"


def mcp_config_paths(workspace: Path) -> list[Path]:
    """Project files, highest precedence first."""
    ws = workspace.resolve()
    return [
        project_config_path(ws),
        ws / "mcp.json",
        ws / ".mcp.json",
        ws / ".cursor" / "mcp.json",
    ]


def read_json_object(path: Path) -> dict[str, Any]:
    """Parsed file, ``{}`` when missing; McpConfigError when broken."""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as exc:
        raise McpConfigError(f"MCP config unreadable ({path.name}): {exc}") from exc
    if not isinstance(data, dict):
        raise McpConfigError(f"MCP config invalid: root must be an object ({path.name})")
    return data


def write_private_json(path: Path, data: dict[str, Any]) -> None:
    """Atomic write; owner-only on POSIX (files may contain tokens)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(json.dumps(data, indent=2, ensure_ascii=False) + "\n")
    os.replace(tmp, path)


def _servers_section(data: dict[str, Any], path: Path) -> dict[str, Any]:
    key = "mcpServers" if "mcpServers" in data or "servers" not in data else "servers"
    section = data.setdefault(key, {})
    if not isinstance(section, dict):
        raise McpConfigError(f"MCP config invalid: {key} must be an object ({path.name})")
    return section


# --- Parsing ---------------------------------------------------------------


def _str_map(raw: Any) -> dict[str, str]:
    return {str(k): str(v) for k, v in raw.items()} if isinstance(raw, dict) else {}


def _str_list(raw: Any) -> list[str]:
    return [str(x) for x in raw] if isinstance(raw, list) else []


def parse_server_spec(name: str, spec: Any) -> McpServerConfig:
    if not isinstance(spec, dict):
        raise McpConfigError(f"{name}: definition must be an object")
    command = spec.get("command") or ""
    args = _str_list(spec.get("args"))
    if isinstance(command, list):  # OpenCode style: ["npx", "-y", "pkg"]
        command, args = (command[0] if command else ""), _str_list(command[1:]) + args
    command = str(command).strip()
    url = str(spec.get("url") or "").strip()
    kind = str(spec.get("type") or spec.get("transport") or "").strip().lower()
    if url:
        transport = "sse" if kind == "sse" else "http" if kind in _HTTP_TYPES else "auto"
        if not url.startswith("${") and urlsplit(url).scheme not in ("http", "https"):
            raise McpConfigError(f"{name}: url must start with http:// or https://")
    elif command:
        transport = "stdio"
    else:
        raise McpConfigError(f"{name}: needs a command (local) or a url (remote)")
    try:
        timeout = int(spec.get("timeoutSec") or spec.get("timeout_sec") or 60)
    except (TypeError, ValueError):
        timeout = 60
    oauth = spec.get("oauth")
    return McpServerConfig(
        name=sanitize_mcp_part(name),
        label=str(name),
        command=command,
        args=args,
        env=_str_map(spec.get("env") or spec.get("environment")),
        cwd=str(spec.get("cwd") or "").strip() or None,
        disabled=spec.get("disabled") is True or spec.get("enabled") is False,
        auto_approve=_str_list(spec.get("autoApprove") or spec.get("auto_approve")),
        disabled_tools=_str_list(spec.get("disabledTools") or spec.get("disabled_tools")),
        timeout_sec=max(10, min(timeout, 300)),
        transport=transport,
        url=url,
        headers=_str_map(spec.get("headers")),
        oauth=oauth if isinstance(oauth, dict) else {},
        raw=spec,
    )


def load_all_servers(workspace: Path) -> tuple[list[McpServerConfig], list[str]]:
    """Every defined server (including disabled / unapproved) and config problems.

    The first definition of a name wins: project files, then the user file.
    """
    ws = workspace.resolve()
    project_paths = mcp_config_paths(ws)
    # .mcp.json / .cursor/mcp.json belong to other tools and are usually shared in git.
    editable = {*project_paths[:2], user_config_path()}
    trust = _trusted_fingerprints(ws)
    out: dict[str, McpServerConfig] = {}
    problems: list[str] = []
    for path in [*project_paths, user_config_path()]:
        try:
            data = read_json_object(path)
            section = _servers_section(data, path) if data else {}
        except McpConfigError as exc:
            problems.append(str(exc))
            continue
        for name, spec in section.items():
            try:
                cfg = parse_server_spec(name, spec)
            except McpConfigError as exc:
                problems.append(str(exc))
                continue
            if cfg.name in out:
                continue
            cfg.scope = SCOPE_PROJECT if path in project_paths else SCOPE_USER
            cfg.source = path
            cfg.editable = path in editable
            cfg.trusted = (
                cfg.scope == SCOPE_USER or trust.get(cfg.name) == spec_fingerprint(spec)
            )
            out[cfg.name] = cfg
    return list(out.values()), problems


def load_mcp_servers(workspace: Path) -> tuple[list[McpServerConfig], str | None]:
    """Servers that may run now (enabled and approved) and an optional problem note."""
    servers, problems = load_all_servers(workspace)
    runnable = [s for s in servers if not s.disabled and s.trusted]
    return runnable, "; ".join(problems) or None


# --- Variable expansion ----------------------------------------------------


def expand_vars(value: str, workspace: Path) -> str:
    """``${VAR}``, ``${env:VAR}``, ``${VAR:-default}``, ``${workspaceFolder}``."""

    def _sub(m: re.Match[str]) -> str:
        key, sep, default = m.group(1).partition(":-")
        key = key.strip().removeprefix("env:")
        if key == "workspaceFolder":
            return str(workspace)
        if key == "userHome":
            return str(Path.home())
        found = os.environ.get(key)
        if found:
            return found
        if sep:
            return default
        raise McpConfigError(f"Environment variable {key} is not set")

    return _VAR.sub(_sub, value)


# --- Approval of project servers -------------------------------------------


def _trust_path() -> Path:
    return config.AGENT_STATE_DIR / "mcp_trust.json"


def _workspace_key(workspace: Path) -> str:
    return os.path.normcase(str(workspace.resolve()))


def spec_fingerprint(spec: dict[str, Any]) -> str:
    relevant = {k: v for k, v in spec.items() if k not in _TRUST_NEUTRAL_KEYS}
    return hashlib.sha256(json.dumps(relevant, sort_keys=True).encode("utf-8")).hexdigest()


def _trusted_fingerprints(workspace: Path) -> dict[str, str]:
    try:
        entry = read_json_object(_trust_path()).get(_workspace_key(workspace))
    except McpConfigError:
        return {}
    return entry if isinstance(entry, dict) else {}


def _set_trust(workspace: Path, name: str, fingerprint: str | None) -> None:
    with _LOCK:
        try:
            data = read_json_object(_trust_path())
        except McpConfigError:
            data = {}
        key = _workspace_key(workspace)
        entry = dict(data[key]) if isinstance(data.get(key), dict) else {}
        if fingerprint:
            entry[name] = fingerprint
        else:
            entry.pop(name, None)
        data[key] = entry
        write_private_json(_trust_path(), data)


# --- Edits -----------------------------------------------------------------


def find_server(workspace: Path, name: str) -> McpServerConfig:
    slug = sanitize_mcp_part(name)
    for srv in load_all_servers(workspace)[0]:
        if srv.name == slug:
            return srv
    raise McpConfigError(f"No MCP server named {name!r}")


def _editable_source(srv: McpServerConfig) -> Path:
    if not srv.editable or srv.source is None:
        where = srv.source.name if srv.source else "another file"
        raise McpConfigError(
            f"{srv.label} is defined in {where} (shared with another tool) — edit that file directly."
        )
    return srv.source


def _edit_spec(workspace: Path, srv: McpServerConfig, changes: dict[str, Any]) -> None:
    """Set keys on a stored definition (None removes) and keep a project approval valid."""
    path = _editable_source(srv)
    with _LOCK:
        data = read_json_object(path)
        spec = _servers_section(data, path).get(srv.label)
        if not isinstance(spec, dict) or spec_fingerprint(spec) != spec_fingerprint(srv.raw):
            raise McpConfigError(f"{srv.label} changed on disk — try again")
        for key, value in changes.items():
            if value is None:
                spec.pop(key, None)
            else:
                spec[key] = value
        write_private_json(path, data)
        if srv.scope == SCOPE_PROJECT and srv.trusted:
            _set_trust(workspace, srv.name, spec_fingerprint(spec))


def save_server(
    workspace: Path,
    name: str,
    spec: dict[str, Any],
    *,
    scope: str = SCOPE_USER,
    replace: str | None = None,
) -> McpServerConfig:
    """Add a server, or replace ``replace`` (which may rename it or move its scope)."""
    label = (name or "").strip()
    if not _SAFE.sub("", label):
        raise McpConfigError("Server name needs at least one letter or digit")
    if scope not in (SCOPE_USER, SCOPE_PROJECT):
        raise McpConfigError("Scope must be user or project")
    new = parse_server_spec(label, spec)
    with _LOCK:
        old = find_server(workspace, replace) if replace else None
        if old:
            _editable_source(old)
        for srv in load_all_servers(workspace)[0]:
            if srv.name == new.name and (old is None or srv.name != old.name):
                raise McpConfigError(f"An MCP server named {srv.label!r} already exists")
        path = user_config_path() if scope == SCOPE_USER else project_config_path(workspace)
        if old and old.scope == scope and old.source:
            path = old.source
        data = read_json_object(path)
        section = _servers_section(data, path)
        if old and old.source == path:
            # Rebuild in place so a rename keeps its position.
            items = [(label, spec) if k == old.label else (k, v) for k, v in section.items()]
            section.clear()
            section.update(items)
        else:
            section[label] = spec
        write_private_json(path, data)
        if old and old.source != path:
            remove_server(workspace, old)
        elif old and old.name != new.name:
            _set_trust(workspace, old.name, None)
        if scope == SCOPE_PROJECT:
            _set_trust(workspace, new.name, spec_fingerprint(spec))  # the user just wrote it
    return find_server(workspace, label)


def remove_server(workspace: Path, name: str | McpServerConfig) -> None:
    with _LOCK:
        srv = find_server(workspace, name) if isinstance(name, str) else name
        path = _editable_source(srv)
        data = read_json_object(path)
        _servers_section(data, path).pop(srv.label, None)
        write_private_json(path, data)
        if srv.scope == SCOPE_PROJECT:
            _set_trust(workspace, srv.name, None)


def set_server_enabled(workspace: Path, name: str, enabled: bool) -> None:
    """Switch a server on or off. Enabling a project server is the user's approval of it."""
    srv = find_server(workspace, name)
    if srv.editable or (enabled and srv.disabled):
        if srv.disabled == enabled:
            _edit_spec(workspace, srv, {"disabled": None if enabled else True, "enabled": None})
        if enabled and srv.scope == SCOPE_PROJECT:
            _set_trust(workspace, srv.name, spec_fingerprint(srv.raw))
        return
    # Never rewrite another tool's shared file: there, approval is the on/off switch.
    _set_trust(workspace, srv.name, spec_fingerprint(srv.raw) if enabled else None)


def set_tool_flag(workspace: Path, name: str, tool: str, flag: str, on: bool) -> None:
    """``flag``: ``enabled`` (offered to the model) or ``auto_approve`` (no confirm)."""
    srv = find_server(workspace, name)
    if flag == "enabled":
        key, alias, current, listed = "disabledTools", "disabled_tools", srv.disabled_tools, not on
    elif flag == "auto_approve":
        key, alias, current, listed = "autoApprove", "auto_approve", srv.auto_approve, on
    else:
        raise McpConfigError(f"Unknown tool flag: {flag}")
    slug = sanitize_mcp_part(tool)
    values = [t for t in current if sanitize_mcp_part(t) != slug]
    if listed:
        values.append(tool)
    _edit_spec(workspace, srv, {alias: None, key: values or None})


def external_tool_name(server: str, tool: str) -> str:
    return f"mcp__{sanitize_mcp_part(server)}__{sanitize_mcp_part(tool)}"
