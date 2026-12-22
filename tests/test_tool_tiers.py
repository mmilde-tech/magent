from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.tool_registry import openai_tool_schemas


class ToolTierTests(unittest.TestCase):
    def test_slim_omits_legacy_patch_tools(self) -> None:
        prev = config.LEGACY_PATCH_TOOLS
        try:
            config.LEGACY_PATCH_TOOLS = False
            with tempfile.TemporaryDirectory() as td:
                ws = Path(td)
                (ws / "main.py").write_text("x=1\n", encoding="utf-8")
                names = {
                    s["function"]["name"]
                    for s in openai_tool_schemas(
                        workspace=ws,
                        permission=PermissionMode.EDIT,
                    )
                }
                self.assertIn("edit_file", names)
                self.assertIn("copy_file", names)
                self.assertNotIn("apply_patch", names)
                self.assertNotIn("replace_lines", names)
        finally:
            config.LEGACY_PATCH_TOOLS = prev


if __name__ == "__main__":
    unittest.main()