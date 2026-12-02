from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import config
from config import PermissionMode
from core.conversation import build_system_prompt


class CompactPromptTests(unittest.TestCase):
    def test_compact_shorter_than_legacy(self) -> None:
        prev_c = config.COMPACT_SYSTEM_PROMPT
        prev_w = config.SYSTEM_PROMPT_WEB_INLINE
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "index.html").write_text("<html></html>", encoding="utf-8")
                config.COMPACT_SYSTEM_PROMPT = True
                config.SYSTEM_PROMPT_WEB_INLINE = False
                compact = build_system_prompt(ws, PermissionMode.EDIT)
                config.COMPACT_SYSTEM_PROMPT = False
                legacy = build_system_prompt(ws, PermissionMode.EDIT)
                self.assertLess(len(compact), len(legacy))
                self.assertIn("load_skill verify-work", compact)
        finally:
            config.COMPACT_SYSTEM_PROMPT = prev_c
            config.SYSTEM_PROMPT_WEB_INLINE = prev_w


if __name__ == "__main__":
    unittest.main()