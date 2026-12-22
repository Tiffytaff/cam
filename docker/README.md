# cambridge in Docker

Ein Container: das Programm, ffmpeg (aus Debian) und MediaMTX (aus dem offiziellen Image
`bluenviron/mediamtx`). cambridge startet MediaMTX selbst und schreibt vorher dessen Config
und die Schwarzbilder. Ohne Symbol neben der Uhr, alle Meldungen in `docker compose logs`.
Das fertige Image liegt auf `ghcr.io/tiffytaff/cambridge` (für PCs und arm64, z. B.
Raspberry Pi oder NAS).

| Im Container | Inhalt |
|---|---|
| `/config/cambridge.toml` | Einstellungen, vom System eingebunden (nur lesen): der Ordner `config/` |
| `/data` | Volume `cambridge-data`: `ftp_upload`, `black_*.mp4`, `mediamtx.generated.yml`, Log |

## Einrichten

1. `cambridge-docker-<Version>.zip` unter Releases herunterladen und entpacken. Darin:
   `docker-compose.yml`, `.env.example`, `cambridge.example.toml` und diese Anleitung.
2. Einstellungen anlegen:
   `mkdir config && cp cambridge.example.toml config/cambridge.toml`
3. In `config/cambridge.toml` für Docker ändern:
   ```toml
   ffmpeg = "ffmpeg"              # aus dem Image
   mediamtx_exe = "mediamtx"      # aus dem Image
   rtsp_listen = "0.0.0.0"        # sonst ist der Port von außen nicht erreichbar
   ```
4. Umgebung anlegen: `cp .env.example .env` und eintragen:
   - `CAMBRIDGE_HOST_ADDRESS`: die IP des Docker-Hosts, die die Kameras erreichen. Kameras
     laden im passiven FTP-Modus (PASV) hoch, dabei nennt der Server diese Adresse für die
     Daten; ohne sie wäre es die interne Docker-Adresse und die Uploads hängen.
   - die Kennwörter, je Name aus `password_env` eine Zeile (z. B. `REOLINK_CAM_PWD=...`).
     Ein neuer Name muss auch in `docker-compose.yml` unter `environment` stehen.

   Umgebungsvariablen des Systems haben Vorrang vor `.env`: ist `REOLINK_CAM_PWD` dort
   schon gesetzt (Windows: `setx`), kann die Zeile in `.env` leer bleiben.
5. Starten: `docker compose up -d`, Meldungen: `docker compose logs -f`

In Blue Iris: `rtsp://<Docker-Host>:8554/<name>`. In Hub/Kamera als FTP-Ziel:
`<Docker-Host>`, Port 2121. Die Zeile „address for Blue Iris on another PC" im Log nennt
`CAMBRIDGE_HOST_ADDRESS`.

## Betrieb

- Einstellungen ändern: Datei bearbeiten, dann `docker compose restart`
  (nach Änderungen an `.env`: `docker compose up -d`)
- Update: das neue Zip in denselben Ordner entpacken (es nennt die neue Version in
  `docker-compose.yml`; `config/` und `.env` bleiben), dann `docker compose pull` und
  `docker compose up -d`
- Stoppen: `docker compose down`. cambridge meldet sich dabei sauber vom Hub ab (SIGTERM).
- Daten ansehen: `docker compose exec cambridge ls -l /data`

## Netzwerk

Standard ist die Port-Zuordnung (8554, 2121, 50000-50010). Unter Linux geht auch das
Host-Netz: in `docker-compose.yml` `network_mode: host` einschalten und `ports` entfernen.
`CAMBRIDGE_HOST_ADDRESS` schadet dann nicht (es ist dieselbe Adresse). Mit Docker Desktop
(Windows, Mac) ab Version 4.34 als Option (Settings → Resources → Network → „Enable host
networking“, Anmeldung bei Docker nötig), ungetestet.
Wer andere Ports will, ändert sie in der Toml und in `ports` gleich.

## Im Repository

Im Ordner `docker/` liest Compose zusätzlich `docker-compose.override.yml` (nicht im Zip):
damit baut `docker compose up -d --build` das Image aus dem lokalen Code. Einstellungen und
`.env` liegen dann in `docker/config/` und `docker/.env` (nicht in Git).
Das Image auf ghcr.io und die Zips entstehen beim Release, siehe „Release“ in der
[README der Wurzel](../README.md).
