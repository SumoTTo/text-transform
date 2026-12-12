@echo off
rem Launch TextTransform without a console window.
cd /d "%~dp0"
where pythonw.exe >nul 2>&1
if %errorlevel%==0 (
    start "" pythonw.exe "%~dp0app.py"
) else (
    start "" py.exe -3w "%~dp0app.py"
)
