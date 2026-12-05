# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

_HAS_PYYAML = importlib.util.find_spec("yaml") is not None

from tools.project_verify import format_verify_full_access_prompt


class VerifyPromptTests(unittest.TestCase):
    def test_prompt_lists_matching_hooks(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            cfg = ws / ".local-agent"
            cfg.mkdir(parents=True)
            (cfg / "verify.yaml").write_text(
                "version: 1\nafter_edit:\n"
                "  - name: ping\n    match: '**/*.js'\n"
                "    command: echo ok\n",
                encoding="utf-8",
            )
            body = format_verify_full_access_prompt(ws, {"js/app.js"})
            self.assertIsNotNone(body)
            assert body is not None
            self.assertIn("ping", body)
            self.assertIn("echo ok", body)
            self.assertIn("Allow", body)

    def test_no_prompt_without_config(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            self.assertIsNone(format_verify_full_access_prompt(Path(td), {"a.js"}))


if __name__ == "__main__":
    unittest.main()