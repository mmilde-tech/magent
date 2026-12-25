# SPDX-License-Identifier: Apache-2.0
# See LICENSE and NOTICE.

"""magent.platform: OS detection, process helpers, shells, binaries — each OS path tested on every OS."""

from __future__ import annotations

import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from magent import platform as plat
from magent.platform import binaries, process, shell


def _as(os_name: str):
    return patch("magent.platform.system", return_value=os_name)


class SystemTests(unittest.TestCase):
    def test_exactly_one_os(self) -> None:
        flags = [plat.is_windows(), plat.is_macos(), plat.is_linux()]
        self.assertEqual(sum(flags), 1)
        self.assertEqual(plat.is_posix(), not plat.is_windows())

    def test_patch_point(self) -> None:
        with _as("macos"):
            self.assertTrue(plat.is_macos())
            self.assertTrue(plat.is_posix())
            self.assertEqual(plat.display_name(), "macOS")


class ProcessKwargsTests(unittest.TestCase):
    def test_windows_flags(self) -> None:
        with _as("windows"):
            kw = process.new_group_kwargs(hidden=True)
            self.assertIn("creationflags", kw)
            self.assertNotIn("start_new_session", kw)
            self.assertIn("creationflags", process.no_window_kwargs())

    def test_posix_flags(self) -> None:
        for name in ("linux", "macos"):
            with _as(name):
                self.assertEqual(process.new_group_kwargs(hidden=True), {"start_new_session": True})
                self.assertEqual(process.no_window_kwargs(), {})

    def test_end_with_parent_only_linux(self) -> None:
        with _as("macos"):
            self.assertEqual(process.end_with_parent_kwargs(), {})
        with _as("windows"):
            self.assertEqual(process.end_with_parent_kwargs(), {})
        with _as("linux"):
            self.assertIn("preexec_fn", process.end_with_parent_kwargs())

    def test_kill_tree_stops_real_child_tree(self) -> None:
        code = (
            "import subprocess, sys, time;"
            "subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)']);"
            "time.sleep(60)"
        )
        proc = subprocess.Popen([sys.executable, "-c", code], **process.new_group_kwargs(hidden=True))
        time.sleep(0.5)
        process.kill_popen_tree(proc)
        proc.wait(timeout=10)
        self.assertIsNotNone(proc.returncode)

    def test_kill_tree_bad_pid(self) -> None:
        self.assertFalse(process.kill_tree(0))


class ListenerParsingTests(unittest.TestCase):
    def test_netstat(self) -> None:
        out = (
            "  Proto  Local Address          Foreign Address        State           PID\n"
            "  TCP    0.0.0.0:8080           0.0.0.0:0              LISTENING       4242\n"
            "  TCP    127.0.0.1:18080        0.0.0.0:0              LISTENING       99\n"
            "  TCP    [::]:8080              [::]:0                 LISTENING       4243\n"
            "  TCP    127.0.0.1:50000        127.0.0.1:8080         ESTABLISHED     7\n"
            "  UDP    0.0.0.0:8080           *:*                                    5\n"
        )
        self.assertEqual(process.parse_netstat_listeners(out, 8080), [4242, 4243])

    def test_lsof_and_ss(self) -> None:
        self.assertEqual(process.parse_lsof_pids("123\n456\n123\n"), [123, 456])
        ss = 'LISTEN 0 512 127.0.0.1:8080 0.0.0.0:* users:(("llama-server",pid=777,fd=3))'
        self.assertEqual(process.parse_ss_listeners(ss), [777])

    def test_basename_of_self(self) -> None:
        import os

        name = process.process_basename(os.getpid())
        self.assertIn("python", name)


class ShellTests(unittest.TestCase):
    def test_split_args_keeps_windows_backslashes(self) -> None:
        with _as("windows"):
            self.assertEqual(shell.split_args(r'/workspace "E:\work\a b"'), ["/workspace", r'"E:\work\a b"'])
        with _as("linux"):
            self.assertEqual(shell.split_args("/workspace '/home/u/a b'"), ["/workspace", "/home/u/a b"])

    def test_posix_prefers_login_zsh(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            zsh = Path(td) / "zsh"
            zsh.write_text("")
            with _as("macos"), patch.dict("os.environ", {"SHELL": str(zsh)}):
                self.assertEqual(shell.posix_shell(), str(zsh))
                self.assertEqual(shell.shell_name(), "zsh")
                self.assertEqual(shell.command_argv("ls")[1:], ["-lc", "ls"])

    def test_posix_ignores_unknown_login_shell(self) -> None:
        with _as("linux"), patch.dict("os.environ", {"SHELL": "/usr/bin/fish"}), patch(
            "magent.platform.shell.shutil.which", side_effect=lambda n: f"/bin/{n}" if n == "bash" else None
        ):
            self.assertEqual(shell.posix_shell(), "/bin/bash")

    def test_windows_argv(self) -> None:
        with _as("windows"), patch("magent.platform.shell.shutil.which", return_value=None):
            argv = shell.command_argv("dir")
            self.assertEqual(argv[0], "powershell")
            self.assertEqual(argv[-2:], ["-Command", "dir"])
            self.assertTrue(shell.is_powershell5())
            self.assertEqual(shell.shell_name(), "PowerShell")


class BinaryTests(unittest.TestCase):
    def test_exe_name(self) -> None:
        with _as("windows"):
            self.assertEqual(binaries.exe_name("llama-server"), "llama-server.exe")
            self.assertEqual(binaries.exe_name("x.EXE"), "x.EXE")
        with _as("linux"):
            self.assertEqual(binaries.exe_name("llama-server"), "llama-server")

    def test_tool_candidates_and_batch(self) -> None:
        base = Path("nm/.bin")
        with _as("windows"):
            self.assertEqual(binaries.tool_candidates(base, "tsc")[0].name, "tsc.cmd")
            self.assertTrue(binaries.is_batch_file(r"C:\x\npx.CMD"))
        with _as("macos"):
            self.assertEqual(binaries.tool_candidates(base, "tsc"), [base / "tsc"])
            self.assertFalse(binaries.is_batch_file("/usr/bin/npx.cmd"))

    def test_venv_python(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            venv = Path(td)
            self.assertIsNone(binaries.venv_python(venv))
            (venv / "bin").mkdir()
            (venv / "bin" / "python3").write_text("")
            self.assertEqual(binaries.venv_python(venv), venv / "bin" / "python3")


class EnvTests(unittest.TestCase):
    def test_posix_reads_only_process_env(self) -> None:
        from magent.platform.env import user_env

        with _as("linux"), patch.dict("os.environ", {"MAGENT_X_TEST": " v "}):
            self.assertEqual(user_env("MAGENT_X_TEST"), "v")
        with _as("linux"), patch.dict("os.environ", {}, clear=False):
            self.assertEqual(user_env("MAGENT_SURELY_UNSET_VAR"), "")


if __name__ == "__main__":
    unittest.main()
