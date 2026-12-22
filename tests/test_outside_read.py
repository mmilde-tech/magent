# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Reads outside the workspace ask first; writes outside stay blocked."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.core.tool_registry import ToolContext, execute_tool
from magent.security.confirm import outside_read_request, tool_needs_confirmation
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call


class OutsideReadTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.parent = Path(tmp.name).resolve() / "parent"
        self.ws = self.parent / "my project"
        self.ws.mkdir(parents=True)
        (self.parent / "main.js").write_text("function widget() {}\n", encoding="utf-8")
        (self.parent / ".env").write_text("KEY=widget\n", encoding="utf-8")
        (self.parent.parent / "secret.txt").write_text("widget\n", encoding="utf-8")
        self.ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT)

    def _needs(self, name: str, **args: object) -> tuple[bool, str]:
        needs, reason, _ = tool_needs_confirmation(
            name, json.dumps(args), workspace=self.ws, read_grants=self.ctx.read_grants
        )
        return needs, reason

    def _run(self, name: str, **args: object) -> dict:
        return execute_tool(name, json.dumps(args), self.ctx)

    def test_parent_folder_asks_with_resolved_path(self) -> None:
        needs, reason = self._needs("list_directory", path="..")
        self.assertTrue(needs)
        self.assertIn(str(self.parent), reason)

    def test_no_prompt_inside_or_for_missing_path(self) -> None:
        self.assertFalse(self._needs("list_directory")[0])
        self.assertFalse(self._needs("read_file", path="../nope.js")[0])

    def test_mcp_token_file_is_never_opened(self) -> None:
        for folder in (self.ws, self.parent):
            state = folder / ".local-agent"
            state.mkdir()
            (state / "mcp_auth.json").write_text('{"widget": "sign-in-value"}', encoding="utf-8")
        self.ctx.read_grants.add(self.parent)
        for base in (".local-agent", "../.local-agent"):
            path = f"{base}/mcp_auth.json"
            for name, args in (
                ("read_file", {"path": path}),
                ("read_file", {"path": f"{base}/MCP_AUTH.json"}),
                ("read_file", {"path": f"{path}::$DATA"}),
                ("read_block", {"path": path, "selector": "widget"}),
                ("search_in_files", {"path": base, "query": "widget"}),
                ("search_in_files", {"path": path, "query": "widget"}),
                ("find_references", {"path": base, "symbol": "widget"}),
                ("copy_file", {"source_path": path, "destination_path": "copy.txt"}),
                ("rename_file", {"old_path": path, "new_path": "copy.txt"}),
                ("move_file", {"source_path": path, "destination_path": "copy.txt"}),
            ):
                with self.subTest(name, **args):
                    self.assertNotIn("sign-in-value", json.dumps(self._run(name, **args)))
                    self.assertFalse((self.ws / "copy.txt").exists())
        out = self._run("read_file", path="../.local-agent/mcp_auth.json")
        self.assertFalse(out["success"])
        self.assertIn("sign-in tokens", out["error"])
        self.ctx.read_grants.clear()
        self.assertFalse(self._needs("read_file", path="../.local-agent/mcp_auth.json")[0])

    def test_blocked_without_grant(self) -> None:
        for name, args in (
            ("list_directory", {"path": ".."}),
            ("find_files", {"path": "..", "query": "main"}),
            ("project_tree", {"path": ".."}),
            ("read_file", {"path": "../main.js"}),
            ("read_block", {"path": "../main.js", "selector": "widget"}),
            ("outline_file", {"path": "../main.js"}),
            ("search_in_files", {"path": "..", "query": "widget"}),
            ("find_references", {"path": "..", "symbol": "widget"}),
        ):
            with self.subTest(name):
                self.assertTrue(self._needs(name, **args)[0])
                out = self._run(name, **args)
                self.assertFalse(out["success"])
                self.assertIn("outside workspace", out["error"])

    def test_folder_grant_covers_tree_and_returns_usable_paths(self) -> None:
        self.ctx.read_grants.add(self.parent)
        main = (self.parent / "main.js").as_posix()
        listed = self._run("list_directory", path="..")
        self.assertIn(main, [e["path"] for e in listed["entries"]])
        found = self._run("find_files", path="..", query="main")
        self.assertEqual([m["path"] for m in found["matches"]], [main])
        hits = self._run("search_in_files", path="..", query="widget")
        self.assertEqual([m["path"] for m in hits["matches"]], [main])
        refs = self._run("find_references", path="..", symbol="widget")
        self.assertEqual([r["file"] for r in refs["references"]], [main])
        self.assertTrue(self._run("project_tree", path="..")["success"])
        self.assertTrue(self._run("outline_file", path="../main.js")["success"])
        self.assertFalse(self._needs("read_file", path=main)[0])
        self.assertIn("widget", self._run("read_file", path=main)["content"])

    def test_grant_does_not_reach_further_up_or_credentials(self) -> None:
        self.ctx.read_grants.add(self.parent)
        self.assertTrue(self._needs("read_file", path="../../secret.txt")[0])
        self.assertFalse(self._run("read_file", path="../../secret.txt")["success"])
        self.assertIn("credentials", self._run("read_file", path="../.env")["error"])

    def test_file_grant_covers_only_that_file(self) -> None:
        self.ctx.read_grants.add(self.parent / "main.js")
        self.assertTrue(self._run("read_file", path="../main.js")["success"])
        self.assertTrue(self._needs("list_directory", path="..")[0])

    def test_grant_never_allows_writes(self) -> None:
        self.ctx.read_grants.add(self.parent)
        self.assertIsNone(
            outside_read_request("write_file", {"path": "../main.js"}, self.ws)
        )
        out = self._run("write_file", path="../new.js", content="x")
        self.assertFalse(out["success"])
        self.assertFalse((self.parent / "new.js").exists())
        out = self._run(
            "edit_file", path="../main.js", old_string="widget", new_string="gadget"
        )
        self.assertFalse(out["success"])
        self.assertIn("widget", (self.parent / "main.js").read_text(encoding="utf-8"))

    def _turn(self, allow: bool) -> tuple[AgentSession, CaptureUI, MagicMock]:
        calls = [("list_directory", {"path": ".."}), ("read_file", {"path": "../main.js"})]
        replies = [
            make_chat_completion("Looking.", [make_tool_call(n, a, call_id=f"c{i}")])
            for i, (n, a) in enumerate(calls)
        ]
        ui = CaptureUI()
        ui.confirm_action = MagicMock(return_value=allow)
        session = AgentSession(
            workspace=self.ws,
            model_id="fake-model",
            permission=PermissionMode.EDIT,
            streaming=False,
        )
        loop = "magent.core.execution_loop."
        with (
            patch(
                loop + "complete_chat",
                side_effect=lambda *_a, **_k: replies.pop(0)
                if replies
                else make_chat_completion("It defines widget()."),
            ),
            patch(loop + "lmstudio.llm_detail", return_value=None),
            patch(loop + "lmstudio.ensure_model_loaded"),
            patch(
                loop + "lmstudio.reconcile_model_choice",
                return_value=("fake-model", None),
            ),
            patch(loop + "create_lm_studio_client", return_value=MagicMock()),
        ):
            session.run_turn("explain how the parent folder works", ui)
        return session, ui, ui.confirm_action

    def test_loop_asks_once_then_reads(self) -> None:
        session, ui, confirm = self._turn(allow=True)
        confirm.assert_called_once()
        self.assertEqual(session.read_grants, {self.parent})
        self.assertEqual([t["result"]["success"] for t in ui.tool_log[:2]], [True, True])

    def test_loop_decline_reads_nothing(self) -> None:
        session, ui, _ = self._turn(allow=False)
        self.assertEqual(session.read_grants, set())
        for entry in ui.tool_log[:2]:
            self.assertFalse(entry["result"]["success"])
            self.assertIn("declined", entry["result"]["error"])


if __name__ == "__main__":
    unittest.main()
