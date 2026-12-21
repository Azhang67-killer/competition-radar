@echo off
rem ============================================================
rem  Double-click this file to open the radar window.
rem  This file is intentionally ASCII-only with CRLF line endings:
rem  cmd.exe misparses LF-only .bat files and garbles non-ASCII bytes.
rem ============================================================
cd /d "%~dp0"
title Radar

set "PYEXE="

where python >nul 2>nul
if not errorlevel 1 (
  python -c "import sys" >nul 2>nul
  if not errorlevel 1 set "PYEXE=python"
)

if not defined PYEXE (
  where py >nul 2>nul
  if not errorlevel 1 (
    py -c "import sys" >nul 2>nul
    if not errorlevel 1 set "PYEXE=py"
  )
)

if not defined PYEXE goto nopython

%PYEXE% "radar_ui.py"
if errorlevel 1 goto failed
goto end

:failed
cls
echo.
echo ============================================================
echo   The launcher could not start.
echo.
echo   Please take a screenshot of this window and send it over.
echo   Fallback that always works: type  python menu.py  here.
echo ============================================================
echo.
pause
goto end

:nopython
cls
echo.
echo ============================================================
echo   Python was not found on this computer.
echo.
echo   1. Open   https://www.python.org/downloads/
echo   2. Click the big yellow "Download Python" button
echo   3. Run the installer, and on the FIRST screen tick
echo         [x] Add python.exe to PATH
echo   4. Close this window, then double-click this file again
echo.
echo   You only install Python once.
echo ============================================================
echo.
start "" https://www.python.org/downloads/
pause
goto end

:end
