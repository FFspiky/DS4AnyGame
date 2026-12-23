@echo off
cd /d "%~dp0"
if exist "%~dp0dist\DS4AnyGame\DS4AnyGame.exe" (
    start "" "%~dp0dist\DS4AnyGame\DS4AnyGame.exe"
) else (
    start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0launch.py"
)
