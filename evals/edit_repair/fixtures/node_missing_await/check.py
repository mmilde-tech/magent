from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

ROOT = (
    Path(os.environ.get("MAGENT_EVAL_WORKSPACE", "")).resolve()
    if os.environ.get("MAGENT_EVAL_WORKSPACE")
    else (Path(__file__).resolve().parent / "project")
)
runner = r"""
const { main } = require('./app');
(async () => {
  const name = await main();
  if (name !== 'Ada') { console.error('got', name); process.exit(1); }
  console.log('ok');
})().catch(e => { console.error(e); process.exit(1); });
"""
r = subprocess.run(["node", "-e", runner], cwd=ROOT, capture_output=True, text=True)
if r.returncode != 0:
    print(r.stdout + r.stderr)
    sys.exit(1)
print("ok")