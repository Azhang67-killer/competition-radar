@echo off
rem Rebuild the desktop shortcut (and re-copy the icon outside the project folder).
cd /d "%~dp0"
title Rebuild desktop shortcut
set "PYEXE="
where python >nul 2>nul
if not errorlevel 1 set "PYEXE=python"
if not defined PYEXE (
  where py >nul 2>nul
  if not errorlevel 1 set "PYEXE=py"
)
if not defined PYEXE goto nopython
%PYEXE% "make_shortcut.py"
goto end
:nopython
echo Python not found. Install it from https://www.python.org/downloads/
echo and tick "Add python.exe to PATH".
pause
:end
