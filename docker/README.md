# cambridge in Docker

Ein Container: das Programm, ffmpeg (aus Debian) und MediaMTX (aus dem offiziellen Image
`bluenviron/mediamtx`). cambridge startet MediaMTX selbst und schreibt vorher dessen Config
und die Schwarzbilder. Ohne Symbol neben der Uhr, alle Meldungen in `docker compose logs`.

| Im Container | Inhalt |
|---|---|
| `/config/cambridge.toml` | Einstellungen, vom System eingebunden (nur lesen): hier `docker/config/` |
| `/data` | Volume `cambridge-data`: `ftp_upload`, `black_*.mp4`, `mediamtx.generated.yml`, Log |

## Einrichten

Im Ordner `docker/` des Repositorys:

1. Einstellungen anlegen:
   `mkdir config && cp ../cambridge/cambridge.example.toml config/cambridge.toml`
2. In `config/cambridge.toml` für Docker ändern:
   ```toml
   ffmpeg = "ffmpeg"              # aus dem Image
   mediamtx_exe = "mediamtx"      # aus dem Image
   rtsp_listen = "0.0.0.0"        # sonst ist der Port von außen nicht erreichbar
   ```
   und unter `[ftp]` die IP des Docker-Hosts, die die Kameras erreichen:
   `masquerade_address = "192.168.178.10"`. Sonst nennt der FTP-Server im passiven Modus
   die interne Docker-Adresse und die Uploads hängen.
3. Kennwörter in `docker/.env` (nicht in Git), Namen wie in `password_env`:
   ```
   REOLINK_CAM_PWD=...
   ```
   Für einen FTP-Login (`[ftp] user`) die Variable zusätzlich in `docker-compose.yml`
   unter `environment` freischalten.
4. Starten: `docker compose up -d --build`, Meldungen: `docker compose logs -f`

In Blue Iris: `rtsp://<Docker-Host>:8554/<name>`. In Hub/Kamera als FTP-Ziel:
`<Docker-Host>`, Port 2121. Die Zeile „address for Blue Iris on another PC" im Log zeigt
die IP im Container, nicht die des Hosts.

## Betrieb

- Einstellungen ändern: Datei bearbeiten, dann `docker compose restart`
- Update: Repository aktualisieren, dann `docker compose up -d --build`
- Stoppen: `docker compose down`. cambridge meldet sich dabei sauber vom Hub ab (SIGTERM).
- Daten ansehen: `docker compose exec cambridge ls -l /data`

## Netzwerk

Standard ist die Port-Zuordnung (8554, 2121, 50000-50010). Unter Linux geht auch das
Host-Netz: in `docker-compose.yml` `network_mode: host` einschalten und `ports` entfernen;
dann braucht es kein `masquerade_address`. Mit Docker Desktop (Windows, Mac) ab Version 4.34
als Option (Settings → Resources → Network → „Enable host networking“, Anmeldung bei Docker
nötig), ungetestet; der Verkehr läuft dort weiter über Docker Desktop, `masquerade_address`
ist vermutlich trotzdem nötig.
Wer andere Ports will, ändert sie in der Toml und in `ports` gleich.
