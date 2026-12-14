@echo off
chcp 65001 >nul
cd /d "%~dp0"
rem 真人 / 打印照片 / 屏幕照片 / 屏幕视频 四类场景采集，每类默认 3 次、每次 10 秒
call "%~dp0tools\run_python.cmd" tools\attack_test.py --trials 3 --seconds 10
if errorlevel 1 pause
