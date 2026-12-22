# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""A write_file reply cut off by the length limit keeps its content and can be continued."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

from magent.config import PermissionMode
from magent.core.execution_loop import AgentSession
from magent.core.llm_limits import effective_llm_max_tokens
from magent.core.tool_registry import ToolContext, execute_tool
from tests.harness.capture_ui import CaptureUI
from tests.harness.fake_llm import make_chat_completion, make_tool_call
from magent.tools.write_file_guard import salvage_truncated_write

PART1 = 'const label = "a\\\\b";\nfunction first() {\n  return 1;\n}\nfunction second() {\n'
PART2 = "  return 2;\n}\n"


def _cut(path: str, content: str, **extra: object) -> str:
    """write_file JSON that stops in the middle of a line."""
    return json.dumps({"path": path, **extra, "content": content + "  retu"})[:-2]


def _reply(raw: str, call_id: str) -> tuple:
    message, err, progress = make_chat_completion("", [make_tool_call("write_file", {}, call_id=call_id)])
    message.tool_calls[0].function.arguments = raw
    progress.finish_reason = "length"
    return message, err, progress


class SalvageTests(unittest.TestCase):
    def test_keeps_full_lines_only(self) -> None:
        got = salvage_truncated_write(_cut("a.js", PART1))
        self.assertEqual((got.path, got.content, got.complete), ("a.js", PART1, False))

    def test_every_cut_position_is_safe(self) -> None:
        text = 'x = "q\\"é\\\\";\n' * 4
        raw = json.dumps({"path": "a.js", "content": text})
        for i in range(len(raw)):
            got = salvage_truncated_write(raw[:i])
            if got:
                self.assertTrue(text.startswith(got.content), i)

    def test_closed_content_is_complete(self) -> None:
        got = salvage_truncated_write(json.dumps({"path": "a.js", "content": "x"})[:-1])
        self.assertTrue(got.complete)

    def test_valid_or_malformed_json_is_left_alone(self) -> None:
        self.assertIsNone(salvage_truncated_write('{"path": "a.js", "content": "x\\n"}'))
        self.assertIsNone(salvage_truncated_write('{"path": "a.js", "content": "x\\n\\d+ more text'))


class AppendTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)
        self.ctx = ToolContext(workspace=self.ws, permission=PermissionMode.EDIT)

    def _append(self, content: str) -> dict:
        args = {"path": "a.txt", "content": content, "append": True}
        return execute_tool("write_file", json.dumps(args), self.ctx)

    def test_append_keeps_existing_text_and_line_endings(self) -> None:
        (self.ws / "a.txt").write_bytes(b"one\r\ntwo")
        self.assertTrue(self._append("three\n")["success"])
        self.assertEqual((self.ws / "a.txt").read_bytes(), b"one\r\ntwo\r\nthree\r\n")

    def test_repeated_lines_dropped_only_when_continuing(self) -> None:
        line = "a line long enough to be a repeat\n"
        (self.ws / "a.txt").write_text(line, encoding="utf-8")
        self._append(line)
        self.assertEqual((self.ws / "a.txt").read_text(encoding="utf-8"), line * 2)
        self.ctx.incomplete_paths.add("a.txt")
        self._append(line + "next\n")
        self.assertEqual((self.ws / "a.txt").read_text(encoding="utf-8"), line * 2 + "next\n")

    def test_append_needs_write_permission(self) -> None:
        self.ctx.permission = PermissionMode.READ_ONLY
        self.assertFalse(self._append("x")["success"])


class LoopTests(unittest.TestCase):
    def setUp(self) -> None:
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.ws = Path(tmp.name)

    def _run(self, replies: list) -> CaptureUI:
        ui = CaptureUI()
        session = AgentSession(
            workspace=self.ws, model_id="fake-model", permission=PermissionMode.EDIT, streaming=False
        )
        loop = "magent.core.execution_loop."
        with (
            patch(
                loop + "complete_chat",
                side_effect=lambda *_a, **_k: replies.pop(0)
                if replies
                else make_chat_completion("Created app.js."),
            ),
            patch(loop + "lmstudio.llm_detail", return_value=None),
            patch(loop + "lmstudio.ensure_model_loaded"),
            patch(loop + "lmstudio.reconcile_model_choice", return_value=("fake-model", None)),
            patch(loop + "create_lm_studio_client", return_value=MagicMock()),
        ):
            session.run_turn("create app.js with two functions", ui)
        return ui

    def test_cut_off_file_is_saved_and_continued(self) -> None:
        rest = {"path": "app.js", "append": True, "content": PART2}
        ui = self._run(
            [
                _reply(_cut("app.js", PART1), "c1"),
                make_chat_completion("", [make_tool_call("write_file", rest, call_id="c2")]),
            ]
        )
        first, second = (t["result"] for t in ui.tool_log[:2])
        self.assertTrue(first["success"] and first["incomplete"], first)
        self.assertIn("append=true", first["hint"])
        self.assertIn("function second() {", first["hint"])
        self.assertTrue(second["success"], second)
        self.assertNotIn("incomplete", second)
        text = (self.ws / "app.js").read_text(encoding="utf-8")
        self.assertTrue(text.endswith("function second() {\n" + PART2), text)

    def test_cut_off_twice_keeps_both_parts(self) -> None:
        self._run(
            [
                _reply(_cut("app.js", "let a = 1;\n"), "c1"),
                _reply(_cut("app.js", "let b = 2;\n", append=True), "c2"),
                make_chat_completion(
                    "",
                    [
                        make_tool_call(
                            "write_file",
                            {"path": "app.js", "append": True, "content": "let c = 3;\n"},
                            call_id="c3",
                        )
                    ],
                ),
            ]
        )
        self.assertEqual(
            (self.ws / "app.js").read_text(encoding="utf-8"),
            "let a = 1;\nlet b = 2;\nlet c = 3;\n",
        )

    def test_existing_file_is_never_replaced_by_a_partial_reply(self) -> None:
        (self.ws / "app.js").write_text("let keep = 1;\n", encoding="utf-8")
        ui = self._run([_reply(_cut("app.js", "let other = 2;\n"), "c1")])
        self.assertFalse(ui.tool_log[0]["result"]["success"])
        self.assertEqual((self.ws / "app.js").read_text(encoding="utf-8"), "let keep = 1;\n")


class LimitTests(unittest.TestCase):
    def test_reply_cap_scales_with_context(self) -> None:
        for ctx, cap in ((65536, 16384), (40960, 10240), (8192, 1024), (None, 8192)):
            with (
                self.subTest(ctx),
                patch("magent.core.llm_limits.loaded_context_tokens", return_value=ctx),
                patch("magent.core.llm_limits.LLM_MAX_TOKENS", 16384),
                patch("magent.core.llm_limits.LLM_MAX_TOKENS_UNKNOWN_CTX", 8192),
            ):
                self.assertEqual(effective_llm_max_tokens("m"), cap)


if __name__ == "__main__":
    unittest.main()
