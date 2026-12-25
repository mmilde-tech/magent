# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import time
import unittest
from unittest.mock import MagicMock

from magent import config
from magent.interface.textual_ui import TextualAgentUI


class StreamPreviewLogTests(unittest.TestCase):
    def test_logs_first_preview_immediately_compact(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = False
        try:
            app = MagicMock()
            ui = TextualAgentUI(app)
            ui._activity_line = MagicMock()
            ui._maybe_log_stream_preview("hello world", "hello world")
            ui._activity_line.assert_called_once()
            self.assertIn("hello world", ui._activity_line.call_args[0][0])
        finally:
            config.STREAM_VERBOSE = prev

    def test_verbose_updates_same_stream_block(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = True
        try:
            app = MagicMock()
            ui = TextualAgentUI(app)
            ui._activity_line = MagicMock()
            ui._update_stream_preview_line = MagicMock()
            ui._maybe_log_stream_preview("hello", "hello")
            ui._last_model_output_log_at = time.monotonic() - 1.0
            ui._maybe_log_stream_preview("hello world", "hello world")
            self.assertEqual(ui._update_stream_preview_line.call_count, 2)
            ui._activity_line.assert_not_called()
        finally:
            config.STREAM_VERBOSE = prev

    def test_throttles_unchanged_hint_compact(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = False
        try:
            app = MagicMock()
            ui = TextualAgentUI(app)
            ui._activity_line = MagicMock()
            ui._last_logged_hint = "same"
            ui._maybe_log_stream_preview("same", "same text")
            ui._activity_line.assert_not_called()
        finally:
            config.STREAM_VERBOSE = prev

    def test_throttles_unchanged_hint_verbose(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = True
        try:
            app = MagicMock()
            ui = TextualAgentUI(app)
            ui._activity_line = MagicMock()
            ui._last_logged_hint = "same text"
            ui._maybe_log_stream_preview("short", "same text")
            ui._activity_line.assert_not_called()
        finally:
            config.STREAM_VERBOSE = prev

    def test_throttles_by_interval(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = False
        app = MagicMock()
        ui = TextualAgentUI(app)
        ui._activity_line = MagicMock()
        ui._maybe_log_stream_preview("a", "text a")
        ui._activity_line.reset_mock()
        ui._maybe_log_stream_preview("ab", "text ab")
        ui._activity_line.assert_not_called()
        ui._last_model_output_log_at = time.monotonic() - 5.0
        ui._maybe_log_stream_preview("abc", "text abc")
        ui._activity_line.assert_called_once()
        config.STREAM_VERBOSE = prev


if __name__ == "__main__":
    unittest.main()