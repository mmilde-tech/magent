from __future__ import annotations

import os
import sys
from pathlib import Path

from tools.verification import tool_validate_syntax

ROOT = Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve() if os.environ.get(
    "MAGENT_EVAL_WORKSPACE"
) else (Path(__file__).resolve().parent / "project")
html = ROOT / "index.html"
if not html.is_file():
    print("missing index.html")
    sys.exit(1)
r = tool_validate_syntax(ROOT, "index.html")
if r.get("valid") is not True:
    print(r.get("error", r))
    sys.exit(1)
text = html.read_text(encoding="utf-8")
if "<div" in text and "</div>" not in text:
    print("div still unclosed")
    sys.exit(1)
print("ok")