# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""edit_file with end_string: a whole block changes in one step, named by its first and last line."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.edit_line_budget import estimate_tool_line_change
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas

SCRIPT = "".join(f"    const body{i} = makeBody({i}, 'orbit-{i}');\n" for i in range(200))
PAGE = (
    "<!doctype html>\n<html>\n<body>\n  <canvas id=\"c\"></canvas>\n"
    "  <script type=\"module\" src=\"app.js\"></script>\n"
    "  <script type=\"module\">\n" + SCRIPT + "  </script>\n</body>\n</html>\n"
)


class BlockEditTests(unittest.TestCase):
    def _edit(self, ws: Path, **args) -> dict:
        ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT)
        return execute_tool("edit_file", json.dumps({"path": "index.html", **args}), ctx)

    def test_removes_a_whole_script_block_in_one_step(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(PAGE, encoding="utf-8")
            (ws / "app.js").write_text(SCRIPT, encoding="utf-8")
            # Indentation in the anchors does not have to match.
            r = self._edit(ws, old_string='<script type="module">', end_string="</script>", new_string="")
            self.assertTrue(r.get("success"), r)
            after = (ws / "index.html").read_text(encoding="utf-8")
            self.assertNotIn("makeBody", after)
            self.assertIn('src="app.js"></script>', after)
            self.assertTrue(after.endswith("</body>\n</html>\n"))

    def test_unclear_start_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(PAGE, encoding="utf-8")
            r = self._edit(ws, old_string="<script", end_string="</script>", new_string="")
            self.assertFalse(r.get("success"))
            r = self._edit(ws, old_string="<template>", end_string="</script>", new_string="")
            self.assertFalse(r.get("success"))
            self.assertEqual((ws / "index.html").read_text(encoding="utf-8"), PAGE)

    def test_moved_block_does_not_count_against_the_line_limit(self) -> None:
        args = {"path": "index.html", "old_string": '<script type="module">', "end_string": "</script>", "new_string": ""}
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text(PAGE, encoding="utf-8")
            self.assertGreater(estimate_tool_line_change(ws, "edit_file", args).delta, 200)
            (ws / "app.js").write_text(SCRIPT, encoding="utf-8")
            self.assertEqual(estimate_tool_line_change(ws, "edit_file", args).delta, 0)

    def test_schema_offers_end_string(self) -> None:
        schema = next(s for s in openai_tool_schemas() if s["function"]["name"] == "edit_file")
        self.assertIn("end_string", schema["function"]["parameters"]["properties"])


if __name__ == "__main__":
    unittest.main()
