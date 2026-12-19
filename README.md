# cam_bridge

Stellt eine Akku-Kamera (Reolink Argus MagiCam am Home Hub) als normale RTSP-Kamera für Blue Iris dar.

```
Hub --FTP--> cam_bridge.py --ffmpeg -c copy--> MediaMTX --RTSP--> Blue Iris / VLC
                                               (schwarz, solange nichts gesendet wird)
```

Die Clips werden nicht neu codiert, außer bei Kameras mit `transcode = true` (Klingel: H.265 → H.264, weil Blue Iris das H.265 nicht anzeigte). Ton wird mitgesendet (AAC 16 kHz Mono), das Schwarzbild hat eine stille Tonspur. Abschalten mit `[stream] audio = false`.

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

## Schwarzbild

`[stream] black_noise` legt schwaches, wechselndes Rauschen über das Schwarzbild (`0` = reines Schwarz). Zum Prüfen, ob Blue Iris ein völlig unbewegtes Bild als Signalausfall wertet.

## Logdatei

Alle Meldungen (Skript, FTP, MediaMTX, ffmpeg) stehen auf dem Bildschirm und in `cam_bridge.log` (höchstens 5 Dateien zu je 5 MB). Die Meldungen eines MediaMTX, das schon vorher lief, fehlen.

## Symbol neben der Uhr

`start.bat` startet die Bridge mit versteckter Konsole und einem Symbol im Infobereich. Ein Klick zeigt oder versteckt die Konsole, das Menü bietet „Open log file“, „Open folder“ und „Quit“. Das X der Konsole ist abgeschaltet.

Autostart: `Win+R`, `shell:startup`, dort eine Verknüpfung zu `start.bat` ablegen.

Zur Fehlersuche ohne Symbol: `.venv\Scripts\python.exe cam_bridge.py`

## Aufräumen

Beim Start und danach einmal am Tag werden Dateien in `upload_dir` gelöscht, die älter als `[cleanup] keep_days` (14) Tage sind, ohne Papierkorb. `0` schaltet das ab.

## Hub einrichten

FTP für die Kamera in der Reolink-App bzw. im Reolink Client: Server = IP des PCs, Port `2121`, anonym, Dateityp Video, Zeitplan Bewegung. Anonyme Anmeldung funktioniert mit Hub und Klingel.

Firewall (PowerShell als Administrator, `HUB-IP` ersetzen):

```powershell
New-NetFirewallRule -DisplayName "cam_bridge FTP" -Direction Inbound -Protocol TCP -LocalPort 2121,50000-50010 -RemoteAddress HUB-IP -Profile Private -Action Allow
```

## Noch offen

- Test mit Blue Iris.
