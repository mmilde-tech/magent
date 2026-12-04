from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
js = (ROOT / "app.js").read_text(encoding="utf-8")
if "getElementById(\"status\")" not in js and "getElementById('status')" not in js:
    print("status element update removed")
    sys.exit(1)
if "Saved:" not in js:
    print("saved message logic removed")
    sys.exit(1)
print("ok")