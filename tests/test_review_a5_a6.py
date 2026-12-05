# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.
from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from tools.verification import evaluate_syntax_gate


class SyntaxGateTouchedTests(unittest.TestCase):
    def test_python_edit_included_without_web_expand(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "app.py").write_text("syntax error here {\n", encoding="utf-8")
            report = evaluate_syntax_gate(ws, {"app.py"}, strict_unknown=False)
            self.assertIn("app.py", report.touched)
            self.assertFalse(report.passed)


if __name__ == "__main__":
    unittest.main()