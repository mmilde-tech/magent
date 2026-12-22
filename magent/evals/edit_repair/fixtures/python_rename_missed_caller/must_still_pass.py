from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
text = (ROOT / "pricing.py").read_text(encoding="utf-8")
if "def format_cents" not in text:
    print("format_cents should remain the canonical name in pricing.py")
    sys.exit(1)
print("ok")