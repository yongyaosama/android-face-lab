@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 换机器后先双击本脚本：检查 Python、ADB、APK 与模型文件状态。
call "%~dp0tools\run_python.cmd" tools\check_env.py
set "RC=%errorlevel%"
echo.
pause
exit /b %RC%
