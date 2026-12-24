# cambridge in Docker

One container: the program, ffmpeg (from Debian) and MediaMTX (from the official image
`bluenviron/mediamtx`). cambridge starts MediaMTX itself and writes its config and the black
pictures beforehand. No icon next to the clock, all messages in `docker compose logs`.
The image is built on your own system, so arm64 works too (Raspberry Pi, NAS).

| In the container | Contents |
|---|---|
| `/config/cambridge.toml` | settings, mounted from the system (read only): the folder `config/` |
| `/data` | volume `cambridge-data`: `ftp_upload`, `black_*.mp4`, `mediamtx.generated.yml`, log |

## Setup

1. Download `cambridge-docker-<version>.zip` from the
   [releases page](https://github.com/Tiffytaff/cambridge/releases/latest) and unpack it. It contains the
   folder `cambridge` with the program (`cambridge/`) and this folder (`docker/`: Dockerfile,
   `docker-compose.yml`, `.env.example`, these instructions). Everything else happens in
   the folder `docker/`.
2. Create the settings:
   `mkdir config && cp ../cambridge/cambridge.example.toml config/cambridge.toml`
3. Change these in `config/cambridge.toml` for Docker:
   ```toml
   ffmpeg = "ffmpeg"              # from the image
   mediamtx_exe = "mediamtx"      # from the image
   rtsp_listen = "0.0.0.0"        # otherwise the port cannot be reached from outside
   ```
4. Create the environment: `cp .env.example .env` and fill in:
   - `CAMBRIDGE_HOST_ADDRESS`: the IP of the Docker host as the cameras reach it. Cameras
     upload in passive FTP mode (PASV), where the server names this address for the data;
     without it, that would be the internal Docker address and the uploads hang.
   - the passwords, one line per name from `password_env` (e.g. `REOLINK_CAM_PWD=...`).
     A new name must also be listed in `docker-compose.yml` under `environment`.

   Environment variables of the system take precedence over `.env`: if `REOLINK_CAM_PWD` is
   already set there (Windows: `setx`), the line in `.env` can stay empty.
5. Build and start: `docker compose up -d --build` (a few minutes the first time),
   messages: `docker compose logs -f`

In Blue Iris: `rtsp://<docker-host>:8554/<name>`. In the hub/camera as FTP target:
`<docker-host>`, port 2121. The line "address for Blue Iris on another PC" in the log shows
`CAMBRIDGE_HOST_ADDRESS`. Settings, Blue Iris and what to check when nothing shows up:
[setup in detail](https://github.com/Tiffytaff/cambridge/blob/main/docs/setup.md).

## Operation

- Change settings: edit the file, then `docker compose restart`
  (after changes to `.env`: `docker compose up -d`)
- Update: unpack the new zip over the old folder (`config/` and `.env` stay),
  then `docker compose up -d --build`
- Stop: `docker compose down`. cambridge logs out of the hub cleanly (SIGTERM).
- Look at the data: `docker compose exec cambridge ls -l /data`

## Network

The default is port mapping (8554, 2121, 50000-50010). On Linux the host network works too:
switch on `network_mode: host` in `docker-compose.yml` and remove `ports`.
`CAMBRIDGE_HOST_ADDRESS` does no harm then (it is the same address). With Docker Desktop
(Windows, Mac) from version 4.34 as an option (Settings → Resources → Network → "Enable host
networking", sign-in to Docker required), untested.
For other ports, change them in the toml and in `ports` alike.

## In the repository

Same steps in the folder `docker/` of the repository; `docker/config/` and `docker/.env`
are not in Git. The zip is built at a release, see "Release" in
[DEVELOPMENT.md](../DEVELOPMENT.md#release).
