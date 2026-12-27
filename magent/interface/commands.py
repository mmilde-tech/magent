# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import os
import shlex
from dataclasses import dataclass
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core import lmstudio
from magent.core.agent_mode import mode_status_line, set_agent_mode
from magent.core.conversation import build_system_prompt
from magent.core.llm_limits import loaded_context_tokens
from magent.core.vision import import_image_file, save_clipboard_image
from magent.core.execution_loop import AgentSession
from magent.interface.terminal_ui import AgentUI
from magent.memory.global_memory import GLOBAL_FILE, ensure_global_memory, load_global_memory
from magent.memory.project_memory import ensure_project_memory, list_memory_files, load_project_memory_summary
from magent.memory.session_memory import SessionRecord, list_sessions
from magent.platform.desktop import example_image_path, screenshot_shortcut
from magent.platform.shell import split_args
from magent.security.backups import BackupStore


@dataclass
class CommandResult:
    handled: bool
    should_exit: bool = False
    message: str | None = None


def _rebuild_messages(session: AgentSession) -> None:
    session.refresh_system_prompt()
    if session.messages:
        session.trim_messages()


_PASSIVE_SLASH: frozenset[str] = frozenset(
    {
        "/help",
        "/sessions",
        "/history",
        "/memory",
        "/status",
        "/usage",
        "/internet",  # switching off must work mid-turn; it applies to the next online action
        "/verbose",
        "/settings",
        "/diff",
        "/serverlog",
        "/processes",
    }
)


def slash_command_is_passive(line: str) -> bool:
    """
    Read-only slash commands safe while a turn is in progress (overlay, no interrupt).

    Mutating or LM-heavy commands (/doctor, /clear, /model switch, …) still use the
    busy dialog or must wait until idle.
    """
    cmd, args = _slash_command_parts(line)
    if not cmd:
        return False
    if cmd in _PASSIVE_SLASH:
        return True
    if cmd == "/project" and not (args and args[0].lower() == "analyze"):
        return True
    if cmd == "/verify" and not (args and args[0].lower() in ("run", "now", "test")):
        return True
    if cmd == "/workspace" and not args:
        return True
    if cmd == "/model" and not args:
        return True
    if cmd == "/provider" and (not args or args[0].lower() == "list"):
        return True
    if cmd == "/skills" and (not args or args[0].lower() in ("list", "help")):
        return True
    return False


def _slash_command_parts(line: str) -> tuple[str, list[str]]:
    """Split a slash command; honor quoted paths on Windows (e.g. /workspace \"E:\\\\foo\")."""
    text = line.strip()
    if not text.startswith("/"):
        return "", []
    try:
        parts = split_args(text)
    except ValueError:
        parts = text.split()
    if not parts:
        return "", []
    return parts[0].lower(), parts[1:]


