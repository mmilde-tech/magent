# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""run_check picks a check that fits; run_tests is offered only when tests exist."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas


class RunCheckTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name).resolve()
        self.ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT)

    def _check(self, **args: str) -> dict:
        return execute_tool("run_check", json.dumps(args), self.ctx)

    def _offered(self) -> set[str]:
        return {
            s["function"]["name"]
            for s in openai_tool_schemas(workspace=self.ws, permission=PermissionMode.EDIT)
        }

    def test_file_without_runner_gets_syntax_check(self) -> None:
        (self.ws / "site.css").write_text("a { color: red; }\n", encoding="utf-8")
        for kind in ("css", "", "node_file"):
            with self.subTest(kind):
                out = self._check(kind=kind, path="site.css")
                self.assertTrue(out["success"], out)
                self.assertEqual(out["runner"], "validate_syntax")
        self.assertFalse(self.ctx.run_check_passed_this_turn)

    def test_kind_may_be_left_out(self) -> None:
        self.assertTrue(self._check().get("skipped"))
        (self.ws / "tests").mkdir()
        (self.ws / "tests" / "test_a.py").write_text(
            "import unittest\nclass A(unittest.TestCase):\n    def test_a(self): pass\n", encoding="utf-8"
        )
        self.assertTrue(self._check()["success"])
        self.assertTrue(self.ctx.run_check_passed_this_turn)

    def test_run_tests_offered_only_with_tests(self) -> None:
        pkg = self.ws / "node_modules" / "x"
        pkg.mkdir(parents=True)
        (pkg / "test_x.py").write_text("", encoding="utf-8")
        self.assertNotIn("run_tests", self._offered())
        (self.ws / "test_app.py").write_text("", encoding="utf-8")
        self.assertIn("run_tests", self._offered())


if __name__ == "__main__":
    unittest.main()
