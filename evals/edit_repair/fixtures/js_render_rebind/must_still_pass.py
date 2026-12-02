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
app = ROOT / "app.js"
r = subprocess.run(["node", "--check", str(app)], capture_output=True, text=True)
if r.returncode != 0:
    print(r.stderr or r.stdout)
    sys.exit(1)
text = app.read_text(encoding="utf-8")
if "getElementById" not in text:
    print("DOM wiring removed")
    sys.exit(1)
print("ok")