# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent.core.context_manager import trim_context
from magent.core.tool_batch_guidance import ToolBatchGuidance
from magent.core.turn_guidance import GUIDANCE_MARKER, is_gate_nudge_content
from magent.core.context_manager import _INVALID_TOOL_ARGUMENTS
from magent.core.turn_repair import parse_tool_arguments, tool_arguments_json_is_repair_placeholder


class ParseToolArgumentsTests(unittest.TestCase):
    def test_array_payload_rejected(self) -> None:
        d, err = parse_tool_arguments("[]")
        self.assertEqual(d, {})
        self.assertIn("object", err or "")

    def test_string_payload_rejected(self) -> None:
        d, err = parse_tool_arguments('"path"')
        self.assertEqual(d, {})
        self.assertIsNotNone(err)

    def test_invalid_repair_placeholder_rejected(self) -> None:
        self.assertTrue(tool_arguments_json_is_repair_placeholder(_INVALID_TOOL_ARGUMENTS))
        d, err = parse_tool_arguments(_INVALID_TOOL_ARGUMENTS)
        self.assertEqual(d, {})
        self.assertIsNotNone(err)
        self.assertIn("invalid json", err.lower())


class ToolBatchGuidanceTests(unittest.TestCase):
    def test_attach_hint_on_tool_result(self) -> None:
        batch = ToolBatchGuidance([], lambda: None)
        result: dict = {"success": False, "error": "x"}
        batch.attach_hint(result, "syntax failed on app.js")
        batch.attach_hint(result, "edit_file failed — see closest_excerpt")
        self.assertIn("syntax failed", result["hint"])
        self.assertIn("edit_file failed", result["hint"])

    def test_flush_defers_until_end(self) -> None:
        messages: list[dict] = [
            {"role": "system", "content": "sys"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "t1"}]},
        ]
        flags = {"trimmed": False}
        batch = ToolBatchGuidance(messages, lambda: flags.update(trimmed=True))
        batch.queue("nudge one")
        self.assertEqual(len(messages), 2)
        batch.flush()
        self.assertTrue(flags["trimmed"])
        self.assertGreater(len(messages), 2)
        self.assertIn(GUIDANCE_MARKER, messages[-1]["content"])

    def test_flush_combines_multiple_nudges(self) -> None:
        messages: list[dict] = [
            {"role": "system", "content": "sys"},
            {"role": "assistant", "content": "", "tool_calls": [{"id": "t1"}, {"id": "t2"}]},
        ]
        batch = ToolBatchGuidance(messages, lambda: None)
        batch.queue("fix plan: try replace_lines next")
        batch.queue("validate_syntax on app.js: unexpected token")
        batch.queue("edit_file failed — see closest_excerpt")
        batch.flush()
        body = messages[-1]["content"]
        self.assertIn("validate_syntax on app.js", body)
        self.assertIn("edit_file failed", body)
        self.assertLess(body.find("validate_syntax"), body.find("edit_file"))


class ContextPinTests(unittest.TestCase):
    def test_trim_pins_real_user_not_gate_nudge(self) -> None:
        task = "Fix the login button color"
        nudge = f"{GUIDANCE_MARKER}\nSyntax verification blocked this turn."
        blob = "x" * 120_000
        messages = [
            {"role": "system", "content": "system"},
            {"role": "user", "content": task},
            {"role": "assistant", "content": blob},
            {"role": "user", "content": nudge},
        ]
        trimmed = trim_context(messages, max_chars=2000)
        after_system = [m for m in trimmed if m.get("role") != "system"]
        self.assertGreater(len(after_system), 0)
        pinned_user = next(m for m in after_system if m.get("role") == "user")
        self.assertEqual(pinned_user["content"], task)
        self.assertFalse(is_gate_nudge_content(pinned_user["content"]))


class SmokeAutofixPathTests(unittest.TestCase):
    def test_relative_to_resolved_workspace(self) -> None:
        from magent.core.smoke_autofix import patch_css_for_smoke_hints

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td).resolve()
            (ws / "styles.css").write_text("h1 { color: #000; }\n", encoding="utf-8")
            # No failure hints → no patch; exercise _css_files + relative_to without ValueError
            changed = patch_css_for_smoke_hints(ws, "")
            self.assertEqual(changed, [])


if __name__ == "__main__":
    unittest.main()