@echo off
chcp 65001 >nul
cd /d "%~dp0"
"C:\Users\29639\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe" -X utf8 tools\system_experiments.py --backpressure
if errorlevel 1 pause
