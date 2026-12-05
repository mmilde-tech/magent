# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# mAgent — local llama-server coding agent — See LICENSE.
# Default Textual UI (sidebar + chat).
$ErrorActionPreference = "Stop"
Set-Location $PSScriptRoot
try {
    [Console]::OutputEncoding = [Console]::InputEncoding = [System.Text.UTF8Encoding]::new($false)
} catch { }
chcp 65001 | Out-Null
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"

$py = Join-Path $PSScriptRoot ".venv\Scripts\python.exe"
if (-not (Test-Path $py)) {
    python -m venv .venv
    & .\.venv\Scripts\pip install -r requirements.txt
}

& $py (Join-Path $PSScriptRoot "main.py") @args
