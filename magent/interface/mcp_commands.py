# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""/mcp — manage MCP servers from the prompt."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from magent import config
from magent.core.mcp_config import (
    SCOPE_PROJECT,
    SCOPE_USER,
    McpConfigError,
    remove_server,
    save_server,
    set_server_enabled,
    set_tool_flag,
)
from magent.core.mcp_hub import McpHub, get_mcp_hub

_USAGE = (
    "/mcp — list servers and status",
    "/mcp add <name> <url> [--header \"Key: value\"] — remote server",
    "/mcp add <name> [--env KEY=value] -- <command> [args…] — local server",
    "/mcp add-json <name> {\"command\": …} — paste a definition",
    "    add options: --project (this workspace only), --transport http|sse",
    "/mcp tools <name> — list tools",
    "/mcp enable|disable <name> [tool] — server or one tool (enable also approves a project server)",
    "/mcp approve|unapprove <name> <tool> — run the tool without asking",
    "/mcp login|logout <name> — browser sign-in for remote servers",
    "/mcp reconnect <name> · /mcp remove <name>",
)

_STATUS_TEXT = {
    "connected": "connected",
    "connecting": "connecting…",
    "idle": "not started",
    "disabled": "off",
    "needs_approval": "needs approval — from a project file; review it, then /mcp enable {name}",
    "needs_auth": "needs sign-in — /mcp login {name}",
    "authorizing": "waiting for browser sign-in",
    "error": "error",
}


def _unquote(word: str) -> str:
    # On Windows the command splitter keeps quotes so paths survive.
    if len(word) >= 2 and word[0] == word[-1] and word[0] in "\"'":
        return word[1:-1]
    return word


def parse_add_args(args: list[str]) -> tuple[str, dict[str, Any], str]:
    """``<name> [options] (<url> | -- <command> [args…])`` → (name, definition, scope)."""
    words = [_unquote(a) for a in args]
    command: list[str] = []
    if "--" in words:
        cut = words.index("--")
        words, command = words[:cut], words[cut + 1 :]
    scope = SCOPE_USER
    env: dict[str, str] = {}
    headers: dict[str, str] = {}
    transport = ""
    plain: list[str] = []
    it = iter(words)
    for word in it:
        if word == "--project":
            scope = SCOPE_PROJECT
        elif word in ("--env", "-e", "--header", "-H", "--transport", "-t"):
            value = next(it, "")
            if word in ("--transport", "-t"):
                transport = value.lower()
                if transport not in ("http", "sse"):
                    raise McpConfigError("--transport must be http or sse")
                continue
            is_env = word in ("--env", "-e")
            key, sep, val = value.partition("=" if is_env else ":")
            if not sep or not key.strip():
                raise McpConfigError("Use --env KEY=value" if is_env else 'Use --header "Key: value"')
            (env if is_env else headers)[key.strip()] = val if is_env else val.strip()
        elif word.startswith("-"):
            raise McpConfigError(f"Unknown option {word} (put the server command after --)")
        else:
            plain.append(word)
    if not plain:
        raise McpConfigError("Usage: /mcp add <name> <url>  or  /mcp add <name> -- <command>")
    name, rest = plain[0], plain[1:]
    if command and not rest:
        spec: dict[str, Any] = {"command": command[0], "args": command[1:]}
        if headers or transport:
            raise McpConfigError("--header and --transport are for remote servers")
        if env:
            spec["env"] = env
    elif len(rest) == 1 and not command and rest[0].startswith(("http://", "https://")):
        if env:
            raise McpConfigError("--env is for local servers")
        spec = {"url": rest[0]}
        if transport:
            spec["type"] = transport
        if headers:
            spec["headers"] = headers
    else:
        raise McpConfigError("Give either a http(s) URL, or -- followed by the server command")
    return name, spec, scope


def _show_server(ui: Any, s: dict[str, Any]) -> None:
    state = _STATUS_TEXT.get(s["status"], s["status"]).format(name=s["name"])
    if s["status"] == "connected":
        state += f" · {len(s['tools'])} tools"
    ui.status(f"  {s['label']} [{s['scope']}] — {state}")
    ui.status(f"      {s['target'][:160]}")
    if s["error"] and s["status"] in ("error", "needs_auth"):
        ui.error(f"{s['label']}: {s['error'][:400]}")
    if s["auth_url"]:
        ui.status(f"      Open in your browser: {s['auth_url']}")


def _report(ui: Any, hub: McpHub, name: str) -> None:
    _show_server(ui, next(s for s in hub.snapshot()["servers"] if s["name"] == name))


