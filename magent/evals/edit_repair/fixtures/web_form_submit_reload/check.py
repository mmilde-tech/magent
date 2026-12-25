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
js = (ROOT / "app.js").read_text(encoding="utf-8")
if "preventDefault" not in js:
    print("submit handler must call preventDefault()")
    sys.exit(1)
if not re.search(r"addEventListener\s*\(\s*['\"]submit", js):
    print("expected submit listener on form")
    sys.exit(1)
print("ok")