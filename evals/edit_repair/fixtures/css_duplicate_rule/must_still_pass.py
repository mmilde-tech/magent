from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
css = ROOT / "styles.css"
if not css.is_file():
    sys.exit(1)
text = css.read_text(encoding="utf-8")
if ".body" not in text:
    print("unrelated .body rule removed")
    sys.exit(1)
print("ok")