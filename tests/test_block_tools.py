from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from config import PermissionMode
from core.tool_registry import ToolContext, execute_tool
from security.backups import BackupStore
from tools.block_resolve import resolve_block_span


class BlockResolveTests(unittest.TestCase):
    def test_python_function(self) -> None:
        text = "def foo():\n    return 1\n\ndef bar():\n    pass\n"
        span = resolve_block_span(text, "a.py", "foo")
        self.assertIsInstance(span, object)
        assert not isinstance(span, str)
        self.assertEqual(span.start_line, 1)
        self.assertGreaterEqual(span.end_line, 2)

    def test_js_function(self) -> None:
        text = "function greet() {\n  return 'hi';\n}\n"
        span = resolve_block_span(text, "a.js", "greet")
        assert not isinstance(span, str)
        self.assertEqual(span.start_line, 1)

    def test_css_rule(self) -> None:
        text = ".card {\n  color: red;\n}\n"
        span = resolve_block_span(text, "a.css", ".card")
        assert not isinstance(span, str)
        self.assertIn("card", span.selector)


class BlockToolTests(unittest.TestCase):
    def test_replace_block(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "x.py").write_text("def foo():\n    return 1\n", encoding="utf-8")
            ctx = ToolContext(
                workspace=ws, permission=PermissionMode.EDIT, backups=BackupStore(ws)
            )
            r = execute_tool(
                "read_block",
                json.dumps({"path": "x.py", "selector": "foo"}),
                ctx,
            )
            self.assertTrue(r["success"])
            self.assertIn("1:", r.get("content", ""))
            r2 = execute_tool(
                "replace_block",
                json.dumps(
                    {
                        "path": "x.py",
                        "selector": "foo",
                        "new_content": "def foo():\n    return 2\n",
                    }
                ),
                ctx,
            )
            self.assertTrue(r2["success"])
            self.assertIn("return 2", (ws / "x.py").read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()