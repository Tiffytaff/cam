@echo off
cd /d "%~dp0"
rem Python environment: .venv here (target PC), or an existing ..\.venv (development).
set "VENV=%~dp0.venv"
if not exist "%VENV%" if exist "%~dp0..\.venv" set "VENV=%~dp0..\.venv"
if not exist "%VENV%" python -m venv "%VENV%"
"%VENV%\Scripts\python.exe" -m pip install -r requirements.txt
rem Settings: from the example next to this file (target PC) or in ..\cambridge (repository).
set "EXAMPLE=cambridge.example.toml"
if not exist "%EXAMPLE%" set "EXAMPLE=..\cambridge\cambridge.example.toml"
if not exist cambridge.toml copy "%EXAMPLE%" cambridge.toml
if not exist ffmpeg\bin\ffmpeg.exe echo MISSING: ffmpeg\bin\ffmpeg.exe - see README.md
if not exist mediamtx\mediamtx.exe echo MISSING: mediamtx\mediamtx.exe - see README.md
pause