def handle_slash_command(
    line: str,
    *,
    session: AgentSession,
    ui: AgentUI,
) -> CommandResult:
    cmd, args = _slash_command_parts(line)
    if not cmd:
        return CommandResult(False)

    if cmd in ("/exit", "/quit"):
        from magent.core.persist_ui import report_persist_to_ui

        report_persist_to_ui(ui, session.persist())
        return CommandResult(True, should_exit=True)

    if cmd == "/help":
        ui.help_text()
        return CommandResult(True)

    if cmd == "/clear":
        session.messages = []
        session.paths_read_session.clear()
        session.path_read_digests_session.clear()
        _rebuild_messages(session)
        ui.status(
            "Conversation cleared — prior file-scope and harness hints removed from context."
        )
        return CommandResult(True)

    if cmd == "/new":
        session.persist()
        rec = SessionRecord.new(session.workspace, session.model_id, session.permission)
        session.session_record = rec
        session.token_totals.reset()
        from magent.core.usage import SESSION as _usage

        _usage.reset()
        session.messages = []
        session.paths_read_session.clear()
        session.path_read_digests_session.clear()
        session.backups = BackupStore(session.workspace)
        _rebuild_messages(session)
        rec.save()
        ui.status(f"New session {rec.id}")
        return CommandResult(True)

    if cmd == "/sessions":
        ui.sessions_table(
            list_sessions(),
            session.session_record.id if session.session_record else None,
        )
        return CommandResult(True)

    if cmd == "/resume":
        if not args:
            ui.error("Usage: /resume <session-id>")
            return CommandResult(True)
        rec = SessionRecord.load(args[0])
        if not rec:
            ui.error(f"Session not found: {args[0]}")
            return CommandResult(True)
        session.session_record = rec
        session.workspace = Path(rec.workspace)
        session.model_id = rec.model_id
        session.permission = PermissionMode(rec.permission)
        from magent.core.harness_user_suffix import strip_harness_suffixes_from_all_user_messages

        session.messages = strip_harness_suffixes_from_all_user_messages(rec.messages or [])
        session._hydrate_token_totals()
        from magent.core.usage import SESSION as _usage

        _usage.reset()
        _rebuild_messages(session)
        if session.permission in (PermissionMode.FULL, PermissionMode.AUTONOMOUS):
            from magent.core.resume_safety import FULL_RESUME_NOTICE

            ui.status(FULL_RESUME_NOTICE)
        ui.status(f"Resumed session {rec.id} — verify workspace state before destructive work.")
        return CommandResult(True)

    if cmd == "/history":
        changes = session.backups.recent_changes(25)
        if not changes:
            ui.status("No file backups from this session yet.")
            return CommandResult(True)
        for c in changes:
            ui.status(f"{c['timestamp']}  {c['operation']}  {c['path']}")
        return CommandResult(True)

    if cmd == "/diff":
        path = args[0] if args else None
        if not path:
            ui.error("Usage: /diff <relative-path>")
            return CommandResult(True)
        result = session.backups.diff_against_backup(path)
        if not result.get("success"):
            ui.error(result.get("error", "diff failed"))
            return CommandResult(True)
        if result.get("lines_added") is not None:
            ui.show_edit_diff(result)
        else:
            ui.show_diff(result.get("diff", ""))
        return CommandResult(True)

    if cmd == "/rollback":
        if not args:
            ui.error("Usage: /rollback <relative-path>")
            return CommandResult(True)
        if not ui.confirm_action(f"Restore {args[0]} from the latest backup?"):
            ui.status("Rollback cancelled.")
            return CommandResult(True)
        result = session.backups.rollback(args[0])
        if result.get("success"):
            ui.status(f"Restored {args[0]}")
        else:
            ui.error(result.get("error", "rollback failed"))
        return CommandResult(True)

    if cmd == "/undo":
        if not session._turn_undo_marks:
            ui.error("No completed turn with file changes to undo.")
            return CommandResult(True)
        mark = session._turn_undo_marks[-1]
        if not ui.confirm_action(
            "Undo the last turn — restore or remove every file changed that turn?"
        ):
            ui.status("Undo cancelled.")
            return CommandResult(True)
        session._turn_undo_marks.pop()
        result = session.backups.undo_changes_from(mark)
        if not result.get("restored") and not result.get("removed_created"):
            ui.error(result.get("error", "undo failed"))
            return CommandResult(True)
        restored = result.get("restored") or []
        removed = result.get("removed_created") or []
        if restored:
            ui.status(f"Undo restored: {', '.join(restored[:12])}")
        if removed:
            ui.status(f"Undo removed created: {', '.join(removed[:12])}")
        for err in result.get("errors") or []:
            ui.error(str(err))
        session.last_turn_touched = set()
        return CommandResult(True)

    if cmd == "/memory":
        ensure_global_memory()
        ui.show_memory("Global memory", load_global_memory())
        proj = load_project_memory_summary(session.workspace)
        ui.show_memory("Project memory", proj or "_(empty — ask the agent to analyze the project.)_")
        return CommandResult(True)

    if cmd == "/project":
        if args and args[0].lower() == "analyze":
            from magent.memory.project_analyzer import run_project_analysis

            ui.status("Project analysis started…")
            result = run_project_analysis(
                session.workspace,
                session.model_id,
                use_llm=True,
                status_cb=ui.status,
            )
            session.refresh_system_prompt()
            ui.status(f"Analysis done. Manifests: {', '.join(result.get('manifests', [])) or 'none'}")
            return CommandResult(True)
        if args and args[0].lower() in ("forget", "clear"):
            from magent.memory.project_history import clear_turn_history

            removed = clear_turn_history(session.workspace)
            session.refresh_system_prompt()
            ui.status(
                f"Cleared {removed} past task(s) and open threads from project memory "
                "(manual notes and project analysis kept)."
            )
            return CommandResult(True)
        root = ensure_project_memory(session.workspace)
        files = list_memory_files(session.workspace)
        ui.status(f"Project memory: {root}")
        ui.status("Files: " + ", ".join(files))
        ui.status("Use /project analyze to re-scan · /project forget to drop past tasks and open threads.")
        return CommandResult(True)

    if cmd == "/edit-evals":
        from magent.tools.run_edit_evals import tool_run_edit_evals

        mode = "plumbing"
        if args:
            sub = args[0].lower()
            if sub in ("plumbing", "suite", "live", "workspace"):
                mode = sub
        result = tool_run_edit_evals(session.workspace, mode=mode, permission=session.permission)
        body = (result.get("output") or result.get("error") or "").strip()
        if result.get("success"):
            ui.status(f"Edit-repair evals ({mode}): passed")
        else:
            ui.error(result.get("error") or "Edit-repair evals failed")
        for line in body.splitlines()[:50]:
            if line.strip():
                ui.activity_note(line.strip()[:400])
        return CommandResult(True)

    if cmd == "/smoke":
        from magent.config import BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE
        from magent.tools.builtin_web_smoke import run_builtin_web_smoke_now

        report = run_builtin_web_smoke_now(
            session.workspace, skip_if_unavailable=BUILTIN_WEB_SMOKE_SKIP_UNAVAILABLE
        )
        for line in report.activity_lines():
            ui.status(line)
        if report.passed:
            if report.hooks_run:
                ui.status("Web smoke: passed")
            elif report.skipped:
                ui.status(f"Web smoke: skipped — {report.skipped[0].get('reason', '?')}")
            else:
                ui.status("Web smoke: nothing to run")
        else:
            err = report.failures[0].get("error", "failed") if report.failures else "failed"
            ui.error(err)
        return CommandResult(True)

    if cmd == "/smokefix":
        from magent.core.smoke_autofix import run_smoke_fixup_command

        run_smoke_fixup_command(session, ui)
        return CommandResult(True)

    if cmd == "/mcp":
        from magent.interface.mcp_commands import handle_mcp_command

        handle_mcp_command(line, args, workspace=session.workspace, ui=ui)
        session.refresh_system_prompt()
        return CommandResult(True)

    if cmd == "/skills":
        from magent.interface.skill_commands import handle_skills_command

        handle_skills_command(args, workspace=session.workspace, ui=ui)
        session.refresh_system_prompt()
        return CommandResult(True)

    if cmd == "/server":
        from magent.core import llama_server

        from magent.config import LM_STUDIO_HOST, MODEL_SERVER_NAME

        force = bool(args and args[0].lower() in ("restart", "hard", "force"))
        if force:
            ui.status(f"Restarting {MODEL_SERVER_NAME} (force)…")
        else:
            ui.status(f"Recovering {MODEL_SERVER_NAME}…")
        err = llama_server.recover_all_running(ui.status, force=force)
        online = lmstudio.is_reachable()
        ui.status(f"{MODEL_SERVER_NAME}: {'online' if online else 'offline'} ({LM_STUDIO_HOST})")
        if err:
            ui.error(err)
        elif online:
            ui.status("Model server ready — resend your last prompt.")
        else:
            ui.status("Still offline — try /serverlog or `/server restart`.")
        return CommandResult(True)

    if cmd in ("/remember", "/forget"):
        from magent.memory.project_notes import forget_note, list_notes, save_note

        if args and session._is_private():
            ui.status("Private session — project notes are not changed.")
        elif args and cmd == "/remember":
            res = save_note(session.workspace, line.strip().split(None, 1)[1], by_user=True)
            session.refresh_system_prompt()
            ui.status(f"Saved: {res['saved']}" if res["success"] else res["error"])
        elif args:
            res = forget_note(session.workspace, " ".join(args))
            session.refresh_system_prompt()
            ui.status(f"Forgotten: {res['forgotten']}" if res["success"] else res["error"])
        else:
            notes = list_notes(session.workspace)
            for i, note in enumerate(notes, 1):
                ui.status(f"{i}. {note}")
            ui.status(
                "Add with /remember <fact>, remove with /forget <number>."
                if notes
                else "No notes for this project yet. Add one with /remember <fact>."
            )
        return CommandResult(True)

    if cmd == "/processes":
        from magent.core.background_processes import listing, stop

        if args and args[0].lower() == "stop":
            done = stop(session.workspace, args[1] if len(args) > 1 else "all")
            ui.status("Stopped " + ", ".join(done["stopped"]) if done["success"] else done["error"])
            return CommandResult(True)
        rows = listing(session.workspace)
        for row in rows:
            where = f" — {row['url']}" if row["url"] else ""
            ui.status(f"{row['id']} {row['status']}: {row['command']}{where}")
        ui.status("Stop with /processes stop [id]." if rows else "No background processes.")
        return CommandResult(True)

    if cmd == "/serverlog":
        from magent.core import llama_server

        vision = False
        count = 30
        if args:
            if args[0].lower() in ("vision", "vlm"):
                vision = True
                if len(args) > 1 and args[1].isdigit():
                    count = int(args[1])
            elif args[0].isdigit():
                count = int(args[0])
                if len(args) > 1 and args[1].lower() in ("vision", "vlm"):
                    vision = True
        tail = llama_server.log_tail(count, vision=vision)
        path = llama_server.VISION_LOG_PATH if vision else llama_server.LOG_PATH
        label = "vision llama-server" if vision else "llama-server"
        if not tail:
            ui.status(
                f"No {label} log at {path} (only written when mAgent starts the server)."
            )
            return CommandResult(True)
        ui.status(f"{label} log — last {count} lines ({path}):")
        for line in tail.splitlines():
            ui.status(f"  {line}")
        return CommandResult(True)

    if cmd == "/doctor":
        from magent.tools.builtin_web_smoke import doctor_web_smoke_lines
        from magent.tools.project_verify import doctor_verify_lines
        from magent.tools.runtime_verify_config import doctor_runtime_verify_lines
        from magent.tools.verification import toolchain_status_lines

        from magent.config import LM_STUDIO_HOST, MODEL_SERVER_NAME
        from magent.tools.status_report import vision_line

        ws = session.workspace.resolve()
        online = lmstudio.is_reachable()
        from magent.core.kit_config import doctor_kit_lines

        for line in doctor_kit_lines():
            ui.status(line)
        from magent.core.llama_profile_doctor import doctor_llama_context_lines

        for line in doctor_llama_context_lines():
            ui.status(line)
        ui.status(f"{MODEL_SERVER_NAME}: {'online' if online else 'offline'} ({LM_STUDIO_HOST})")
        ui.status(f"Workspace: {ws}")
        ui.status(f"Writable: {os.access(ws, os.W_OK)}")
        ui.status(f"Permission: {session.permission.value}")
        for line in doctor_verify_lines(ws):
            ui.status(line)
        for line in doctor_web_smoke_lines():
            ui.status(line)
        for line in doctor_runtime_verify_lines(ws):
            ui.status(line)
        ui.status("Syntax toolchain:")
        for line in toolchain_status_lines():
            ui.status(f"  {line}")
        from magent.config import DOCTOR_TOOL_CALLING_SMOKE, LLM_TIMEOUT_SEC, WRITE_FILE_STREAM_WARN_CHARS
        from magent.core.context_manager import doctor_context_lines
        from magent.core.lmstudio_tool_smoke import doctor_tool_calling_lines
        from magent.core.model_health import doctor_model_lines
        from magent.security.model_trust import doctor_model_trust_lines

        session.trim_messages()
        ui.status(f"{MODEL_SERVER_NAME} HTTP timeout: {LLM_TIMEOUT_SEC}s (MAGENT_LLM_TIMEOUT_SEC).")
        if WRITE_FILE_STREAM_WARN_CHARS > 0:
            ui.status(
                f"Large write_file stream warn: ≥{WRITE_FILE_STREAM_WARN_CHARS} chars "
                "(MAGENT_WRITE_FILE_STREAM_WARN_CHARS)."
            )
        for line in doctor_context_lines(session.messages):
            ui.status(line)
        for line in doctor_model_lines(session.model_id):
            ui.status(line)
        for line in doctor_model_trust_lines():
            ui.status(line)
        ui.status(vision_line(session.model_id))
        if DOCTOR_TOOL_CALLING_SMOKE:
            ui.status(f"Running tool API smoke (one {MODEL_SERVER_NAME} call)…")
            for line in doctor_tool_calling_lines(session.model_id):
                ui.status(line)
        else:
            ui.status("Tool API smoke: skipped (MAGENT_DOCTOR_TOOL_SMOKE=0).")
        ctx_tok = loaded_context_tokens(session.model_id)
        if ctx_tok:
            ui.status(f"{MODEL_SERVER_NAME} context length: {ctx_tok} tokens (for {session.model_id}).")
        return CommandResult(True)

    if cmd == "/verify":
        from magent.config import VERIFY_GATE_SKIP_WITHOUT_FULL
        from magent.tools.project_verify import (
            evaluate_verify_gate,
            hooks_for_edit,
            load_verify_hooks,
            verify_config_path,
        )

        path = verify_config_path(session.workspace)
        if not path.is_file():
            ui.status("No .local-agent/verify.yaml — see docs/examples/verify.yaml.example")
            return CommandResult(True)
        hooks, err = load_verify_hooks(session.workspace)
        if err:
            ui.error(err)
            return CommandResult(True)
        ui.status(f"Config: {path}")
        for i, h in enumerate(hooks, 1):
            match = f" match={h.match!r}" if h.match else " (always when gate runs)"
            ui.status(f"  [{i}] {h.name}{match}")
            ui.status(f"      $ {h.command[:120]}")
        if args and args[0].lower() in ("run", "now", "test"):
            touched = args[1:] if len(args) > 1 else ["."]
            report = evaluate_verify_gate(
                session.workspace,
                touched,
                permission=session.permission,
                skip_without_full=VERIFY_GATE_SKIP_WITHOUT_FULL,
            )
            for line in report.activity_lines():
                ui.status(line)
            if report.failures:
                ui.error(report.failures[0].get("error", "verify failed"))
        elif args:
            matched = hooks_for_edit(hooks, args)
            ui.status(f"Hooks matching {args}: {len(matched)}")
        return CommandResult(True)

    if cmd == "/verbose":
        if args and args[0].lower() in ("on", "1", "true", "yes"):
            session.stream_verbose = True
        elif args and args[0].lower() in ("off", "0", "false", "no"):
            session.stream_verbose = False
        else:
            session.stream_verbose = not session.stream_verbose
        config.STREAM_VERBOSE = session.stream_verbose
        from magent.core.user_settings import _spec_by_key, set_value

        spec = _spec_by_key().get("stream_verbose")
        if spec:
            set_value(spec, session.stream_verbose)
        state = "on" if session.stream_verbose else "off"
        ui.status(
            f"Stream verbose {state} (saved) — default is on; activity log shows more model text while steps run. "
            "When the model picks a tool, mAgent prints the full narrative line first."
        )
        return CommandResult(True)

    if cmd == "/settings":
        from magent.core.user_settings import (
            SETTING_REGISTRY,
            get_value,
            reset_to_defaults,
            set_value,
            _spec_by_key,
        )

        if args and args[0].lower() == "reset":
            reset_to_defaults()
            session.refresh_system_prompt()
            ui.status("Settings reset to defaults. Textual UI: use sidebar switches or Ctrl+Shift+S.")
            return CommandResult(True)
        if len(args) >= 2:
            key = args[0].lower()
            spec = _spec_by_key().get(key)
            if not spec:
                for s in SETTING_REGISTRY:
                    if s.config_name.lower() == key:
                        spec = s
                        break
            if not spec:
                ui.error(f"Unknown setting {args[0]!r}. Use /settings for keys.")
                return CommandResult(True)
            raw = args[1].lower()
            if spec.kind == "bool":
                val = raw in ("1", "on", "true", "yes")
            else:
                try:
                    val = int(args[1])
                except ValueError:
                    ui.error(f"Need integer for {spec.key}: {spec.int_choices}")
                    return CommandResult(True)
            set_value(spec, val)
            if spec.config_name == "SYSTEM_PROMPT_WEB_RULES":
                session.refresh_system_prompt()
            ui.status(f"{spec.label} → {get_value(spec)}")
            return CommandResult(True)
        by_cat: dict[str, list] = {}
        for s in SETTING_REGISTRY:
            by_cat.setdefault(s.category, []).append(s)
        for cat, specs in by_cat.items():
            ui.status(f"── {cat} ──")
            for s in specs:
                ui.status(f"  {s.key} = {get_value(s)}  ({s.label})")
        ui.status(
            "Change: /settings <key> on|off|<int>  ·  /settings reset  ·  "
            "Textual UI: left sidebar (persisted in .local-agent/ui_settings.json)"
        )
        return CommandResult(True)

    if cmd == "/usage":
        from magent.core.usage import SESSION

        for line in SESSION.lines():
            ui.status(line)
        return CommandResult(True)

    if cmd == "/internet":
        from magent.security import internet

        sub = args[0].lower() if args else "status"
        if sub in internet.MODES:
            internet.set_mode(sub, persist="--once" not in [a.lower() for a in args[1:]])
            approved = getattr(session, "internet_approved", None)
            if sub == "off" and approved is not None:
                approved.clear()
            ui.status(internet.status_line())
            return CommandResult(True)
        if sub == "log":
            if len(args) > 1 and args[1].lower() == "clear":
                internet.clear_log()
                ui.status("Internet activity log cleared.")
                return CommandResult(True)
            for line in internet.log_lines():
                ui.status(line)
            return CommandResult(True)
        if sub == "status":
            from magent.tools.web_search import search_backend

            ui.status(internet.status_line())
            approved = getattr(session, "internet_approved", set())
            ui.status(f"Search: {search_backend()} · approved this session: {len(approved)}")
            ui.status("Use: /internet off | ask | on [--once]  ·  /internet log [clear]")
            return CommandResult(True)
        ui.error("Use: /internet off | ask | on [--once] | status | log [clear]")
        return CommandResult(True)

    if cmd == "/provider":
        from magent.core.provider_switch import provider_rows, switch_provider

        sub = args[0].lower() if args else "list"
        if sub == "use" and len(args) >= 2:
            if session.turn_running:
                ui.error("Wait for the current turn to finish, then switch provider.")
                return CommandResult(True)
            res = switch_provider(session, args[1], confirm=ui.confirm_action, status=ui.status)
            (ui.status if res.ok else ui.error)(res.message)
            return CommandResult(True)
        if sub == "test":
            from magent.core.provider_cli import test_lines

            for ok, line in test_lines(args[1] if len(args) > 1 else ""):
                (ui.status if ok else ui.error)(line)
            return CommandResult(True)
        if sub == "key":
            ui.status("Type keys in a terminal so they stay hidden:  magent provider key NAME")
            return CommandResult(True)
        for row in provider_rows():
            mark = "*" if row["active"] else " "
            model = f"  model={row['model']}" if row["model"] else ""
            ui.status(f" {mark} {row['name']:<12} {row['kind']:<18} {row['label']:<16} {row['where']}{model}")
            if row["problem"]:
                ui.status(f"     ! {row['problem']}")
        ui.status("Switch: /provider use NAME  ·  check: /provider test [NAME]  ·  add: config.toml (docs/PROVIDERS.md)")
        return CommandResult(True)

    if cmd == "/status":
        from magent.core.context_manager import estimate_message_chars
        from magent.core.llm_stream_stats import chars_to_token_estimate
        from magent.tools.project_verify import doctor_verify_lines
        from magent.tools.status_report import (
            last_turn_lines,
            last_turn_mode_lines,
            project_rules_line,
            trust_config_lines,
            vision_line,
        )
        from magent.tools.verification import toolchain_status_lines

        from magent.config import LM_STUDIO_HOST, MODEL_SERVER_NAME

        online = lmstudio.is_reachable()
        ui.status(f"{MODEL_SERVER_NAME}: {'online' if online else 'offline'} ({LM_STUDIO_HOST})")
        ui.status(f"Model: {session.model_id}")
        ui.status(vision_line(session.model_id))
        ui.status(f"Workspace: {session.workspace.resolve()}")
        ui.status(f"Permission: {session.permission.value}")
        ui.status(f"Stream verbose: {'on' if session.stream_verbose else 'off'} (/verbose)")
        sid = session.session_record.id if session.session_record else "—"
        ui.status(f"Session: {sid}")
        ui.status(f"Messages in context: {len(session.messages)}")
        ui.status(
            f"Context estimate: ~{chars_to_token_estimate(estimate_message_chars(session.messages))} tokens"
        )
        ctx_tok = loaded_context_tokens(session.model_id)
        if ctx_tok:
            ui.status(f"Server n_ctx (effective): {ctx_tok}")
        from magent.core.llama_profile_doctor import doctor_llama_context_lines

        for line in doctor_llama_context_lines():
            ui.status(line)
        ui.status(project_rules_line(session.workspace))
        ui.status(f"Global memory file: {GLOBAL_FILE}")
        ui.status("Trust gates:")
        for line in trust_config_lines():
            ui.status(f"  {line}")
        for line in last_turn_mode_lines(session.last_turn_mode):
            ui.status(line)
        for line in last_turn_lines(session.last_turn_trust):
            ui.status(line)
        for line in doctor_verify_lines(session.workspace):
            ui.status(f"  {line}")
        ui.status("Syntax toolchain:")
        for line in toolchain_status_lines():
            ui.status(f"  {line}")
        return CommandResult(True)

    if cmd == "/plan":
        if args and args[0].lower() in ("off", "0", "false", "act"):
            set_agent_mode(session, "act")
        elif args and args[0].lower() in ("on", "1", "true"):
            set_agent_mode(session, "plan")
        else:
            set_agent_mode(session, "act" if session.planning_mode else "plan")
        _rebuild_messages(session)
        ui.status(mode_status_line(session))
        return CommandResult(True)

    if cmd == "/ask":
        if args and args[0].lower() in ("off", "0", "false", "act"):
            set_agent_mode(session, "act")
        elif args and args[0].lower() in ("on", "1", "true"):
            set_agent_mode(session, "ask")
        else:
            set_agent_mode(session, "act" if session.ask_mode else "ask")
        _rebuild_messages(session)
        ui.status(mode_status_line(session))
        return CommandResult(True)

    if cmd == "/act":
        set_agent_mode(session, "act")
        _rebuild_messages(session)
        ui.status(f"{mode_status_line(session)} Send your instruction or 'execute the plan'.")
        return CommandResult(True)

    if cmd == "/attach":
        if not args:
            if session.pending_images:
                for p in session.pending_images:
                    ui.status(f"Pending attach: {p.name}")
                return CommandResult(True)
            path, err = save_clipboard_image(session.workspace)
            if path and not err:
                session.pending_images.append(path)
                ui.status(
                    f"Attached {path.name} from clipboard — {screenshot_shortcut()} first, "
                    "then /attach or Ctrl+Shift+V."
                )
                return CommandResult(True)
            ui.status(
                f"Images cannot be Ctrl+V pasted into a terminal. Copy a screenshot ({screenshot_shortcut()}), "
                "then /attach clipboard, /attach alone, or Ctrl+Shift+V. "
                f"Or: /attach {example_image_path()} — or paste a quoted path in your task text."
            )
            if err:
                ui.error(err)
            return CommandResult(True)
        sub = args[0].lower()
        if sub == "clear":
            session.pending_images.clear()
            ui.status("Cleared pending images.")
            return CommandResult(True)
        if sub == "clipboard":
            path, err = save_clipboard_image(session.workspace)
        else:
            path, err = import_image_file(session.workspace, Path(shlex.join(args)))
        if err:
            ui.error(err)
            return CommandResult(True)
        assert path is not None
        session.pending_images.append(path)
        ui.status(
            f"Attached {path.name} — sent with your next message "
            f"(vision bridge via MAGENT_VISION_LLAMA_MODEL, loaded only for the image)."
        )
        return CommandResult(True)

    if cmd == "/permissions":
        # AUTONOMOUS is never reached by cycling — only by name (/permissions autonomous).
        order = [PermissionMode.READ_ONLY, PermissionMode.EDIT, PermissionMode.FULL]
        if args:
            wanted = args[0].lower().strip().replace("-", "_")
            aliases = {"read": "read_only", "readonly": "read_only", "ro": "read_only", "auto": "autonomous"}
            try:
                target = PermissionMode(aliases.get(wanted, wanted))
            except ValueError:
                ui.error("Usage: /permissions [read_only|edit|full|autonomous]")
                return CommandResult(True)
            if session.ask_mode:
                session.permission_stash = target
                session.permission = PermissionMode.READ_ONLY
            else:
                session.permission = target
            _rebuild_messages(session)
            if target == PermissionMode.AUTONOMOUS:
                ui.status(
                    "⚠ AUTONOMOUS — no Allow/Deny prompts. Edits, shell and local installs in "
                    f"{session.workspace} run unattended; secrets, outside paths, git push, sudo "
                    "and global installs are refused automatically. /permissions edit to end."
                )
            else:
                ui.status(f"Permission → {target.value}")
            return CommandResult(True)
        if session.ask_mode:
            stash = session.permission_stash or PermissionMode.EDIT
            idx = order.index(stash) if stash in order else len(order) - 1
            session.permission_stash = order[(idx + 1) % len(order)]
            session.permission = PermissionMode.READ_ONLY
            _rebuild_messages(session)
            ui.status(
                f"ASK mode — disk access READ ONLY; after /act → {session.permission_stash.value}"
            )
            return CommandResult(True)
        idx = order.index(session.permission) if session.permission in order else len(order) - 1
        session.permission = order[(idx + 1) % len(order)]
        _rebuild_messages(session)
        ui.status(f"Permission → {session.permission.value}")
        return CommandResult(True)

    if cmd == "/workspace":
        if args:
            path = Path(args[0] if len(args) == 1 else " ".join(args)).expanduser()
            if not path.is_dir():
                ui.error(f"Not a directory: {path}")
                return CommandResult(True)
            session.workspace = path.resolve()
            session.backups = BackupStore(session.workspace)
            ensure_project_memory(session.workspace)
            _rebuild_messages(session)
            ui.status(f"Workspace → {session.workspace}")
        else:
            ui.status(f"Workspace: {session.workspace.resolve()}")
        return CommandResult(True)

    if cmd == "/model":
        from magent.config import (
            MODEL_SERVER_NAME,
            model_list_help_line,
            model_preload_suffix,
            model_sync_empty_message,
            model_sync_switch_hint,
        )

        try:
            llms = lmstudio.list_llms()
        except Exception as e:
            ui.error(f"Cannot reach {MODEL_SERVER_NAME}: {e}")
            return CommandResult(True)
        if not args:
            ui.models_table(llms, session.model_id)
            ui.status(model_list_help_line())
            return CommandResult(True)
        if args[0].lower() == "audit":
            from magent.config import LLAMA_MODEL_PATH, MODEL_TRUST_HASH_ON_AUDIT
            from magent.security.model_trust import audit_local_gguf

            sub = args[1].lower() if len(args) > 1 else ""
            want_hash = sub in ("hash", "full") or (sub == "" and MODEL_TRUST_HASH_ON_AUDIT)
            if sub and sub not in ("hash", "full", "quick"):
                ui.error("Usage: /model audit [quick|hash] — hash = full SHA256 (slow)")
                return CommandResult(True)
            if sub == "quick":
                want_hash = False
            if not LLAMA_MODEL_PATH:
                ui.status("Model audit: set MAGENT_LLAMA_MODEL (llama-server path to your GGUF).")
                return CommandResult(True)
            if want_hash:
                ui.status("Computing SHA256 (large files take ~1 min)…")
            rep = audit_local_gguf(compute_hash=want_hash)
            if rep is None:
                ui.status("Model trust checks are off (MAGENT_MODEL_TRUST=0).")
                return CommandResult(True)
            for line in rep.doctor_lines(verbose=want_hash):
                ui.status(line)
            return CommandResult(True)
        if args[0].lower() == "sync":
            loaded = [m for m in llms if m.loaded]
            if not loaded:
                ui.status(model_sync_empty_message())
                return CommandResult(True)
            if len(loaded) == 1:
                session.model_id = loaded[0].id
                session.persist()
                ui.status(f"Synced agent → {loaded[0].id}. {model_sync_switch_hint()}")
                return CommandResult(True)
            ui.models_table(llms, session.model_id)
            ui.status("Several models are loaded — pick one with `/model <#>` or `/model <partial-name>`.")
            return CommandResult(True)
        try:
            new_id = lmstudio.resolve_llm_choice(args[0], llms)
        except ValueError as e:
            ui.error(str(e))
            return CommandResult(True)
        session.model_id = new_id
        load_msg = ""
        try:
            lmstudio.ensure_model_loaded(new_id)
            load_msg = model_preload_suffix(success=True)
        except Exception as e:
            load_msg = model_preload_suffix(success=False, error=str(e))
        session.persist()
        ui.status(
            f"Model → {new_id}{load_msg}. "
            "Esc stops the current task; /model alone does not cancel an in-progress turn."
        )
        return CommandResult(True)

    ui.error(f"Unknown command: {cmd}. Try /help")
    return CommandResult(True)
