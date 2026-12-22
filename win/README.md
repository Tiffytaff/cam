# cambridge unter Windows

FTP-Version und Stream-Version in einem Programm. Jede Kamera bekommt in Blue Iris eine
RTSP-Adresse (`rtsp://<IP>:8554/<name>`), ohne Ereignis ein Schwarzbild.
Quelle je Kamera: `upload_type = "ftp"` (Clips vom FTP-Server) oder `"rtsp"`
(Livestream vom Home Hub bei Ereignis). Es sendet immer nur ein Clip je Kamera.

Das Programm selbst liegt in `..\cambridge`, hier nur das, was Windows braucht.

## Auf einen PC bringen

1. Python installieren.
2. `deploy.bat C:\Progs\cambridge` (Zielordner frei wählbar). Kopiert Programm und
   Windows-Dateien in einen Ordner. Ein erneuter Aufruf aktualisiert das Programm;
   `cambridge.toml`, `.venv`, `ffmpeg`, `mediamtx` und die Daten bleiben.
3. In den Zielordner legen: `ffmpeg\bin\ffmpeg.exe` (mit `ffprobe.exe`), `mediamtx\mediamtx.exe`
4. Im Zielordner `setup.bat` doppelklicken (legt `.venv` und `cambridge.toml` an).
5. `cambridge.toml` anpassen. Kennwörter stehen nicht darin, nur der Name der
   Umgebungsvariablen (`password_env`). Setzen: `setx REOLINK_CAM_PWD "..."`,
   danach ein neues Fenster öffnen oder neu anmelden.

Im Repository geht es auch ohne Kopieren: `setup.bat` und `start.bat` hier nehmen das
Programm aus `..\cambridge` und eine vorhandene `..\.venv`.

## Starten

`start.bat`: Symbol neben der Uhr (Klick = Konsole zeigen/verstecken, Rechtsklick = Log,
Ordner, Quit). Einstellungen und Daten liegen im Ordner von `start.bat`.

Mit Konsole: `.venv\Scripts\python.exe cambridge.py --terminal`. Parameter:
- `--terminal`: Konsole bleibt sichtbar, kein Symbol
- `--config <Datei>`: Einstellungen (Standard: `cambridge.toml` neben `cambridge.py`)
- `--data <Ordner>`: ftp_upload, Schwarzdateien, erzeugte MediaMTX-Config, Log; relative Pfade
  der Einstellungen gelten ab hier (Standard: Ordner von `cambridge.py`)

Die Einstellungen sind in `cambridge.example.toml` erklärt, Änderungen wirken nach einem Neustart.
