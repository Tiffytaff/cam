# cam

**cambridge** lässt Reolink-Akkukameras (Argus MagiCam am Home Hub, Türklingel) in Blue Iris
wie normale RTSP-Kameras aussehen. Ohne Ereignis zeigt MediaMTX ein Schwarzbild; bei einem
Ereignis wird ein Clip eingespielt: per FTP von der Kamera hochgeladen oder als Livestream
vom Hub geholt. Blue Iris greift nie selbst auf Hub oder Kamera zu, die Akkus werden geschont.

## Installieren

- Windows: [win/README.md](win/README.md)
- Docker: [docker/README.md](docker/README.md)

## Ordner

| Ordner | Inhalt |
|---|---|
| `cambridge/` | Das Programm, einmal für alle Umgebungen: `cambridge.py`, `tray.py` (Symbol neben der Uhr, nur Windows), `cambridge.example.toml` (alle Einstellungen erklärt), `tests/` |
| `win/` | Windows: `setup.bat`, `start.bat`, `get_tools.py`. Anleitung in [win/README.md](win/README.md) |
| `docker/` | Docker: `Dockerfile`, `docker-compose.yml`, `docker-compose.override.yml` (lokal bauen). Anleitung in [docker/README.md](docker/README.md) |
| `sampleclips/` | Beispielclips zum Testen, nicht in Git |

Die frühere reine FTP-Version (`cam_bridge`) ist mit dem Git-Tag `ftp-version` abrufbar:
`git checkout ftp-version -- ftp`

## Aufruf

```
cambridge.py [--terminal] [--config DATEI] [--data ORDNER]
```

- `--terminal`: Konsole statt Symbol neben der Uhr (außerhalb von Windows immer)
- `--config`: Einstellungen, Standard `cambridge.toml` neben `cambridge.py`
- `--data`: Ordner für alles Geschriebene (Uploads, Schwarzbilder, MediaMTX-Config, Log);
  relative Pfade der Einstellungen gelten ab hier. Standard: Ordner von `cambridge.py`

Kennwörter stehen nie in den Einstellungen, nur der Name einer Umgebungsvariablen (`password_env`).

## Release

Auf GitHub unter Releases → „Draft a new release“ einen neuen Tag wie `v1.0` auf `main`
anlegen und veröffentlichen, oder `git tag v1.0` und `git push origin v1.0`. Dann baut
GitHub (`.github/workflows/release.yml`):

- das Docker-Image `ghcr.io/tiffytaff/cambridge:1.0` und `:latest` (amd64 und arm64)
- `cambridge-win-1.0.zip` und `cambridge-docker-1.0.zip` mit `make-zip.ps1` und hängt sie
  ans Release. Das Docker-Zip nennt in `docker-compose.yml` genau dieses Image.

Neue Images auf ghcr.io sind anfangs privat: einmal unter Packages → cambridge → Package
settings auf öffentlich stellen.

Zips lokal bauen: `powershell -ExecutionPolicy Bypass -File make-zip.ps1` ergibt beide
in `dist\`. Version: Tag `v*` auf dem Commit, sonst die Commit-Kennung, oder `-Version 1.0`.
Nicht committete Änderungen meldet das Skript.

## Tests

```
.venv\Scripts\python.exe -m unittest discover -s cambridge\tests -v
```

`test_config.py` braucht nichts außer Python (unter 1 s). `test_bridge.py` startet echtes
ffmpeg und MediaMTX (etwa 20 s): einen FTP-Upload mit Login und einen Stream-Clip mit
nachgebautem Hub. ffmpeg und MediaMTX werden in `win\ffmpeg`, `win\mediamtx` oder im
Suchpfad gesucht, oder über `CAMBRIDGE_FFMPEG` und `CAMBRIDGE_MEDIAMTX` angegeben; fehlen
sie, wird `test_bridge.py` übersprungen. Die Tests benutzen die Ports 8591, 2191, 8599 und
50120-50130.
