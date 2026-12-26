# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import argparse
import os
import threading
from pathlib import Path

from magent import config
from magent.config import (
    AUTO_ANALYZE_ON_START,
    AppConfig,
    PermissionMode,
    ensure_dirs,
)
from magent.core import llama_server, lmstudio
from magent.core.execution_loop import AgentSession
from magent.memory.global_memory import ensure_global_memory
from magent.memory.project_analyzer import memory_is_stale, run_project_analysis
from magent.core.skills import ensure_skills_dirs
from magent.memory.project_memory import ensure_project_memory, load_project_memory_summary
from magent.core.resume_safety import full_resume_notice
from magent.memory.session_memory import SessionRecord


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="magent", description="mAgent (local llama-server or LM Studio)")
    parser.add_argument("-w", "--workspace", type=Path, default=None)
    parser.add_argument("-m", "--model", default=None)
    parser.add_argument("--read-only", action="store_true")
    parser.add_argument("--resume", metavar="SESSION_ID", default=None)
    parser.add_argument(
        "--classic",
        action="store_true",
        help="Rich + prompt_toolkit UI (also auto-selected in legacy PowerShell/cmd)",
    )
    parser.add_argument(
        "--tui",
        action="store_true",
        help="Force full-screen Textual UI (best in Windows Terminal)",
    )
    parser.add_argument(
        "--no-analyze",
        action="store_true",
        help="Skip automatic project memory analysis on startup",
    )
    parser.add_argument(
        "--analyze",
        action="store_true",
        help="Force project analysis on startup",
    )
    return parser.parse_args()


def resolve_startup_workspace(explicit: Path | None) -> Path:
    """Project folder: -w flag, else dir you launched from (MAGENT_START_DIR), else cwd."""
    if explicit is not None:
        return explicit.expanduser().resolve()
    start_dir = os.environ.get("MAGENT_START_DIR", "").strip()
    if start_dir:
        candidate = Path(start_dir).expanduser()
        if candidate.is_dir():
            return candidate.resolve()
    return Path.cwd().resolve()


def _provider_model(provider, preferred: str | None) -> tuple[bool, str | None]:
    """(reachable, model id) for a configured (non-implicit) provider."""
    from magent.providers import create_client

    want = (preferred or provider.model or "").strip()
    if not want and provider.kind == "anthropic":
        from magent.providers.anthropic_adapter import default_model

        want = default_model(provider.platform)
    try:
        client = create_client(provider)
        ids = [m.id for m in client.models.list()]
    except Exception:
        # Some endpoints have no model list; a configured model is enough to try.
        return (bool(want), want or None)
    if want:
        return True, want
    # A local server (Ollama, vLLM) usually serves one model; a cloud catalogue needs an explicit choice.
    return True, (ids[0] if ids and provider.is_local else None)


def bootstrap(
    args: argparse.Namespace,
    status_cb=None,
) -> tuple[AgentSession | None, str | None, Path | None, PermissionMode | None, bool, str | None]:
    """
    Returns (session, model_id, workspace, permission, lm_online, error_message).
    """
    ensure_dirs()
    from magent.core.user_settings import load_and_apply

    load_and_apply()
    config.refresh_vision_settings()
    ensure_global_memory()

    workspace = resolve_startup_workspace(args.workspace)
    ensure_project_memory(workspace)
    ensure_skills_dirs(workspace)

    cli_read_only = bool(args.read_only)
    permission = PermissionMode.READ_ONLY if cli_read_only else PermissionMode.EDIT
    from magent import providers
    from magent.providers.registry import ProviderError, check_usable

    try:
        provider = providers.active_provider()
    except ProviderError as exc:
        return None, None, None, None, False, str(exc)
    blocked = check_usable(provider)
    if blocked:
        return None, None, None, None, False, blocked
    if provider.implicit:
        server_err = llama_server.ensure_all_running(status_cb)
        if server_err:
            return None, None, None, None, False, server_err
        online = lmstudio.is_reachable()
        model_id = lmstudio.pick_model_id(args.model)
        server_name, server_at = config.MODEL_SERVER_NAME, config.LM_STUDIO_HOST
    else:
        online, model_id = _provider_model(provider, args.model)
        server_name, server_at = f"provider '{provider.name}'", provider.base_url or provider.kind
    if online and not model_id:
        return None, None, None, None, online, f"{server_name} is up but no chat models were found."
    if not online:
        return None, None, None, None, False, f"Cannot reach {server_name} at {server_at}."

    resumed_cli = bool(args.resume)
    session_record: SessionRecord | None = None
    if args.resume:
        session_record = SessionRecord.load(args.resume)
        if not session_record:
            return None, None, None, None, online, f"Session not found: {args.resume}"
        workspace = Path(session_record.workspace)
        model_id = session_record.model_id or model_id
        if cli_read_only:
            permission = PermissionMode.READ_ONLY
        else:
            stored = PermissionMode(session_record.permission)
            # Never silently resume into FULL/AUTONOMOUS — require explicit /permissions.
            if stored in (PermissionMode.FULL, PermissionMode.AUTONOMOUS):
                permission = PermissionMode.EDIT
            else:
                permission = stored

    do_analyze = args.analyze or (AUTO_ANALYZE_ON_START and not args.no_analyze and memory_is_stale(workspace))
    if do_analyze:
        import sys

        if status_cb:
            status_cb("Analyzing project for memory…")
        else:
            print("[mAgent] Analyzing project memory…", file=sys.stderr)
        run_project_analysis(workspace, model_id, use_llm=True, status_cb=status_cb)

    if not session_record:
        session_record = SessionRecord.new(workspace, model_id, permission)
        # First save happens on persist — avoids empty "(untitled)" files on each app open.

    session = AgentSession(
        workspace=workspace,
        model_id=model_id,
        permission=permission,
        session_record=session_record,
        messages=session_record.messages if session_record.messages else [],
    )
    session.stream_verbose = bool(config.STREAM_VERBOSE)
    notice = full_resume_notice(resumed=resumed_cli, permission=permission)
    if notice:
        session.startup_notices.append(notice)
    from magent.security.model_trust import startup_model_trust_notice

    trust_note = startup_model_trust_notice()
    if trust_note:
        session.startup_notices.append(trust_note)
    if session.messages:
        session.trim_messages()

    # Start MCP servers in the background so the first turn rarely waits for them.
    from magent.core.mcp_hub import prepare_mcp_for_turn

    threading.Thread(
        target=prepare_mcp_for_turn, args=(workspace,), kwargs={"wait": 0}, daemon=True
    ).start()

    _ = load_project_memory_summary(workspace)
    return session, model_id, workspace, permission, online, None
