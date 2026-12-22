# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""write_file content_from: existing code goes into another file without being retyped."""

import json
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.execution_loop import identical_tool_call_should_stop
from magent.core.tool_registry import ToolContext, execute_tool

PART2 = "".join(f"planets.push(makePlanet({i}));\n" for i in range(300))


class ContentFromTests(unittest.TestCase):
    def _write(self, ws: Path, **args) -> dict:
        ctx = ToolContext(workspace=ws, permission=PermissionMode.EDIT)
        return execute_tool("write_file", json.dumps(args), ctx)

    def test_draft_is_appended_without_retyping(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".local-agent").mkdir()
            (ws / ".local-agent" / "part2.js").write_text(PART2, encoding="utf-8")
            (ws / "app.js").write_text("const planets = [];\n", encoding="utf-8")
            r = self._write(ws, path="app.js", content_from=".local-agent/part2.js", append=True)
            self.assertTrue(r.get("success"), r)
            self.assertEqual((ws / "app.js").read_text(encoding="utf-8"), "const planets = [];\n" + PART2)

    def test_secrets_and_missing_files_are_refused(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
            r = self._write(ws, path="notes.txt", content_from=".env")
            self.assertFalse(r.get("success"))
            r = self._write(ws, path="notes.txt", content_from="nope.js")
            self.assertFalse(r.get("success"))
            self.assertFalse((ws / "notes.txt").exists())

    def test_identical_failed_edit_is_not_rerun(self) -> None:
        self.assertTrue(identical_tool_call_should_stop(2, "edit_file"))
        self.assertFalse(identical_tool_call_should_stop(2, "read_file"))


if __name__ == "__main__":
    unittest.main()
