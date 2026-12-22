@echo off
rem Copy cambridge to a target folder, e.g.:  deploy.bat C:\Progs\cambridge
rem The program files are overwritten. cambridge.toml, .venv, ffmpeg, mediamtx and the
rem data (ftp_upload, black files, log) in the target folder are left as they are.
if "%~1"=="" (
    echo usage: deploy.bat TARGETFOLDER
    exit /b 1
)
set "TARGET=%~f1"
if not exist "%TARGET%" mkdir "%TARGET%" || exit /b 1
for %%F in (cambridge.py tray.py cambridge.example.toml) do (
    copy /y "%~dp0..\cambridge\%%F" "%TARGET%\" >nul || goto failed
)
for %%F in (start.bat setup.bat requirements.txt README.md) do (
    copy /y "%~dp0%%F" "%TARGET%\" >nul || goto failed
)
echo copied to %TARGET%
if not exist "%TARGET%\.venv" echo next: run setup.bat in %TARGET%
exit /b 0
:failed
echo copy failed
exit /b 1
