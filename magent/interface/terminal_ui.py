# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

from rich import box
from rich.console import Console, Group
from rich.markdown import Markdown
from rich.padding import Padding
from rich.panel import Panel
from rich.rule import Rule
from rich.style import Style
from rich.text import Text
from rich.theme import Theme

from magent.config import MODEL_SERVER_NAME, PermissionMode
from magent.interface.chat_palette import DISPLAY_NAME
from magent.core import lmstudio
from magent.core.terminal_env import is_modern_terminal
from magent.security.package_install import PackageInstallRequest, format_package_install_prompt
from magent.security.permissions import mode_label

THEME = Theme(
    {
        "banner.title": "bold #E8DCC8",
        "banner.sub": "#A8A29E",
        "status.ok": "bold #7DD3A0",
        "status.bad": "bold #F87171",
        "status.warn": "bold #FBBF24",
        "user.label": "bold #93C5FD",
        "agent.label": "bold #C4B5FD",
        "tool.label": "bold #5EEAD4",
        "muted": "dim #78716C",
        "accent": "#F97316",
    }
)

def panel_box():
    """ASCII borders in legacy PowerShell/cmd; smooth Unicode in Windows Terminal."""
    return box.ROUNDED if is_modern_terminal() else box.ASCII


def prompt_markup():
    from prompt_toolkit.formatted_text import HTML

    if is_modern_terminal():
        return HTML("<b><ansicyan>&#x276F;</ansicyan></b> ")
    return HTML("<b><ansicyan>&gt;</ansicyan></b> ")


_CONSOLE_LEGACY = not is_modern_terminal()
console = Console(
    theme=THEME,
    highlight=False,
    legacy_windows=_CONSOLE_LEGACY,
    emoji=not _CONSOLE_LEGACY,
)


