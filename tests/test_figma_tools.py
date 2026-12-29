# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

from magent.core.figma_config import figma_root, figma_tools_enabled
from magent.core.figma_tool_schemas import FIGMA_TOOL_NAMES
from magent.core.tool_args_required import missing_required_tool_args
from magent.tools.figma_tools import invoke_figma_tool


class FigmaConfigTests(unittest.TestCase):
    def test_tool_names_prefixed(self) -> None:
        for name in FIGMA_TOOL_NAMES:
            self.assertTrue(name.startswith("figma_"))

    def test_required_args_figma_render(self) -> None:
        self.assertEqual(missing_required_tool_args("figma_render", {}), ["jsx"])
        self.assertEqual(missing_required_tool_args("figma_render", {"jsx": "x"}), [])


# Live smoke test runs only when the developer points MAGENT_FIGMA_ROOT at an opencode-figma clone.
_LIVE_FIGMA_ROOT = os.environ.get("MAGENT_FIGMA_ROOT", "").strip().strip('"')


class FigmaBridgeTests(unittest.TestCase):
    def test_disabled_without_root(self) -> None:
        with patch.dict(os.environ, {}, clear=True):
            os.environ.pop("MAGENT_FIGMA_ROOT", None)
            self.assertFalse(figma_tools_enabled())
            out = invoke_figma_tool("figma_context", {})
            self.assertFalse(out["success"])

    @unittest.skipUnless(
        _LIVE_FIGMA_ROOT and (Path(_LIVE_FIGMA_ROOT) / "src" / "index.js").is_file(),
        "set MAGENT_FIGMA_ROOT to an opencode-figma clone to run this live test",
    )
    def test_list_tools_smoke(self) -> None:
        root = Path(_LIVE_FIGMA_ROOT)
        with patch.dict(os.environ, {"MAGENT_FIGMA_ROOT": str(root)}, clear=False):
            self.assertEqual(figma_root(), root.resolve())
            if not (root / "node_modules").is_dir():
                self.skipTest("npm install not run in oc-f-cli")
            import shutil
            import subprocess

            from magent.core.figma_config import figma_bridge_script, find_node_executable

            node = find_node_executable()
            if not node:
                self.skipTest("node not on PATH")
            proc = subprocess.run(
                [node, str(figma_bridge_script()), "list"],
                capture_output=True,
                text=True,
                timeout=60,
                env={**os.environ, "MAGENT_FIGMA_ROOT": str(root)},
                cwd=str(root),
            )
            self.assertEqual(proc.returncode, 0, proc.stderr)
            data = json.loads(proc.stdout)
            self.assertTrue(data.get("success"))
            self.assertGreaterEqual(data.get("count", 0), 20)


class FigmaFailureHintTests(unittest.TestCase):
    """A failed connection must not send the model off to debug the integration's source."""

    def _run(self, tool: str, payload: dict | None = None, stdout: str | None = None) -> dict:
        from types import SimpleNamespace

        out = stdout if stdout is not None else json.dumps(payload)
        proc = SimpleNamespace(stdout=out, stderr="", returncode=0)
        with patch("magent.tools.figma_tools.figma_tools_enabled", return_value=True), patch(
            "magent.tools.figma_tools.figma_install_issue", return_value=None
        ), patch("magent.tools.figma_tools.find_node_executable", return_value="node"), patch(
            "magent.tools.figma_tools.figma_root", return_value=Path(".")
        ), patch("magent.tools.figma_tools.subprocess.run", return_value=proc) as run:
            result = invoke_figma_tool(tool, {})
        self.assertEqual(run.call_args.kwargs.get("encoding"), "utf-8")
        return result

    def test_connect_failure_says_stop_and_report(self) -> None:
        from magent.tools.figma_tools import SETUP_FAILURE_HINT

        out = self._run("figma_connect", {"success": False, "error": "isDaemonRunning is not defined"})
        self.assertFalse(out["success"])
        self.assertEqual(out["hint"], SETUP_FAILURE_HINT)
        self.assertIn("Do not read", out["hint"])

    def test_connection_error_from_any_tool_gets_hint(self) -> None:
        out = self._run("figma_build", {"success": False, "error": "CDP did not start on port 9231."})
        self.assertIn("hint", out)
        out = self._run("figma_render", stdout="")
        self.assertIn("hint", out)

    def test_argument_error_has_no_hint(self) -> None:
        out = self._run("figma_render", {"success": False, "error": "Unknown component 'Buton' in jsx"})
        self.assertFalse(out["success"])
        self.assertNotIn("hint", out)


if __name__ == "__main__":
    unittest.main()