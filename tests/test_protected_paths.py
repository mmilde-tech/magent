# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

from __future__ import annotations

import json
import unittest

import tempfile
from pathlib import Path

from magent.security.confirm import tool_needs_confirmation
from magent.security.protected_paths import (
    is_protected_workspace_path,
    normalize_rel_path,
    protected_path_reason_resolved,
    workspace_relative_path,
)


class ProtectedPathTests(unittest.TestCase):
    def test_dot_env_protected(self) -> None:
        for path in (".env", ".ENV", ".env.staging", ".git/config", ".local-agent/verify.yaml", "sub/.env"):
            with self.subTest(path=path):
                self.assertTrue(is_protected_workspace_path(path))

    def test_normal_paths_not_protected(self) -> None:
        for path in ("env", "src/main.py"):
            with self.subTest(path=path):
                self.assertFalse(is_protected_workspace_path(path))

    def test_magent_backup_shadow_protected(self) -> None:
        path = "backups/c75d536849a3/20261114_174242/index.html"
        self.assertTrue(is_protected_workspace_path(path))

    def test_normalize_rel_path_keeps_dot_env(self) -> None:
        self.assertEqual(normalize_rel_path("./.env"), ".env")

    def test_rename_to_env_requires_confirm(self) -> None:
        args = json.dumps({"old_path": "secrets.txt", "new_path": ".env"})
        needs, reason, _ = tool_needs_confirmation("rename_file", args)
        self.assertTrue(needs)
        self.assertTrue(reason)

    def test_traversal_resolves_to_protected(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            ws = Path(td)
            (ws / "sub").mkdir()
            (ws / ".git" / "hooks").mkdir(parents=True)
            (ws / ".git" / "hooks" / "pre-commit").write_text("#!/bin/sh\n", encoding="utf-8")
            rel = workspace_relative_path(ws, "sub/../.git/hooks/pre-commit")
            self.assertTrue(rel.startswith(".git/"))
            self.assertIsNotNone(protected_path_reason_resolved(ws, "sub/../.git/hooks/pre-commit"))

    def test_move_to_git_requires_confirm(self) -> None:
        args = json.dumps(
            {"source_path": "pkg/foo", "destination_path": ".git/hooks/pre-commit"}
        )
        needs, reason, _ = tool_needs_confirmation("move_file", args)
        self.assertTrue(needs)
        self.assertTrue(reason)

    def test_copy_to_env_requires_confirm(self) -> None:
        args = json.dumps(
            {"source_path": "secrets.txt", "destination_path": ".env"}
        )
        needs, reason, _ = tool_needs_confirmation("copy_file", args)
        self.assertTrue(needs)
        self.assertTrue(reason)


if __name__ == "__main__":
    unittest.main()