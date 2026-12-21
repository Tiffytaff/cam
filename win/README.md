# cambridge

FTP-Version und Stream-Version in einem Programm. Jede Kamera bekommt in Blue Iris eine
RTSP-Adresse (`rtsp://127.0.0.1:8554/<name>`), ohne Ereignis ein Schwarzbild.
Quellen je Kamera: `ftp = true` (Clips vom FTP-Server) und/oder `stream = true`
(Livestream vom Home Hub bei Ereignis). Es sendet immer nur ein Clip je Kamera.

## Einrichten

1. Python installieren.
2. In diesen Ordner legen (beides kommt nicht in Git): `ffmpeg\bin\ffmpeg.exe`, `mediamtx\mediamtx.exe`
3. `setup.bat` doppelklicken (legt `.venv` und `cambridge.toml` an).
4. `cambridge.toml` anpassen. Das Kennwort des Hubs steht nicht darin, nur der Name der
   Umgebungsvariablen (`password_env`). Setzen: `setx REOLINK_CAM_PWD "..."`,
   danach ein neues Fenster öffnen oder neu anmelden.

## Starten

`start.bat`: Symbol neben der Uhr (Klick = Konsole zeigen/verstecken, Rechtsklick = Log, Ordner, Quit).
Mit Konsole: `.venv\Scripts\python.exe cambridge.py --terminal`. Weitere Parameter: `--config <Datei>` (Standard `cambridge.toml` im Skriptordner) und `--data <Ordner>` (ftp_upload, Schwarzdateien, erzeugte MediaMTX-Config und Log; Standard: Skriptordner). Meldungen stehen im Log (`[global] log`).

Die Einstellungen sind in `cambridge.example.toml` erklärt, Änderungen wirken nach einem Neustart.
