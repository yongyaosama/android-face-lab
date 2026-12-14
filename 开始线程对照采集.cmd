@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 单/双进程 × 1/2/4 线程的进程与线程 CPU、UI 卡顿；每配置 3 次 × 30 秒
call "%~dp0tools\run_python.cmd" tools\cpu_jank.py --trials 3 --seconds 30
if errorlevel 1 pause
