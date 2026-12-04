from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
html = (ROOT / "index.html").read_text(encoding="utf-8")
if "stops" not in html:
    print("layout changed")
    sys.exit(1)
print("ok")