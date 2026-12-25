from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.tools.run_tests import tool_run_tests


class RunTestsToolTests(unittest.TestCase):
    def test_pytest_runs_in_workspace(self) -> None:
        from tests.helpers.pytest_venv import ensure_pytest_venv

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ensure_pytest_venv(ws)
            (ws / "tests").mkdir()
            (ws / "tests" / "test_ok.py").write_text(
                "def test_x():\n    assert 1 + 1 == 2\n",
                encoding="utf-8",
            )
            r = tool_run_tests(ws, permission=PermissionMode.EDIT)
            self.assertTrue(r["success"])
            self.assertEqual(r["runner"], "pytest")

    def test_read_only_blocked(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            r = tool_run_tests(ws, permission=PermissionMode.READ_ONLY)
            self.assertFalse(r["success"])


if __name__ == "__main__":
    unittest.main()