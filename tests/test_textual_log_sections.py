# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import threading
import unittest
from unittest.mock import MagicMock

from magent.interface.chat_palette import LOG_SECTION_RULE, log_section_break
from magent.interface.textual_ui import TextualAgentUI


class TextualLogSectionTests(unittest.TestCase):
    def test_section_rule_is_compact(self) -> None:
        self.assertIn("─", log_section_break())
        self.assertLessEqual(len(LOG_SECTION_RULE), 80)

    def test_dividers_only_between_sections(self) -> None:
        app = MagicMock()
        app._thread_id = threading.get_ident()
        chunks: list[str] = []

        def capture(markup: str) -> None:
            chunks.append(markup)

        app.write_log = capture
        app.append_activity_log = capture
        ui = TextualAgentUI(app)

        ui.user_input_echo("hi")
        ui._activity_line("note one")
        ui._activity_line("note two")
        ui.tool_call("read_file", '{"path":"a"}')
        ui.tool_result("read_file", {"success": True})
        ui.assistant_message("done")

        joined = "".join(chunks)
        self.assertEqual(joined.count(LOG_SECTION_RULE), 3)


if __name__ == "__main__":
    unittest.main()