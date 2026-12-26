# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

from typing import TYPE_CHECKING

from magent.config import PermissionMode

if TYPE_CHECKING:
    from magent.core.execution_loop import AgentSession


def _restore_permission_if_stashed(session: AgentSession) -> None:
    stash = getattr(session, "permission_stash", None)
    if stash is not None:
        session.permission = stash
        session.permission_stash = None


def activate_act(session: AgentSession) -> None:
    session.planning_mode = False
    session.ask_mode = False
    _restore_permission_if_stashed(session)


def activate_plan(session: AgentSession, *, on: bool) -> None:
    session.ask_mode = False
    _restore_permission_if_stashed(session)
    session.planning_mode = on


def toggle_ask(session: AgentSession, args: list[str]) -> None:
    if args and args[0].lower() in ("off", "0", "false", "act"):
        session.ask_mode = False
        _restore_permission_if_stashed(session)
        return
    if args and args[0].lower() in ("on", "1", "true"):
        _enter_ask(session)
        return
    if session.ask_mode:
        session.ask_mode = False
        _restore_permission_if_stashed(session)
    else:
        _enter_ask(session)


def _enter_ask(session: AgentSession) -> None:
    session.planning_mode = False
    session.ask_mode = True
    if session.permission_stash is None:
        session.permission_stash = session.permission
    session.permission = PermissionMode.READ_ONLY


def mode_status_line(session: AgentSession) -> str:
    if session.planning_mode:
        return "Mode → PLAN (no tools — outline only)"
    if session.ask_mode:
        return "Mode → ASK (read-only tools — explain / explore; use /act to edit)"
    return "Mode → ACT (full tools — edits enabled per permission)"


def sidebar_agent_mode_markup(session: AgentSession) -> str:
    # Keep in sync with interface.chat_palette (avoid import cycle).
    plan, ask, act, dim = "#d4a574", "#7ab8da", "#89b882", "#9d9d9d"
    if session.planning_mode:
        return f"[{plan}]PLAN[/] [{dim}](no tools)[/]"
    if session.ask_mode:
        return f"[{ask}]ASK[/] [{dim}](read-only tools)[/]"
    return f"[{act}]ACT[/] [{dim}](tools)[/]"


def internet_markup() -> str:
    """Sidebar line for the internet switch (security/internet.py)."""
    from magent.security import internet

    m = internet.mode()
    color = {"off": "#89b882", "ask": "#7ab8da", "on": "#d4a574"}[m]
    hint = {"off": "private", "ask": "asks first", "on": "search free"}[m]
    return f"{internet.ICONS[m]} [{color}]{m.upper()}[/] [#9d9d9d]({hint} · /internet)[/]"


MODE_SELECT_OPTIONS: tuple[tuple[str, str], ...] = (
    ("Agent", "act"),
    ("Ask", "ask"),
    ("Plan", "plan"),
)


def current_mode_key(session: AgentSession) -> str:
    if session.planning_mode:
        return "plan"
    if session.ask_mode:
        return "ask"
    return "act"


def set_agent_mode(session: AgentSession, mode_key: str) -> None:
    """Set ACT / ASK / PLAN explicitly (for UI dropdown and commands)."""
    key = mode_key.lower().strip()
    if key == current_mode_key(session):
        return
    if key == "plan":
        activate_plan(session, on=True)
        return
    if key == "ask":
        session.planning_mode = False
        if not session.ask_mode:
            _enter_ask(session)
        return
    activate_act(session)
