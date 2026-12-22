from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.fix_plan import (
    FixPlanState,
    FixIssue,
    parse_report_issues,
    resolve_open_issues_on_turn_success,
)
from magent.core.tool_registry import ToolContext, execute_tool
from magent.security.backups import BackupStore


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

    def test_issues_stay_open_until_turn_success(self) -> None:
        state = FixPlanState(
            issues=[
                FixIssue(id="1", file="b.js", symbol_or_lines="", problem="x", fix="y"),
            ]
        )
        resolve_open_issues_on_turn_success(
            state,
            syntax_gate="passed",
            runtime_verify="failed",
            touched_paths={"b.js"},
        )
        self.assertEqual(state.issues[0].status, "open")
        resolve_open_issues_on_turn_success(
            state,
            syntax_gate="passed",
            runtime_verify="passed",
            touched_paths={"b.js"},
        )
        self.assertEqual(state.issues[0].status, "done")

    def test_syntax_alone_does_not_close_issues(self) -> None:
        state = FixPlanState(
            issues=[
                FixIssue(id="1", file="b.js", symbol_or_lines="", problem="x", fix="y"),
            ]
        )
        resolve_open_issues_on_turn_success(
            state,
            syntax_gate="passed",
            runtime_verify="skipped",
            touched_paths={"b.js"},
            project_tests="skipped",
        )
        self.assertEqual(state.issues[0].status, "open")

    def test_issue_without_file_never_auto_closed(self) -> None:
        state = FixPlanState(
            issues=[
                FixIssue(id="1", file="", symbol_or_lines="", problem="x", fix="y"),
            ]
        )
        resolve_open_issues_on_turn_success(
            state,
            syntax_gate="passed",
            runtime_verify="passed",
            touched_paths={"b.js"},
            project_tests="passed",
        )
        self.assertEqual(state.issues[0].status, "open")

    def test_parse_root_cause_and_refs(self) -> None:
        plan, err = parse_report_issues(
            [
                {
                    "id": "1",
                    "file": "a.js",
                    "problem": "p",
                    "fix": "f",
                    "root_cause": "missing await",
                    "references_checked": ["b.js", "c.js"],
                }
            ]
        )
        self.assertIsNone(err)
        assert plan is not None
        self.assertEqual(plan.issues[0].root_cause, "missing await")
        self.assertEqual(plan.issues[0].references_checked, ["b.js", "c.js"])


if __name__ == "__main__":
    unittest.main()