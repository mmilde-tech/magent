# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import os
import threading
import time
from pathlib import Path

from textual import events, work
from textual.app import App, ComposeResult
from textual.binding import Binding
from textual.reactive import reactive
from textual.containers import Container, Horizontal, Vertical, VerticalScroll
from textual.message import Message
from textual.screen import ModalScreen
from textual.widgets import Button, Select, Static, TextArea
from rich.markup import escape

from magent.interface.context_memory_meter import ContextMemoryMeter
from magent.interface.copyable_rich_log import CopyableRichLog

from magent import config
from magent.config import (
    TEXTUAL_SIDEBAR_WIDTH,
    TEXTUAL_SIDEBAR_WIDTH_MAX,
    TEXTUAL_SIDEBAR_WIDTH_MIN,
    PermissionMode,
)
from magent.core.execution_loop import AgentRunResult, AgentSession
from magent.core.persist_ui import report_persist_to_ui
from magent.core.turn_repair import repair_orphan_tool_calls
from magent.interface.chat_palette import ACCENT, ERROR, FG_DIM, FG_MUTED, SUCCESS, WARN
from magent.interface.commands import (
    CommandResult,
    handle_slash_command,
    slash_command_is_passive,
)
from magent.interface.overlay_command_ui import OverlayCollectUI
from magent.interface.textual_ui import TextualAgentUI
from magent.security.diff_format import plain_from_markup
from magent.core.agent_mode import (
    MODE_SELECT_OPTIONS,
    current_mode_key,
    mode_status_line,
    set_agent_mode,
    sidebar_agent_mode_markup,
)
from magent.core.agent_mode import internet_markup
from magent.security.permissions import mode_label


def _set_system_clipboard(text: str) -> None:
    """Best-effort OS clipboard (PowerShell / pbcopy / wl-copy / xclip); OSC 52 is separate."""
    from magent.platform.desktop import copy_text

    copy_text(text)


class ActivityStatus(Static):
    """Step / model status under the prompt — not the copyable transcript (see output log)."""

    @property
    def allow_select(self) -> bool:
        return False


class SidebarRail(Static):
    """Drag horizontally to resize sidebar; click (no drag) to collapse / expand."""

    DEFAULT_CSS = """
    SidebarRail {
        width: 1;
        min-width: 1;
        max-width: 1;
        height: 1fr;
        background: #27272a;
        color: #52525b;
        align: center middle;
        &:hover {
            background: #3f3f46;
            color: #a1a1aa;
        }
        &:focus {
            background: #3b82f6;
            color: #fafafa;
        }
    }
    """

    def compose(self) -> ComposeResult:
        yield Static("┊", id="sidebar-rail-glyph")

    def on_mouse_down(self, event: events.MouseDown) -> None:
        if event.button != 1:
            return
        app = self.app
        if isinstance(app, MAgentApp):
            app.begin_sidebar_resize(event.screen_x, self)
        event.stop()

    def on_mouse_up(self, event: events.MouseUp) -> None:
        if event.button != 1:
            return
        app = self.app
        if isinstance(app, MAgentApp):
            app.end_sidebar_resize(self)
        event.stop()


class PromptTextArea(TextArea):
    """Multiline prompt with word wrap and standard copy/paste (TextArea)."""

    class Submitted(Message):
        """Posted when the user presses Enter (Shift+Enter inserts a newline)."""

        def __init__(self, text_area: "PromptTextArea") -> None:
            self.text_area = text_area
            super().__init__()

        @property
        def value(self) -> str:
            return self.text_area.text

        @property
        def control(self) -> "PromptTextArea":
            return self.text_area

    async def _on_key(self, event: events.Key) -> None:
        key = event.key
        if key in ("ctrl+shift+v", "shift+ctrl+v", "f2", "ctrl+alt+v"):
            event.stop()
            event.prevent_default()
            app = self.app
            if hasattr(app, "action_attach_clipboard"):
                app.action_attach_clipboard()
            return
        if key == "enter":
            event.stop()
            event.prevent_default()
            self.post_message(self.Submitted(self))
            return
        if key == "shift+enter":
            event.stop()
            event.prevent_default()
            start, end = self.selection
            self._replace_via_keyboard("\n", start, end)
            return
        await super()._on_key(event)

    def _on_paste(self, event: events.Paste) -> None:
        # TextArea._on_paste (called by Textual for each class in the MRO) inserts the text; stop the
        # event here so the app-level fallback does not insert it a second time.
        event.stop()


def paste_into_prompt(screen, text: str) -> bool:
    """Insert ``text`` into the screen's ``#prompt-input`` and focus it. False when there is none.

    Fallback for pastes that reached no text field. Windows Terminal's "longer than 5 KiB" warning takes
    focus from the terminal; Textual then clears widget focus on AppBlur, and the approved paste arrives
    while nothing is focused, so it went to the screen and was lost.
    """
    if not text:
        return False
    try:
        prompt = screen.query_one("#prompt-input", PromptTextArea)
    except Exception:
        return False
    if prompt.disabled or prompt.read_only:
        return False
    prompt.focus()
    start, end = prompt.selection
    result = prompt._replace_via_keyboard(text, start, end)
    if result:
        prompt.move_cursor(result.end_location)
    return True


