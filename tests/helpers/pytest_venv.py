# Copyright (c) 2026 M.Milde
# mAgent — local llama-server coding agent (https://github.com/mmilde-tech/magent)
# Free use; no sale, rebrand, or profit from this software.
# See LICENSE.

from __future__ import annotations

import subprocess
import sys
from pathlib import Path


def venv_python(ws: Path) -> Path:
    if sys.platform == "win32":
        return ws / ".venv" / "Scripts" / "python.exe"
    return ws / ".venv" / "bin" / "python"


def ensure_pytest_venv(ws: Path) -> Path:
    """Create .venv in ws and install pytest; return interpreter path (no .resolve())."""
    py = venv_python(ws)
    if not py.is_file():
        subprocess.run([sys.executable, "-m", "venv", str(ws / ".venv")], check=True)
    subprocess.run(
        [str(py), "-m", "pip", "install", "pytest", "-q"],
        check=True,
        capture_output=True,
    )
    return py