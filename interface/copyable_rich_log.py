# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

"""RichLog with selectable text and working clipboard copy (Textual RichLog lacks get_selection)."""

from __future__ import annotations

from rich.text import Text

from textual import events
from textual.binding import Binding
from textual.strip import Strip
from textual.geometry import Size
from textual.widgets import RichLog
from textual.selection import Selection

try:
    from textual.actions import SkipAction
except ImportError:
    SkipAction = Exception  # type: ignore[misc, assignment]


class CopyableRichLog(RichLog):
    """Agent output log — drag to select, Ctrl+C / Ctrl+Insert to copy."""

    ALLOW_SELECT = True

    BINDINGS = [
        Binding("ctrl+c,ctrl+insert", "copy_log_selection", "Copy selection", show=False),
        Binding("ctrl+a", "select_all_log", "Select all log", show=False),
        Binding("end,ctrl+end", "scroll_to_tail", "Follow latest", show=False),
    ]

    DEFAULT_CSS = """
    CopyableRichLog {
        &:focus {
            background-tint: $foreground 4%;
        }
    }
    """

    def __init__(self, *args, **kwargs) -> None:
        kwargs.setdefault("auto_scroll", False)
        super().__init__(*args, **kwargs)
        self._plain_lines: list[str] = []
        self._follow_tail = True

    def _wants_tail_follow(self) -> bool:
        """True when the user is at (or near) the bottom — only then auto-scroll on new lines."""
        if not self.size.height:
            return True
        return self.scroll_offset.y >= max(0, self.max_scroll_y - 1)

    def watch_scroll_y(self, old_value: float, new_value: float) -> None:
        super().watch_scroll_y(old_value, new_value)
        self._follow_tail = self._wants_tail_follow()

    def watch_size(self, old_size, new_size) -> None:  # type: ignore[no-untyped-def]
        if self._follow_tail:
            self.call_after_refresh(self._scroll_to_tail_immediate)

    def _scroll_to_tail_immediate(self) -> None:
        self.scroll_end(animate=False, immediate=True, x_axis=False)

    @property
    def allow_select(self) -> bool:
        return True

    def _rebuild_plain_lines(self) -> None:
        self._plain_lines = [strip.text for strip in self.lines]

    def write(self, *args, **kwargs):  # type: ignore[no-untyped-def]
        # Textual flushes early writes via write(*DeferredRender) — scroll_end is the 5th positional arg.
        # Strip scroll_end here; we scroll after layout when _follow_tail (avoids duplicate kwargs + stuck scroll).
        kwargs.pop("scroll_end", None)
        if len(args) >= 5:
            args = (*args[:4], None, *args[5:])
        result = super().write(*args, **kwargs)
        self._rebuild_plain_lines()
        if self._follow_tail:
            self.call_after_refresh(self._scroll_to_tail_immediate)
        return result

    def scroll_to_tail(self) -> None:
        """Jump to latest output and resume tail-follow (e.g. End key)."""
        self._follow_tail = True
        self._scroll_to_tail_immediate()

    def clear(self):  # type: ignore[no-untyped-def]
        result = super().clear()
        self._plain_lines = []
        return result

    def pop_tail_lines(self, count: int) -> None:
        """Remove the last N rendered strip lines (e.g. before replacing a streaming paragraph)."""
        if count <= 0 or not self.lines:
            return
        n = min(count, len(self.lines))
        del self.lines[-n:]
        self.virtual_size = Size(self._widest_line_width, len(self.lines))
        self._line_cache.clear()
        self._rebuild_plain_lines()
        self.refresh()

    def get_selection(self, selection: Selection) -> tuple[str, str] | None:
        if not self._plain_lines:
            self._rebuild_plain_lines()
        if not self._plain_lines:
            return None
        text = "\n".join(self._plain_lines)
        return selection.extract(text), "\n"

    def selection_updated(self, selection: Selection | None) -> None:
        self._line_cache.clear()
        self.refresh()

    def render_line(self, y: int) -> Strip:
        """RichLog omits Strip.apply_offsets — required for mouse text selection."""
        scroll_x, scroll_y = self.scroll_offset
        content_y = scroll_y + y
        width = self.scrollable_content_region.width

        if content_y >= len(self.lines):
            strip = Strip.blank(width, self.rich_style)
            return strip.apply_offsets(scroll_x, content_y)

        line = self._render_line(content_y, scroll_x, width)
        strip = line.apply_style(self.rich_style)
        strip = self._selection_strip(strip, content_y)
        return strip.apply_offsets(scroll_x, content_y)

    def _selection_strip(self, strip: Strip, content_y: int) -> Strip:
        selection = self.text_selection
        if selection is None:
            return strip
        span = selection.get_span(content_y)
        if span is None:
            return strip
        start, end = span
        if end == -1:
            end = len(strip.text)
        selection_style = self.screen.get_component_rich_style("screen--selection")
        line_text = Text(strip.text, no_wrap=True)
        line_text.stylize(self.rich_style)
        line_text.stylize(selection_style, start, end)
        segments = self.app.console.render(line_text)
        from rich.segment import Segment

        lines = list(Segment.split_lines(segments))
        if not lines:
            return strip
        cell_len = sum(seg.cell_length for seg in lines[0])
        return Strip(lines[0], cell_len)

    def on_mouse_scroll_down(self, event: events.MouseScrollDown) -> None:
        self.focus(scroll_visible=False)

    def on_mouse_scroll_up(self, event: events.MouseScrollUp) -> None:
        self.focus(scroll_visible=False)

    async def _on_click(self, event: events.Click) -> None:
        if event.widget is self:
            self.focus(scroll_visible=False)
        await super()._on_click(event)

    def action_copy_log_selection(self) -> None:
        selected = self.screen.get_selected_text()
        if not selected:
            raise SkipAction()
        app = self.app
        push = getattr(app, "_push_selection_to_clipboard", None)
        if callable(push):
            push(selected)
        else:
            app.copy_to_clipboard(selected)

    def action_select_all_log(self) -> None:
        self.screen.select_container(self)

    def action_scroll_to_tail(self) -> None:
        self.scroll_to_tail()