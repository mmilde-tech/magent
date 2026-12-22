# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""Phase 1 package layout: legacy import shim, state-dir precedence, one-time state migration."""

from __future__ import annotations

import importlib.util
import os
import subprocess
import sys
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest import mock

from magent import _legacy_imports, paths

ROOT = Path(__file__).resolve().parents[1]


class LegacyImportShimTests(unittest.TestCase):
    def test_legacy_names_are_same_module_objects(self) -> None:
        # Fresh interpreter: the shim must not leak into this test process.
        code = (
            "import warnings; warnings.simplefilter('error', DeprecationWarning)\n"
            "from magent import _legacy_imports\n"
            "try:\n"
            "    _legacy_imports.install()\n"
            "except DeprecationWarning:\n"
            "    pass\n"
            "_legacy_imports.install(warn=False)\n"
            "import core.execution_loop, magent.core.execution_loop\n"
            "import config, magent.config\n"
            "from core.execution_loop import AgentSession\n"
            "assert core.execution_loop is magent.core.execution_loop\n"
            "assert config is magent.config\n"
            "assert AgentSession is magent.core.execution_loop.AgentSession\n"
            "import core\n"
            "assert core is magent.core\n"
            "print('ok')\n"
        )
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertIn("ok", out.stdout)

    def test_legacy_names_absent_without_shim(self) -> None:
        code = (
            "import importlib.util, sys\n"
            "import magent\n"
            "for n in ('core', 'tools', 'security', 'interface', 'memory', 'config', 'main'):\n"
            "    assert importlib.util.find_spec(n) is None, n\n"
            "print('ok')\n"
        )
        env = {k: v for k, v in os.environ.items() if k != "MAGENT_LEGACY_IMPORTS"}
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=60, env=env
        )
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_env_var_installs_shim(self) -> None:
        code = "import magent\nimport core.agent_mode, magent.core.agent_mode\n" \
               "assert core.agent_mode is magent.core.agent_mode\nprint('ok')\n"
        env = dict(os.environ, MAGENT_LEGACY_IMPORTS="1")
        out = subprocess.run(
            [sys.executable, "-c", code], cwd=ROOT, capture_output=True, text=True, timeout=120, env=env
        )
        self.assertEqual(out.returncode, 0, out.stderr)

    def test_install_is_idempotent_and_warns_once(self) -> None:
        was = _legacy_imports.is_installed()
        try:
            _legacy_imports.uninstall()
            with warnings.catch_warnings(record=True) as caught:
                warnings.simplefilter("always")
                _legacy_imports.install()
                _legacy_imports.install()
            self.assertEqual(sum(issubclass(w.category, DeprecationWarning) for w in caught), 1)
            self.assertEqual(sys.meta_path.count(_legacy_imports._FINDER), 1)
        finally:
            _legacy_imports.uninstall()
            if was:
                _legacy_imports.install(warn=False)


class VersionEntryTests(unittest.TestCase):
    def test_cli_version(self) -> None:
        out = subprocess.run(
            [sys.executable, "-m", "magent", "--version"], cwd=ROOT, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(out.returncode, 0, out.stderr)
        from magent.__about__ import __version__

        self.assertEqual(out.stdout.strip(), f"mAgent {__version__}")


class StateDirPrecedenceTests(unittest.TestCase):
    def test_explicit_override_wins(self) -> None:
        with mock.patch.dict(os.environ, {"MAGENT_AGENT_STATE_DIR": "/x/state"}):
            self.assertEqual(
                paths.resolve_agent_state_dir(Path("/install"), kit_mode=True), Path("/x/state")
            )

    def test_kit_mode_keeps_install_dir(self) -> None:
        with mock.patch.dict(os.environ, {"MAGENT_AGENT_STATE_DIR": ""}):
            self.assertEqual(
                paths.resolve_agent_state_dir(Path("/install"), kit_mode=True),
                Path("/install") / ".local-agent",
            )

    def test_default_is_user_dir(self) -> None:
        with mock.patch.dict(os.environ, {"MAGENT_AGENT_STATE_DIR": ""}):
            got = paths.resolve_agent_state_dir(Path("/install"), kit_mode=False)
        self.assertEqual(got, paths.user_state_dir())
        self.assertNotEqual(got, Path("/install") / ".local-agent")


class StateMigrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        base = Path(self._tmp.name)
        self.old = base / "install" / ".local-agent"
        self.new = base / "user"
        (self.old / "sessions").mkdir(parents=True)
        (self.old / "sessions" / "a.json").write_text("{}", encoding="utf-8")
        (self.old / "ui_settings.json").write_text('{"x": 1}', encoding="utf-8")
        (self.old / "mcp_auth.json").write_text("{}", encoding="utf-8")
        (self.old / "llama-server.log").write_text("noise", encoding="utf-8")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_copies_once_and_keeps_originals(self) -> None:
        copied = paths.migrate_install_state(self.old, self.new)
        self.assertIn("sessions/", copied)
        self.assertIn("ui_settings.json", copied)
        self.assertTrue((self.new / "sessions" / "a.json").is_file())
        self.assertFalse((self.new / "llama-server.log").exists())
        self.assertTrue((self.old / "ui_settings.json").is_file())
        self.assertTrue((self.new / paths.MIGRATION_MARKER).is_file())
        # Second run: marker present → nothing copied, even for new old-side files.
        (self.old / "global_memory.md").write_text("m", encoding="utf-8")
        self.assertEqual(paths.migrate_install_state(self.old, self.new), [])
        self.assertFalse((self.new / "global_memory.md").exists())

    def test_never_overwrites(self) -> None:
        self.new.mkdir(parents=True)
        (self.new / "ui_settings.json").write_text('{"x": 2}', encoding="utf-8")
        copied = paths.migrate_install_state(self.old, self.new)
        self.assertNotIn("ui_settings.json", copied)
        self.assertEqual((self.new / "ui_settings.json").read_text(encoding="utf-8"), '{"x": 2}')

    def test_same_dir_is_noop(self) -> None:
        self.assertEqual(paths.migrate_install_state(self.old, self.old), [])
        self.assertFalse((self.old / paths.MIGRATION_MARKER).exists())


class WheelContentsTests(unittest.TestCase):
    def test_pyproject_ships_only_magent_package(self) -> None:
        import tomllib

        data = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))
        find = data["tool"]["setuptools"]["packages"]["find"]
        self.assertEqual(find["include"], ["magent*"])
        self.assertNotIn("py-modules", data["tool"]["setuptools"])
        self.assertEqual(data["project"]["scripts"]["magent"], "magent.cli:main")

    def test_no_old_top_level_modules_left(self) -> None:
        for name in ("core", "tools", "security", "interface", "memory", "evals"):
            self.assertFalse((ROOT / name / "__init__.py").exists(), name)
        for name in ("config.py", "main.py"):
            self.assertFalse((ROOT / name).exists(), name)
        self.assertIsNotNone(importlib.util.find_spec("magent.core.execution_loop"))


if __name__ == "__main__":
    unittest.main()