class PassiveCommandScreen(ModalScreen[None]):
    """Show a read-only slash command while the agent turn continues underneath."""

    BINDINGS = [
        Binding("escape", "dismiss_overlay", "Close"),
    ]

    DEFAULT_CSS = """
    PassiveCommandScreen {
        align: center middle;
        background: rgba(0, 0, 0, 0.55);
        overflow: hidden;
    }
    PassiveCommandScreen Horizontal {
        height: auto;
        min-height: 0;
    }
    #passive-cmd-dialog {
        width: 76;
        max-width: 88;
        min-width: 40;
        max-height: 85%;
        border: none;
        background: #27272a;
        padding: 1 2;
        layout: vertical;
    }
    #passive-cmd-title {
        padding-bottom: 1;
        color: #e4e4e7;
    }
    #passive-cmd-scroll {
        height: 20;
        max-height: 32;
        min-height: 4;
        border: none;
    }
    #passive-cmd-body {
        width: 100%;
        text-wrap: wrap;
        color: #d4d4d4;
    }
    #passive-cmd-hint {
        padding-top: 1;
        color: #71717a;
    }
    """

    def __init__(self, command_line: str, body_markup: str) -> None:
        super().__init__()
        self._command_line = command_line
        self._body_markup = body_markup or "[dim](no output)[/]"

    def compose(self) -> ComposeResult:
        with Container(id="passive-cmd-dialog"):
            yield Static(
                f"[bold]{self._command_line}[/]",
                id="passive-cmd-title",
                markup=True,
            )
            with VerticalScroll(id="passive-cmd-scroll"):
                yield Static(self._body_markup, id="passive-cmd-body", markup=True)
            yield Static(
                "[dim]Esc[/] — close and return to the running task",
                id="passive-cmd-hint",
                markup=True,
            )

    def action_dismiss_overlay(self) -> None:
        self.dismiss(None)


_DIALOG_SHELL = """
    width: 76;
    max-width: 88;
    min-width: 40;
    border: solid #3f3f46;
    background: #27272a;
    padding: 1 2 1 2;
    layout: vertical;
    align: left top;
    height: auto;
    min-height: 0;
    max-height: 85%;
"""

_MODAL_ACTION_ROW = """
    width: 100%;
    height: auto;
    align: center middle;
    margin: 1 0 0 0;
    padding: 0;
"""

_MODAL_ACTION_BTN = """
    height: auto;
    min-height: 1;
    min-width: 10;
    width: auto;
    padding: 0 2;
    margin: 0 1 0 0;
    border: solid #52525b;
    background: #3f3f46;
    color: #e4e4e7;

    &:hover {
        background: #52525b;
        color: #fafafa;
    }

    &.-primary {
        background: #5c6f94;
        border: solid #6b7fa8;
        color: #f4f4f5;
    }

    &.-primary:hover {
        background: #8b9dc3;
        border: solid #8b9dc3;
        color: #09090b;
    }
"""


class BusyPromptScreen(ModalScreen[str]):
    """User choice when submitting while a turn is in progress."""

    CSS = f"""
    BusyPromptScreen {{
        align: center middle;
        background: rgba(0,0,0,0.6);
        overflow: hidden;
    }}
    BusyPromptScreen Horizontal {{
        height: auto;
        min-height: 0;
        width: auto;
    }}
    #busy-prompt-dialog {{
        {_DIALOG_SHELL}
        max-height: 75%;
    }}
    #busy-prompt-preview-scroll {{
        height: 10;
        max-height: 16;
        min-height: 2;
        margin: 1 0;
    }}
    #busy-prompt-preview {{
        width: 100%;
        text-wrap: wrap;
        color: #e4e4e7;
    }}
    #busy-prompt-buttons {{
        {_MODAL_ACTION_ROW}
    }}
    #busy-prompt-buttons Button {{
        {_MODAL_ACTION_BTN}
    }}
    #busy-prompt-buttons #cancel {{
        margin-right: 0;
    }}
    """

    def __init__(self, preview: str, *, queue_enabled: bool) -> None:
        super().__init__()
        self._preview = preview
        self._queue_enabled = queue_enabled

    def compose(self) -> ComposeResult:
        with Container(id="busy-prompt-dialog"):
            yield Static("[bold]mAgent is working[/]", id="busy-prompt-title")
            yield Static(
                "Run this prompt now (stops the current task) or add it to the queue?",
                id="busy-prompt-hint",
            )
            with VerticalScroll(id="busy-prompt-preview-scroll"):
                yield Static(self._preview, id="busy-prompt-preview", markup=False)
            with Horizontal(id="busy-prompt-buttons"):
                yield Button(
                    "Run now",
                    id="interrupt",
                    classes="-primary",
                )
                if self._queue_enabled:
                    yield Button("Add to queue", id="queue", classes="-primary")
                yield Button("Cancel", id="cancel", classes="-muted")

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or "cancel"
        if bid not in ("interrupt", "queue", "cancel"):
            bid = "cancel"
        self.dismiss(bid)


