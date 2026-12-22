# cambridge on Windows

FTP version and stream version in one program. Each camera gets an RTSP address in Blue Iris
(`rtsp://<IP>:8554/<name>`), a black picture when there is no event.
Source per camera: `upload_type = "ftp"` (clips from the FTP server) or `"rtsp"`
(live stream from the Home Hub on an event). Only one clip per camera is sent at a time.

## Installation

1. Install Python from python.org (tick "Add python.exe to PATH").
2. Download `cambridge-win-<version>.zip` and unpack it, e.g. to `C:\Progs`
   (gives `C:\Progs\cambridge`).
3. Double-click `setup.bat` in the folder. It creates `.venv`, downloads ffmpeg and
   MediaMTX (fixed versions, checksum verified) and creates `cambridge.toml`.
   Without internet: put `ffmpeg\bin\ffmpeg.exe` (with `ffprobe.exe`) and
   `mediamtx\mediamtx.exe` there yourself; existing files are not replaced.
4. Adjust `cambridge.toml`. Passwords are not in it, only the name of the environment
   variable (`password_env`). Set it with `setx REOLINK_CAM_PWD "..."`, then open a new
   window or sign in again.

## Update

Quit cambridge (icon next to the clock, Quit), unpack the new zip into the same folder and
let it replace the files, then run `setup.bat`. `cambridge.toml`, `.venv`, `ffmpeg`,
`mediamtx` and the data stay; they are not in the zip.

## Starting

`start.bat`: icon next to the clock (click = show/hide console, right-click = log, folder,
Quit). Settings and data are in the folder of `start.bat`.

With a console: `.venv\Scripts\python.exe cambridge.py --terminal`. Parameters:
- `--terminal`: the console stays visible, no icon
- `--config <file>`: settings (default: `cambridge.toml` next to `cambridge.py`)
- `--data <folder>`: ftp_upload, black files, generated MediaMTX config, log; relative paths
  in the settings count from here (default: folder of `cambridge.py`)

The settings are explained in `cambridge.example.toml`; changes take effect after a restart.

## In the repository

The program is in `..\cambridge`, here is only what Windows needs. `setup.bat` and
`start.bat` also work here: they take the program from `..\cambridge` and an existing
`..\.venv`.

The zip for users is built at a release, see "Release" in the README of the root folder.
