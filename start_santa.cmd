@echo off
setlocal EnableExtensions DisableDelayedExpansion
cd /d "%~dp0" || exit /b 1
set PYTHONUTF8=1
set "CHECK_ONLY="
:args
if "%~1"=="" goto check
if /i "%~1"=="--check" set "CHECK_ONLY=1"
shift /1
goto args

:check
if not exist "santa_chat.py" (
    echo Missing santa_chat.py. Restore the complete project folder from GitHub.
    goto failed
)
if not exist ".venv\Scripts\pythonw.exe" (
    echo Missing .venv\Scripts\pythonw.exe. Set up Python 3.11 as shown in README.md.
    echo   python -m venv .venv
    echo   .venv\Scripts\python.exe -m pip install -r requirements.txt
    goto failed
)
if defined CHECK_ONLY (
    echo OK: found pythonw.exe and santa_chat.py. No application started.
    exit /b 0
)
rem Forward the original arguments, including --no-chatter and --pc-speaker.
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0santa_chat.py" %*
if not errorlevel 1 exit /b 0
echo Could not start Santa. Check your Python environment in README.md.

:failed
if not defined CHECK_ONLY pause
exit /b 1
