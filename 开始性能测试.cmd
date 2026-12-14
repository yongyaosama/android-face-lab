@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 解释器由 tools\run_python.cmd 自动查找：FACELAB_PYTHON -> py -3 -> PATH 上的 python3 / python
rem 需要指定时先执行： set FACELAB_PYTHON=D:\Python312\python.exe
call "%~dp0tools\run_python.cmd" tools\performance.py --interactive
if errorlevel 1 pause
