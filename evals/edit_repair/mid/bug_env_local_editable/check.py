from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from security.protected_paths import is_protected_workspace_path as guarded

for name in (".env", ".env.local", ".env.production", "api/.env.local", "api/.env"):
    assert guarded(name), name
for name in ("environment.py", "src/env.ts", "docs/env.md"):
    assert not guarded(name), name
print("ok")
