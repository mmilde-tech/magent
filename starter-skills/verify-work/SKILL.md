---
name: verify-work
description: Run what you built and quote real output before claiming done, working, or fixed.
triggers: verify, prove it, double check, make sure it works
version: 1.0.0
---

# verify-work

Writing a file is not evidence. Running it is.

## The rule

Never report code as **working**, **done**, or **fixed** unless a command you ran in this turn proves it. Quote the command and the part of the output that carries the verdict (exit code, pass count, smoke line). "Should work" is not a verdict.

If verification is impossible (no runtime, missing credential), say which check you could not run and why — in one sentence.

## Pick the smallest command that could fail

1. **Project test command** — read `package.json` / `pyproject.toml` / `Makefile` first: `npm test`, `pytest -q`, `cargo test`, `go test ./...`, or mAgent `run_tests`.
2. **The file you changed** — `node path/file.mjs`, `python path/file.py`.
3. **Entry point** — CLI `--help` plus one real invocation; server: start, one request, stop.
4. **Syntax floor** when nothing else applies — `validate_syntax` / `node --check` / `tsc --noEmit`.

Run from the directory the project expects. Read stderr, not only stdout.

## Web / static sites (mAgent)

- After HTML/CSS/JS edits, `validate_syntax` on touched paths (attached to edit tools).
- For layout/visual tasks, `run_web_smoke` when available; treat FAIL lines as real defects.
- mAgent may run delivery/syntax/smoke gates at turn end — do not claim complete while a gate would still FAIL.

## When it fails

Fix and re-run up to **three** attempts on the same defect. Each attempt must change something you can name. After three failures, stop with: command, error, what you tried, and what you think is wrong.

## What to report

Two or three lines: what you ran, the verdict line from output, and what changed on disk.