# Long live edit-repair eval with incremental scores for Claude Code / Cursor review.
$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
Set-Location $Root

$log = Join-Path $Root "evals\edit_repair\baselines\overnight_eval.log"
$args = @(
    "scripts/run_edit_evals.py",
    "--live",
    "--runs", "3",
    "--write-baseline",
    "--resume"
)

Write-Host "Starting overnight eval (log: $log)" -ForegroundColor Cyan
Write-Host "Tip: in another window, block sleep for this python PID:" -ForegroundColor DarkGray
Write-Host "  powershell -File scripts\Prevent-SleepUntil-Process.ps1 -ProcessId <pid>" -ForegroundColor DarkGray
python @args 2>&1 | Tee-Object -FilePath $log -Append