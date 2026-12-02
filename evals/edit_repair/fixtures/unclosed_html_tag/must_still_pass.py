from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve() if os.environ.get(
    "MAGENT_EVAL_WORKSPACE"
) else (Path(__file__).resolve().parent / "project")
text = (ROOT / "index.html").read_text(encoding="utf-8")
if 'id="main"' not in text:
    print("main id missing")
    sys.exit(1)
if "<h1>Page</h1>" not in text:
    print("heading removed")
    sys.exit(1)
print("ok")