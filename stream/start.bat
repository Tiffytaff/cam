@echo off
cd /d "%~dp0"
rem conhost.exe: classic console window, only this one can be hidden reliably
start "" conhost.exe "%~dp0.venv\Scripts\python.exe" cambridgestream.py --tray
