from __future__ import annotations

import sys
import os
from pathlib import Path

ROOT = Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve() if os.environ.get(
    "MAGENT_EVAL_WORKSPACE"
) else (Path(__file__).resolve().parent / "project")
html = (ROOT / "index.html").read_text(encoding="utf-8")
if 'id="go"' not in html:
    print("button id changed")
    sys.exit(1)
print("ok")