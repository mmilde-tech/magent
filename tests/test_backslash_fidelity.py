# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Backslashes the model writes reach the file; only clear over-escaping is undone."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from magent.config import PermissionMode
from magent.core.tool_call_heal import heal_message_tool_calls
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas

QUOTED = 'console.log("say \\"hi\\"");\n'
SAMPLES = (
    QUOTED,
    "const re = /\\\\d+\\/\"x\"/;\n",
    'path = "C:\\\\temp\\\\new"\n',
    "s = 'it\\'s'\n",
    'a = "one\\ntwo\\\\n"\n',
)


class BackslashFidelityTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "a.txt"
        self.ctx = ToolContext(workspace=Path(tmp.name), permission=PermissionMode.EDIT)

    def _call(self, name: str, **args: object) -> dict:
        """Same route as a model call: heal, then run."""
        fn = SimpleNamespace(name=name, arguments=json.dumps({"path": "a.txt", **args}))
        msg = SimpleNamespace(
            content="", tool_calls=[SimpleNamespace(id="1", type="function", function=fn)]
        )
        heal_message_tool_calls(msg, openai_tool_schemas())
        return execute_tool(name, fn.arguments, self.ctx)

    def _text(self) -> str:
        return self.file.read_bytes().decode("utf-8")

    def test_write_file_keeps_escapes(self) -> None:
        for text in SAMPLES:
            with self.subTest(text):
                self.file.unlink(missing_ok=True)
                self.assertTrue(self._call("write_file", content=text)["success"])
                self.assertEqual(self._text(), text)

    def test_edit_file_keeps_escapes(self) -> None:
        for text in SAMPLES:
            with self.subTest(text):
                self.file.write_bytes(f"start\n{text}end\n".encode())
                new = text.rstrip("\n") + " // edited\n"
                res = self._call("edit_file", old_string=text, new_string=new)
                self.assertTrue(res["success"], res)
                self.assertEqual(self._text(), f"start\n{new}end\n")

    def test_replace_lines_keeps_escapes(self) -> None:
        self.file.write_bytes(b"start\nold\nend\n")
        res = self._call(
            "replace_lines", start_line=2, end_line=2, content=QUOTED, expected_old="old"
        )
        self.assertTrue(res["success"], res)
        self.assertEqual(self._text(), f"start\n{QUOTED}end\n")

    def test_apply_patch_keeps_escapes(self) -> None:
        for text in SAMPLES:
            with self.subTest(text):
                line = text.rstrip("\n")
                self.file.write_bytes(f"start\n{text}old\n".encode())
                res = self._call(
                    "apply_patch", patch=f"@@ -1,3 +1,3 @@\n start\n {line}\n-old\n+{line} new\n"
                )
                self.assertTrue(res["success"], res)
                self.assertEqual(self._text(), f"start\n{text}{line} new\n")

    def test_over_escaped_calls_still_work(self) -> None:
        bad, good = '<p class=\\"b\\">\n', '<p class="b">\n'
        self._call("write_file", content=bad)
        self.assertEqual(self._text(), good)
        res = self._call("edit_file", old_string=bad, new_string='<p class=\\"c\\">\n')
        self.assertTrue(res["success"], res)
        self.assertEqual(self._text(), '<p class="c">\n')
        res = self._call(
            "apply_patch", patch='@@ -1 +1 @@\n-<p class=\\"c\\">\n+<p class=\\"d\\">\n'
        )
        self.assertTrue(res["success"], res)
        self.assertEqual(self._text(), '<p class="d">\n')

    def test_over_escaped_edit_of_escaped_code(self) -> None:
        self.file.write_bytes(QUOTED.encode())
        over = json.dumps(QUOTED.rstrip("\n"))[1:-1]
        res = self._call("edit_file", old_string=over, new_string=over.replace("hi", "yo"))
        self.assertTrue(res["success"], res)
        self.assertEqual(self._text(), QUOTED.replace("hi", "yo"))

    def test_patch_context_is_kept_from_disk(self) -> None:
        self.file.write_bytes(f"{QUOTED}old\n".encode())
        res = self._call(
            "apply_patch", patch='@@ -1,2 +1,2 @@\n console.log("say "hi"");\n-old\n+new\n'
        )
        self.assertTrue(res["success"], res)
        self.assertEqual(self._text(), f"{QUOTED}new\n")


if __name__ == "__main__":
    unittest.main()
