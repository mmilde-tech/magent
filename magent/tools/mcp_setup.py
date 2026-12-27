# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Agent tools to set up an MCP server and prove that it works.

- ``mcp_add_server`` writes a definition (the user always confirms: it starts a program or connects to a
  service), then connects it and reports the result like ``mcp_test_server``.
- ``mcp_test_server`` connects (or re-checks) one server, lists its tools, starts browser sign-in when the
  server asks for it, and can make one test call.

The config files themselves stay protected from file tools (security/protected_paths.py): this is the only
way the model changes them, and only through the confirmation in security/confirm.py. Online parts go through
the internet switch (core/internet_gate.py).
"""

from __future__ import annotations

import re
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from magent import config
from magent.core.mcp_config import (
    SCOPE_PROJECT,
    SCOPE_USER,
    McpConfigError,
    expand_vars,
    external_tool_name,
    find_server,
    load_all_servers,
    parse_server_spec,
    sanitize_mcp_part,
    save_server,
)

SETUP_TOOL_NAMES = frozenset({"mcp_add_server", "mcp_test_server"})

# Up to here a first `npx -y pkg` start may download its package.
_CONNECT_WAIT_SEC = 120
# How long a test waits for the user to finish browser sign-in.
_SIGN_IN_WAIT_SEC = 180
_SECRETISH = re.compile(r"(?i)token|secret|key|pass|auth|cookie|credential|bearer")
_MAX_LISTED_TOOLS = 40


def mcp_setup_schemas(*, read_only: bool = False) -> list[dict]:
    """``read_only`` (ASK mode / read-only permission): only the test, without calls that change things."""
    test = {
        "type": "function",
        "function": {
            "name": "mcp_test_server",
            "description": (
                "Check that one MCP server works: connect, list its tools, start browser sign-in if it needs "
                "one. Optional: call one of its tools as a test (use a harmless read-only tool). Call it again "
                "after the user signed in."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Server name, as in mcp_status."},
                    "tool": {"type": "string", "description": "Optional tool to call as a test (its plain name)."},
                    "arguments": {"type": "object", "description": "Arguments for that test call."},
                },
                "required": ["name"],
            },
        },
    }
    if read_only:
        return [test]
    add = {
        "type": "function",
        "function": {
            "name": "mcp_add_server",
            "description": (
                "Add (or with replace=true change) an MCP server so its tools become available, then connect "
                "and test it. Give url for a remote server, or command + args for a local one. The user "
                "confirms the definition. Never invent secrets: use ${ENV_VAR} references or ask the user."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "name": {"type": "string", "description": "Short name, e.g. the app name."},
                    "url": {"type": "string", "description": "Remote server URL (http/https)."},
                    "transport": {"type": "string", "enum": ["http", "sse"], "description": "Remote only; omit to auto-detect."},
                    "headers": {"type": "object", "description": "Remote only, e.g. {\"Authorization\": \"Bearer ${API_TOKEN}\"}."},
                    "command": {"type": "string", "description": "Local server program, e.g. npx, uvx, docker, node."},
                    "args": {"type": "array", "items": {"type": "string"}, "description": "Arguments for command."},
                    "env": {"type": "object", "description": "Environment for a local server, e.g. {\"API_KEY\": \"${API_KEY}\"}."},
                    "scope": {"type": "string", "enum": ["user", "project"], "description": "user (default): every project; project: this workspace only."},
                    "replace": {"type": "boolean", "description": "Replace an existing server of this name."},
                },
                "required": ["name"],
            },
        },
    }
    return [add, test]


def mcp_setup_turn_suffix(*, can_add: bool, can_search: bool) -> str:
    """Workflow for a turn that sets up or checks an MCP connection."""
    from magent.security import internet

    lines = ["\n- MCP connection task. Steps:", "  1. mcp_status: is a server for this app already configured?"]
    if can_search:
        lines.append(
            "  2. Find the app's official MCP server with web_search (prefer the vendor's own docs): remote URL "
            "or local command, how it signs in (browser OAuth, API token, or a desktop app setting to switch on)."
        )
    elif internet.mode() == "off":
        lines.append(
            "  2. Internet is off: no web search, and remote servers or npx/uvx downloads cannot connect. Use what "
            "you know for sure or ask the user for the server URL/command; say if it needs the internet."
        )
    else:
        lines.append("  2. Use what you know for sure about the app's MCP server, or ask the user for its URL/command.")
    if can_add:
        lines.append(
            "  3. mcp_add_server with that definition (the user confirms). Secrets: never invent or guess them; "
            "use ${ENV_VAR} references and tell the user what to set, or prefer browser sign-in when the server "
            "offers it. Steps outside mAgent (install Node/uv, switch on the app's MCP server, create a token): "
            "tell the user exactly what to do."
        )
    else:
        lines.append("  3. Adding a server needs Agent ACT with edit permission (/act); you can only check servers now.")
    lines.append(
        "  4. Prove it works with mcp_test_server (it also runs after mcp_add_server): if it asks for sign-in, "
        "tell the user, then test again; on an error, read the hint, fix the definition (replace=true) and test "
        "again. When it connects, test one harmless read-only tool. Report the result honestly: working with its "
        "tools listed, or what still blocks it and what the user must do."
    )
    return "\n".join(lines)


# --- Definition from tool arguments -------------------------------------------------------------------


def _str_dict(raw: Any, what: str) -> dict[str, str]:
    if raw in (None, ""):
        return {}
    if not isinstance(raw, dict):
        raise McpConfigError(f"{what} must be an object of name → value")
    return {str(k).strip(): str(v) for k, v in raw.items() if str(k).strip()}


def spec_from_args(args: dict[str, Any]) -> tuple[str, dict[str, Any], str, bool]:
    """(name, mcpServers definition, scope, replace) from ``mcp_add_server`` arguments."""
    name = str(args.get("name") or "").strip()
    if not name:
        raise McpConfigError("name is required")
    url = str(args.get("url") or "").strip()
    command = args.get("command")
    cmd_args = args.get("args") or []
    if isinstance(command, list):
        command, cmd_args = (command[0] if command else ""), [*command[1:], *cmd_args]
    command = str(command or "").strip()
    if isinstance(cmd_args, str):
        cmd_args = cmd_args.split()
    if not isinstance(cmd_args, list):
        raise McpConfigError("args must be a list of strings")
    if bool(url) == bool(command):
        raise McpConfigError("Give either url (remote server) or command (local server), not both")
    spec: dict[str, Any]
    if url:
        spec = {"url": url}
        transport = str(args.get("transport") or "").strip().lower()
        if transport:
            if transport not in ("http", "sse"):
                raise McpConfigError("transport must be http or sse")
            spec["type"] = transport
        headers = _str_dict(args.get("headers"), "headers")
        if headers:
            spec["headers"] = headers
        if args.get("env"):
            raise McpConfigError("env is for local servers; a remote server takes headers")
    else:
        spec = {"command": command, "args": [str(a) for a in cmd_args]}
        env = _str_dict(args.get("env"), "env")
        if env:
            spec["env"] = env
        if args.get("headers"):
            raise McpConfigError("headers are for remote servers; a local server takes env")
    scope = str(args.get("scope") or SCOPE_USER).strip().lower()
    if scope not in (SCOPE_USER, SCOPE_PROJECT):
        raise McpConfigError("scope must be user or project")
    parse_server_spec(name, spec)  # same validation as the config files
    return name, spec, scope, args.get("replace") is True


def _masked(key: str, value: str) -> str:
    """Show ${VAR} references as they are; hide literal values of secret-looking keys."""
    if "${" in value or not _SECRETISH.search(key) or len(value) <= 4:
        return value
    return f"{value[:3]}… ({len(value)} characters, hidden)"


def describe_add(args: dict[str, Any]) -> str:
    """Confirmation text for ``mcp_add_server`` — what will run or be contacted, and where it is saved."""
    try:
        name, spec, scope, replace = spec_from_args(args)
    except McpConfigError as exc:
        return f"Add MCP server? (invalid definition: {exc})"
    where = "for every project" if scope == SCOPE_USER else "for this workspace only"
    lines = [f"{'Replace' if replace else 'Add'} MCP server {name!r} ({where})?"]
    if "url" in spec:
        lines.append(f"Connects to: {spec['url']}" + (f" ({spec['type']})" if spec.get("type") else ""))
        for k, v in (spec.get("headers") or {}).items():
            lines.append(f"Header: {k}: {_masked(k, v)}")
        lines.append("Data you use its tools with is sent to that service.")
    else:
        lines.append("Starts this program on your computer: " + " ".join([spec["command"], *spec["args"]]))
        for k, v in (spec.get("env") or {}).items():
            lines.append(f"Env: {k}={_masked(k, v)}")
    lines.append("Each of its tools still asks before it runs, unless you approve the tool.")
    return "\n".join(lines)


def network_action(workspace: Path, name: str, args: dict[str, Any]) -> tuple[str, str] | None:
    """(internet kind, detail) when this setup call goes online, else None."""
    from magent.providers.base import _is_local_url

    if name == "mcp_add_server":
        try:
            _, spec, _, _ = spec_from_args(args)
        except McpConfigError:
            return None
        if "url" in spec:
            try:
                url = expand_vars(spec["url"], workspace)
            except McpConfigError:
                url = spec["url"]
            return None if _is_local_url(url) else ("mcp_remote", f"Connect MCP server {url}")
        from magent.security.network_policy import classify_command

        hit = classify_command(" ".join([spec["command"], *spec["args"]]))
        return (hit[0], f"Start MCP server (may download it): {hit[1]}") if hit else None
    if name == "mcp_test_server":
        try:
            cfg = find_server(workspace, str(args.get("name") or ""))
            url = expand_vars(cfg.url, workspace) if cfg.is_remote else ""
        except McpConfigError:
            return None
        if url and not _is_local_url(url):
            return "mcp_remote", f"Test MCP server {cfg.label} ({url})"
    return None


def test_call_needs_confirm(workspace: Path, args: dict[str, Any]) -> str:
    """Confirm text when ``mcp_test_server`` would call a tool the user has not approved, else ""."""
    tool = str(args.get("tool") or "").strip()
    if not tool:
        return ""
    from magent.core.mcp_hub import mcp_tool_auto_approved

    server = str(args.get("name") or "")
    ext = external_tool_name(server, tool)
    if mcp_tool_auto_approved(workspace, ext):
        return ""
    import json

    shown = json.dumps(args.get("arguments") or {}, ensure_ascii=False)
    if len(shown) > 2000:
        shown = shown[:2000] + " … (truncated)"
    return f"Test MCP server {server}: run its tool {tool}?\n{shown}"


# --- Running -----------------------------------------------------------------------------------------


def _wait(done: Callable[[], bool], timeout: float, should_cancel: Callable[[], bool] | None) -> bool:
    deadline = time.monotonic() + timeout
    while not done():
        if should_cancel and should_cancel():
            return False
        if time.monotonic() >= deadline:
            return False
        time.sleep(0.2)
    return True


def _hint(error: str, remote: bool) -> str:
    low = error.lower()
    if "internet is off" in low:
        return "Internet is off (private mode). Ask the user to allow it with /internet ask, or use a local server."
    if "environment variable" in low and "not set" in low:
        return "Ask the user to set that environment variable (never guess a key), restart mAgent, and test again."
    if any(s in low for s in ("not found", "no such file", "cannot find", "is not recognized", "winerror 2")):
        return "The program could not be started: check that it is installed (e.g. Node.js for npx, uv for uvx)."
    if "401" in low or "403" in low or "unauthor" in low or "forbidden" in low or "authorization" in low:
        return "The server rejected the credentials: check the token or header with the user."
    if "404" in low or "405" in low:
        return "Nothing answers MCP at that URL: check the exact endpoint in the app's documentation."
    if "timed out" in low or "timeout" in low:
        return "No answer in time: is the app/server running and reachable?" if remote else (
            "The server did not answer in time: a first download can be slow; test again once."
        )
    if "connect" in low or "refused" in low:
        return "Could not reach the server: is the app running (desktop apps must have their MCP server switched on)?"
    return "Check the server's documentation for the right command/URL and settings."


def _tools_summary(st: Any) -> list[dict[str, Any]]:
    out = []
    for t in st.tools[:_MAX_LISTED_TOOLS]:
        line = (t.description or "").splitlines()[0][:120] if t.description else ""
        out.append({"name": t.tool_name, "read_only": t.read_only, "description": line})
    return out


def tool_mcp_test_server(
    workspace: Path,
    name: str,
    *,
    tool: str = "",
    arguments: Any = None,
    should_cancel: Callable[[], bool] | None = None,
) -> dict[str, Any]:
    from magent.core.mcp_hub import (
        AUTHORIZING,
        CONNECTED,
        CONNECTING,
        DISABLED,
        NEEDS_APPROVAL,
        NEEDS_AUTH,
        get_mcp_hub,
    )

    if not config.MCP_ENABLED:
        return {"success": False, "error": "MCP is off. The user can turn it on with /settings mcp_enabled on."}
    hub = get_mcp_hub(workspace)
    hub.sync()
    try:
        st = hub.state(name)
    except McpConfigError:
        known = [s.label for s in load_all_servers(workspace)[0]]
        return {
            "success": False,
            "error": f"No MCP server named {name!r}." + (f" Configured: {', '.join(known)}." if known else ""),
        }
    label, slug, remote = st.cfg.label, st.cfg.name, st.cfg.is_remote
    base: dict[str, Any] = {"server": label, "transport": st.cfg.transport, "target": st.cfg.target}
    if st.status == DISABLED:
        return {**base, "success": False, "status": "off", "error": f"{label} is switched off. The user can run /mcp enable {slug}."}
    if st.status == NEEDS_APPROVAL:
        return {
            **base, "success": False, "status": "needs_approval",
            "error": f"{label} comes from a project file and needs the user's approval: /mcp enable {slug}.",
        }

    if st.status == AUTHORIZING:
        # The user is signing in (started by an earlier test): wait for it to finish.
        if not _wait(lambda: st.status != AUTHORIZING, _SIGN_IN_WAIT_SEC, should_cancel):
            return {
                **base, "success": False, "status": "authorizing", "auth_url": st.auth_url,
                "error": "Sign-in is not finished yet.",
                "next": "Ask the user to finish signing in in the browser, then call mcp_test_server again.",
            }
    if st.status == CONNECTED and st.client and st.client.alive:
        try:  # a real round trip, not only the remembered state
            st.client.list_tools()
        except Exception:
            hub.reconnect(slug)
    elif st.status != CONNECTING and st.status != NEEDS_AUTH:
        hub.reconnect(slug)
    _wait(lambda: st.settled.is_set() and st.status != CONNECTING, _CONNECT_WAIT_SEC, should_cancel)

    if st.status == NEEDS_AUTH:
        try:
            hub.login(slug)  # opens the browser
        except McpConfigError as exc:
            return {**base, "success": False, "status": "needs_auth", "error": str(exc)}
        _wait(lambda: bool(st.auth_url) or st.status != AUTHORIZING, 20, should_cancel)
        if st.status == CONNECTING or st.status == CONNECTED:  # tokens were still valid
            _wait(lambda: st.status != CONNECTING, _CONNECT_WAIT_SEC, should_cancel)
        elif st.status == AUTHORIZING:
            return {
                **base, "success": False, "status": "authorizing", "auth_url": st.auth_url,
                "error": f"{label} needs the user to sign in.",
                "next": (
                    "Tell the user a browser window opened to sign in (give them auth_url in case it did not), "
                    "then call mcp_test_server again with the same name: it waits for the sign-in to finish."
                ),
            }
    if st.status != CONNECTED:
        error = st.error or st.status
        return {
            **base, "success": False, "status": st.status, "error": error[:1500], "hint": _hint(error, remote),
        }

    result: dict[str, Any] = {
        **base, "success": True, "status": "connected", "tool_count": len(st.tools), "tools": _tools_summary(st),
    }
    if len(st.tools) > _MAX_LISTED_TOOLS:
        result["more_tools"] = len(st.tools) - _MAX_LISTED_TOOLS
    if st.tools and not any(st.tool_enabled(t.tool_name) for t in st.tools):
        result["note"] = "All of its tools are switched off for the model (/mcp enable <name> <tool>)."
    if tool:
        bind = next((t for t in st.tools if sanitize_mcp_part(t.tool_name) == sanitize_mcp_part(tool)), None)
        if bind is None:
            result.update(success=False, error=f"{label} has no tool {tool!r} — pick one from tools.")
            return result
        call = hub.call_external(
            bind.external_name, arguments if isinstance(arguments, dict) else {}, should_cancel=should_cancel
        )
        ok = bool(call.get("success"))
        shown = str(call.get("content") if ok else call.get("error") or "")
        result["test_call"] = {"tool": bind.tool_name, "success": ok, ("output" if ok else "error"): shown[:2000]}
        if not call.get("success"):
            result["success"] = False
            result["error"] = f"Connected, but the test call to {bind.tool_name} failed."
    result["next"] = (
        "Its tools are offered to the model from the next message on."
        if result["success"] else "Fix the call arguments or pick a read-only tool, then test again."
    )
    return result


def tool_mcp_add_server(
    workspace: Path, args: dict[str, Any], *, should_cancel: Callable[[], bool] | None = None
) -> dict[str, Any]:
    if not config.MCP_ENABLED:
        return {"success": False, "error": "MCP is off. The user can turn it on with /settings mcp_enabled on."}
    try:
        name, spec, scope, replace = spec_from_args(args)
        existing = None
        try:
            existing = find_server(workspace, name)
        except McpConfigError:
            pass
        if existing and not replace:
            return {
                "success": False,
                "error": (
                    f"An MCP server named {existing.label!r} already exists ({existing.target}). "
                    "Test it with mcp_test_server, or call mcp_add_server with replace=true to change it."
                ),
            }
        saved = save_server(workspace, name, spec, scope=scope, replace=existing.label if existing else None)
    except (McpConfigError, OSError) as exc:
        return {"success": False, "error": str(exc)}
    result = tool_mcp_test_server(workspace, saved.name, should_cancel=should_cancel)
    result["saved"] = f"{saved.label} → {saved.source}"
    return result
