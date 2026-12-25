# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""run_terminal keeps the end of long output and can be cancelled in the foreground."""

from __future__ import annotations

import json
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from magent.config import PermissionMode
from magent.core.tool_registry import ToolContext, execute_tool
from magent.tools.terminal import cap_output, shell_command_blocked, shell_name, tool_run_terminal


class CapOutputTests(unittest.TestCase):
    def test_short_output_unchanged(self) -> None:
        self.assertEqual(cap_output("ok\n", limit=100), "ok\n")

    def test_long_output_keeps_head_and_tail(self) -> None:
        text = "START " + "x" * 5000 + " FAILED: 3 tests"
        out = cap_output(text, limit=400)
        self.assertTrue(out.startswith("START"))
        self.assertTrue(out.endswith("FAILED: 3 tests"))
        self.assertIn("chars omitted", out)
        self.assertLess(len(out), 500)


class BlockedPatternTests(unittest.TestCase):
    def test_root_and_home_deletes_blocked_in_any_spelling(self) -> None:
        for cmd in (
            "rm -fr /",
            "rm -r -f /",
            "rm --recursive --force /",
            "rm -rf ~",
            "rm -rf /*",
            "Remove-Item -Recurse -Force C:\\",
            "Remove-Item -Recurse -Force 'D:/'",
        ):
            self.assertIsNotNone(shell_command_blocked(cmd), cmd)

    def test_workspace_deletes_not_blocked(self) -> None:
        for cmd in ("rm -rf dist", "rm -fr build/", "Remove-Item -Recurse -Force dist", "rm -f a.txt"):
            self.assertIsNone(shell_command_blocked(cmd), cmd)


class ForegroundCancelTests(unittest.TestCase):
    def test_registry_passes_cancel_to_foreground_command(self) -> None:
        cancel = lambda: False  # noqa: E731
        with tempfile.TemporaryDirectory() as td, \
                patch("magent.core.tool_registry.shell_tools.tool_run_terminal",
                      return_value={"success": True}) as run:
            ctx = ToolContext(workspace=Path(td), permission=PermissionMode.FULL)
            ctx.should_cancel = cancel
            execute_tool("run_terminal", json.dumps({"command": "echo hi"}), ctx)
        self.assertIs(run.call_args.kwargs.get("should_cancel"), cancel)

    def test_cancel_stops_a_running_command(self) -> None:
        call = "& " if shell_name() == "PowerShell" else ""
        command = f'{call}"{sys.executable}" -c "import time; time.sleep(30)"'
        started = time.monotonic()
        with tempfile.TemporaryDirectory() as td:
            result = tool_run_terminal(
                Path(td),
                command,
                PermissionMode.FULL,
                60,
                should_cancel=lambda: time.monotonic() - started > 1.0,
            )
        self.assertFalse(result["success"])
        self.assertTrue(result.get("cancelled"), result)
        self.assertLess(time.monotonic() - started, 15)


if __name__ == "__main__":
    unittest.main()