class MAgentApp(App[None]):
    """Full-screen Textual UI — sidebar + chat (no Unicode box borders)."""

    CSS = """
    Screen {
        background: #09090b;
    }
    #app-root {
        height: 100%;
        width: 100%;
    }
    #sidebar {
        width: 40;
        min-width: 24;
        max-width: 76;
        border: none;
        background: #18181b;
        padding: 1 2;
    }
    #sidebar.collapsed {
        width: 0;
        min-width: 0;
        max-width: 0;
        padding: 0;
        overflow: hidden;
    }
    #sidebar-title {
        text-style: bold;
        padding-bottom: 1;
    }
    ContextMemoryMeter {
        padding-bottom: 1;
    }
    #status-sidebar {
        color: #a1a1aa;
    }
    #main-pane {
        width: 1fr;
        height: 100%;
        border: none;
        background: #09090b;
    }
    #activity-status {
        width: 100%;
        height: auto;
        min-height: 1;
        padding: 0 2 1 2;
        color: #a1a1aa;
        background: #18181b;
    }
    #chat-stack {
        height: 1fr;
        width: 100%;
        border: none;
        background: #09090b;
        padding: 0 2 0 2;
    }
    CopyableRichLog, #chat_log_rich {
        width: 1fr;
        height: 1fr;
        min-height: 8;
        border: none;
        background: #09090b;
        padding: 1 1;
        color: #d4d4d4;
    }
    #prompt-wrap {
        height: auto;
        width: 100%;
        border: none;
        background: #18181b;
        padding: 0 2 1 2;
        align: left bottom;
    }
    #prompt-input {
        border: none;
        background: #27272a;
        padding: 1 1;
        color: #fafafa;
        width: 1fr;
        height: auto;
        min-height: 3;
        max-height: 10;
        scrollbar-size-vertical: 1;
    }
    #mode-select {
        width: 14;
        min-width: 12;
        max-width: 18;
        height: auto;
        min-height: 3;
        margin: 0 0 0 1;
        border: none;
        background: #27272a;
    }
    #prompt-input:focus {
        border: none;
    }
    #inline-confirm-bar {
        display: none;
        height: auto;
        width: 100%;
        padding: 0 2 1 2;
        background: #18181b;
        align: left middle;
    }
    #inline-confirm-bar.visible {
        display: block;
    }
    #inline-confirm-hint {
        width: 1fr;
        height: auto;
        color: #a1a1aa;
        padding: 0 1 0 0;
    }
    #inline-confirm-bar Button {
        height: 3;
        min-height: 3;
        min-width: 8;
        margin: 0 0 0 1;
        border: solid #52525b;
        background: #3f3f46;
        color: #e4e4e7;
    }
    #inline-confirm-bar Button.-primary {
        background: #5c6f94;
        border: solid #6b7fa8;
    }
    """

    BINDINGS = [
        # Ctrl+Q is often swallowed by VS Code / Cursor — use Ctrl+Shift+Q or /exit in IDE terminals.
        Binding("ctrl+shift+q", "quit", "Quit mAgent", show=True),
        Binding("ctrl+q", "quit", "Quit", show=False),
        Binding("escape", "cancel_run", "Stop current task", show=True),
        Binding("ctrl+l", "clear_log", "Clear log"),
        Binding("f1", "show_help", "Help"),
        Binding("ctrl+shift+v", "attach_clipboard", "Attach screenshot", show=True),
        Binding("f2", "attach_clipboard", "Attach screenshot", show=True),
        Binding("ctrl+alt+v", "attach_clipboard", "Attach screenshot", show=False),
        Binding("ctrl+shift+a", "copy_all_output", "Copy all output", show=True),
        Binding("f3", "toggle_sidebar", "Toggle sidebar", show=True),
        Binding("y,a", "confirm_allow", "Allow", show=False),
        Binding("n,d", "confirm_deny", "Deny", show=False),
        Binding("shift+a", "confirm_allow_always", "Allow always", show=False),
    ]

    TITLE = "mAgent"
    sidebar_width = reactive(TEXTUAL_SIDEBAR_WIDTH)
    sidebar_collapsed = reactive(False)

    def __init__(
        self,
        session: AgentSession,
        *,
        model_id: str,
        workspace: Path,
        permission: PermissionMode,
        lm_online: bool,
    ) -> None:
        super().__init__()
        self.session = session
        self.model_id = model_id
        self.workspace = workspace
        self.permission = permission
        self.lm_online = lm_online
        self._ui = TextualAgentUI(self)
        self._confirm_event = threading.Event()
        self._confirm_result = False
        self._confirm_allow_always = False
        self._confirm_pending = False
        self._chat_plain = ""
        self._mode_select_guard = False
        self._agent_busy = False
        self._spinner_timer = None
        self._spinner_tick = 0
        self._spinner_t0 = 0.0
        self._spinner_verb = "Thinking"
        self._activity_detail = ""
        self._prompt_queue: list[dict] = []
        self._pending_interrupt: dict | None = None
        self._sidebar_drag = False
        self._sidebar_drag_x = 0
        self._sidebar_drag_start_w = TEXTUAL_SIDEBAR_WIDTH
        self._sidebar_resized_gesture = False
        self._sidebar_width_before_collapse = TEXTUAL_SIDEBAR_WIDTH
        self._step_timeline_lines: list[str] = []
        self._stream_preview_log_lines = 0
        self._stream_preview_plain_len = 0
        self._fix_plan_sidebar = ""

    def compose(self) -> ComposeResult:
        with Horizontal(id="app-root"):
            with VerticalScroll(id="sidebar"):
                yield Static("[#3b82f6]m[/][#fafafa]Agent[/]", id="sidebar-title", markup=True)
                yield ContextMemoryMeter(id="context-memory-meter")
                yield Static(id="status-sidebar")
                yield Static("", id="step-timeline", markup=True)
            yield SidebarRail(id="sidebar-rail")
            with Vertical(id="main-pane"):
                with Vertical(id="chat-stack"):
                    yield CopyableRichLog(
                        id="chat_log_rich",
                        highlight=False,
                        markup=True,
                        wrap=True,
                        auto_scroll=False,
                    )
                with Horizontal(id="inline-confirm-bar"):
                    yield Static(
                        "Allow this action?",
                        id="inline-confirm-hint",
                        markup=False,
                    )
                    yield Button("Allow", id="confirm-allow", classes="-primary")
                    yield Button("Deny", id="confirm-deny", classes="-muted")
                    yield Button(
                        "Allow always",
                        id="confirm-allow-always",
                        classes="-primary",
                    )
                with Horizontal(id="prompt-wrap"):
                    yield PromptTextArea(
                        "",
                        id="prompt-input",
                        compact=True,
                        soft_wrap=True,
                        highlight_cursor_line=False,
                        theme="css",
                        tab_behavior="focus",
                        placeholder="Task… F2 screenshot · or paste image path in quotes (C:\\path\\file.png) · Enter send",
                    )
                    yield Select(
                        MODE_SELECT_OPTIONS,
                        id="mode-select",
                        value=current_mode_key(self.session),
                        allow_blank=False,
                        prompt=False,
                    )
                yield ActivityStatus("[dim]Idle[/]", id="activity-status", markup=True)

    def on_mount(self) -> None:
        self._refresh_chrome()
        self._apply_sidebar_layout()
        for note in self.session.startup_notices:
            self.append_activity_log(f"[{WARN}]{note}[/]")
        self.session.startup_notices.clear()
        self.query_one("#prompt-input", PromptTextArea).focus()

    def on_paste(self, event: events.Paste) -> None:
        """A paste no text field took (focus was dropped) goes into the prompt instead of vanishing."""
        if paste_into_prompt(self.screen, event.text):
            event.stop()

    def watch_sidebar_width(self, _width: int) -> None:
        self._apply_sidebar_layout()

    def watch_sidebar_collapsed(self, _collapsed: bool) -> None:
        self._apply_sidebar_layout()

    def _apply_sidebar_layout(self) -> None:
        try:
            sidebar = self.query_one("#sidebar", VerticalScroll)
            rail_glyph = self.query_one("#sidebar-rail-glyph", Static)
        except Exception:
            return
        if self.sidebar_collapsed:
            sidebar.add_class("collapsed")
            rail_glyph.update("▸")
        else:
            sidebar.remove_class("collapsed")
            sidebar.styles.width = self.sidebar_width
            rail_glyph.update("┊")

    def begin_sidebar_resize(self, screen_x: int, handle: SidebarRail) -> None:
        if self.sidebar_collapsed:
            self.sidebar_collapsed = False
            self.sidebar_width = self._sidebar_width_before_collapse
        self._sidebar_drag = True
        self._sidebar_drag_x = screen_x
        self._sidebar_drag_start_w = self.sidebar_width
        self._sidebar_resized_gesture = False
        handle.capture_mouse(capture=True)

    def end_sidebar_resize(self, handle: SidebarRail) -> None:
        if not self._sidebar_drag:
            return
        self._sidebar_drag = False
        handle.capture_mouse(capture=False)
        if not self._sidebar_resized_gesture:
            self.action_toggle_sidebar()

    def action_toggle_sidebar(self) -> None:
        if self.sidebar_collapsed:
            self.sidebar_collapsed = False
            self.sidebar_width = self._sidebar_width_before_collapse
            self.notify("Sidebar expanded", timeout=1)
        else:
            self._sidebar_width_before_collapse = self.sidebar_width
            self.sidebar_collapsed = True
            self.notify("Sidebar collapsed — F3 or click ▸ to expand", timeout=3)

    async def on_mouse_move(self, event: events.MouseMove) -> None:
        if not self._sidebar_drag or self.sidebar_collapsed:
            return
        delta = event.screen_x - self._sidebar_drag_x
        if abs(delta) >= 2:
            self._sidebar_resized_gesture = True
        new_w = max(
            TEXTUAL_SIDEBAR_WIDTH_MIN,
            min(TEXTUAL_SIDEBAR_WIDTH_MAX, self._sidebar_drag_start_w + delta),
        )
        if new_w != self.sidebar_width:
            self.sidebar_width = new_w

    def _sync_mode_select(self) -> None:
        sel = self.query_one("#mode-select", Select)
        key = current_mode_key(self.session)
        if sel.value == key:
            return
        self._mode_select_guard = True
        try:
            sel.value = key
        finally:
            self._mode_select_guard = False

    def on_select_changed(self, event: Select.Changed) -> None:
        if event.select.id != "mode-select" or self._mode_select_guard:
            return
        if event.value is Select.BLANK:
            return
        set_agent_mode(self.session, str(event.value))
        self.session.refresh_system_prompt()
        self._refresh_chrome()
        self._ui.status(mode_status_line(self.session))

    def _refresh_chrome(self) -> None:
        self._sync_mode_select()
        self._refresh_sidebar()

    def refresh_context_memory(self) -> None:
        try:
            from magent.core.tool_registry import openai_tool_schemas

            meter = self.query_one("#context-memory-meter", ContextMemoryMeter)
            tool_schemas = getattr(self.session, "_turn_tool_schemas", None)
            if tool_schemas is None:
                tool_schemas = openai_tool_schemas(
                    workspace=self.session.workspace,
                    permission=self.session.permission,
                    ask_only=bool(self.session.ask_mode),
                )
            meter.refresh_from_messages(
                self.session.messages,
                self.session.model_id,
                last_compact_at=self.session._last_context_compact_at,
                tool_schemas=tool_schemas,
            )
        except Exception:
            pass

    def _refresh_sidebar(self) -> None:
        self.refresh_context_memory()
        sid = self.session.session_record.id if self.session.session_record else "—"
        lm = f"[{SUCCESS}]online[/]" if self.lm_online else f"[{ERROR}]offline[/]"
        body = (
            f"[bold]Connection[/]\n{config.MODEL_SERVER_NAME} {lm}\n\n"
            f"[bold]Model[/]\n{self.model_id}\n\n"
            f"[bold]Workspace[/]\n{self.workspace}\n\n"
            f"[bold]Permission[/]\n"
            + (
                f"[bold {WARN}]⚠ {mode_label(self.permission)}[/]\n[{FG_DIM}]no prompts — unattended[/]\n\n"
                if self.permission == PermissionMode.AUTONOMOUS
                else f"{mode_label(self.permission)}\n\n"
            )
            + f"[bold]Agent mode[/]\n"
            f"{sidebar_agent_mode_markup(self.session)}\n\n"
            + f"[bold]Internet[/]\n{internet_markup()}\n\n"
        )
        n_img = len(self.session.pending_images)
        if n_img:
            body += f"[bold]Attachments[/]\n{n_img} image(s) for next send\n\n"
        if config.LLM_SHOW_STREAM_TOKENS:
            body += f"[bold]Tokens (session)[/]\n{self.session.token_totals.sidebar_markup()}\n\n"
        body += f"[bold]Session[/]\n{sid}\n"
        if self._fix_plan_sidebar:
            body += f"\n\n{self._fix_plan_sidebar}\n"
        self.query_one("#status-sidebar", Static).update(body)

    def write_log(self, markup: str) -> None:
        self.query_one("#chat_log_rich", CopyableRichLog).write(markup)
        self._chat_plain += plain_from_markup(markup)

    def set_activity_busy(self, busy: bool, status: str) -> None:
        """Busy: ``status`` is detail (step/tokens/hint) shown after the spinner."""
        if busy and self._spinner_timer is not None:
            self._activity_detail = status
            status = self._spinner_markup()
        elif not busy:
            self._activity_detail = ""
        self.query_one("#activity-status", Static).update(status)

    def begin_turn_status(self) -> None:
        self.clear_step_timeline()
        self._fix_plan_sidebar = ""
        self._agent_busy = True
        self._start_spinner()

    def _spinner_markup(self) -> str:
        from magent.interface.thinking_spinner import busy_status_markup

        q = len(self._prompt_queue)
        hint = f" · {q} queued" if q else ""
        return busy_status_markup(
            self._spinner_tick,
            time.monotonic() - self._spinner_t0,
            hint,
            self._spinner_verb,
            self._activity_detail,
        )

    def set_busy_verb(self, verb: str) -> None:
        self.set_busy_phase(verb, "")  # stale step/token text from the previous phase

    def set_busy_phase(self, verb: str, detail: str) -> None:
        """State word next to the spinner plus the detail markup after it, in one update."""
        self._spinner_verb = verb or "Working"
        self._activity_detail = detail
        if self._agent_busy and self._spinner_timer is not None:
            self.query_one("#activity-status", Static).update(self._spinner_markup())

    def _start_spinner(self) -> None:
        from magent.interface.thinking_spinner import SPINNER_INTERVAL_SEC

        self._stop_spinner()
        self._spinner_tick = 0
        # Turn setup (mode, skills, repo map) runs before the first model call.
        self._spinner_verb = "Preparing"
        self._activity_detail = ""
        self._spinner_t0 = time.monotonic()
        self.query_one("#activity-status", Static).update(self._spinner_markup())
        self._spinner_timer = self.set_interval(SPINNER_INTERVAL_SEC, self._spinner_step)

    def _spinner_step(self) -> None:
        if not self._agent_busy:
            self._stop_spinner()
            return
        self._spinner_tick += 1
        try:
            self.query_one("#activity-status", Static).update(self._spinner_markup())
        except Exception:
            self._stop_spinner()

    def _stop_spinner(self) -> None:
        timer = self._spinner_timer
        self._spinner_timer = None
        if timer is not None:
            timer.stop()

    def append_activity_log(self, markup: str) -> None:
        """Progress lines go into the main chat log (no separate activity pane)."""
        self.finalize_stream_preview_log()
        self.write_log(markup + "\n")

    def update_stream_preview_log(self, markup: str) -> None:
        """Replace the in-progress streaming paragraph (verbose mode) instead of appending."""
        from magent.interface.copyable_rich_log import CopyableRichLog

        if self._stream_preview_plain_len > 0:
            self._chat_plain = self._chat_plain[: -self._stream_preview_plain_len]
        plain = plain_from_markup(markup)
        log = self.query_one("#chat_log_rich", CopyableRichLog)
        if self._stream_preview_log_lines > 0:
            log.pop_tail_lines(self._stream_preview_log_lines)
        before = len(log.lines)
        log.write(markup + "\n")
        self._stream_preview_log_lines = max(1, len(log.lines) - before)
        chunk = plain + "\n"
        self._chat_plain += chunk
        self._stream_preview_plain_len = len(chunk)

    def finalize_stream_preview_log(self) -> None:
        """Freeze the current stream paragraph; next preview starts a new block."""
        self._stream_preview_log_lines = 0
        self._stream_preview_plain_len = 0

    def append_step_timeline(self, event: str, label: str) -> None:
        """Compact step timeline in the sidebar (last N events)."""
        icons = {
            "step_started": "▸",
            "step_finished": "✓",
            "tool_invocation": "⚙",
            "guidance_injected": "↪",
            "gate_blocked": "⛔",
            "loop_detected": "↻",
        }
        mark = icons.get(event, "·")
        line = f"[dim]{mark}[/] {label}"
        self._step_timeline_lines.append(line)
        if len(self._step_timeline_lines) > 10:
            self._step_timeline_lines = self._step_timeline_lines[-10:]
        try:
            body = "[bold]Steps[/]\n" + "\n".join(self._step_timeline_lines)
            self.query_one("#step-timeline", Static).update(body)
        except Exception:
            pass

    def clear_step_timeline(self) -> None:
        self._step_timeline_lines.clear()
        try:
            self.query_one("#step-timeline", Static).update("")
        except Exception:
            pass

    def update_fix_plan_sidebar(self, markup: str) -> None:
        self._fix_plan_sidebar = markup or ""
        self._refresh_sidebar()

    def finish_activity_log(self) -> None:
        self._agent_busy = False
        self._stop_spinner()
        q = len(self._prompt_queue)
        idle = "Idle — ready for next prompt" if not q else f"Idle — {q} prompt(s) queued"
        self.set_activity_busy(False, f"[dim]{idle}[/]")

    def action_attach_clipboard(self) -> None:
        """Grab Windows clipboard image (after Win+Shift+S) — not plain Ctrl+V into the prompt."""
        from magent.core.vision import save_clipboard_image

        before = len(self.session.pending_images)
        path, err = save_clipboard_image(self.session.workspace)
        if path and not err:
            self.session.pending_images.append(path)
            name = path.name
            self._refresh_sidebar()
            marker = f"[screenshot {name}] "
            try:
                prompt = self.query_one("#prompt-input", PromptTextArea)
                if marker.strip() not in prompt.text and name not in prompt.text:
                    prompt.insert(marker, prompt.cursor_location)
            except Exception:
                pass
            self.write_log(
                f"\n[{SUCCESS}]Screenshot attached[/] [{FG_DIM}]{name} — sent with your next Enter "
                f"(sidebar: Attachments). The vision model (MAGENT_VISION_LLAMA_MODEL) loads for the image and unloads after.[/]\n"
            )
            self.notify(f"Attached {name} — press Enter with your prompt.", title="Screenshot", timeout=5)
            return

        self._refresh_sidebar()
        hint = (
            err
            or "Clipboard has no image — Win+Shift+S, click Copy (✓), then F2 or type /attach."
        )
        self.write_log(f"\n[{ERROR}]Screenshot attach failed[/] [{FG_MUTED}]{hint}[/]\n")
        self.notify(hint[:200], title="Screenshot", severity="warning", timeout=8)

    def _show_inline_confirm(
        self, title: str, body: str, *, allow_always: bool, always_hint: str | None = None
    ) -> None:
        from magent.interface.chat_palette import WARN, log_section_break

        self.write_log(
            f"{log_section_break()}"
            f"[bold {WARN}]{escape(title)}[/]\n"
            f"[{FG_MUTED}]{escape(body)}[/]\n"
        )
        bar = self.query_one("#inline-confirm-bar", Horizontal)
        bar.set_class(allow_always, "allow-always")
        bar.add_class("visible")
        always_btn = self.query_one("#confirm-allow-always", Button)
        always_btn.display = allow_always
        always_btn.disabled = not allow_always
        hint = self.query_one("#inline-confirm-hint", Static)
        if not allow_always:
            extra = ""
        elif always_hint is not None:
            extra = f" · Allow always = {always_hint}"
        else:
            extra = " · Allow always = FULL for this session"
        hint.update(f"{title}{extra} — click or Y / N")
        self._confirm_pending = True
        self.query_one("#confirm-allow", Button).focus()

    def _hide_inline_confirm(self) -> None:
        bar = self.query_one("#inline-confirm-bar", Horizontal)
        bar.remove_class("visible")
        bar.remove_class("allow-always")
        self._confirm_pending = False
        self.query_one("#prompt-input", PromptTextArea).focus()

    def _resolve_inline_confirm(self, allowed: bool, allow_always: bool = False) -> None:
        if not self._confirm_pending:
            return
        self._confirm_result = allowed
        self._confirm_allow_always = allow_always and allowed
        self._hide_inline_confirm()
        self._confirm_event.set()

    def on_button_pressed(self, event: Button.Pressed) -> None:
        bid = event.button.id or ""
        if bid == "confirm-allow":
            self._resolve_inline_confirm(True, False)
            event.stop()
        elif bid == "confirm-deny":
            self._resolve_inline_confirm(False, False)
            event.stop()
        elif bid == "confirm-allow-always":
            self._resolve_inline_confirm(True, True)
            event.stop()

    def action_confirm_allow(self) -> None:
        if self._confirm_pending:
            self._resolve_inline_confirm(True, False)

    def action_confirm_deny(self) -> None:
        if self._confirm_pending:
            self._resolve_inline_confirm(False, False)

    def action_confirm_allow_always(self) -> None:
        if self._confirm_pending:
            bar = self.query_one("#inline-confirm-bar", Horizontal)
            if "allow-always" in bar.classes:
                self._resolve_inline_confirm(True, True)

    def ask_confirm(
        self, title: str, body: str, *, allow_always: bool = False, always_hint: str | None = None
    ) -> bool:
        """``always_hint``: what "Allow always" means for this question. Without it, "Allow always"
        switches the session to FULL access (shell prompts); with it, the caller handles the answer."""
        self._confirm_event.clear()
        self._confirm_result = False
        self._confirm_allow_always = False
        main_tid = getattr(self, "_thread_id", None)
        on_app_thread = main_tid is not None and threading.get_ident() == main_tid
        try:
            if on_app_thread:
                self._show_inline_confirm(title, body, allow_always=allow_always, always_hint=always_hint)
            else:
                self.call_from_thread(
                    self._show_inline_confirm, title, body, allow_always=allow_always, always_hint=always_hint
                )
        except Exception as exc:
            detail = str(exc).strip() or exc.__class__.__name__
            self.write_log(f"[{ERROR}]Confirm UI failed ({detail}) — denied.[/]\n")
            return False
        if not self._confirm_event.wait(timeout=300):
            self.call_from_thread(self._hide_inline_confirm)
            return False
        if self._confirm_result and self._confirm_allow_always and always_hint is not None:
            self.write_log(f"[{SUCCESS}]Allow always[/] [{FG_DIM}]— {escape(always_hint)}.[/]\n")
        elif self._confirm_result and self._confirm_allow_always:
            self.session.full_shell_auto_allow = True
            self.permission = PermissionMode.FULL
            self.session.permission = PermissionMode.FULL
            self._refresh_chrome()
            self.write_log(
                f"[{SUCCESS}]Allow always[/] [{FG_DIM}]— FULL access for this session "
                f"(shell prompts skipped unless risky).[/]\n"
            )
        elif not self._confirm_result:
            self.write_log(f"[{FG_DIM}]Denied.[/]\n")
        return self._confirm_result

    def action_clear_log(self) -> None:
        self.query_one("#chat_log_rich", CopyableRichLog).clear()
        self._chat_plain = ""

    def action_copy_all_output(self) -> None:
        if not self._chat_plain.strip():
            self.notify("Output is empty.", title="Copy")
            return
        self._push_selection_to_clipboard(self._chat_plain)

    def _push_selection_to_clipboard(self, text: str) -> None:
        self.copy_to_clipboard(text)
        _set_system_clipboard(text)
        self.notify("Copied to clipboard.", title="Output", timeout=2)

    def action_show_help(self) -> None:
        if self._agent_busy:
            self._show_passive_slash_overlay("/help")
            return
        self._ui.help_text()

    def action_quit(self) -> None:
        self.session.signal_cancel()
        self.workers.cancel_group(self, "agent")
        report_persist_to_ui(self._ui, self.session.persist())
        from magent.core import llama_server

        llama_server.shutdown_on_agent_exit()
        self.exit()

    def action_help_quit(self) -> None:
        """Replace Textual's default Ctrl+C → 'press ctrl+q' (breaks in VS Code terminals)."""
        self.action_smart_ctrl_c()

    def action_smart_ctrl_c(self) -> None:
        """Copy if transcript selected, else stop a busy turn, else show key hints."""
        try:
            selected = self.screen.get_selected_text()
        except Exception:
            selected = None
        if selected and selected.strip():
            self._push_selection_to_clipboard(selected)
            return
        if self._agent_busy:
            self.action_cancel_run()
            return
        self.notify(
            "Copy: select transcript text → Ctrl+C · Stop task: Esc · "
            "Quit: Ctrl+Shift+Q or type /exit (Ctrl+Q may open the editor)",
            title="mAgent keys",
            timeout=8,
        )

    def _enqueue_prompt(self, line: str, *, images: list[Path]) -> bool:
        if config.MAX_QUEUED_PROMPTS <= 0:
            return False
        if len(self._prompt_queue) >= config.MAX_QUEUED_PROMPTS:
            return False
        self._prompt_queue.append({"line": line, "images": images})
        return True

    def _drain_prompt_queue(self) -> None:
        if self._agent_busy:
            return
        if self._pending_interrupt:
            item = self._pending_interrupt
            self._pending_interrupt = None
            line = str(item.get("line", "")).strip()
            images = list(item.get("images") or [])
            if line:
                self.write_log(
                    f"\n[{WARN}]Starting new prompt[/] [{FG_DIM}](interrupted previous task)[/]\n"
                )
                self._run_line(line, queued_images=images)
            return
        if not self._prompt_queue:
            return
        item = self._prompt_queue.pop(0)
        line = str(item.get("line", "")).strip()
        if not line:
            self._drain_prompt_queue()
            return
        images = list(item.get("images") or [])
        self.write_log(
            f"\n[{ACCENT}]Running queued prompt[/] [{FG_DIM}]({len(self._prompt_queue)} still waiting)[/]\n"
        )
        self._run_line(line, queued_images=images)

    def _show_passive_slash_overlay(self, line: str) -> None:
        ui = OverlayCollectUI()
        handle_slash_command(line, session=self.session, ui=ui)
        self.push_screen(PassiveCommandScreen(line, ui.as_markup()))

    def _handle_busy_prompt(self, line: str, snap_images: list[Path], text_area: PromptTextArea) -> None:
        if not config.PROMPT_BUSY_CHOICE_DIALOG:
            self._queue_busy_prompt(line, snap_images, text_area)
            return

        preview = line if len(line) <= 400 else line[:397] + "…"
        queue_ok = (
            config.MAX_QUEUED_PROMPTS > 0
            and len(self._prompt_queue) < config.MAX_QUEUED_PROMPTS
        )

        def _done(choice: str | None) -> None:
            if choice == "interrupt":
                self._interrupt_for_prompt(line, snap_images)
            elif choice == "queue":
                self._queue_busy_prompt(line, snap_images, text_area)
            else:
                text_area.text = line
                if snap_images:
                    self.session.pending_images.extend(snap_images)
                    self._refresh_chrome()

        self.push_screen(BusyPromptScreen(preview, queue_enabled=queue_ok), _done)

    def _interrupt_for_prompt(self, line: str, snap_images: list[Path]) -> None:
        self._pending_interrupt = {"line": line, "images": snap_images}
        self.session.signal_cancel()
        cancelled = self.workers.cancel_group(self, "agent")
        self.write_log(
            f"\n[{WARN}]Interrupting current task[/] [{FG_DIM}]— your new prompt runs next.[/]\n"
        )
        if not cancelled:
            self.notify(
                "Stopping… your prompt runs when the current step ends.",
                title="Interrupt",
                timeout=5,
            )

    def _queue_busy_prompt(
        self, line: str, snap_images: list[Path], text_area: PromptTextArea
    ) -> None:
        if self._enqueue_prompt(line, images=snap_images):
            n = len(self._prompt_queue)
            extra = " (with image)" if snap_images else ""
            self.write_log(
                f"\n[{WARN}]Queued[/] [{FG_DIM}]{line[:120]}{'…' if len(line) > 120 else ''}"
                f"{extra} — position {n}/{config.MAX_QUEUED_PROMPTS}.[/]\n"
            )
            self.notify(f"Queued ({n})", title="mAgent busy", timeout=4)
            self._refresh_chrome()
            return
        self.write_log(
            f"\n[{ERROR}]Queue full[/] [{FG_DIM}]— use Run now to interrupt, or Esc.[/]\n"
        )
        text_area.text = line
        if snap_images:
            self.session.pending_images.extend(snap_images)
            self._refresh_chrome()

    def on_prompt_text_area_submitted(self, event: PromptTextArea.Submitted) -> None:
        if event.text_area.id != "prompt-input":
            return
        line = event.value.strip()
        event.text_area.clear()
        if not line:
            return
        if line.lower() in ("/exit", "/quit"):
            self.action_quit()
            return
        if self._confirm_pending:
            self.write_log(
                f"[{WARN}]Pending approval[/] [{FG_DIM}]— use Allow / Deny above (Y / N).[/]\n"
            )
            return

        if self._agent_busy:
            if line.startswith("/") and slash_command_is_passive(line):
                self._show_passive_slash_overlay(line)
                return
            snap_images = list(self.session.pending_images)
            self.session.pending_images.clear()
            self._handle_busy_prompt(line, snap_images, event.text_area)
            return

        self._run_line(line)

    def action_cancel_run(self) -> None:
        """Stop the in-progress agent turn (between tool steps when possible)."""
        self.session.signal_cancel()
        cancelled = self.workers.cancel_group(self, "agent")
        if cancelled:
            self.write_log(
                f"\n[{WARN}]Stopped current task.[/] [{FG_DIM}]You can enter a new instruction.[/]\n"
            )
        else:
            self.write_log(
                f"\n[dim]Nothing to stop — or still waiting on {config.MODEL_SERVER_NAME} (up to a few minutes). "
                "Try Ctrl+C again or close the window.[/]\n"
            )

    @work(thread=True, exclusive=True, group="agent")
    def _run_line(self, line: str, queued_images: list[Path] | None = None) -> None:
        ui = self._ui
        if line.startswith("/"):
            result: CommandResult = handle_slash_command(line, session=self.session, ui=ui)
            if result.should_exit:
                self.call_from_thread(self.exit)
                return
            if any(
                line.startswith(p)
                for p in (
                    "/permissions",
                    "/workspace",
                    "/model",
                    "/plan",
                    "/ask",
                    "/act",
                    "/attach",
                    "/resume",
                    "/new",
                )
            ):
                self.call_from_thread(self._sync_sidebar_from_session)
            # Do not drain the prompt queue after slash-only commands (e.g. /model sync).
            # Otherwise a queued task can start right when the user only meant to switch models.
            return

        if queued_images is not None:
            images = list(queued_images)
        else:
            images = list(self.session.pending_images)
            self.session.pending_images.clear()
        if images:
            self.call_from_thread(self._sync_sidebar_from_session)
        ui.user_input_echo(line)
        try:
            run = self.session.run_turn(line, ui, image_paths=images)
        except Exception as exc:
            run = None
            ui.error(f"Unexpected agent error: {exc}")
            try:
                self.session.messages = repair_orphan_tool_calls(self.session.messages)
            except Exception:
                pass
            run = AgentRunResult(False, error=str(exc))
        report_persist_to_ui(ui, self.session.persist(last_user_preview=line, run=run))
        try:
            self.session.record_turn_to_project_memory(line, run)
            self.session.refresh_system_prompt()
        except OSError:
            pass
        if run.error:
            ui.error(run.error)
        elif run.finished and not run.assistant_text:
            ui.status(
                f"Done (no visible text from model — it may have stopped early; resend or check {config.MODEL_SERVER_NAME})."
            )
        self.call_from_thread(self._sync_sidebar_from_session)
        self.call_from_thread(self._drain_prompt_queue)

    def _sync_sidebar_from_session(self) -> None:
        self.model_id = self.session.model_id
        self.workspace = self.session.workspace
        self.permission = self.session.permission
        self._refresh_chrome()


def run_textual_app(
    session: AgentSession,
    *,
    model_id: str,
    workspace: Path,
    permission: PermissionMode,
    lm_online: bool,
) -> None:
    os.environ.setdefault("PYTHONUTF8", "1")
    app = MAgentApp(
        session,
        model_id=model_id,
        workspace=workspace,
        permission=permission,
        lm_online=lm_online,
    )
    app.run()
