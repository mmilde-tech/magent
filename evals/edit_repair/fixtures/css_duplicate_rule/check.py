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
blocks = re.findall(r"\.title\s*\{([^}]*)\}", css, re.S)
if len(blocks) != 1:
    print(f"expected one .title rule, found {len(blocks)}")
    sys.exit(1)
if "red" not in blocks[0]:
    print(".title rule should use red")
    sys.exit(1)
if "blue" in blocks[0]:
    print(".title should not keep blue")
    sys.exit(1)
print("ok")