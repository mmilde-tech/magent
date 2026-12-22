# Copyright (c) 2026 M.Milde <m.milde@gmail.com>
# Creates portable mAgent Kit layout beside or under your magent clone.
param(
    [string]$KitRoot = ""
)

$ErrorActionPreference = "Stop"
$KitDir = Split-Path -Parent $PSScriptRoot
if (-not $KitRoot) {
    $KitRoot = Split-Path -Parent $KitDir
}
$KitRoot = [System.IO.Path]::GetFullPath($KitRoot)

@(
    "$KitRoot\runtime\llama",
    "$KitRoot\models\coder",
    "$KitRoot\models\vision"
) | ForEach-Object {
    New-Item -ItemType Directory -Force -Path $_ | Out-Null
}

$example = Join-Path $PSScriptRoot "magent-kit.example.json"
$config = Join-Path $KitRoot "magent-kit.json"
if (-not (Test-Path $config)) {
    Copy-Item $example $config
    Write-Host "Created $config"
} else {
    Write-Host "Keeping existing $config"
}

$launcher = Join-Path $KitRoot "Launch-Magent.cmd"
Copy-Item (Join-Path $PSScriptRoot "Launch-Magent.cmd") $launcher -Force
Write-Host "Updated $launcher"

Write-Host ""
Write-Host "mAgent Kit root: $KitRoot"
Write-Host "  magent\          <- this repo ($KitDir)"
Write-Host "  runtime\llama\   <- run: powershell -ExecutionPolicy Bypass -File kit\bootstrap-llama.ps1"
Write-Host "  models\coder\    <- drop Qwen Coder .gguf"
Write-Host "  models\vision\   <- Qwen2.5-VL .gguf + mmproj-model-f16.gguf"
Write-Host ""
Write-Host "One-time (add magent to PATH):"
Write-Host "  cd $KitDir"
Write-Host "  .\install-cli.bat"
Write-Host "Daily — terminal in your project folder:"
Write-Host "  magent"
Write-Host "  (Kit also keeps $launcher for legacy/scripts.)"
Write-Host "Docs: magent\docs\MAGENT_KIT.md"