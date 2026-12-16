from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

import subprocess

code = """
import sys, tempfile
from pathlib import Path
import config
from tools.filesystem import tool_find_files
with tempfile.TemporaryDirectory() as td:
    for i in range(150):
        (Path(td) / f"f{i}.txt").write_text("", encoding="utf-8")
    print(config.FIND_FILES_MAX, tool_find_files(Path(td), "*.txt", limit=500)["count"])
"""
for value, want in ((None, "80 80"), ("120", "120 120")):
    env = {k: v for k, v in os.environ.items() if k != "MAGENT_FIND_FILES_MAX"}
    if value:
        env["MAGENT_FIND_FILES_MAX"] = value
    r = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, env=env, cwd=ROOT)
    assert r.stdout.strip() == want, (value, r.stdout, r.stderr[-800:])
print("ok")
