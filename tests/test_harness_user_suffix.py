# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.harness_user_suffix import (
    strip_harness_suffixes_from_all_user_messages,
    strip_harness_suffixes_from_prior_user_messages,
    strip_harness_user_suffixes,
)


class HarnessUserSuffixTests(unittest.TestCase):
    def test_strip_file_scope_block(self) -> None:
        raw = "fix gradients\n\n---\n[mAgent file scope]\n User limited writes"
        self.assertEqual(strip_harness_user_suffixes(raw), "fix gradients")

    def test_prior_user_messages_stripped_not_last(self) -> None:
        old = {
            "role": "user",
            "content": "css only\n\n---\n[mAgent file scope]\n blocked js",
        }
        new = {"role": "user", "content": "fix js\n\n---\n[mAgent task scope]\n x"}
        msgs = [old, {"role": "assistant", "content": "ok"}, new]
        strip_harness_suffixes_from_prior_user_messages(msgs)
        self.assertEqual(msgs[0]["content"], "css only")
        self.assertIn("[mAgent task scope]", msgs[2]["content"])

    def test_persist_strips_all_user_harness(self) -> None:
        msgs = [
            {
                "role": "user",
                "content": "a\n\n---\n[mAgent file scope]\n x",
            }
        ]
        out = strip_harness_suffixes_from_all_user_messages(msgs)
        self.assertEqual(out[0]["content"], "a")


if __name__ == "__main__":
    unittest.main()