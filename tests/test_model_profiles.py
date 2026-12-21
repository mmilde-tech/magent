# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import unittest

from core.model_profiles import profile_prompt_addon, resolve_model_profile


class ModelProfileTests(unittest.TestCase):
    def test_gemma_profile(self) -> None:
        prof = resolve_model_profile("google/gemma-3-4b")
        self.assertEqual(prof.key, "gemma")
        self.assertIn("index.html", prof.prompt_addon)

    def test_qwen_coder(self) -> None:
        prof = resolve_model_profile("qwen/qwen2.5-coder-7b")
        self.assertEqual(prof.key, "qwen_coder")

    def test_qwen4_agentic(self) -> None:
        prof = resolve_model_profile("qwen4-35b-a3b-ud-iq2_xxs-00001-of-00002")
        self.assertEqual(prof.key, "qwen4")
        self.assertTrue(prof.adaptive_thinking)

    def test_qwen3_coder_not_adaptive(self) -> None:
        prof = resolve_model_profile("qwen3-coder-30b-a3b-instruct-q4_k_s")
        self.assertEqual(prof.key, "qwen_coder")
        self.assertFalse(prof.adaptive_thinking)

    def test_addon_non_empty_for_gemma(self) -> None:
        self.assertIn("Gemma", profile_prompt_addon("gemma-2-9b"))


if __name__ == "__main__":
    unittest.main()