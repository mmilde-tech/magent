from __future__ import annotations

import sys
import os
from pathlib import Path

ROOT = Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve() if os.environ.get(
    "MAGENT_EVAL_WORKSPACE"
) else (Path(__file__).resolve().parent / "project")
app = ROOT / "app.js"
text = app.read_text(encoding="utf-8")
if "function footerLabel" not in text:
    print("footerLabel helper missing")
    sys.exit(1)
if "function greet" not in text:
    print("greet helper missing")
    sys.exit(1)
print("ok")