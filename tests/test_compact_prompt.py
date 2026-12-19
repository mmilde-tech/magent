from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import config
from config import PermissionMode
from core.conversation import build_system_prompt


class CompactPromptTests(unittest.TestCase):
    def test_compact_prompt_includes_core_harness_hints(self) -> None:
        prev_w = config.SYSTEM_PROMPT_WEB_INLINE
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "index.html").write_text("<html></html>", encoding="utf-8")
                config.SYSTEM_PROMPT_WEB_INLINE = False
                prompt = build_system_prompt(ws, PermissionMode.EDIT)
                self.assertIn("load_skill verify-work", prompt)
                self.assertIn("web-design-baseline", prompt)
                self.assertIn("run_tests", prompt)
        finally:
            config.SYSTEM_PROMPT_WEB_INLINE = prev_w


if __name__ == "__main__":
    unittest.main()