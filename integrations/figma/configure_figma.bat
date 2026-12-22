@echo off
REM Configure the optional Figma Desktop integration for mAgent.
REM Usage: configure_figma.bat "C:\path\to\opencode-figma"

if "%~1"=="" (
  echo Usage: configure_figma.bat "C:\path\to\opencode-figma"
  echo.
  echo Pass the folder of your opencode-figma clone:
  echo https://github.com/mmilde-tech/opencode-figma
  exit /b 1
)

if not exist "%~1\" (
  echo Folder not found: %~1
  exit /b 1
)

echo Setting MAGENT_FIGMA_ROOT to %~1
setx MAGENT_FIGMA_ROOT "%~1"

echo.
echo Figma configuration complete.
echo Restart your terminal to apply the environment variable.
echo.
echo Then:
echo 1. Make sure Figma Desktop is running with a design file open
echo 2. Run 'npm install' in %~1
echo 3. You can then use mAgent's figma_* tools
