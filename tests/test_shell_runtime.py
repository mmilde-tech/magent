# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.
import unittest
from unittest.mock import patch

from magent.core.shell_runtime import (
    _rewrite_powershell_and_outside_quotes,
    prepare_shell_command,
)
from magent.tools.terminal import _shell_failure_hint


class TestPrepareShellCommand(unittest.TestCase):
    @patch("magent.core.shell_runtime.platform.system", return_value="Windows")
    @patch("magent.core.shell_runtime.shutil.which", return_value=None)
    def test_rewrites_and_on_powershell5(self, _which, _sys) -> None:
        cmd, notes = prepare_shell_command("cd foo && grep bar index.html")
        self.assertIn("; ", cmd)
        self.assertNotIn("&&", cmd)
        self.assertTrue(any("&&" in n for n in notes))

    @patch("magent.core.shell_runtime.platform.system", return_value="Linux")
    def test_leaves_bash_unchanged(self, _sys) -> None:
        raw = "cd foo && grep bar"
        self.assertEqual(prepare_shell_command(raw), (raw, []))


class TestRewriteAndOutsideQuotes(unittest.TestCase):
    def test_skips_and_inside_double_quotes(self) -> None:
        raw = 'Write-Output "foo && bar"; cd x && dir'
        out = _rewrite_powershell_and_outside_quotes(raw)
        self.assertIn('"foo && bar"', out)
        self.assertIn("; cd x; dir", out)

    def test_rewrites_unquoted_and(self) -> None:
        self.assertEqual(
            _rewrite_powershell_and_outside_quotes("cd a && cd b"),
            "cd a; cd b",
        )


class TestShellFailureHint(unittest.TestCase):
    def test_parser_error_and(self) -> None:
        hint = _shell_failure_hint(
            "The token '&&' is not a valid statement separator in this version.",
            [],
        )
        self.assertIn("search_in_files", hint)


if __name__ == "__main__":
    unittest.main()