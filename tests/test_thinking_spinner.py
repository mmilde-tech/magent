import re
import unittest
from unittest.mock import patch

from rich.text import Text

from magent.core.llm_stream_stats import StreamProgress
from magent.interface.thinking_spinner import (
    SPINNER_FRAMES,
    busy_status_markup,
    format_elapsed,
    spinner_frame,
    stream_phase,
    verb_for_tool,
)


class ThinkingSpinnerTests(unittest.TestCase):
    def test_frames_cycle(self):
        n = len(SPINNER_FRAMES)
        self.assertEqual(spinner_frame(0), spinner_frame(n))
        self.assertNotEqual(spinner_frame(0), spinner_frame(1))

    def test_markup_has_elapsed_and_hint(self):
        m = busy_status_markup(3, 12.9, " · 2 queued")
        self.assertIn("Working…", m)
        self.assertIn("12s · 2 queued", m)

    def test_hint_and_verb(self):
        m = busy_status_markup(0, 3, "", "Reading")
        self.assertIn("Reading…", m)
        self.assertIn("esc to interrupt", m)

    def test_detail_is_kept(self):
        m = busy_status_markup(0, 3, "", "Thinking", "Step 2 · 340 tok · 18 tok/s")
        self.assertIn("Step 2 · 340 tok · 18 tok/s", m)
        self.assertTrue(m.index("Thinking") < m.index("Step 2"))

    def test_verb_for_tool(self):
        self.assertEqual(verb_for_tool("read_file"), "Reading")
        self.assertEqual(verb_for_tool("edit_file"), "Editing")
        self.assertEqual(verb_for_tool("run_tests"), "Verifying")
        self.assertEqual(verb_for_tool("web_search"), "Researching")
        self.assertEqual(verb_for_tool("something_new"), "Working")

    def test_negative_elapsed_clamped(self):
        self.assertIn(" 0s", busy_status_markup(0, -5))

    def test_format_elapsed(self):
        self.assertEqual(format_elapsed(42.9), "42s")
        self.assertEqual(format_elapsed(399), "6m 39s")
        self.assertEqual(format_elapsed(3725), "1h 02m")

    def test_stream_phase_follows_the_model(self):
        self.assertEqual(stream_phase(""), ("Waiting for model", ""))
        self.assertEqual(stream_phase("waiting for first tokens…"), ("Waiting for model", ""))
        self.assertEqual(
            stream_phase("Reading prompt 45% (3.1k/6.9k tok) · ~11s left"),
            ("Reading prompt", "45% (3.1k/6.9k tok) · ~11s left"),
        )
        self.assertEqual(
            stream_phase("Reading prompt 100% (1.0k/1.0k tok) · model is thinking…"), ("Thinking", "")
        )
        # The reasoning hint's own token count and timer are dropped: the line has both already.
        self.assertEqual(stream_phase("Thinking… ~863 tok · 398s"), ("Thinking", ""))
        self.assertEqual(stream_phase("Reasoning…"), ("Thinking", ""))
        self.assertEqual(stream_phase("Preparing tool(s): edit_file"), ("Preparing tool call", "edit_file"))
        self.assertEqual(stream_phase("Root cause is in moveCards"), ("Writing", "Root cause is in moveCards"))
        self.assertEqual(stream_phase("Root cause is in moveCards", verbose=True), ("Writing", ""))
        self.assertEqual(stream_phase("Complete"), ("Finishing", ""))


class _FakeApp:
    def __init__(self):
        self.phase = ("", "")

    def call_from_thread(self, cb, *args, **kwargs):
        cb(*args, **kwargs)

    def set_busy_phase(self, verb, detail):
        self.phase = (verb, detail)

    def __getattr__(self, _name):
        return lambda *a, **k: None


class StatusLineTests(unittest.TestCase):
    """The busy line shows one timer and one state word, following what mAgent is doing."""

    def setUp(self):
        from magent import config
        from magent.interface.textual_ui import TextualAgentUI

        self.patches = [
            patch.object(config, "LLM_SHOW_STREAM_TOKENS", True),
            patch.object(config, "STREAM_VERBOSE", True),
        ]
        for p in self.patches:
            p.start()
        self.app = _FakeApp()
        self.ui = TextualAgentUI(self.app)

    def tearDown(self):
        for p in reversed(self.patches):
            p.stop()

    def line(self, turn_elapsed=399):
        verb, detail = self.app.phase
        return Text.from_markup(busy_status_markup(0, turn_elapsed, "", verb, detail)).plain

    def test_streaming_reasoning_has_one_timer_and_one_state(self):
        self.ui.llm_wait_start(1, "qwen", context_tokens_est=30000)
        progress = StreamProgress(
            completion_est=863, elapsed_sec=398.0, first_token_sec=218.0, reasoning_chars=3452
        )
        self.ui.llm_live_preview("Thinking… ~863 tok · 398s", 1, "qwen", progress=progress)
        text = self.line()
        self.assertEqual(re.findall(r"\b\d+m \d+s\b|\b\d+s\b", text), ["6m 39s"], text)
        self.assertNotIn("Streaming", text)
        self.assertEqual(text.count("Thinking"), 1, text)
        self.assertIn("Step 1", text)
        self.assertIn("~863 out", text)
        self.assertIn("tok/s", text)

    def test_phases_follow_the_process(self):
        self.ui.llm_wait_start(2, "qwen", context_tokens_est=30000)
        self.assertEqual(self.app.phase[0], "Waiting for model")
        self.assertIn("ctx ~30.0k", self.line())
        self.ui.llm_live_preview("Reading prompt 45% (13k/30k tok) · ~11s left", 2, "qwen")
        self.assertEqual(self.app.phase[0], "Reading prompt")
        self.assertIn("~11s left", self.line())
        self.ui.llm_live_preview("Preparing tool(s): read_file", 2, "qwen", progress=StreamProgress(completion_est=40))
        self.assertEqual(self.app.phase[0], "Preparing tool call")
        self.ui.tool_call("read_file", '{"path": "a.js"}')
        text = self.line()
        self.assertEqual(self.app.phase[0], "Reading")
        self.assertIn("Step 2", text)
        self.assertIn("read_file", text)
        self.assertNotIn("out", text)  # the finished model call's counter is gone
        self.ui.llm_wait_start(3, "qwen", context_tokens_est=31000)
        self.assertEqual(self.app.phase[0], "Waiting for model")
        self.assertIn("Step 3", self.line())


if __name__ == "__main__":
    unittest.main()
