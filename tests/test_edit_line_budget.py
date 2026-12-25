# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.core.edit_line_budget import (
    LineChangeEstimate,
    _line_delta,
    edit_line_budget_block_reason,
    estimate_tool_line_change,
    record_line_change,
)
from magent.core.tool_registry import ToolContext, execute_tool
from magent.security.backups import BackupStore


class EditLineBudgetTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.backups = BackupStore(self.ws)
        self.prev_limit = config.MAX_EDIT_LINES_PER_FILE_PER_TURN
        config.MAX_EDIT_LINES_PER_FILE_PER_TURN = 8

    def tearDown(self) -> None:
        config.MAX_EDIT_LINES_PER_FILE_PER_TURN = self.prev_limit
        self.tmp.cleanup()

    def test_line_delta_uses_max_not_sum(self) -> None:
        before = "a\nb\nc\n"
        after = "a\nx\nc\n"
        self.assertEqual(_line_delta(before, after), 1)

    def test_block_reason_math(self) -> None:
        budget: dict[str, int] = {"app.js": 5}
        est = LineChangeEstimate(rel="app.js", delta=4, is_new_file=False)
        self.assertIsNotNone(
            edit_line_budget_block_reason(budget, est, limit=8),
        )
        est2 = LineChangeEstimate(rel="app.js", delta=3, is_new_file=False)
        self.assertIsNone(edit_line_budget_block_reason(budget, est2, limit=8))

    def test_record_accumulates(self) -> None:
        budget: dict[str, int] = {}
        est = LineChangeEstimate(rel="a.js", delta=3, is_new_file=False)
        record_line_change(budget, est)
        record_line_change(budget, est)
        self.assertEqual(budget["a.js"], 6)

    def test_new_file_write_exempt(self) -> None:
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, backups=self.backups)
        big = "\n".join(f"line {i}" for i in range(200))
        r = execute_tool(
            "write_file",
            json.dumps({"path": "new.js", "content": big}),
            ctx,
        )
        self.assertTrue(r["success"])

    def test_whole_file_replace_over_budget(self) -> None:
        lines = "\n".join(f"const x{i} = {i};" for i in range(40))
        (self.ws / "app.js").write_text(lines + "\n", encoding="utf-8")
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, backups=self.backups)
        est = estimate_tool_line_change(
            self.ws,
            "write_file",
            {"path": "app.js", "content": "const only = 1;\n"},
        )
        self.assertIsNotNone(est)
        assert est is not None
        self.assertGreater(est.delta, 8)
        err = edit_line_budget_block_reason(ctx.edit_line_budget, est, limit=8)
        self.assertIsNotNone(err)

        r = execute_tool(
            "write_file",
            json.dumps({"path": "app.js", "content": "const only = 1;\n"}),
            ctx,
        )
        self.assertFalse(r["success"])
        self.assertTrue(r.get("edit_line_budget"))

    def test_budget_tracks_successful_edit(self) -> None:
        (self.ws / "x.js").write_text("const v = 1;\n", encoding="utf-8")
        ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT, backups=self.backups)
        r = execute_tool(
            "edit_file",
            json.dumps(
                {
                    "path": "x.js",
                    "old_string": "const v = 1;",
                    "new_string": "const v = 2;",
                }
            ),
            ctx,
        )
        self.assertTrue(r["success"])
        self.assertGreater(ctx.edit_line_budget.get("x.js", 0), 0)