# Magic2-Bridge (Variante A, FTP)

Stellt die Reolink Argus MagiCam (am Home Hub) für Blue Iris als Dauer-RTSP-Kamera dar.
Blue Iris greift **nie** auf Hub/Kamera zu, nur auf `rtsp://127.0.0.1:8554/magic2`.

```
Hub --FTP--> magic2_bridge.py --Rohbilder--> 1 ffmpeg (Encoder) --RTSP--> MediaMTX --> Blue Iris
              (Schwarz im Leerlauf, Clip-Bilder bei Upload)
```

## Einrichtung

1. Python ≥ 3.11 (getestet mit 3.15), dann `pip install -r requirements.txt`.
2. **ffmpeg** (inkl. ffprobe) installieren, in `PATH` oder in `config.toml` unter `[tools]` eintragen.
3. **MediaMTX** laden, nach `mediamtx\` entpacken und aus dem Hauptordner mit unserer Konfiguration starten (separates Fenster/Dienst): `.\mediamtx\mediamtx.exe .\mediamtx.yml`. Das Skript startet es nicht, warnt aber beim Start, wenn der Port nicht erreichbar ist.
4. `config.example.toml` → `config.toml` kopieren; Passwort besser per `setx MAGIC2_FTP_PASSWORD "..."` setzen. Auflösung/FPS an die Magic 2 anpassen.
5. **Firewall** (Admin-PowerShell), FTP-Port und Passiv-Ports für das LAN:
   ```powershell
   New-NetFirewallRule -DisplayName "Magic2 FTP" -Direction Inbound -Protocol TCP -LocalPort 2121,50000-50010 -Action Allow -Profile Private
   ```
6. Start: `python magic2_bridge.py` (Beenden mit Strg+C).

## FTP am Home Hub einrichten

Am Hub in der **Reolink-App/Reolink Client** (Hub → Geräteeinstellungen → Kamera „Magic 2“ → Aufnahme/Überwachung → FTP; Menünamen variieren je nach Firmware):

| Feld | Wert |
|---|---|
| Server | LAN-IP des Windows-PCs (feste IP/DHCP-Reservierung!) |
| Port | `2121` (wie `[ftp] port`) |
| Benutzer / Passwort | wie in `config.toml` |
| Remote-Verzeichnis | leer oder `magic2` (Unterordner unter `upload_dir`) |
| Dateityp | **Video** (kein Bild; JPGs würden ohnehin ignoriert) |
| Zeitplan | nur **Bewegung** (Ereignis), Kamera Magic 2 |
| Nachlaufzeit | kurz halten (ca. 5–10 s); Akku-Kameras laden ohnehin nur alle 5 Min. |
| Stream-Typ | Sub-Stream spart Dekodierzeit und Platz; Main für beste Qualität |

Mit dem Test-Button am Hub prüfen, ob die Verbindung steht (im Log erscheint `EMPFANGEN ...`).

## Dateischema (noch offen – bewusst nicht geraten)

Das Skript loggt jeden Upload mit relativem Pfad und akzeptiert zunächst **alle** Videos
(`camera_regex = ""`). So geht's:

1. Eine Bewegung an der Magic 2 und eine an einer anderen Hub-Kamera auslösen.
2. Aus `magic2.log` bzw. aus `ftp_upload/` Pfade/Dateinamen ansehen und mir schicken.
3. Daraus setze ich `camera_regex` (Unterordner oder Namensteil/Kanalnummer) fest.

Bis dahin würden Clips anderer Kameras ebenfalls eingespeist – bis dahin nur die Magic 2 am Hub auf FTP stellen.

## Verhalten

- Clips werden auf `width x height @ fps` normalisiert (Letterbox), Wiedergabe in Echtzeit, ohne Ton.
- Neue Clips während der Wiedergabe → Warteschlange (`max_queue`), danach werden weitere verworfen. Zwischen Clips `gap_seconds` Schwarz.
- Nach Wiedergabe: `archive` (Unterordnerstruktur bleibt) oder `delete`. Defekte Clips → `archive/_failed`.
- Alte Dateien in Archiv **und** Upload-Ordner (z. B. Bilder, andere Kameras) werden nach `cleanup_days` gelöscht.
- Encoder-Absturz → automatischer Neustart (Stream bricht kurz ab, Blue Iris verbindet neu). Encoder-Meldungen: `ffmpeg.log`.
- Log: `magic2.log` (Uhrzeit, Dateiname, Dauer, Fehler).
- Variante B (reolink-aio) später unter derselben RTSP-Adresse, **nie gleichzeitig** mit A (nur einer darf publizieren).

## Test-Ablauf

1. MediaMTX starten: `.\mediamtx\mediamtx.exe .\mediamtx.yml`.
2. `python magic2_bridge.py --test C:\pfad\beispiel.mp4` (ohne Pfad: erste Videodatei in `upload_dir`). Nach 8 s Schwarz läuft der Clip, danach wieder Schwarz; die Datei bleibt unberührt.
3. In **VLC**: Medium → Netzwerkstream → `rtsp://127.0.0.1:8554/magic2`. Erwartet: Schwarz → Clip → Schwarz.
4. **Blue Iris**: Kamera hinzufügen → Adresse `rtsp://127.0.0.1:8554/magic2`, Port 8554, Protokoll RTSP/TCP, Auflösung/FPS wie in der Config; Bewegungserkennung aktivieren (Wechsel Schwarz→Clip löst aus). Erneut `--test` starten und die Aufnahme prüfen.
5. Echttest: Bewegung vor der Kamera → nach dem FTP-Upload (bis ~5 Min Verzögerung) erscheint der Clip im Stream.
