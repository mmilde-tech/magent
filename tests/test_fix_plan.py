from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import config
from config import PermissionMode
from core.fix_plan import FixPlanState, parse_report_issues
from core.tool_registry import ToolContext, execute_tool
from security.backups import BackupStore


class FixPlanTests(unittest.TestCase):
    def test_parse_and_focus(self) -> None:
        plan, err = parse_report_issues(
            [{"id": "1", "file": "a.js", "problem": "x", "fix": "y"}]
        )
        self.assertIsNone(err)
        assert plan is not None
        self.assertIn("issue 1/1", plan.focus_nudge() or "")

    def test_report_issues_tool(self) -> None:
        prev = config.FIX_PLAN_ENABLED
        config.FIX_PLAN_ENABLED = True
        try:
            with tempfile.TemporaryDirectory() as td:
                ctx = ToolContext(
                    workspace=Path(td),
                    permission=PermissionMode.EDIT,
                    backups=BackupStore(Path(td)),
                )
                r = execute_tool(
                    "report_issues",
                    json.dumps(
                        {
                            "issues": [
                                {
                                    "id": "A",
                                    "file": "b.js",
                                    "symbol_or_lines": "init",
                                    "problem": "bug",
                                    "fix": "patch",
                                }
                            ]
                        }
                    ),
                    ctx,
                )
                self.assertTrue(r["success"])
                self.assertIsInstance(ctx.fix_plan, FixPlanState)
        finally:
            config.FIX_PLAN_ENABLED = prev


if __name__ == "__main__":
    unittest.main()