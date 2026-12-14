@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 驱动 HOME/旋转/强停重开并断言画面恢复；权限与模型失败两项需人工配合
call "%~dp0tools\run_python.cmd" tools\lifecycle_check.py
if errorlevel 1 pause
