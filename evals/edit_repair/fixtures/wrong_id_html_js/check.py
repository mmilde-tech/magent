from __future__ import annotations

import re
import sys
import os
from pathlib import Path

ROOT = Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve() if os.environ.get(
    "MAGENT_EVAL_WORKSPACE"
) else (Path(__file__).resolve().parent / "project")
app = ROOT / "app.js"
text = app.read_text(encoding="utf-8")
if 'getElementById("go")' not in text and "getElementById('go')" not in text:
    print("id mismatch not fixed")
    sys.exit(1)
print("ok")