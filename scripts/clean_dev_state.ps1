# Remove local runtime and test artifacts from the mAgent repo tree (not your project workspaces).
# Usage: powershell -File scripts/clean_dev_state.ps1

$ErrorActionPreference = "SilentlyContinue"
$root = Split-Path -Parent $PSScriptRoot

$targets = @(
    ".pytest_cache",
    ".ruff_cache",
    "backups",
    "sessions",
    "logs"
)

foreach ($name in $targets) {
    $path = Join-Path $root $name
    if (Test-Path $path) {
        Remove-Item -LiteralPath $path -Recurse -Force
        Write-Host "Removed $name"
    }
}

Get-ChildItem -LiteralPath $root -Recurse -Directory -Filter "__pycache__" | ForEach-Object {
    Remove-Item -LiteralPath $_.FullName -Recurse -Force
}
Write-Host "Removed __pycache__ directories"
Write-Host "Done. Runtime now defaults to .local-agent/ (see config.STATE_DIR)."