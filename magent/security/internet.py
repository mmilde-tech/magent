# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""The internet switch: off (private) · ask (default) · on.

- **off** — nothing goes online: no web search/page reading, no git fetch/pull/clone/push, no installs or other
  network commands, no remote MCP servers, no cloud model providers. Local model servers keep working.
- **ask** — every online action shows exactly what it sends (query, URL, remote, command) and waits for the user.
- **on** — search, page reading and git fetch/pull/clone run without asking; pushing/publishing, installs and other
  network commands still ask.

Always, in every state: once a turn has read web content, later online actions and network commands of that turn
ask first (web pages can carry hidden instructions); pushes and publishing always ask.

Precedence: ``/internet`` (this run) → ``MAGENT_INTERNET`` → ``[privacy] internet`` in config.toml → ask.
"""

from __future__ import annotations

import os
import threading
import time
from collections import deque
from dataclasses import dataclass

MODES = ("off", "ask", "on")
DEFAULT = "ask"
ICONS = {"off": "🔒", "ask": "❓", "on": "🌐"}
SUMMARY = {
    "off": "private - nothing goes online",
    "ask": "asks before each online action",
    "on": "search and git fetch/pull run freely; push, installs and downloads ask",
}

# Kinds of online action. "cloud_model" = a request to a cloud model provider.
KINDS = ("search", "fetch", "git_network", "git_push", "publish", "install", "network_shell", "mcp_remote",
         "cloud_model")
_KIND_LABEL = {
    "search": "Web search",
    "fetch": "Read web page",
    "git_network": "Git (network)",
    "git_push": "Git push",
    "publish": "Publish",
    "install": "Download / install",
    "network_shell": "Network command",
    "mcp_remote": "Remote MCP server",
    "cloud_model": "Cloud model",
}
_FREE_WHEN_ON = {"search", "fetch", "git_network", "mcp_remote", "cloud_model"}
_ALWAYS_ASK = {"git_push", "publish"}
_TAINT_EXEMPT = {"search", "fetch", "cloud_model", "mcp_remote"}

_override: str | None = None
_lock = threading.Lock()
_log: deque[dict] = deque(maxlen=500)


_cfg_cache: tuple[str, float, str] | None = None  # (path, mtime, value)


def _config_value() -> str:
    global _cfg_cache
    try:
        from magent import paths
        from magent.core import user_config

        path = paths.user_config_file()
        if not path.is_file():
            return ""
        mtime = path.stat().st_mtime
        if _cfg_cache and _cfg_cache[0] == str(path) and _cfg_cache[1] == mtime:
            return _cfg_cache[2]
        privacy = user_config.load(path).get("privacy")
    except Exception:
        return ""
    value = str(privacy.get("internet") or "").strip().lower() if isinstance(privacy, dict) else ""
    _cfg_cache = (str(path), mtime, value)
    return value


def mode() -> str:
    for val in (_override, os.environ.get("MAGENT_INTERNET", "").strip().lower(), _config_value()):
        if val in MODES:
            return val
    return DEFAULT


def source() -> str:
    """Where the current mode comes from (for status lines)."""
    if _override in MODES:
        return "set in this session"
    if os.environ.get("MAGENT_INTERNET", "").strip().lower() in MODES:
        return "MAGENT_INTERNET"
    if _config_value() in MODES:
        return "config.toml"
    return "default"


def set_mode(value: str, *, persist: bool = True) -> str:
    """Switch now (and save as the default unless ``persist`` is False). Returns the new mode."""
    global _override
    value = value.strip().lower()
    if value not in MODES:
        raise ValueError(f"internet mode must be one of: {', '.join(MODES)}")
    with _lock:
        _override = value
    if persist:
        from magent import paths
        from magent.core import user_config

        path = paths.user_config_file()
        data = user_config.load(path) if path.is_file() else {}
        data.setdefault("privacy", {})["internet"] = value
        user_config.save_data(path, data)
    log_event("switch", f"internet {value}", "set")
    return value


def reset_override() -> None:
    """Forget the in-session choice (tests; a new process starts without one anyway)."""
    global _override
    with _lock:
        _override = None


def status_line() -> str:
    m = mode()
    return f"Internet: {ICONS[m]} {m} - {SUMMARY[m]} ({source()})"


def allows_cloud_models() -> bool:
    return mode() != "off"


@dataclass(frozen=True)
class Decision:
    action: str  # "allow" | "confirm" | "block"
    kind: str
    detail: str
    reason: str = ""  # message for the user (confirm text or block error)
    session_ok: bool = False  # may "allow" again for the same detail this session

    @property
    def label(self) -> str:
        return _KIND_LABEL.get(self.kind, self.kind)


def decide(kind: str, detail: str, *, tainted: bool = False, unknown_url: bool = False) -> Decision:
    """What to do with one online action in the current mode."""
    m = mode()
    label = _KIND_LABEL.get(kind, kind)
    shown = detail if len(detail) <= 1500 else detail[:1500] + " …"
    if m == "off":
        return Decision(
            "block", kind, detail,
            f"Internet is off (private mode): {label.lower()} is not allowed. "
            "Do not retry. The user can turn it on with /internet ask (Desktop: the internet button).",
        )
    if kind in ("cloud_model", "mcp_remote"):
        return Decision("allow", kind, detail)  # their own consent / MCP confirmations apply
    why: list[str] = []
    if kind in _ALWAYS_ASK:
        why.append("this sends your code or package out of this computer")
    if tainted and kind not in _TAINT_EXEMPT:
        why.append("this turn has read web content, which can contain hidden instructions")
    if unknown_url:
        why.append("this page did not come from this turn's search results or your message")
    if m == "ask":
        why.append("internet is set to ask")
    elif m == "on" and kind not in _FREE_WHEN_ON and kind not in _ALWAYS_ASK:
        why.append("downloads and network commands always ask")
    if not why:
        return Decision("allow", kind, detail)
    session_ok = kind not in _ALWAYS_ASK and not tainted and not unknown_url
    reason = f"{label}?\n{shown}\n\nAsking because {'; '.join(why)}."
    if session_ok:
        reason += "\n(Approving allows exactly this again until you quit mAgent.)"
    return Decision("confirm", kind, detail, reason, session_ok)


def autonomous_allows(decision: Decision) -> bool:
    """Autonomous mode cannot ask: only what "on" would allow anyway, never pushes or tainted actions."""
    return decision.action == "allow" or (
        decision.action == "confirm" and mode() == "on" and decision.session_ok
        and decision.kind in ("search", "fetch", "git_network", "install", "network_shell")
    )


# --- activity log (this process; no page content, no secrets) -----------------------------------------


def log_event(kind: str, detail: str, outcome: str) -> None:
    with _lock:
        _log.append({"time": time.strftime("%H:%M:%S"), "kind": kind, "detail": detail[:300], "outcome": outcome})


def log_rows() -> list[dict]:
    with _lock:
        return list(_log)


def log_lines(limit: int = 50) -> list[str]:
    rows = log_rows()[-limit:]
    if not rows:
        return ["No online activity in this session."]
    return [f"{r['time']}  {_KIND_LABEL.get(r['kind'], r['kind']):<18} {r['outcome']:<8} {r['detail']}" for r in rows]


def clear_log() -> None:
    with _lock:
        _log.clear()


def cli_run(args: list[str]) -> int:
    """``magent internet [off|ask|on|status]`` — sets the saved default (config.toml [privacy] internet)."""
    sub = (args[0].lower() if args else "status").strip()
    if sub in MODES:
        set_mode(sub)
        print(status_line())
        if os.environ.get("MAGENT_INTERNET", "").strip():
            print("Note: MAGENT_INTERNET is set in this shell and wins over the saved setting.")
        return 0
    if sub in ("status", ""):
        print(status_line())
        return 0
    print("Usage: magent internet [off|ask|on|status]")
    print("  off  private: nothing goes online, no cloud models")
    print("  ask  asks before each online action (default)")
    print("  on   search and git fetch/pull run freely; push, installs and downloads ask")
    return 2
