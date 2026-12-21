@echo off
cd /d "%~dp0"
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
if not exist cambridge.toml copy cambridge.example.toml cambridge.toml
if not exist ffmpeg\bin\ffmpeg.exe echo MISSING: ffmpeg\bin\ffmpeg.exe - see README.md
if not exist mediamtx\mediamtx.exe echo MISSING: mediamtx\mediamtx.exe - see README.md
pause
