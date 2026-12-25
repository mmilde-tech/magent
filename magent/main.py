# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

#!/usr/bin/env python3
"""mAgent — interactive terminal agent (local llama-server + optional VLM, or LM Studio)."""

from __future__ import annotations

from prompt_toolkit import PromptSession
from prompt_toolkit.history import FileHistory

from magent.config import AGENT_STATE_DIR
from magent.core.persist_ui import report_persist_to_ui
from magent.core.startup import bootstrap, parse_args
from magent.core.terminal_env import configure_stdio_utf8
from magent.interface.commands import handle_slash_command
from magent.interface.terminal_ui import AgentUI, console, prompt_markup
from magent.interface.textual_app import run_textual_app
from magent.memory.project_memory import load_project_memory_summary


def main_classic(session, model_id, workspace, permission, lm_online) -> int:
    ui = AgentUI()
    ui.show_splash(
        model_id=model_id,
        workspace=workspace,
        permission=permission,
        lm_online=lm_online,
    )
    for note in session.startup_notices:
        ui.error(note)
    session.startup_notices.clear()
    if load_project_memory_summary(workspace):
        ui.status("Project memory loaded.")
    else:
        ui.status("Tip: /project analyze to refresh memory.")

    history_path = AGENT_STATE_DIR / "input_history"
    prompt_session = PromptSession(history=FileHistory(str(history_path)), multiline=False)
    console.print("[muted]Classic UI.[/] Use [accent]run.bat[/] without [accent]--classic[/] for full-screen layout.\n")
    console.print("[muted]Ready.[/] Describe a task or [accent]/help[/].\n")

    while True:
        try:
            line = prompt_session.prompt(prompt_markup()).strip()
        except (EOFError, KeyboardInterrupt):
            report_persist_to_ui(ui, session.persist())
            from magent.core import llama_server

            llama_server.shutdown_on_agent_exit()
            console.print("\n[muted]Goodbye.[/]")
            return 0

        if not line:
            continue

        if line.startswith("/"):
            result = handle_slash_command(line, session=session, ui=ui)
            if result.should_exit:
                from magent.core import llama_server

                llama_server.shutdown_on_agent_exit()
                console.print("[muted]Goodbye.[/]")
                return 0
            continue

        ui.user_input_echo(line)
        images = list(session.pending_images)
        session.pending_images.clear()
        try:
            run = session.run_turn(line, ui, image_paths=images)
        except Exception as exc:
            from magent.core.execution_loop import AgentRunResult
            from magent.core.turn_repair import repair_orphan_tool_calls

            try:
                session.messages = repair_orphan_tool_calls(session.messages)
            except Exception:
                pass
            run = AgentRunResult(False, error=str(exc))
            ui.error(f"Unexpected agent error: {exc}")
        report_persist_to_ui(ui, session.persist(last_user_preview=line, run=run))
        try:
            session.record_turn_to_project_memory(line, run)
            session.refresh_system_prompt()
        except OSError:
            pass
        if run.error:
            ui.error(run.error)
        elif run.finished and not run.assistant_text:
            ui.status("Done (no text response).")


def main() -> int:
    configure_stdio_utf8()
    args = parse_args()
    use_classic = args.classic and not args.tui

    def status(msg: str) -> None:
        if use_classic:
            console.print(f"[dim]{msg}[/]")

    session, model_id, workspace, permission, lm_online, err = bootstrap(
        args, status_cb=status if use_classic else None
    )
    if err:
        if use_classic:
            AgentUI().error(err)
        else:
            import sys

            print(err, file=sys.stderr)
        return 1

    assert session and model_id and workspace and permission is not None

    if use_classic:
        return main_classic(session, model_id, workspace, permission, lm_online)

    run_textual_app(
        session,
        model_id=model_id,
        workspace=workspace,
        permission=permission,
        lm_online=lm_online,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
