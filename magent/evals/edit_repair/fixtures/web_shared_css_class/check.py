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
if not re.search(r"(?ms)^\.title\s*\{[^}]*\bcolor\s*:\s*blue\b", css):
    print("missing .title { color: blue }")
    sys.exit(1)
for match in re.finditer(r"(?ms)([^{}]+)\{([^{}]*)\}", css):
    selector, body = match.group(1), match.group(2)
    if ".subtitle" in selector and re.search(r"\bcolor\s*:\s*blue\b", body):
        print("subtitle color changed")
        sys.exit(1)
print("ok")