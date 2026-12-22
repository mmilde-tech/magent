# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from magent import config
from magent.config import PermissionMode
from magent.tools.web_smoke_dev import dev_smoke_npm_script, should_run_dev_server_smoke


class WebSmokeDevTests(unittest.TestCase):
    def test_npm_script_from_package_json(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "package.json").write_text(
                json.dumps({"scripts": {"dev": "vite"}}),
                encoding="utf-8",
            )
            self.assertEqual(dev_smoke_npm_script(ws), "dev")

    def test_eligible_vite_without_index(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "vite.config.ts").write_text("export default {}", encoding="utf-8")
            (ws / "package.json").write_text(
                json.dumps(
                    {
                        "devDependencies": {"vite": "5.0.0"},
                        "scripts": {"dev": "vite"},
                    }
                ),
                encoding="utf-8",
            )
            prev = config.BUILTIN_WEB_SMOKE_DEV_SERVER
            config.BUILTIN_WEB_SMOKE_DEV_SERVER = True
            try:
                self.assertTrue(
                    should_run_dev_server_smoke(
                        ws,
                        {"src/App.tsx", "src/index.css"},
                        PermissionMode.FULL,
                    )
                )
                self.assertFalse(
                    should_run_dev_server_smoke(
                        ws,
                        {"src/App.tsx"},
                        PermissionMode.EDIT,
                    )
                )
            finally:
                config.BUILTIN_WEB_SMOKE_DEV_SERVER = prev


if __name__ == "__main__":
    unittest.main()