---
name: python-script
description: Write a small Python script or command-line tool that runs on the first try — argparse, main guard, venv, run it.
triggers: python script, python tool, command line tool, command-line tool, cli tool, automate with python, write a script, small script
version: 1.0.0
---

# python-script

## Shape
```python
"""One line: what the script does."""
from __future__ import annotations
import argparse
import sys
from pathlib import Path

def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("input", type=Path)
    ap.add_argument("-o", "--output", type=Path, default=None)
    args = ap.parse_args(argv)
    ...
    return 0

if __name__ == "__main__":
    sys.exit(main())
```
- Standard library first. Third-party packages only when they save real work; then add
  `requirements.txt` and install into a project venv (`python -m venv .venv`; `.venv\Scripts\python -m pip
  install -r requirements.txt` on Windows, `.venv/bin/python` elsewhere). Never a global install.
- Paths with `pathlib`, files opened with `encoding="utf-8"`. No hard-coded user folders.
- Errors the user can fix → one clear message to stderr and exit code 1, not a traceback.
- Long jobs print progress; destructive actions get a `--dry-run` flag.

## Check
Run `--help` and one real invocation on sample input (create a tiny sample if none exists). Quote the
output and the exit code. For logic with edge cases, add a short test (see **write-a-test**).
