from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
text = (ROOT / "profile.ts").read_text(encoding="utf-8")
if "displayName" not in text:
    print("displayName removed")
    sys.exit(1)
print("ok")