@echo off
REM Script to configure Figma integration for mAgent

echo Setting up Figma integration...
echo.

REM Set the environment variable
setx MAGENT_FIGMA_ROOT "E:\work\oc-f-cli"

echo.
echo Figma configuration complete.
echo.
echo Please restart your terminal/command prompt to apply the environment variable.
echo.
echo Then:
echo 1. Make sure Figma Desktop is running with a design file open
echo 2. Run 'npm install' in E:\work\oc-f-cli
echo 3. You can then use mAgent's figma_* tools

pause