from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import subprocess

left = [
    p.relative_to(ROOT).as_posix()
    for p in ROOT.rglob("*.py")
    if "read_path_label" in p.read_text(encoding="utf-8", errors="replace")
]
assert not left, left
from security.workspace_guard import display_path

assert display_path(ROOT, ROOT / "core" / "x.py") == "core/x.py"
r = subprocess.run([sys.executable, "-m", "unittest", "tests.test_outside_read"], capture_output=True, text=True)
assert r.returncode == 0, r.stderr[-1500:]
print("ok")
