# mAgent installer for Windows 10/11.
# SPDX-License-Identifier: Apache-2.0
#
#   irm https://raw.githubusercontent.com/mmilde-tech/magent/main/install.ps1 | iex
#   # or, from a downloaded copy of the repository:
#   powershell -ExecutionPolicy Bypass -File install.ps1
#
# What it does (no administrator rights needed):
#   1. finds Python 3.11+ (offers to install it with winget)
#   2. creates a private venv in %LOCALAPPDATA%\mAgent\venv and installs mAgent into it
#   3. puts a `magent` command in %LOCALAPPDATA%\mAgent\bin and adds that folder to your user PATH
#   4. runs `magent setup` (llama.cpp + a model that fits your computer)
#
# Options (environment variables): MAGENT_SOURCE, MAGENT_HOME, MAGENT_WITH_BROWSER=1, MAGENT_SKIP_SETUP=1,
# MAGENT_NO_PATH=1 (do not change the user PATH)
$ErrorActionPreference = "Stop"

function Say($msg) { Write-Host $msg }

$MagentHome = if ($env:MAGENT_HOME) { $env:MAGENT_HOME } else { Join-Path $env:LOCALAPPDATA "mAgent" }
$Venv = Join-Path $MagentHome "venv"
$BinDir = Join-Path $MagentHome "bin"

# --- 1. Python ---------------------------------------------------------------
function Find-Python {
    $cands = @()
    if (Get-Command py -ErrorAction SilentlyContinue) {
        foreach ($v in "3.13", "3.12", "3.11") { $cands += , @("py", "-$v") }
    }
    foreach ($n in "python", "python3") {
        $c = Get-Command $n -ErrorAction SilentlyContinue
        # Skip the Microsoft Store stub (WindowsApps) — it opens the Store instead of running Python.
        if ($c -and $c.Source -notlike "*WindowsApps*") { $cands += , @($c.Source) }
    }
    foreach ($cand in $cands) {
        $exe = $cand[0]
        $rest = @($cand | Select-Object -Skip 1)
        try {
            & $exe @rest -c "import sys; raise SystemExit(0 if sys.version_info >= (3, 11) else 1)" 2>$null
            if ($LASTEXITCODE -eq 0) {
                $path = (& $exe @rest -c "import sys; print(sys.executable)").Trim()
                return $path
            }
        } catch { }
    }
    return $null
}

$Py = Find-Python
if (-not $Py) {
    Say "mAgent needs Python 3.11 or newer."
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        $ans = Read-Host "Install Python 3.12 now with winget? [Y/n]"
        if ($ans -eq "" -or $ans -match "^[Yy]") {
            winget install --id Python.Python.3.12 -e --scope user --accept-package-agreements --accept-source-agreements
            $env:Path = [Environment]::GetEnvironmentVariable("Path", "User") + ";" + [Environment]::GetEnvironmentVariable("Path", "Machine")
            $Py = Find-Python
        }
    }
    if (-not $Py) {
        Say "Install Python from https://www.python.org/downloads/ (tick 'Add python.exe to PATH'), then run this again."
        exit 1
    }
}
Say "Using Python at $Py"

# --- 2. venv + mAgent --------------------------------------------------------
$Source = $env:MAGENT_SOURCE
if (-not $Source) {
    $here = if ($PSScriptRoot) { $PSScriptRoot } else { "" }
    if ($here -and (Test-Path (Join-Path $here "pyproject.toml")) -and (Test-Path (Join-Path $here "magent"))) {
        $Source = $here
    } else {
        $Source = "https://github.com/mmilde-tech/magent/archive/refs/heads/main.zip"
    }
}
Say "Creating $Venv"
New-Item -ItemType Directory -Force -Path $MagentHome | Out-Null
& $Py -m venv $Venv
if ($LASTEXITCODE -ne 0) { throw "Could not create the virtual environment" }
$VPy = Join-Path $Venv "Scripts\python.exe"
& $VPy -m pip install --quiet --upgrade pip
Say "Installing mAgent from $Source"
& $VPy -m pip install --quiet --upgrade $Source
if ($LASTEXITCODE -ne 0) { throw "pip install failed" }

if ($env:MAGENT_WITH_BROWSER -eq "1") {
    Say "Installing browser checks (Playwright + Chromium, ~150 MB)"
    & $VPy -m pip install --quiet "playwright>=1.49,<2"
    & $VPy -m playwright install chromium
}

# --- 3. command on PATH ------------------------------------------------------
New-Item -ItemType Directory -Force -Path $BinDir | Out-Null
$Shim = Join-Path $BinDir "magent.cmd"
$MagentExe = Join-Path $Venv "Scripts\magent.exe"
Set-Content -Path $Shim -Encoding ASCII -Value "@echo off`r`n`"$MagentExe`" %*"
$userPath = [Environment]::GetEnvironmentVariable("Path", "User")
if (-not $userPath) { $userPath = "" }
if ($env:MAGENT_NO_PATH -ne "1" -and -not ($userPath.Split(";") -contains $BinDir)) {
    [Environment]::SetEnvironmentVariable("Path", ($userPath.TrimEnd(";") + ";" + $BinDir).TrimStart(";"), "User")
    Say "Added $BinDir to your user PATH (new terminals will find ``magent``)."
}
$env:Path = "$BinDir;$env:Path"
& $Shim --version

# --- 4. model setup ----------------------------------------------------------
if ($env:MAGENT_SKIP_SETUP -ne "1") {
    Say ""
    & $Shim setup
    if ($LASTEXITCODE -ne 0) { Say "Setup did not finish. Run ``magent setup`` again at any time." }
}

Say ""
Say "mAgent is installed. Open a NEW terminal in a project folder and run:  magent"
Say "Check the install any time with:  magent doctor"
Say "Uninstall: delete $Venv and $BinDir (your settings and sessions stay in $MagentHome)."
