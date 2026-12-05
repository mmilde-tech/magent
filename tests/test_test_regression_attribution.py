from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock
from unittest.mock import MagicMock

from core.project_test_runner import TestRunOutcome
from core.test_regression_attribution import (
    regressions_attributable_to_touched,
    related_paths_for_test,
)
from core.test_regression_gate import ProjectTestBaseline, find_regressed_test_ids
from core.turn_gates import TestRegressionGateCounters, run_test_regression_gate


class RegressionAttributionUnitTests(unittest.TestCase):
    def test_related_paths_include_imported_module(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "zzz").mkdir()
            (ws / "zzz" / "ops.py").write_text("def sub(): return 1\n", encoding="utf-8")
            (ws / "tests").mkdir()
            (ws / "tests" / "test_sub.py").write_text(
                "from zzz.ops import sub\n\ndef test_sub():\n    assert sub() == 1\n",
                encoding="utf-8",
            )
            related = related_paths_for_test(ws, "tests/test_sub.py::test_sub")
            self.assertIn("zzz/ops.py", related)
            self.assertIn("tests/test_sub.py", related)

    def test_not_attributable_when_only_unrelated_file_touched(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "zzz").mkdir()
            (ws / "zzz" / "ops.py").write_text("def sub(): return 1\n", encoding="utf-8")
            (ws / "src").mkdir()
            (ws / "src" / "ui.py").write_text("x = 1\n", encoding="utf-8")
            (ws / "tests").mkdir()
            (ws / "tests" / "test_sub.py").write_text(
                "from zzz.ops import sub\n\ndef test_sub():\n    assert sub() == 1\n",
                encoding="utf-8",
            )
            regressed = ["tests/test_sub.py::test_sub"]
            self.assertFalse(
                regressions_attributable_to_touched(
                    ws, regressed, {"src/ui.py"}
                )
            )

    def test_attributable_when_imported_module_touched(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "zzz").mkdir()
            (ws / "zzz" / "ops.py").write_text("def sub(): return 2\n", encoding="utf-8")
            (ws / "tests").mkdir()
            (ws / "tests" / "test_sub.py").write_text(
                "from zzz.ops import sub\n\ndef test_sub():\n    assert sub() == 1\n",
                encoding="utf-8",
            )
            self.assertTrue(
                regressions_attributable_to_touched(
                    ws,
                    ["tests/test_sub.py::test_sub"],
                    {"zzz/ops.py"},
                )
            )


class StaleDiskCacheGateUnitTests(unittest.TestCase):
    def test_gate_proceeds_and_refreshes_when_cache_stale(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "zzz").mkdir()
            (ws / "zzz" / "ops.py").write_text("def sub(): return 1\n", encoding="utf-8")
            (ws / "src").mkdir()
            (ws / "src" / "ui.py").write_text("BUTTON = 'blue'\n", encoding="utf-8")
            (ws / "tests").mkdir()
            (ws / "tests" / "test_sub.py").write_text(
                "from zzz.ops import sub\n\ndef test_sub():\n    assert sub() == 1\n",
                encoding="utf-8",
            )
            baseline = ProjectTestBaseline(
                cache_key="old",
                runner="pytest",
                command="pytest",
                passed_ids=frozenset(["tests/test_sub.py::test_sub"]),
                failed_ids=frozenset(),
                exit_code=0,
                success=True,
                ran=True,
                from_disk_cache=True,
            )
            after = TestRunOutcome(
                success=False,
                runner="pytest",
                command="pytest",
                exit_code=1,
                passed_ids=[],
                failed_ids=["tests/test_sub.py::test_sub"],
            )
            regressed = find_regressed_test_ids(baseline, after)
            self.assertTrue(regressed)

            ui = MagicMock()
            with mock.patch(
                "core.project_test_runner.run_detected_tests", return_value=after
            ):
                with mock.patch(
                    "core.test_baseline_cache.save_cached_baseline"
                ) as save_mock:
                    result = run_test_regression_gate(
                        workspace=ws,
                        touched_paths={"src/ui.py"},
                        baseline=baseline,
                        counters=TestRegressionGateCounters(),
                        ui=ui,
                    )
            self.assertEqual(result.action, "proceed")
            save_mock.assert_called_once()
            note = ui.activity_note.call_args_list[-1][0][0]
            self.assertIn("refreshed baseline", note)


if __name__ == "__main__":
    unittest.main()