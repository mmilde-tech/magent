# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.turn_completion import (
    DeliveryGateReport,
    TurnTrustReport,
    assistant_disk_path_crosscheck,
    format_turn_completion_block,
    mode_completion_footer,
)


class TurnCompletionTests(unittest.TestCase):
    def test_crosscheck_backup_path_in_summary(self) -> None:
        msg = "Updated backups/c75d536849a3/20261114_174242/index.html"
        note = assistant_disk_path_crosscheck(msg, {"css/styles.css"}, Path("."))
        self.assertIsNotNone(note)
        assert note is not None
        self.assertIn("backups", note.lower())
        self.assertIn("css/styles.css", note)

    def test_crosscheck_chat_path_not_on_disk(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<p>x</p>", encoding="utf-8")
            note = assistant_disk_path_crosscheck(
                "I updated index.html with new cards.",
                {"css/styles.css"},
                ws,
            )
            self.assertIsNotNone(note)
            assert note is not None
            self.assertIn("index.html", note)
            self.assertIn("css/styles.css", note)

    def test_completion_block_lists_gates(self) -> None:
        trust = TurnTrustReport(syntax="passed", delivery="passed", web_smoke="skipped")
        block = format_turn_completion_block(["index.html"], trust)
        self.assertIn("index.html", block)
        self.assertIn("**Syntax:** passed", block)
        self.assertIn("**Delivery:** passed", block)

    def test_crosscheck_suppressed_on_explore_read(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<p>x</p>", encoding="utf-8")
            note = assistant_disk_path_crosscheck(
                "Project uses index.html, css/styles.css.",
                set(),
                ws,
                explore_read_turn=True,
            )
            self.assertIsNone(note)

    def test_delivery_report_lines(self) -> None:
        rep = DeliveryGateReport(passed=False, issues=["index.html not edited"])
        self.assertTrue(any("FAIL" in ln for ln in rep.activity_lines()))

    def test_mode_footer_ask_when_no_edits(self) -> None:
        foot = mode_completion_footer(
            ask_mode=True,
            planning_mode=False,
            permission=PermissionMode.READ_ONLY,
            edited_this_turn=False,
        )
        self.assertIsNotNone(foot)
        assert foot is not None
        self.assertIn("Ask", foot)

    def test_mode_footer_suppressed_after_edits(self) -> None:
        self.assertIsNone(
            mode_completion_footer(
                ask_mode=True,
                planning_mode=False,
                permission=PermissionMode.READ_ONLY,
                edited_this_turn=True,
            )
        )

    def test_completion_block_markdown_gates(self) -> None:
        trust = TurnTrustReport(syntax="passed", delivery="passed", web_smoke="skipped")
        block = format_turn_completion_block(["index.html"], trust)
        self.assertIn("#### Turn complete", block)
        self.assertIn("`index.html`", block)
        self.assertIn("**Syntax:** passed", block)


if __name__ == "__main__":
    unittest.main()