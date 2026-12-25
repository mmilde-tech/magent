@echo off
rem Copyright (c) 2026 M.Milde <m.milde@gmail.com>
rem mAgent — local llama-server coding agent — See LICENSE.
if not defined MAGENT_START_DIR set "MAGENT_START_DIR=%CD%"
cd /d "%~dp0"
if not defined MAGENT_KIT_ROOT if exist "%~dp0..\magent-kit.json" set "MAGENT_KIT_ROOT=%~dp0.."
if not defined MAGENT_KIT_ROOT if exist "%~dp0magent-kit.json" set "MAGENT_KIT_ROOT=%~dp0"
chcp 65001 >nul 2>&1
set PYTHONUTF8=1
set PYTHONIOENCODING=utf-8
if not exist ".venv\Scripts\python.exe" (
  echo Creating virtual environment...
  python -m venv .venv
  call .venv\Scripts\pip install -r requirements.txt
  echo One-time: installing Playwright Chromium for built-in web smoke...
  call .venv\Scripts\python -m playwright install chromium
)
call .venv\Scripts\activate.bat
python -m magent %*
rem mAgent — Textual UI default; add --classic for Rich mode.
