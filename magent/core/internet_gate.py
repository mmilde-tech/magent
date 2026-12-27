# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Map a tool call to an online action and ask the internet switch what to do (security/internet.py).

Used by the agent loop before a tool runs: ``block`` → the tool does not run and the model is told why;
``confirm`` → the user sees exactly what goes out; ``allow`` → runs (and is logged).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from magent.security import internet
from magent.security.network_policy import classify_command


def _remote_mcp(workspace: Path, name: str) -> str | None:
    """URL host of a remote (non-local) MCP server that provides ``name``, else None."""
    try:
        from magent.core.mcp_hub import get_mcp_hub
        from magent.providers.base import _is_local_url

        found = get_mcp_hub(workspace).find_tool(name)
    except Exception:
        return None
    if not found:
        return None
    cfg = found[0].cfg
    if cfg.transport == "stdio" or not cfg.url or _is_local_url(cfg.url):
        return None
    return f"{cfg.label if hasattr(cfg, 'label') else cfg.name} ({cfg.url})"


def network_decision(name: str, args: dict[str, Any], ctx: Any, workspace: Path) -> internet.Decision | None:
    """Decision for a tool call that goes online; None for tools that stay on this computer."""
    tainted = bool(getattr(ctx, "web_tainted", False))
    unknown_url = False
    if name == "web_search":
        kind, detail = "search", f'Search the web for: "{str(args.get("query") or "").strip()}"'
    elif name == "web_fetch":
        url = str(args.get("url") or "").strip()
        known = set(getattr(ctx, "web_urls", set()) or set())
        unknown_url = url not in known and url not in str(getattr(ctx, "user_text", "") or "")
        kind, detail = "fetch", f"Read page: {url}"
    elif name in ("git_fetch", "git_pull", "git_push", "git_clone"):
        from magent.tools.git_remote import describe

        kind = "git_push" if name == "git_push" else "git_network"
        try:
            detail = describe(workspace, name, args)
        except Exception:
            detail = f"{name} {args.get('remote') or args.get('url') or ''}".strip()
    elif name == "run_terminal":
        cmd = str(args.get("command") or "")
        hit = classify_command(cmd)
        if hit is None:
            return None
        kind, detail = hit[0], cmd
    elif name.startswith("mcp__"):
        where = _remote_mcp(workspace, name)
        if where is None:
            return None
        kind, detail = "mcp_remote", f"{name} on {where}"
    elif name in ("mcp_add_server", "mcp_test_server"):
        from magent.tools.mcp_setup import network_action

        hit = network_action(workspace, name, args)
        if hit is None:
            return None
        kind, detail = hit
    else:
        return None
    return internet.decide(kind, detail, tainted=tainted, unknown_url=unknown_url)
