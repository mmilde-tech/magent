from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
db = (ROOT / "db.js").read_text(encoding="utf-8")
if "async function loadUser" not in db:
    print("loadUser removed")
    sys.exit(1)
print("ok")