class AgentUI:
    def __init__(self) -> None:
        self._streaming = False
        self._stream_buffer = ""
        self._live_line_started = False

    def show_splash(
        self,
        *,
        model_id: str | None,
        workspace: Path,
        permission: PermissionMode,
        lm_online: bool,
    ) -> None:
        from magent.config import MODEL_SERVER_NAME, model_loaded_suffix

        model_line = model_id if model_id else ("—" if lm_online else f"{MODEL_SERVER_NAME} offline")
        loaded = ""
        if model_id and lm_online:
            try:
                for m in lmstudio.list_llms():
                    if m.id == model_id:
                        loaded = model_loaded_suffix(loaded=m.loaded)
                        break
            except Exception:
                pass

        status = Text()
        status.append(f"{MODEL_SERVER_NAME}: ", style="muted")
        status.append("Connected\n" if lm_online else "Not reachable\n", style="status.ok" if lm_online else "status.bad")
        status.append("Model: ", style="muted")
        status.append(f"{model_line}{loaded}\n", style="banner.title")
        status.append("Workspace: ", style="muted")
        status.append(f"{workspace.resolve()}\n", style="banner.title")
        status.append("Permission: ", style="muted")
        status.append(f"{mode_label(permission)}\n", style="status.warn" if permission != PermissionMode.READ_ONLY else "muted")

        body = Group(
            Text("Local AI coding environment", style="banner.sub"),
            Rule(style="dim"),
            status,
            Text("Type a task in plain English, or /help for commands.", style="muted"),
        )
        console.print()
        console.print(
            Panel(
                Padding(body, (0, 1)),
                title="[banner.title]LOCAL CODE AGENT[/]",
                border_style="#44403C",
                box=panel_box(),
                padding=(1, 2),
            )
        )
        console.print()

    def user_input_echo(self, text: str) -> None:
        console.print()
        console.print(
            Panel(Text(text), title="[user.label]You[/]", border_style="#3B82F6", box=panel_box(), padding=(0, 1))
        )

    def assistant_message(self, text: str) -> None:
        console.print()
        console.print(
            Panel(
                Markdown(text) if _looks_markdown(text) else Text(text),
                title=f"[agent.label]{DISPLAY_NAME}[/]",
                border_style="#8B5CF6",
                box=panel_box(),
                padding=(0, 1),
            )
        )

    def status(self, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        console.print(f"[muted][{ts}][/] {message}")

    def begin_turn_activity(self) -> None:
        pass

    def end_turn_activity(self) -> None:
        pass

    def llm_wait_start(
        self, step: int, model_id: str, *, context_tokens_est: int = 0
    ) -> None:
        extra = f" · ctx ~{context_tokens_est // 1000}k tok" if context_tokens_est else ""
        self.status(f"{MODEL_SERVER_NAME} thinking (step {step}) — {model_id}{extra}")

    def llm_wait_tick(self, elapsed_sec: int, step: int, model_id: str) -> None:
        self.status(f"Still thinking… {elapsed_sec}s (step {step}, {model_id})")

    def llm_wait_end(self) -> None:
        pass

    def llm_live_preview(self, hint: str, step: int, model_id: str, *, progress=None) -> None:
        from magent.config import LLM_SHOW_STREAM_TOKENS
        from magent.core.llm_stream_stats import progress_status_suffix

        extra = ""
        if LLM_SHOW_STREAM_TOKENS and progress:
            suffix = progress_status_suffix(progress)
            if suffix:
                extra = f" · {suffix}"
        self.status(f"[step {step}]{extra} {hint}")

    def activity_note(self, message: str) -> None:
        self.status(message)

    def step_timeline_event(self, event: str, label: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self.status(f"{ts} │ {label}")

    def fix_plan_update(self, state: object | None) -> None:
        from magent.core.fix_plan import FixPlanState, fix_plan_sidebar_markup

        if not isinstance(state, FixPlanState) or not state.issues:
            return
        for line in state.sidebar_lines():
            self.status(f"Fix plan · {line}")

    def verify_gate_summary(self, report) -> None:
        if not hasattr(report, "activity_lines"):
            return
        for line in report.activity_lines():
            if line.startswith("FAIL"):
                style = "status.bad"
            elif line.startswith("NOTE"):
                style = "muted"
            elif line.startswith("SKIP"):
                style = "status.warn"
            elif line.startswith("OK") or "passed" in line.lower():
                style = "status.ok"
            else:
                style = "muted"
            console.print(f"[{style}]{line}[/]")

    def syntax_gate_summary(self, report) -> None:
        from magent.tools.verification import SyntaxGateReport

        if not isinstance(report, SyntaxGateReport):
            return
        for line in report.activity_lines():
            if line.startswith("FAIL"):
                style = "status.bad"
            elif line.startswith("UNKNOWN"):
                style = "status.warn"
            elif line.startswith("Gate:") and "all edited" in line:
                style = "status.ok"
            elif line.startswith("Gate:"):
                style = "status.warn"
            else:
                style = "muted"
            console.print(f"[{style}]{line}[/]")

    def read_before_edit_summary(self, report) -> None:
        if not hasattr(report, "activity_lines"):
            return
        for line in report.activity_lines():
            if "FAIL" in line:
                style = "status.bad"
            elif "passed" in line.lower():
                style = "status.ok"
            else:
                style = "muted"
            console.print(f"[{style}]{line}[/]")

    def delivery_gate_summary(self, report) -> None:
        if not hasattr(report, "activity_lines"):
            return
        for line in report.activity_lines():
            if line.startswith("Delivery gate: FAIL"):
                style = "status.bad"
            elif "passed" in line.lower():
                style = "status.ok"
            else:
                style = "muted"
            console.print(f"[{style}]{line}[/]")

    def turn_completion_summary(
        self,
        *,
        modified_paths: list[str],
        trust,
        path_crosscheck: str | None = None,
        explore_read_turn: bool = False,
        mode_footer: str | None = None,
        fuzzy_edits: list[dict[str, str]] | None = None,
    ) -> None:
        from magent.core.turn_completion import format_turn_completion_block

        body = format_turn_completion_block(
            modified_paths,
            trust,
            path_crosscheck=path_crosscheck,
            explore_read_turn=explore_read_turn,
            mode_footer=mode_footer,
            fuzzy_edits=fuzzy_edits,
        )
        console.print()
        console.print(
            Panel(
                Text(body),
                title="[status.ok]Completion[/]",
                border_style="#7DD3A0",
                box=panel_box(),
                padding=(0, 1),
            )
        )

    def iteration_start(self, n: int) -> None:
        self.status(f"Step {n}…")

    def tool_call(self, name: str, args: str) -> None:
        try:
            pretty = json.dumps(json.loads(args), indent=2, ensure_ascii=False)
        except json.JSONDecodeError:
            pretty = args
        body = Text(pretty, style="dim")
        arrow = ">" if _CONSOLE_LEGACY else ">"
        console.print(
            Panel(
                body,
                title=f"[tool.label]{arrow} {name}[/]",
                border_style="#14B8A6",
                box=box.ASCII if _CONSOLE_LEGACY else box.SIMPLE,
            )
        )

    def tool_result(self, name: str, result: dict) -> None:
        ok = result.get("success", False)
        mark = "ok" if ok else "x"
        title = f"[{'status.ok' if ok else 'status.bad'}]{mark} {name}[/]"
        preview = json.dumps(result, indent=2, ensure_ascii=False)
        if len(preview) > 1200:
            preview = preview[:1200] + "\n… (truncated)"
        console.print(
            Panel(Text(preview, style="dim"), title=title, border_style="dim", box=box.ASCII if _CONSOLE_LEGACY else box.SIMPLE)
        )

    def stream_token(self, token: str) -> None:
        if not self._streaming:
            self._streaming = True
            self._stream_buffer = ""
            console.print()
            console.print(f"[agent.label]{DISPLAY_NAME}[/] ", end="")
            self._live_line_started = True
        self._stream_buffer += token
        console.print(token, end="", style="")

    def end_stream(self) -> None:
        if self._live_line_started:
            console.print()
            if self._stream_buffer.strip():
                console.print(
                    Panel(
                        Markdown(self._stream_buffer) if _looks_markdown(self._stream_buffer) else Text(self._stream_buffer),
                        border_style="#8B5CF6",
                        box=panel_box(),
                    )
                )
        self._streaming = False
        self._stream_buffer = ""
        self._live_line_started = False

    def confirm_action(self, reason: str) -> bool:
        console.print()
        console.print(Panel(Text(reason, style="status.warn"), title="Confirm", border_style="#F59E0B", box=panel_box()))
        try:
            answer = console.input("[muted]Allow? [y/N]: [/]").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return answer in ("y", "yes")

    def confirm_full_shell(self, reason: str) -> bool:
        return self.confirm_action(reason)

    def confirm_project_test_run(self, reason: str, command: str) -> str:
        from magent.core.project_test_consent import ConsentChoice

        console.print()
        console.print(
            Panel(Text(reason, style="status.warn"), title="Project tests", border_style="#F59E0B", box=panel_box())
        )
        try:
            answer = console.input(
                "[muted][y] this session · [a] always · [n] never · other = cancel: [/]"
            ).strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "cancel"
        if answer in ("a", "always"):
            return "always"
        if answer in ("n", "never"):
            return "never"
        if answer in ("y", "yes", ""):
            return "once"
        return "cancel"

    def confirm_skill_use(self, reason: str) -> str:
        console.print()
        console.print(Panel(Text(reason, style="status.warn"), title="Skill", border_style="#F59E0B", box=panel_box()))
        try:
            answer = console.input("[muted][y] yes · [a] always · [n] no: [/]").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return "cancel"
        if answer in ("a", "always"):
            return "always"
        if answer in ("y", "yes"):
            return "once"
        return "cancel"

    def confirm_package_install(self, req: PackageInstallRequest, reason: str) -> bool:
        console.print()
        body = Text(reason if reason else format_package_install_prompt(req))
        console.print(
            Panel(
                body,
                title="[status.warn]Package install[/]",
                border_style="#F59E0B",
                box=panel_box(),
            )
        )
        if req.global_install:
            console.print("[status.bad]Warning: global/user install — affects more than this project.[/]")
        try:
            answer = console.input("[muted]Install packages? [y/N]: [/]").strip().lower()
        except (EOFError, KeyboardInterrupt):
            return False
        return answer in ("y", "yes")

    def error(self, message: str) -> None:
        console.print(Panel(Text(message, style="status.bad"), title="Error", border_style="red", box=panel_box()))

    def models_table(self, llms: list[lmstudio.LlmInfo], current: str | None) -> None:
        lines = []
        for i, m in enumerate(llms, 1):
            tags = []
            if m.loaded:
                tags.append("loaded")
            if current and m.id == current:
                tags.append("current")
            suffix = f"  ({', '.join(tags)})" if tags else ""
            lines.append(f"  [{i}] {m.id}{suffix}")
        console.print(
            Panel("\n".join(lines), title=f"{MODEL_SERVER_NAME} models", border_style="dim", box=panel_box())
        )

    def sessions_table(self, rows: list[dict[str, str]], current_id: str | None) -> None:
        if not rows:
            self.status("No saved sessions yet.")
            return
        lines = []
        for r in rows:
            mark = " ◀" if current_id and r.get("id") == current_id else ""
            lines.append(f"  {r.get('id')}  {r.get('title','')[:40]}  {r.get('updated_at','')[:19]}{mark}")
        console.print(Panel("\n".join(lines), title="Sessions", border_style="dim", box=panel_box()))

    def show_diff(self, text: str) -> None:
        from rich.syntax import Syntax

        console.print(Panel(Syntax(text, "diff", theme="monokai", word_wrap=True), title="Diff", box=panel_box()))

    def show_edit_diff(self, info: dict) -> None:
        from magent.config import MAX_EDIT_DIFF_LINES
        from magent.security.diff_format import format_diff_markup, truncate_unified_diff

        path = info.get("path", "?")
        raw = info.get("diff", "")
        if raw in ("(no textual difference)", "(no backup — file was not modified via agent yet)"):
            self.status(f"{path} — {raw}")
            return
        added = int(info.get("lines_added", 0))
        removed = int(info.get("lines_removed", 0))
        body, truncated = truncate_unified_diff(raw, MAX_EDIT_DIFF_LINES, path=path)
        title = f"[tool.label]{path}[/]  [status.ok]+{added}[/]  [status.bad]-{removed}[/]"
        if truncated:
            title += "  [muted](truncated)[/]"
        console.print(
            Panel(
                Text.from_markup(format_diff_markup(body)),
                title=title,
                border_style="#14B8A6",
                box=panel_box(),
                padding=(0, 1),
            )
        )

    def show_memory(self, title: str, body: str) -> None:
        preview = body if len(body) < 4000 else body[:4000] + "\n…"
        console.print(Panel(Markdown(preview) if _looks_markdown(preview) else Text(preview), title=title, box=panel_box()))

    def help_text(self) -> None:
        body = """\
**Commands** (prefix with `/`)

| Command | Description |
|---------|-------------|
| `/help` | Show this help |
| `/model` | List model aliases; `/model qwen` to switch |
| `/model audit` | GGUF metadata + template trust check (add `hash` for SHA256) |
| `/model sync` | Match the agent to the server's active model |
| `/plan` | Toggle PLAN (outline, no tools) |
| `/ask` | Toggle ASK (read-only tools; explains / explores) |
| `/act` | ACT mode — full tools (execute a plan or apply fixes) |
| `/attach <path>` | Image with next message (vision bridge) |
| `/attach clipboard` | Windows screenshot from clipboard |
| `/attach clear` | Drop pending images |
| *(in task text)* | `"C:\\path\\file.png" describe the image` — quoted path + intent (see QUICKSTART) |
| `/workspace [path]` | Show or change workspace |
| `/permissions` | Cycle read-only → edit → full (shell needs **full**); `/permissions autonomous` = no prompts (unattended runs) |
| `/clear` | Clear conversation |
| `/new` | New session id (saved separately) |
| `/sessions` | List saved sessions |
| `/resume <id>` | Load a saved session |
| `/history` | Recent file changes this session |
| `/diff [path]` | Diff vs last backup |
| `/rollback <path>` | Restore file from last backup |
| `/undo` | Revert all files changed on the last turn |
| `/memory` | Global + project memory |
| `/project` | Project memory paths |
| `/project analyze` | Re-scan workspace + LLM refine memory |
| `/project forget` | Drop past tasks + open threads from memory (keeps manual notes) |
| `/doctor` | Health: model server (llama or LM Studio), workspace, verify.yaml, runtime-verify.yaml, Playwright |
| `/provider` | Model providers: list, `use NAME` (switch now), `test [NAME]` |
| `/usage` | Tokens this session per provider/model, cache use, estimated cloud cost |
| `/internet off / ask / on` | Internet switch: off = private (nothing online, no cloud models), ask = approve each online action, on = search/fetch freely (push, installs still ask). `status`, `log` |
| `/mcp` | MCP servers: list, add, sign in, tools (`/mcp help`) |
| `/skills` | Your skills and Anthropic's public skills; `always` / `ask` / `remove <name>` (`/skills help`) |
| `/server` | Recover crashed llama-server without quitting mAgent (`/server restart` = force) |
| `/remember [fact]` | Save a lasting note about this project, or list the notes |
| `/forget <number>` | Remove a note |
| `/processes [stop [id]]` | List or stop apps mAgent runs in the background |
| `/serverlog [N]` | Last N lines of the llama-server log (default 30) |
| `/smoke` | Built-in headless browser smoke (mAgent Playwright; not npm) |
| `/smokefix` | Autofix + focused agent pass for contrast/theme failures |
| `/edit-evals [plumbing\\|workspace\\|suite\\|live]` | Verify edits / project checks (any workspace) |
| `/verify` | List project hooks; `/verify run` runs them (FULL) |
| `/status` | Model server, session, syntax toolchain (Node/tsc/esbuild) |
| `/verbose` | Toggle fuller model text in the activity log while steps run (`/verbose on` / `off`) |
| `/exit` | Quit |

Natural language tasks use the agent (tools: files, git, verify, shell commands in full mode)."""
        console.print(Panel(Markdown(body), title="Help", border_style="dim", box=panel_box()))


def _looks_markdown(text: str) -> bool:
    return any(marker in text for marker in ("```", "##", "**", "- ", "`"))
