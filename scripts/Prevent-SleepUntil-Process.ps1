# Keep system and display awake until a process exits (for long eval runs).
param(
    [Parameter(Mandatory = $true)]
    [int]$ProcessId
)

$ErrorActionPreference = "Stop"

Add-Type -TypeDefinition @"
using System;
using System.Runtime.InteropServices;
public static class MagentPower {
    [DllImport("kernel32.dll", CharSet = CharSet.Auto, SetLastError = true)]
    private static extern uint SetThreadExecutionState(uint esFlags);
    public static void StayAwake() {
        SetThreadExecutionState(unchecked((uint)0x80000003));
    }
    public static void AllowSleep() {
        SetThreadExecutionState(unchecked((uint)0x80000000));
    }
}
"@

$proc = Get-Process -Id $ProcessId -ErrorAction SilentlyContinue
if (-not $proc) {
    Write-Host "Process $ProcessId not found — nothing to wait for."
    exit 0
}

[MagentPower]::StayAwake()
Write-Host "Sleep blocked (system + display) until PID $ProcessId ($($proc.ProcessName)) exits."
Write-Host "Close this window or Ctrl+C to release early (eval keeps running)."

try {
    Wait-Process -Id $ProcessId
} catch {
    Write-Host "Wait ended: $_"
} finally {
    [MagentPower]::AllowSleep()
    Write-Host "Sleep prevention released."
}