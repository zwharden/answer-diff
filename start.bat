@echo off
chcp 65001 >nul
cd /d "%~dp0"
where py >nul 2>nul
if %errorlevel%==0 (
  py "%~dp0answer_diff.py"
) else (
  python "%~dp0answer_diff.py"
)
pause
