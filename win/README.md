# cambridge unter Windows

FTP-Version und Stream-Version in einem Programm. Jede Kamera bekommt in Blue Iris eine
RTSP-Adresse (`rtsp://<IP>:8554/<name>`), ohne Ereignis ein Schwarzbild.
Quelle je Kamera: `upload_type = "ftp"` (Clips vom FTP-Server) oder `"rtsp"`
(Livestream vom Home Hub bei Ereignis). Es sendet immer nur ein Clip je Kamera.

## Installieren

1. Python von python.org installieren (Haken bei „Add python.exe to PATH“).
2. `cambridge-win-<Version>.zip` herunterladen und entpacken, z. B. nach `C:\Progs`
   (ergibt `C:\Progs\cambridge`).
3. Im Ordner `setup.bat` doppelklicken. Es legt `.venv` an, lädt ffmpeg und MediaMTX
   herunter (feste Versionen, Prüfsumme wird kontrolliert) und legt `cambridge.toml` an.
   Ohne Internet: `ffmpeg\bin\ffmpeg.exe` (mit `ffprobe.exe`) und `mediamtx\mediamtx.exe`
   selbst hineinlegen, vorhandene Dateien werden nicht ersetzt.
4. `cambridge.toml` anpassen. Kennwörter stehen nicht darin, nur der Name der
   Umgebungsvariablen (`password_env`). Setzen: `setx REOLINK_CAM_PWD "..."`,
   danach ein neues Fenster öffnen oder neu anmelden.

## Aktualisieren

cambridge beenden (Symbol neben der Uhr, Quit), das neue Zip in denselben Ordner entpacken
und Dateien ersetzen lassen, dann `setup.bat`. `cambridge.toml`, `.venv`, `ffmpeg`,
`mediamtx` und die Daten bleiben, sie sind nicht im Zip.

## Starten

`start.bat`: Symbol neben der Uhr (Klick = Konsole zeigen/verstecken, Rechtsklick = Log,
Ordner, Quit). Einstellungen und Daten liegen im Ordner von `start.bat`.

Mit Konsole: `.venv\Scripts\python.exe cambridge.py --terminal`. Parameter:
- `--terminal`: Konsole bleibt sichtbar, kein Symbol
- `--config <Datei>`: Einstellungen (Standard: `cambridge.toml` neben `cambridge.py`)
- `--data <Ordner>`: ftp_upload, Schwarzdateien, erzeugte MediaMTX-Config, Log; relative Pfade
  der Einstellungen gelten ab hier (Standard: Ordner von `cambridge.py`)

Die Einstellungen sind in `cambridge.example.toml` erklärt, Änderungen wirken nach einem Neustart.

## Im Repository

Das Programm liegt in `..\cambridge`, hier nur das, was Windows braucht. `setup.bat` und
`start.bat` laufen auch hier: sie nehmen das Programm aus `..\cambridge` und eine
vorhandene `..\.venv`.

Release: auf `main` einen Tag setzen und pushen, z. B. `git tag v1.0` und
`git push origin v1.0`. GitHub baut dann mit `make-zip.ps1` das Zip
`cambridge-win-1.0.zip` und legt damit ein Release an
(`.github/workflows/release.yml`). Es enthält `cambridge.py`, `tray.py`,
`cambridge.example.toml`, `start.bat`, `setup.bat`, `get_tools.py`, `requirements.txt`
und diese README. Das Zip gehört nicht ins Repository.

Zip lokal bauen: `powershell -ExecutionPolicy Bypass -File win\make-zip.ps1` ergibt
`dist\cambridge-win-<Version>.zip`. Version: Tag `v*` auf dem Commit, sonst die
Commit-Kennung, oder `-Version 1.0`. Nicht committete Änderungen meldet das Skript.
