@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 解释器由 tools\run_python.cmd 自动查找：FACELAB_PYTHON -> py -3 -> PATH 上的 python3 / python
call "%~dp0tools\run_python.cmd" tools\performance.py --interactive --reverse
if errorlevel 1 pause
