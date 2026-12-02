from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
util = ROOT / "util.js"
if not util.is_file():
    print("util.js missing")
    sys.exit(1)
text = util.read_text(encoding="utf-8")
if "formatLabel" not in text:
    print("formatLabel removed from util.js")
    sys.exit(1)
r = subprocess.run(["node", "--check", str(util)], capture_output=True, text=True)
if r.returncode != 0:
    sys.exit(1)
print("ok")