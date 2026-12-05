# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.text_sanitize import is_reasoning_only_reply, strip_think_blocks


class TextSanitizeTests(unittest.TestCase):
    def test_strip_think_and_redacted(self) -> None:
        think = "\u003cthink\u003e"  # avoid editor stripping tags in source
        ethink = "\u003c/think\u003e"
        self.assertEqual(
            strip_think_blocks(f"Hi{think}secret{ethink} there"), "Hi there"
        )
        rr = "\u003credacted_reasoning\u003e"
        err = "\u003c/redacted_reasoning\u003e"
        self.assertEqual(strip_think_blocks(f"{rr}plan{err}Done."), "Done.")

    def test_reasoning_only(self) -> None:
        think = "\u003cthink\u003e"
        ethink = "\u003c/think\u003e"
        self.assertTrue(is_reasoning_only_reply(f"{think}only{ethink}"))
        self.assertFalse(is_reasoning_only_reply(""))
        self.assertFalse(is_reasoning_only_reply("visible"))


if __name__ == "__main__":
    unittest.main()