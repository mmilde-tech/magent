from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
types = (ROOT / "types.ts").read_text(encoding="utf-8")
if "userId" not in types or "name" not in types:
    print("User interface fields changed unexpectedly")
    sys.exit(1)
print("ok")