from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from magent import config
from magent.config import PermissionMode
from magent.core.conversation import build_system_prompt


class CompactPromptTests(unittest.TestCase):
    def test_compact_prompt_includes_core_harness_hints(self) -> None:
        prev_w = config.SYSTEM_PROMPT_WEB_INLINE
        try:
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "index.html").write_text("<html></html>", encoding="utf-8")
                config.SYSTEM_PROMPT_WEB_INLINE = False
                prompt = build_system_prompt(ws, PermissionMode.EDIT)
                self.assertIn("run_tests", prompt)
                self.assertIn("symbol=name", prompt)
                # Prompts may name the skill tools only when the turn offers them.
                with patch.object(config, "TOOL_SKILLS_ENABLED", False):
                    self.assertNotIn("load_skill", build_system_prompt(ws, PermissionMode.EDIT))
                with patch.object(config, "TOOL_SKILLS_ENABLED", True):
                    self.assertIn("load_skill", build_system_prompt(ws, PermissionMode.EDIT))
        finally:
            config.SYSTEM_PROMPT_WEB_INLINE = prev_w


if __name__ == "__main__":
    unittest.main()