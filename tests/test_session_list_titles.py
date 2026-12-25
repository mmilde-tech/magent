from __future__ import annotations

import unittest

from magent.memory.session_memory import session_display_title, session_has_transcript


class SessionListTitlesTests(unittest.TestCase):
    def test_title_from_first_user_message(self) -> None:
        data = {"title": "", "messages": [{"role": "user", "content": "Redesign the gradient CSS"}]}
        self.assertEqual(session_display_title(data), "Redesign the gradient CSS")

    def test_empty_session_hidden_from_has_transcript(self) -> None:
        self.assertFalse(session_has_transcript({"messages": []}))
        self.assertFalse(session_has_transcript({"messages": [{"role": "system", "content": "x"}]}))

    def test_tool_only_assistant_counts(self) -> None:
        data = {
            "messages": [
                {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [{"id": "1", "type": "function", "function": {"name": "read_file"}}],
                }
            ]
        }
        self.assertTrue(session_has_transcript(data))


if __name__ == "__main__":
    unittest.main()