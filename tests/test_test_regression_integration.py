# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.core.project_test_runner import run_detected_tests
from magent.core.test_regression_gate import (
    ProjectTestBaseline,
    capture_test_regression_baseline,
    find_regressed_test_ids,
)
from tests.helpers.pytest_venv import ensure_pytest_venv


class RegressionIntegrationTests(unittest.TestCase):
    def test_pytest_regression_detects_broken_test(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ensure_pytest_venv(ws)
            (ws / "calc.py").write_text(
                "def add(a, b):\n    return a + b\n",
                encoding="utf-8",
            )
            (ws / "tests").mkdir()
            (ws / "tests" / "test_calc.py").write_text(
                "from calc import add\n\n"
                "def test_add():\n    assert add(1, 2) == 3\n\n"
                "def test_sub():\n    assert add(0, 0) == 0\n",
                encoding="utf-8",
            )
            baseline = capture_test_regression_baseline(ws)
            assert baseline is not None
            self.assertTrue(baseline.ran)
            self.assertTrue(baseline.success)
            self.assertGreater(len(baseline.passed_ids), 0)
            (ws / "calc.py").write_text(
                "def add(a, b):\n    return a - b\n",
                encoding="utf-8",
            )
            after = run_detected_tests(ws)
            regressed = find_regressed_test_ids(baseline, after)
            self.assertTrue(regressed)
            self.assertTrue(
                any("test_add" in r for r in regressed) or "__exit_code_regression__" in regressed
            )

    def test_same_size_one_char_edit_still_regresses(self) -> None:
        """+ vs - keeps file size; -B avoids stale .pyc between back-to-back runs."""
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ensure_pytest_venv(ws)
            (ws / "calc.py").write_text(
                "def add(a, b):\n    return a + b\n",
                encoding="utf-8",
            )
            (ws / "tests").mkdir()
            (ws / "tests" / "test_calc.py").write_text(
                "from calc import add\n\ndef test_add():\n    assert add(1, 2) == 3\n",
                encoding="utf-8",
            )
            baseline = capture_test_regression_baseline(ws)
            assert baseline is not None
            (ws / "calc.py").write_text(
                "def add(a, b):\n    return a - b\n",
                encoding="utf-8",
            )
            after = run_detected_tests(ws)
            regressed = find_regressed_test_ids(baseline, after)
            self.assertTrue(regressed)

    def test_exit_code_only_regression(self) -> None:
        from magent.core.project_test_runner import TestRunOutcome

        before = ProjectTestBaseline(
            cache_key="x",
            runner="npm",
            command="npm test",
            passed_ids=frozenset(),
            failed_ids=frozenset(),
            exit_code=0,
            success=True,
            ran=True,
        )
        after = TestRunOutcome(
            success=False,
            runner="npm",
            command="npm test",
            exit_code=1,
            failed_ids=[],
        )
        regressed = find_regressed_test_ids(before, after)
        self.assertEqual(regressed, ["__exit_code_regression__"])


if __name__ == "__main__":
    unittest.main()