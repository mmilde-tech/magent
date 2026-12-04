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
css = (ROOT / "styles.css").read_text(encoding="utf-8")
if not re.search(r"(?m)^\.title\s*\{", css):
    print("missing .title rule")
    sys.exit(1)
if re.search(r"\.card\s+\.subtitle\s*\{[^}]*color:\s*blue", css):
    print("wrong rule was modified instead of adding .title")
    sys.exit(1)
print("ok")