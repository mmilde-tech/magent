from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(os.environ["MAGENT_EVAL_WORKSPACE"]).resolve()
sys.path.insert(0, str(ROOT))
os.chdir(ROOT)

from types import SimpleNamespace
from unittest.mock import MagicMock

from interface.commands import handle_slash_command

def run(line):
    asked = []
    changes = [{"timestamp": str(i), "operation": "edit_file", "path": f"f{i}"} for i in range(60)]
    session = MagicMock()
    session.backups.recent_changes = lambda limit=20: (asked.append(limit), changes[:limit])[1]
    ui = MagicMock()
    handle_slash_command(line, session=session, ui=ui)
    return len(ui.status.call_args_list), len(ui.error.call_args_list)

assert run("/history") == (25, 0), run("/history")
assert run("/history 5") == (5, 0), run("/history 5")
for bad in ("/history abc", "/history 0", "/history -3"):
    shown, errors = run(bad)
    assert shown == 0 and errors == 1, (bad, shown, errors)
print("ok")
