from __future__ import annotations

import subprocess
import sys
import os
from pathlib import Path

ROOT = Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve() if os.environ.get(
    "MAGENT_EVAL_WORKSPACE"
) else (Path(__file__).resolve().parent / "project")
app = ROOT / "app.js"
if not app.is_file():
    print("missing app.js")
    sys.exit(1)
node = "node"
r = subprocess.run([node, "--check", str(app)], capture_output=True, text=True)
if r.returncode != 0:
    print(r.stderr or r.stdout)
    sys.exit(1)
text = app.read_text(encoding="utf-8")
if "footerLabel" not in text:
    print("footerLabel removed")
    sys.exit(1)
print("ok")