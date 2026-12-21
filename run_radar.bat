@echo off
chcp 65001 >nul
cd /d "%~dp0"
python radar.py >> run.log 2>&1
