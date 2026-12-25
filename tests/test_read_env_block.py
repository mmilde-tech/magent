# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from magent.config import PermissionMode
from magent.tools.filesystem import tool_read_file


class ReadEnvBlockTests(unittest.TestCase):
    def test_dot_env_not_readable(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / ".env").write_text("SECRET=1", encoding="utf-8")
            out = tool_read_file(ws, ".env", PermissionMode.FULL)
            self.assertFalse(out.get("success"))
            self.assertIn(".env", str(out.get("error", "")))


if __name__ == "__main__":
    unittest.main()