from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from magent.config import PermissionMode
from magent.core.tool_registry import ToolContext, execute_tool
from magent.core.turn_gates import UndefinedNamesGateCounters, run_undefined_names_gate
from magent.security.backups import BackupStore
from magent.tools.undefined_names import undefined_names


class UndefinedNamesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def put(self, rel: str, text: str) -> None:
        (self.ws / rel).write_text(text, encoding="utf-8")

    def test_python_typo_and_valid_code(self) -> None:
        self.put("a.py", "import os\n\n\ndef f(x):\n    return helpr(x) + os.sep\n")
        self.assertEqual(undefined_names(self.ws, "a.py"), {"helpr": 5})
        self.put(
            "b.py",
            "from typing import Any\n\nCOUNT = 0\n\n\nclass A:\n    y = 1\n\n    def m(self) -> Any:\n"
            "        global LATE\n        LATE = [z for z in range(3) if (k := z)]\n"
            "        try:\n            return __file__, __class__, COUNT\n"
            "        except ValueError as e:\n            return e\n\n\n"
            "def g():\n    n = 1\n\n    def h():\n        nonlocal n\n        n += 1\n        return LATE\n"
            "    return h\n",
        )
        self.assertEqual(undefined_names(self.ws, "b.py"), {})
        self.put("c.py", "from os import *\nprint(anything)\n")
        self.assertEqual(undefined_names(self.ws, "c.py"), {})

    def test_javascript_across_files(self) -> None:
        self.put("lib.js", "function helper(x) { return x; }\nwindow.boot = () => 1;\n")
        self.put(
            "app.js",
            "const { pick } = lib;\nclass A { draw(c) { c(); pick(); } }\n"
            "const o = { run(a, b) { return a(b); } };\n"
            "boot(); helper(1); new A(); setTimeout(() => {}, 1);\n"
            "const s = `${helper(2)} text(now)`; // comment(here)\nif (s) { go(1); }\n",
        )
        self.assertEqual(undefined_names(self.ws, "app.js"), {"go": 6})

    def test_library_page_reports_only_near_misses(self) -> None:
        self.put("index.html", '<script src="https://cdn.test/d3.js"></script><script src="a.js"></script>')
        self.put("a.js", "function renderChart() {}\nd3plot(1);\nrenderChrt();\n")
        self.assertEqual(undefined_names(self.ws, "a.js"), {"renderChrt": 3})

    def test_browser_classes_are_not_reported(self) -> None:
        self.put("a.js", "class Player {}\nnew IntersectionObserver(() => {});\nnew Playr();\n")
        self.assertEqual(undefined_names(self.ws, "a.js"), {"Playr": 3})

    def test_inline_script_lines(self) -> None:
        self.put("index.html", "<body>\n<p>call(me)</p>\n<script>\nstart();\n</script>\n</body>")
        self.assertEqual(undefined_names(self.ws, "index.html"), {"start": 4})

    def edit(self, ctx: ToolContext, path: str, old: str, new: str) -> dict:
        args = json.dumps({"path": path, "old_string": old, "new_string": new})
        return execute_tool("edit_file", args, ctx)

    def test_edit_reports_only_what_it_caused(self) -> None:
        self.put("lib.js", "function helper(x) {\n  return x;\n}\n")
        self.put("app.js", "function main() {\n  old_bug();\n  return helper(1);\n}\nmain();\n")
        ctx = ToolContext(
            workspace=self.ws, permission=PermissionMode.EDIT, backups=BackupStore(self.ws)
        )
        fine = self.edit(ctx, "app.js", "helper(1)", "helper(2)")
        self.assertTrue(fine["success"], fine)
        self.assertNotIn("undefined_names", fine)
        # Renaming the function breaks its caller in another file.
        renamed = self.edit(ctx, "lib.js", "function helper(x)", "function helperTwo(x)")
        self.assertIn("app.js line 3: helper", renamed["undefined_names"])

        counters = UndefinedNamesGateCounters()
        args = {"workspace": self.ws, "undefined": ctx.undefined_names, "counters": counters}
        first = run_undefined_names_gate(**args, ui=MagicMock())
        self.assertEqual(first.action, "retry")
        self.assertIn("helper", first.nudge)
        self.assertNotIn("old_bug", first.nudge)
        self.assertEqual(run_undefined_names_gate(**args, ui=MagicMock()).action, "proceed")
        self.edit(ctx, "app.js", "helper(2)", "helperTwo(2)")
        args["counters"] = UndefinedNamesGateCounters()
        self.assertEqual(run_undefined_names_gate(**args, ui=MagicMock()).action, "proceed")


class EditFeedbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.file = self.ws / "a.js"
        self.file.write_text(
            "function one() {\n  let a = 1;\n  return a;\n}\nfunction two() {\n  let b = 2;\n  return a;\n}\n",
            encoding="utf-8",
        )

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def edit(self, old: str, new: str) -> dict:
        from magent.tools.filesystem import tool_edit_file

        return tool_edit_file(self.ws, "a.js", old, new)

    def test_ambiguous_match_names_the_places(self) -> None:
        res = self.edit("  return a;", "  return 0;")
        self.assertEqual(
            res["places"],
            [
                {"line": 3, "in": "one", "line_above": "  let a = 1;"},
                {"line": 7, "in": "two", "line_above": "  let b = 2;"},
            ],
        )

    def test_repeated_insert_is_not_applied_twice(self) -> None:
        old, new = "  let a = 1;", "  let a = 1;\n  let extra = 5;"
        self.assertTrue(self.edit(old, new)["success"])
        again = self.edit(old, new)
        self.assertTrue(again["no_op"])
        self.assertIn("already contains", again["error"])
        self.assertEqual(self.file.read_text(encoding="utf-8").count("extra"), 1)

    def test_edits_that_shorten_text_still_work(self) -> None:
        self.assertTrue(self.edit("function two() {\n  let b = 2;", "function two() {")["success"])
        same = self.edit("  let a = 1;", "  let a = 1;")
        self.assertIn("identical", same["error"])


if __name__ == "__main__":
    unittest.main()
