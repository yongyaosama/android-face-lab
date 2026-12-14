@echo off
rem ===========================================================================
rem  run_python.cmd -- 查找可用的 Python 3 并带着参数运行它
rem  用法： call "%~dp0tools\run_python.cmd" -X utf8 tools\performance.py --interactive
rem  覆盖： set FACELAB_PYTHON=D:\Python312\python.exe
rem  查找顺序：FACELAB_PYTHON -> Windows py 启动器 -> PATH 上的 python3.exe / python.exe
rem  每个候选都会真实执行一次探测，因此 Windows 应用商店的 python.exe 占位程序会被跳过。
rem  退出码：传递 Python 的退出码；找不到解释器时为 9009。
rem ===========================================================================
setlocal EnableExtensions
set "PROBE=import sys;sys.exit(0 if sys.version_info[0]==3 and sys.version_info[1]>=9 else 1)"
set "PY="
set "PY_PRE="

rem ---- 1) 用户显式指定的解释器 ---------------------------------------------
if defined FACELAB_PYTHON (
  if exist "%FACELAB_PYTHON%" (
    "%FACELAB_PYTHON%" -c "%PROBE%" >nul 2>nul
    if not errorlevel 1 set "PY=%FACELAB_PYTHON%"
  )
)

rem ---- 2) Windows 的 py 启动器（取最新的 Python 3） ------------------------
if not defined PY (
  py -3 -c "%PROBE%" >nul 2>nul
  if not errorlevel 1 (
    set "PY=py"
    set "PY_PRE=-3"
  )
)

rem ---- 3) PATH 上的 python3.exe / python.exe，逐个验证 ----------------------
if not defined PY (
  for /f "delims=" %%P in ('where python3.exe 2^>nul') do (
    if not defined PY (
      "%%P" -c "%PROBE%" >nul 2>nul
      if not errorlevel 1 set "PY=%%P"
    )
  )
)
if not defined PY (
  for /f "delims=" %%P in ('where python.exe 2^>nul') do (
    if not defined PY (
      "%%P" -c "%PROBE%" >nul 2>nul
      if not errorlevel 1 set "PY=%%P"
    )
  )
)

if not defined PY (
  echo.
  echo [FaceLab] 没有找到可用的 Python 3.9 或更高版本。
  echo.
  echo   任选一种方式即可：
  echo     1. 安装 Python 3.9+，安装时勾选 "Add python.exe to PATH"
  echo     2. 先执行  set FACELAB_PYTHON=D:\Python312\python.exe
  echo        然后在同一窗口运行本脚本，或直接双击工程的 .cmd
  echo   注意：Windows 自带的 WindowsApps\python3.exe 是应用商店占位程序，不能使用。
  echo.
  exit /b 9009
)

rem 不在工程目录留下 __pycache__
set "PYTHONDONTWRITEBYTECODE=1"
"%PY%" %PY_PRE% -X utf8 %*
exit /b %errorlevel%
