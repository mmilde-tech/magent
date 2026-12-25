# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.core.conversation import (
    SNAPSHOT_COPY_USER_SUFFIX,
    augment_user_text_for_snapshot_copy,
    build_system_prompt,
)
from magent.core.intent_signals import (
    user_pure_snapshot_copy_turn,
    user_snapshot_copy_turn,
)
from magent.core.tool_registry import ToolContext, execute_tool, openai_tool_schemas
from magent.core.turn_mode import compute_turn_mode_state, primary_mode_key
from magent.core.turn_setup import build_user_message_content
from magent.core.edit_file_scope import UserEditFileScope
from magent.security.backups import BackupStore
from magent.tools.filesystem import expand_copy_globs, tool_copy_file


_BACKUP_MSG = (
    "backup the current state of the gradient generator - include all files - css, html and js."
)


class ExpandCopyGlobsTests(unittest.TestCase):
    def test_brace_and_comma(self) -> None:
        self.assertEqual(
            expand_copy_globs("*.{html,css,js}"),
            ["*.html", "*.css", "*.js"],
        )
        self.assertEqual(
            expand_copy_globs("*.html,*.css"),
            ["*.html", "*.css"],
        )


class CopyFileToolTests(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = tempfile.TemporaryDirectory()
        self.ws = Path(self.tmp.name)
        self.backups = BackupStore(self.ws)
        (self.ws / "index.html").write_text("<html>ok</html>\n", encoding="utf-8")
        (self.ws / "css").mkdir()
        (self.ws / "css" / "styles.css").write_text("body{color:red}\n", encoding="utf-8")
        (self.ws / "js").mkdir()
        (self.ws / "js" / "app.js").write_text("console.log(1)\n", encoding="utf-8")
        (self.ws / "readme.txt").write_text("notes\n", encoding="utf-8")

    def tearDown(self) -> None:
        self.tmp.cleanup()

    def test_copy_single_file(self) -> None:
        r = tool_copy_file(
            self.ws, "index.html", "backup/index.html", PermissionMode.EDIT, self.backups
        )
        self.assertTrue(r["success"], r)
        dest = self.ws / "backup" / "index.html"
        self.assertTrue(dest.is_file())
        self.assertEqual(dest.read_text(encoding="utf-8"), "<html>ok</html>\n")
        self.assertNotIn("content", r)
        self.assertEqual(r["count"], 1)

    def test_copy_dir_with_glob(self) -> None:
        r = tool_copy_file(
            self.ws,
            ".",
            "backup/gradient",
            PermissionMode.EDIT,
            self.backups,
            glob="*.{html,css,js}",
        )
        self.assertTrue(r["success"], r)
        self.assertEqual(r["count"], 3)
        self.assertTrue((self.ws / "backup" / "gradient" / "index.html").is_file())
        self.assertTrue((self.ws / "backup" / "gradient" / "css" / "styles.css").is_file())
        self.assertTrue((self.ws / "backup" / "gradient" / "js" / "app.js").is_file())
        self.assertFalse((self.ws / "backup" / "gradient" / "readme.txt").exists())

    def test_skip_existing_without_overwrite(self) -> None:
        dest = self.ws / "backup" / "index.html"
        dest.parent.mkdir(parents=True)
        dest.write_text("old\n", encoding="utf-8")
        r = tool_copy_file(
            self.ws, "index.html", "backup/index.html", PermissionMode.EDIT, self.backups
        )
        self.assertFalse(r["success"])
        self.assertEqual(dest.read_text(encoding="utf-8"), "old\n")

    def test_overwrite(self) -> None:
        dest = self.ws / "backup" / "index.html"
        dest.parent.mkdir(parents=True)
        dest.write_text("old\n", encoding="utf-8")
        r = tool_copy_file(
            self.ws,
            "index.html",
            "backup/index.html",
            PermissionMode.EDIT,
            self.backups,
            overwrite=True,
        )
        self.assertTrue(r["success"], r)
        self.assertEqual(dest.read_text(encoding="utf-8"), "<html>ok</html>\n")

    def test_readonly_denied(self) -> None:
        r = tool_copy_file(
            self.ws, "index.html", "backup/index.html", PermissionMode.READ_ONLY, self.backups
        )
        self.assertFalse(r["success"])

    def test_same_path_rejected(self) -> None:
        r = tool_copy_file(
            self.ws, "index.html", "index.html", PermissionMode.EDIT, self.backups
        )
        self.assertFalse(r["success"])


class SnapshotCopyIntentTests(unittest.TestCase):
    def test_user_backup_request(self) -> None:
        self.assertTrue(user_snapshot_copy_turn(_BACKUP_MSG))
        self.assertTrue(user_pure_snapshot_copy_turn(_BACKUP_MSG))

    def test_not_screenshot_copy(self) -> None:
        self.assertFalse(
            user_snapshot_copy_turn("copy the layout from the screenshot")
        )

    def test_not_restore(self) -> None:
        self.assertFalse(user_snapshot_copy_turn("restore from backup"))

    def test_mixed_fix_is_not_pure(self) -> None:
        msg = "backup the current files then fix the broken slider"
        self.assertTrue(user_snapshot_copy_turn(msg))
        self.assertFalse(user_pure_snapshot_copy_turn(msg))

    def test_mixed_explain_is_not_pure(self) -> None:
        msg = "backup the current files then explain index.html"
        self.assertTrue(user_snapshot_copy_turn(msg))
        self.assertFalse(user_pure_snapshot_copy_turn(msg))

    def test_turn_mode_snapshot(self) -> None:
        from magent import config

        prev = config.HARNESS_SIMPLE_MODES
        config.HARNESS_SIMPLE_MODES = False
        try:
            state = compute_turn_mode_state(
                _BACKUP_MSG,
                Path("."),
                ask_mode=False,
                vision_bridged=False,
                file_scope_active=False,
            )
            self.assertTrue(state.snapshot_copy_turn)
            self.assertFalse(state.read_only_turn)
            self.assertEqual(primary_mode_key(state, ask_mode=False), "snapshot_copy")
        finally:
            config.HARNESS_SIMPLE_MODES = prev

    def test_suffix_injected(self) -> None:
        text = augment_user_text_for_snapshot_copy(_BACKUP_MSG)
        self.assertIn("copy_file", text)
        self.assertIn(SNAPSHOT_COPY_USER_SUFFIX.strip()[:20], text)
        self.assertEqual(augment_user_text_for_snapshot_copy(text), text)

    def test_user_message_gets_snapshot_suffix(self) -> None:
        from magent import config

        prev = config.HARNESS_SIMPLE_MODES
        config.HARNESS_SIMPLE_MODES = True
        try:
            state = compute_turn_mode_state(
                _BACKUP_MSG,
                Path("."),
                ask_mode=False,
                vision_bridged=False,
                file_scope_active=False,
            )
            content = build_user_message_content(
                _BACKUP_MSG,
                [],
                state,
                UserEditFileScope(),
                Path("."),
                ask_mode=False,
            )
            self.assertIsInstance(content, str)
            self.assertIn("copy_file", content)
            self.assertNotIn("[mAgent EDIT]", content)
        finally:
            config.HARNESS_SIMPLE_MODES = prev


class SnapshotCopyExecuteTests(unittest.TestCase):
    def test_read_and_write_blocked_on_backup_turn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>\n", encoding="utf-8")
            ctx = ToolContext(
                workspace=ws,
                permission=PermissionMode.EDIT,
                user_text=_BACKUP_MSG,
            )
            read = execute_tool("read_file", json.dumps({"path": "index.html"}), ctx)
            self.assertFalse(read["success"])
            self.assertIn("copy_file", read["error"])
            write = execute_tool(
                "write_file",
                json.dumps({"path": "backup/index.html", "content": "<html></html>\n"}),
                ctx,
            )
            self.assertFalse(write["success"])
            self.assertIn("copy_file", write["error"])

    def test_copy_file_allowed_on_backup_turn(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "index.html").write_text("<html></html>\n", encoding="utf-8")
            ctx = ToolContext(
                workspace=ws,
                permission=PermissionMode.EDIT,
                backups=BackupStore(ws),
                user_text=_BACKUP_MSG,
            )
            result = execute_tool(
                "copy_file",
                json.dumps(
                    {
                        "source_path": "index.html",
                        "destination_path": "backup/index.html",
                    }
                ),
                ctx,
            )
            self.assertTrue(result["success"], result)
            self.assertTrue((ws / "backup" / "index.html").is_file())


class CopyFileSchemaTests(unittest.TestCase):
    def test_copy_file_in_act_tools(self) -> None:
        from magent.core import tool_registry as tr

        tr._ALL_TOOL_SCHEMAS = None
        names = {s["function"]["name"] for s in openai_tool_schemas(ask_only=False)}
        self.assertIn("copy_file", names)

    def test_copy_file_not_in_ask(self) -> None:
        names = {s["function"]["name"] for s in openai_tool_schemas(ask_only=True)}
        self.assertNotIn("copy_file", names)

    def test_system_prompt_mentions_copy_file(self) -> None:
        prompt = build_system_prompt(Path("."), PermissionMode.EDIT)
        self.assertIn("copy_file", prompt)


if __name__ == "__main__":
    unittest.main()