def _list(ui: Any, hub: McpHub) -> None:
    hub.ensure_ready(wait=config.MCP_STARTUP_WAIT_SEC)
    snap = hub.snapshot()
    if not snap["servers"]:
        ui.status("No MCP servers yet.")
        for line in _USAGE[1:4]:
            ui.status(f"  {line}")
    else:
        ui.status(f"MCP servers — {snap['tools_offered']} tools offered to the model:")
        for s in snap["servers"]:
            _show_server(ui, s)
        if snap["tools_enabled"] > snap["tools_offered"]:
            ui.status(
                f"  {snap['tools_enabled']} tools are on but only {snap['max_tools']} fit — "
                "switch some off with /mcp disable <name> <tool>."
            )
        ui.status("  More: /mcp help")
    for problem in snap["problems"]:
        ui.error(problem)


def handle_mcp_command(line: str, args: list[str], *, workspace: Path, ui: Any) -> None:
    """Returns nothing; every problem is shown as a UI error."""
    sub = args[0].lower() if args else "list"
    rest = args[1:]
    if sub in ("help", "?"):
        for usage in _USAGE:
            ui.status(usage)
        return
    if not config.MCP_ENABLED:
        ui.error("MCP is off — turn it on with /settings mcp_enabled on")
        return
    hub = get_mcp_hub(workspace)
    wait = config.MCP_STARTUP_WAIT_SEC
    try:
        if sub in ("list", "status"):
            _list(ui, hub)
        elif sub in ("add", "add-json"):
            if sub == "add":
                name, spec, scope = parse_add_args(rest)
            else:
                # JSON must come from the raw line: word splitting would drop its quotes.
                words = line.strip().split(None, 3)
                scope = SCOPE_USER
                if len(words) > 2 and words[2] == "--project":
                    scope = SCOPE_PROJECT
                    words = [*words[:2], *words[3].split(None, 1)] if len(words) > 3 else []
                if len(words) < 4:
                    raise McpConfigError("Usage: /mcp add-json [--project] <name> {…}")
                name = words[2]
                try:
                    spec = json.loads(words[3])
                except ValueError as exc:
                    raise McpConfigError(f"Not valid JSON: {exc}") from exc
            saved = save_server(workspace, name, spec, scope=scope)
            ui.status(f"Added {saved.label} ({saved.source}) — connecting…")
            hub.ensure_ready(wait=wait)
            _report(ui, hub, saved.name)
        elif not rest:
            raise McpConfigError(f"Usage: /mcp {sub} <name> — see /mcp help")
        else:
            name = _unquote(rest[0])
            tool = _unquote(rest[1]) if len(rest) > 1 else ""
            st = hub.state(name)
            slug = st.cfg.name
            if sub in ("enable", "disable"):
                if tool:
                    _require_tool(st, tool)
                    set_tool_flag(workspace, slug, tool, "enabled", sub == "enable")
                    hub.sync()
                    ui.status(f"{st.cfg.label}: {tool} {'on' if sub == 'enable' else 'off'}")
                else:
                    set_server_enabled(workspace, slug, sub == "enable")
                    hub.ensure_ready(wait=wait)
                    _report(ui, hub, slug)
            elif sub in ("approve", "unapprove"):
                if not tool:
                    raise McpConfigError(f"Usage: /mcp {sub} <name> <tool>")
                _require_tool(st, tool)
                set_tool_flag(workspace, slug, tool, "auto_approve", sub == "approve")
                hub.sync()
                ui.status(
                    f"{st.cfg.label}: {tool} "
                    + ("runs without asking" if sub == "approve" else "asks before running")
                )
            elif sub == "tools":
                hub.ensure_ready(wait=wait)
                _report(ui, hub, slug)
                for t in next(s for s in hub.snapshot()["servers"] if s["name"] == slug)["tools"]:
                    marks = [] if t["enabled"] else ["off"]
                    marks += ["no confirm"] if t["auto_approve"] else []
                    mark = f" ({', '.join(marks)})" if marks else ""
                    summary = t["description"].splitlines()[0][:110]
                    ui.status(f"    {t['name']}{mark} — {summary}")
            elif sub == "reconnect":
                hub.reconnect(slug, wait=wait)
                _report(ui, hub, slug)
            elif sub in ("remove", "rm", "delete"):
                remove_server(workspace, slug)
                hub.sync()
                ui.status(f"Removed {st.cfg.label}")
            elif sub == "login":
                hub.login(slug)
                deadline = time.monotonic() + 20
                while st.status == "authorizing" and not st.auth_url and time.monotonic() < deadline:
                    time.sleep(0.1)
                _report(ui, hub, slug)
                if st.status == "authorizing":
                    ui.status("Finish signing in there, then check with /mcp.")
            elif sub == "logout":
                hub.logout(slug)
                ui.status(f"Signed out of {st.cfg.label}")
            else:
                raise McpConfigError(f"Unknown: /mcp {sub} — see /mcp help")
    except (McpConfigError, OSError) as exc:
        ui.error(str(exc))


def _require_tool(st: Any, tool: str) -> None:
    """Catch typos while the tool list is known (a server that is down may still be edited)."""
    if st.tools and tool not in {t.tool_name for t in st.tools}:
        raise McpConfigError(f"{st.cfg.label} has no tool {tool!r} — see /mcp tools {st.cfg.name}")
