from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock

from magent.core.syntax_remediation import apply_syntax_autofixes, maybe_autofix_syntax_after_edit
from magent.tools.verification import evaluate_syntax_gate, tool_validate_syntax


class SyntaxAutofixTests(unittest.TestCase):
    def test_autofix_after_edit(self) -> None:
        css = ".a { color: red; }\n.a { color: blue; }\n"
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            p = ws / "styles.css"
            p.write_text(css, encoding="utf-8")
            check = tool_validate_syntax(ws, "styles.css")
            self.assertFalse(check.get("valid"))
            fixed = maybe_autofix_syntax_after_edit(ws, "styles.css", check)
            self.assertTrue(fixed.get("valid"))

    def test_autofix_at_gate(self) -> None:
        css = ":root { --x: 1; }\n:root { --x: 2; }\n"
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "theme.css").write_text(css, encoding="utf-8")
            report = evaluate_syntax_gate(ws, {"theme.css"}, strict_unknown=False)
            self.assertFalse(report.passed)
            ui = MagicMock()
            after = apply_syntax_autofixes(ws, report, ui=ui, strict_unknown=False)
            self.assertTrue(after.passed)


if __name__ == "__main__":
    unittest.main()