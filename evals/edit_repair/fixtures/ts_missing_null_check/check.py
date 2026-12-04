from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
text = (ROOT / "profile.ts").read_text(encoding="utf-8")
unsafe = "avatarUrl.length" in text or (
    "avatarUrl" in text
    and not any(tok in text for tok in ("avatarUrl?.", "avatarUrl &&", "avatarUrl ===", "if (profile.avatarUrl"))
)
if unsafe:
    print("null avatar still dereferenced unsafely")
    sys.exit(1)
if "avatarUrl" not in text:
    print("avatar handling removed")
    sys.exit(1)
print("ok")