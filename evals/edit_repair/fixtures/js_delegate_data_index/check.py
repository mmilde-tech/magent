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
text = (ROOT / "app.js").read_text(encoding="utf-8")
if re.search(r"target\.getAttribute\s*\(\s*['\"]data-index", text):
    print("delegation still reads data-index from event.target")
    sys.exit(1)
if "closest" not in text:
    print("expected closest() to resolve row from delegated input")
    sys.exit(1)
print("ok")