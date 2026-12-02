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
main = ROOT / "main.js"
text = main.read_text(encoding="utf-8")
if "./util.js" not in text and "'./util.js'" not in text and '"./util.js"' not in text:
    print("import still points at wrong module path")
    sys.exit(1)
r = subprocess.run(["node", "--check", str(main)], capture_output=True, text=True)
if r.returncode != 0:
    print(r.stderr or r.stdout)
    sys.exit(1)
print("ok")