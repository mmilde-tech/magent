# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from core.project_test_runner import build_edit_check_command, detect_test_runner
from core.test_regression_gate import ProjectTestBaseline, find_regressed_test_ids
from tools.run_tests import tool_run_tests
from config import PermissionMode


class ProjectTestRunnerTests(unittest.TestCase):
    def test_detect_pytest_without_magent_interpreter(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "tests").mkdir()
            (ws / "tests" / "test_x.py").write_text(
                "def test_ok():\n    assert True\n",
                encoding="utf-8",
            )
            spec = detect_test_runner(ws)
            self.assertIsNotNone(spec)
            assert spec is not None
            self.assertEqual(spec.runner, "pytest")
            self.assertNotIn("-m", spec.argv[:1])

    def test_detect_npm_when_test_script(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "package.json").write_text(
                json.dumps({"scripts": {"test": "node test.js"}}),
                encoding="utf-8",
            )
            spec = detect_test_runner(ws)
            self.assertIsNotNone(spec)
            assert spec is not None
            self.assertEqual(spec.runner, "npm")

    def test_run_tests_structured_result(self) -> None:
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
            self.assertIn("passed", r)
            self.assertIn("failed", r)
            self.assertIn("output_tail", r)
            self.assertTrue(r["success"])

    def test_pytest_collects_tests_helpers_module(self) -> None:
        from core.project_test_runner import run_detected_tests
        from tests.helpers.pytest_venv import ensure_pytest_venv

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ensure_pytest_venv(ws)
            (ws / "tests").mkdir()
            (ws / "tests" / "helpers.py").write_text("def x():\n    return 1\n", encoding="utf-8")
            (ws / "tests" / "test_h.py").write_text(
                "from helpers import x\n\ndef test_h():\n    assert x() == 1\n",
                encoding="utf-8",
            )
            out = run_detected_tests(ws)
            self.assertTrue(out.success, out.output_tail)

    def test_build_tsc_check(self) -> None:
        import sys

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "tsconfig.json").write_text("{}", encoding="utf-8")
            bin_dir = ws / "node_modules" / ".bin"
            bin_dir.mkdir(parents=True)
            if sys.platform == "win32":
                (bin_dir / "tsc.cmd").write_text("@echo off\n", encoding="utf-8")
            else:
                shim = bin_dir / "tsc"
                shim.write_text("#!/bin/sh\n", encoding="utf-8")
                shim.chmod(0o755)
            built = build_edit_check_command(ws, kind="tsc")
            self.assertIsNotNone(built)
            assert built is not None
            argv, _runner = built
            self.assertTrue(any("tsc" in part for part in argv))

    def test_build_tsc_none_without_local_or_global(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "tsconfig.json").write_text("{}", encoding="utf-8")
            with patch.object(shutil, "which", return_value=None):
                built = build_edit_check_command(ws, kind="tsc")
            self.assertIsNone(built)

    def test_regression_ids_by_test_id(self) -> None:
        before = ProjectTestBaseline(
            cache_key="x",
            runner="pytest",
            command="pytest",
            passed_ids=frozenset({"tests/a.py::test_one", "tests/a.py::test_two"}),
            ran=True,
        )
        from core.project_test_runner import TestRunOutcome

        after = TestRunOutcome(
            success=False,
            runner="pytest",
            command="pytest",
            exit_code=1,
            passed_ids=["tests/a.py::test_two"],
            failed_ids=["tests/a.py::test_one"],
        )
        reg = find_regressed_test_ids(before, after)
        self.assertIn("tests/a.py::test_one", reg)

    def test_output_keeps_first_failures_and_drops_passing_names(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "tests").mkdir()
            body = "import unittest\n\n\nclass T(unittest.TestCase):\n"
            body += "".join(f"    def test_ok{i}(self): print('noise ' * 50)\n" for i in range(60))
            body += "".join(f"    def test_z{i}(self): self.assertEqual({i}, 'want{i}')\n" for i in range(5))
            (ws / "tests" / "test_many.py").write_text(body, encoding="utf-8")
            from core.project_test_runner import TestRunnerSpec

            spec = TestRunnerSpec(
                runner="unittest",
                argv=[sys.executable, "-m", "unittest", "discover", "-s", "tests", "-q"],
                cwd=ws,
            )
            with patch("core.project_test_runner.detect_test_runner", return_value=spec):
                r = tool_run_tests(ws, permission=PermissionMode.EDIT)
            self.assertFalse(r["success"])
            self.assertIn("want0", r["output_tail"])
            self.assertIn("2 more failure(s)", r["output_tail"])
            self.assertIn("failures=5", r["output_tail"])
            self.assertNotIn("noise", r["output_tail"])

    def test_pytest_follows_project_testpaths(self) -> None:
        from tests.helpers.pytest_venv import ensure_pytest_venv

        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            ensure_pytest_venv(ws)
            (ws / "pytest.ini").write_text("[pytest]\ntestpaths = tests\n", encoding="utf-8")
            (ws / "tests").mkdir()
            for name in ("a", "b"):
                (ws / "tests" / f"test_{name}.py").write_text(f"def test_{name}(): pass\n", encoding="utf-8")
            # A helper, not a test: pytest must not collect it.
            (ws / "test_helpers.py").write_text("def test_key(workspace): return 1\n", encoding="utf-8")
            whole = tool_run_tests(ws, permission=PermissionMode.EDIT)
            self.assertTrue(whole["success"], whole)
            self.assertEqual(whole["passed"], 2)
            one = tool_run_tests(ws, permission=PermissionMode.EDIT, filter="tests/test_a.py")
            self.assertEqual(one["passed"], 1, one)

    def test_pytest_failure_sections(self) -> None:
        from core.project_test_runner import focus_output

        raw = (
            "...F\n=========== FAILURES ===========\n______ test_bad ______\n"
            "t.py:3: in test_bad\n    assert 1 == 2\nE   assert 1 == 2\n"
            "=========== PASSES ===========\n______ test_chatty ______\nnoise\n"
            "=========== short test summary info ===========\nPASSED t.py::test_chatty\n"
            "FAILED t.py::test_bad - assert 1 == 2\n1 failed, 1 passed in 0.1s\n"
        )
        out = focus_output(raw, success=False)
        self.assertIn("E   assert 1 == 2", out)
        self.assertIn("1 failed, 1 passed", out)
        self.assertNotIn("noise", out)

    def test_result_counts_passing_tests(self) -> None:
        from core.project_test_runner import TestRunOutcome, outcome_to_tool_dict

        ids = [f"tests/test_a.py::test_{i}" for i in range(600)]
        r = outcome_to_tool_dict(
            TestRunOutcome(
                success=False, runner="pytest", command="", exit_code=1, passed_ids=ids, failed_ids=ids
            )
        )
        self.assertEqual((r["passed"], r["failed_count"], len(r["failed"])), (600, 600, 30))
        self.assertLess(len(json.dumps(r)), 3000)

    def test_text_only_change_needs_no_project_check(self) -> None:
        from core.turn_budget import only_text_changed

        self.assertTrue(only_text_changed({"ANSWER.md", "docs/shot.png"}))
        self.assertFalse(only_text_changed({"ANSWER.md", "app.py"}))
        self.assertFalse(only_text_changed(set()))


if __name__ == "__main__":
    unittest.main()