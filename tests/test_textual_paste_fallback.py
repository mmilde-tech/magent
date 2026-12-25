# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Large pastes must land in the prompt even when the terminal dropped widget focus (Windows Terminal
shows a >5 KiB paste warning, Textual clears focus on AppBlur, then the paste arrives)."""

from __future__ import annotations

import unittest

from textual import events
from textual.app import App, ComposeResult
from textual.widgets import Static

from magent.interface.textual_app import PromptTextArea, paste_into_prompt

BIG = "line one\\n" + ("x" * 6000) + "\\nlast line"


class _PromptApp(App[None]):
    def compose(self) -> ComposeResult:
        yield Static("transcript", id="log")
        yield PromptTextArea(id="prompt-input")

    def on_paste(self, event: events.Paste) -> None:  # same fallback as MAgentApp
        if paste_into_prompt(self.screen, event.text):
            event.stop()


class PasteFallbackTests(unittest.IsolatedAsyncioTestCase):
    async def test_paste_with_no_focus_lands_in_prompt(self) -> None:
        app = _PromptApp()
        async with app.run_test() as pilot:
            app.screen.set_focus(None)
            await pilot.pause()
            self.assertIsNone(app.focused)
            app.post_message(events.Paste(BIG))
            await pilot.pause()
            prompt = app.query_one("#prompt-input", PromptTextArea)
            self.assertEqual(prompt.text, BIG)
            self.assertIs(app.focused, prompt)

    async def test_paste_after_app_blur_lands_in_prompt(self) -> None:
        app = _PromptApp()
        async with app.run_test() as pilot:
            app.query_one("#prompt-input", PromptTextArea).focus()
            await pilot.pause()
            app.post_message(events.AppBlur())
            await pilot.pause()
            app.post_message(events.Paste(BIG))
            app.post_message(events.AppFocus())
            await pilot.pause()
            self.assertEqual(app.query_one("#prompt-input", PromptTextArea).text, BIG)

    async def test_focused_prompt_inserts_once(self) -> None:
        app = _PromptApp()
        async with app.run_test() as pilot:
            prompt = app.query_one("#prompt-input", PromptTextArea)
            prompt.focus()
            await pilot.pause()
            app.post_message(events.Paste("hello"))
            await pilot.pause()
            self.assertEqual(prompt.text, "hello")


if __name__ == "__main__":
    unittest.main()
