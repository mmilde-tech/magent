# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from tools.validator_capabilities import resolve_project_eslint, resolve_project_tsc


class NpxNoInstallTests(unittest.TestCase):
    @patch("tools.validator_capabilities.get_toolchain_capabilities")
    def test_tsc_argv_prefers_no_install(self, mock_caps) -> None:
        caps = mock_caps.return_value
        caps.node = "/node"
        caps.tsc = None
        caps.npx_tsc = True
        with tempfile.TemporaryDirectory() as td:
            argv = resolve_project_tsc(Path(td))
            self.assertEqual(argv, ["npx", "--no-install", "tsc"])

    @patch("tools.validator_capabilities.get_toolchain_capabilities")
    def test_eslint_argv_prefers_no_install(self, mock_caps) -> None:
        caps = mock_caps.return_value
        caps.node = "/node"
        caps.eslint = None
        caps.npx_eslint = True
        with tempfile.TemporaryDirectory() as td:
            argv = resolve_project_eslint(Path(td))
            self.assertEqual(argv, ["npx", "--no-install", "eslint"])


if __name__ == "__main__":
    unittest.main()