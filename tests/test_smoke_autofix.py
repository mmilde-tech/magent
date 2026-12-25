# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.context_manager import _collapse_stale_web_smoke_tools
from magent.core.intent_signals import user_requested_smoke_contrast_audit, user_smoke_fixup_turn
from magent.core.smoke_autofix import patch_css_for_smoke_hints


class SmokeAutofixTests(unittest.TestCase):
    def test_user_smoke_fixup_turn(self) -> None:
        self.assertTrue(user_smoke_fixup_turn("/smokefix"))
        self.assertTrue(user_smoke_fixup_turn("[mAgent smoke fix pass] fix h1"))
        self.assertFalse(user_smoke_fixup_turn("add a chart"))

    def test_smoke_contrast_only_when_requested(self) -> None:
        self.assertFalse(user_requested_smoke_contrast_audit("fix the gradient button"))
        self.assertFalse(user_requested_smoke_contrast_audit("run a smoke test on index"))
        self.assertTrue(user_requested_smoke_contrast_audit("/smokefix"))
        self.assertTrue(
            user_requested_smoke_contrast_audit("/smoke and fix contrast on the header")
        )

    def test_h1_black_patch(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            css = ws / "styles.css"
            css.write_text(
                ".header h1 {\n    font-size: 2rem;\n    color: #000000;\n}\n",
                encoding="utf-8",
            )
            changed = patch_css_for_smoke_hints(ws, "Contrast (light): main heading (h1)")
            self.assertEqual(["styles.css"], changed)
            self.assertIn("var(--text-primary)", css.read_text(encoding="utf-8"))

    def test_collapse_stale_smoke_tools(self) -> None:
        tid_old = "call_old"
        tid_new = "call_new"
        messages = [
            {"role": "assistant", "tool_calls": [{"id": tid_old, "function": {"name": "run_web_smoke"}}]},
            {"role": "tool", "tool_call_id": tid_old, "content": '{"passed": false, "huge": "' + "x" * 500 + '"}'},
            {"role": "assistant", "tool_calls": [{"id": tid_new, "function": {"name": "run_web_smoke"}}]},
            {"role": "tool", "tool_call_id": tid_new, "content": '{"passed": false, "current": true}'},
        ]
        out = _collapse_stale_web_smoke_tools(messages, keep_recent=1)
        old_body = next(m["content"] for m in out if m.get("tool_call_id") == tid_old)
        new_body = next(m["content"] for m in out if m.get("tool_call_id") == tid_new)
        self.assertIn("_stale", old_body)
        self.assertIn("current", new_body)


class SmokeAutofixReportTests(unittest.TestCase):
    def test_no_patch_without_hint(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "styles.css").write_text("h1 { color: red; }", encoding="utf-8")
            self.assertEqual([], patch_css_for_smoke_hints(ws, "JavaScript error on load"))


if __name__ == "__main__":
    unittest.main()