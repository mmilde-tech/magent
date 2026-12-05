# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.llm_retry import call_with_llm_retries, is_transient_llm_error


class LlmRetryTests(unittest.TestCase):
    def test_transient_timeout(self) -> None:
        self.assertTrue(is_transient_llm_error("Request timed out"))

    def test_non_retry_400(self) -> None:
        self.assertFalse(is_transient_llm_error("Error code: 400 — model not loaded"))

    def test_retries_then_success(self) -> None:
        calls = {"n": 0}

        def flaky() -> str:
            calls["n"] += 1
            if calls["n"] < 2:
                raise ConnectionError("connection reset")
            return "ok"

        self.assertEqual(
            call_with_llm_retries(flaky, attempts=3, base_delay_sec=0.01),
            "ok",
        )
        self.assertEqual(calls["n"], 2)


if __name__ == "__main__":
    unittest.main()