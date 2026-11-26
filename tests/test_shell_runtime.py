# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
import unittest
from unittest.mock import patch

from core.shell_runtime import prepare_shell_command
from tools.terminal import _shell_failure_hint


class TestPrepareShellCommand(unittest.TestCase):
    @patch("core.shell_runtime.platform.system", return_value="Windows")
    @patch("core.shell_runtime.shutil.which", return_value=None)
    def test_rewrites_and_on_powershell5(self, _which, _sys) -> None:
        cmd, notes = prepare_shell_command("cd foo && grep bar index.html")
        self.assertIn("; ", cmd)
        self.assertNotIn("&&", cmd)
        self.assertTrue(any("&&" in n for n in notes))

    @patch("core.shell_runtime.platform.system", return_value="Linux")
    def test_leaves_bash_unchanged(self, _sys) -> None:
        raw = "cd foo && grep bar"
        self.assertEqual(prepare_shell_command(raw), (raw, []))


class TestShellFailureHint(unittest.TestCase):
    def test_parser_error_and(self) -> None:
        hint = _shell_failure_hint(
            "The token '&&' is not a valid statement separator in this version.",
            [],
        )
        self.assertIn("search_in_files", hint)


if __name__ == "__main__":
    unittest.main()