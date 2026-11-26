from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from config import PermissionMode
from tools.run_tests import tool_run_tests


class RunTestsToolTests(unittest.TestCase):
    def test_pytest_runs_in_workspace(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "tests").mkdir()
            (ws / "tests" / "test_ok.py").write_text(
                "def test_x():\n    assert 1 + 1 == 2\n",
                encoding="utf-8",
            )
            r = tool_run_tests(ws, permission=PermissionMode.FULL)
            self.assertTrue(r["success"])
            self.assertEqual(r["runner"], "pytest")


if __name__ == "__main__":
    unittest.main()