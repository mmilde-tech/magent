from __future__ import annotations

import unittest

from magent.core.execution_loop import (
    empty_reply_should_auto_continue,
    identical_tool_call_should_stop,
    push_guidance,
    tool_call_signature,
)


class EmptyReplyContinueTests(unittest.TestCase):
    def test_after_tool_step(self) -> None:
        self.assertTrue(
            empty_reply_should_auto_continue(
                iteration=2, user_text="hello", ask_mode=False
            )
        )

    def test_fix_intent_first_step(self) -> None:
        self.assertTrue(
            empty_reply_should_auto_continue(
                iteration=1, user_text="fix the theme toggle bug", ask_mode=False
            )
        )

    def test_ask_mode_off(self) -> None:
        self.assertFalse(
            empty_reply_should_auto_continue(
                iteration=3, user_text="fix it", ask_mode=True
            )
        )

    def test_casual_first_turn_off(self) -> None:
        self.assertFalse(
            empty_reply_should_auto_continue(
                iteration=1, user_text="what does this repo do?", ask_mode=False
            )
        )

    def test_identical_tool_call_stops_after_nudge_budget(self) -> None:
        self.assertFalse(identical_tool_call_should_stop(1))
        self.assertFalse(identical_tool_call_should_stop(2))
        self.assertFalse(identical_tool_call_should_stop(3))
        self.assertTrue(identical_tool_call_should_stop(4))

    def test_identical_restore_file_stops_sooner(self) -> None:
        self.assertFalse(identical_tool_call_should_stop(1, "restore_file"))
        self.assertTrue(identical_tool_call_should_stop(2, "restore_file"))

    def test_identical_write_file_stops_sooner(self) -> None:
        self.assertFalse(identical_tool_call_should_stop(1, "write_file"))
        self.assertTrue(identical_tool_call_should_stop(2, "write_file"))

    def test_tool_signature_ignores_json_spacing(self) -> None:
        a = tool_call_signature("read_file", '{"path": "a"}')
        b = tool_call_signature("read_file", '{ "path" : "a" }')
        self.assertEqual(a, b)

    def test_guidance_replaces_previous_nudge(self) -> None:
        messages = [
            {"role": "user", "content": "fix the page"},
            {
                "role": "user",
                "content": "Syntax verification blocked finishing this turn. old details",
            },
        ]
        push_guidance(messages, "Syntax verification blocked finishing this turn. new details")
        self.assertEqual(len(messages), 2)
        self.assertIn("new details", messages[-1]["content"])
        push_guidance(messages, "Built-in browser smoke found a contrast issue.")
        self.assertEqual(len(messages), 2)


if __name__ == "__main__":
    unittest.main()