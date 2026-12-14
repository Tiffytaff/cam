# cam_bridge

Stellt eine Akku-Kamera (Reolink Argus MagiCam am Home Hub) als normale RTSP-Kamera für Blue Iris dar.

```
Hub --FTP--> cam_bridge.py --ffmpeg -c copy--> MediaMTX --RTSP--> Blue Iris / VLC
                                               (schwarz, solange nichts gesendet wird)
```

Die Clips werden nicht neu codiert. Ton wird weggelassen.

## Einrichtung

1. Python ≥ 3.11, im Projektordner:
   ```powershell
   python -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
2. **ffmpeg** nach `ffmpeg\` entpacken (`ffmpeg\bin\ffmpeg.exe`).
3. **MediaMTX** (ab 1.16.0) nach `mediamtx\` entpacken. Unsere Konfiguration ist [mediamtx.yml](mediamtx.yml) im Projektordner.

## Start

Das Skript erzeugt die Schwarz-Dateien und startet MediaMTX, falls es noch nicht läuft. `Strg+C` beendet beides (ein vorher selbst gestartetes MediaMTX bleibt an):

```powershell
.\.venv\Scripts\python.exe cam_bridge.py
```

Ansehen: `rtsp://127.0.0.1:8554/magic1`, `.../magic2`, `.../klingel`

Test ohne Geräte (zweites Terminal): eine Aufnahme hochladen, deren Name wie beim Gerät beginnt:
`curl.exe -T "Magic 2_01_Hub_....mp4" ftp://127.0.0.1:2121/`

## Kameras

Alle Kameras laden auf denselben FTP-Server. [cam_bridge.toml](cam_bridge.toml) ordnet sie über den Anfang des Dateinamens zu (`match`) und enthält je Kamera Stream, Clip-Werte und Schwarz-Datei.

Neue Kamera: Abschnitt `[[camera]]` in `cam_bridge.toml` und Pfad in `mediamtx.yml` ergänzen, dann das Skript neu starten.

## Hub einrichten

FTP für die Kamera in der Reolink-App bzw. im Reolink Client: Server = IP des PCs, Port `2121`, anonym, Dateityp Video, Zeitplan Bewegung. Anonyme Anmeldung funktioniert mit Hub und Klingel.

Firewall (PowerShell als Administrator, `HUB-IP` ersetzen):

```powershell
New-NetFirewallRule -DisplayName "cam_bridge FTP" -Direction Inbound -Protocol TCP -LocalPort 2121,50000-50010 -RemoteAddress HUB-IP -Profile Private -Action Allow
```

## Noch offen

- Archivieren und Aufräumen: hochgeladene Dateien bleiben liegen.
- Test mit Blue Iris.
