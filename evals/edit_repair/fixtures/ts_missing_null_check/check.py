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
guarded = any(
    tok in text
    for tok in (
        "avatarUrl?.",
        "avatarUrl &&",
        "avatarUrl ===",
        "if (profile.avatarUrl",
    )
)
# `a && a.length` still contains "avatarUrl.length"; that access is guarded.
unsafe = "avatarUrl" in text and not guarded
if unsafe:
    print("null avatar still dereferenced unsafely")
    sys.exit(1)
if "avatarUrl" not in text:
    print("avatar handling removed")
    sys.exit(1)
print("ok")