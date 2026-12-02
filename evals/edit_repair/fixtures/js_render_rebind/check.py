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
if text.count("addEventListener") > 1 and "removeEventListener" not in text and "{ once:" not in text:
    if text.count("render();") > 1:
        print("still calls render() twice with stacked listeners")
        sys.exit(1)
if re.search(r"render\s*\(\s*\)\s*;\s*render\s*\(\s*\)", text):
    print("duplicate render() calls remain")
    sys.exit(1)
print("ok")