from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import subprocess

# Fast tests around every area the tasks touch, plus an import of the whole application.
r = subprocess.run(
    [sys.executable, "-c", "import main, core.execution_loop, interface.commands, tools.filesystem"],
    capture_output=True,
    text=True,
)
assert r.returncode == 0, r.stderr[-1500:]
r = subprocess.run(
    [sys.executable, "-m", "unittest", "tests.test_outside_read", "tests.test_tool_tiers", "tests.test_repo_map"],
    capture_output=True,
    text=True,
)
assert r.returncode == 0, r.stderr[-1500:]
print("ok")
