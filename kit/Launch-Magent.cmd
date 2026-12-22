@echo off
rem mAgent Kit launcher — copy to your kit root (folder that contains magent\ and magent-kit.json).
setlocal
if not defined MAGENT_KIT_ROOT set "MAGENT_KIT_ROOT=%~dp0"
if not defined MAGENT_START_DIR set "MAGENT_START_DIR=%CD%"
if not exist "%MAGENT_KIT_ROOT%magent\run.bat" (
  echo [mAgent Kit] Expected: %MAGENT_KIT_ROOT%magent\run.bat
  echo Run once from the magent repo: powershell -ExecutionPolicy Bypass -File kit\setup-kit.ps1
  echo Or fix MAGENT_KIT_ROOT.
  exit /b 1
)
cd /d "%MAGENT_KIT_ROOT%magent"
call run.bat %*