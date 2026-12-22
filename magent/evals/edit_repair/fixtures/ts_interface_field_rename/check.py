from __future__ import annotations

import os
import re
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
text = (ROOT / "greet.ts").read_text(encoding="utf-8")
if re.search(r"user\.id\b", text):
    print("greet.ts still references user.id")
    sys.exit(1)
if "userId" not in text:
    print("expected userId in greet.ts")
    sys.exit(1)
print("ok")