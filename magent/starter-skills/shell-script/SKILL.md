---
name: shell-script
description: Write PowerShell, Bash or batch scripts that are safe to re-run — quoting, errors, dry runs, cross-platform notes.
triggers: powershell script, ps1, bash script, shell script, batch file, .bat file, .cmd file, automate this task, cron job, scheduled task
version: 1.0.0
---

# shell-script

## Pick the shell
Windows → PowerShell (`.ps1`); Linux/macOS → Bash (`.sh`); `.bat`/`.cmd` only when the user asks or for
a tiny launcher. Python (see **python-script**) when logic grows beyond ~40 lines.

## PowerShell
- Top: `Set-StrictMode -Version Latest` and `$ErrorActionPreference = "Stop"`; `param(...)` block with types;
  `[switch]$WhatIf`-style dry run for anything that deletes or moves.
- Windows PowerShell 5.1 has no `&&`/`||` — use `; if ($?) { ... }`. Write files with
  `-Encoding utf8`. Paths with `Join-Path`, always quoted.
- Running a `.ps1` may need `powershell -ExecutionPolicy Bypass -File script.ps1` — tell the user.

## Bash
- Top: `#!/usr/bin/env bash` and `set -euo pipefail`; quote every variable (`"$file"`); `mktemp` for temp
  files; `trap 'rm -f "$tmp"' EXIT`.
- `rm -rf "$dir"` only after checking `"$dir"` is not empty and is inside the expected folder.

## Batch
`@echo off`, `setlocal`, quote paths (`"%~dp0file.txt"`). Batch files must keep **CRLF** line endings —
LF-only `.bat` files fail with "The syntax of the command is incorrect".

## Check
Run it once with the dry-run flag (or on a test folder) and once for real when safe; quote the output. Say
which OS/shell you tested on.
