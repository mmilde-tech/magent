# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

import config
from core.llm_chat import live_preview_text


class StreamVerboseTests(unittest.TestCase):
    def test_normal_preview_capped(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = False
        try:
            long = "word " * 80
            out = live_preview_text(long)
            self.assertLessEqual(len(out), config.LIVE_PREVIEW_MAX_CHARS)
            self.assertTrue(out.endswith("…"))
        finally:
            config.STREAM_VERBOSE = prev

    def test_verbose_preview_much_longer(self) -> None:
        prev = config.STREAM_VERBOSE
        config.STREAM_VERBOSE = True
        try:
            long = "word " * 80
            out = live_preview_text(long)
            self.assertGreater(len(out), config.LIVE_PREVIEW_MAX_CHARS)
        finally:
            config.STREAM_VERBOSE = prev


if __name__ == "__main__":
    unittest.main()