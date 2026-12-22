# cam

**cambridge** makes Reolink battery cameras (Argus MagiCam on the Home Hub, doorbell) look
like ordinary RTSP cameras to Blue Iris. Without an event, MediaMTX shows a black picture; on
an event, a clip is played in: uploaded by the camera via FTP or fetched as a live stream
from the hub. Blue Iris never accesses the hub or the camera itself, which spares the batteries.

## Installation

- Windows: [win/README.md](win/README.md)
- Docker: [docker/README.md](docker/README.md)

## Folders

| Folder | Contents |
|---|---|
| `cambridge/` | The program, once for all environments: `cambridge.py`, `tray.py` (icon next to the clock, Windows only), `cambridge.example.toml` (all settings explained), `tests/` |
| `win/` | Windows: `setup.bat`, `start.bat`, `get_tools.py`. Instructions in [win/README.md](win/README.md) |
| `docker/` | Docker: `Dockerfile`, `docker-compose.yml`. Instructions in [docker/README.md](docker/README.md) |
| `sampleclips/` | Sample clips for testing, not in Git |

The earlier FTP-only version (`cam_bridge`) is available with the Git tag `ftp-version`:
`git checkout ftp-version -- ftp`

## Usage

```
cambridge.py [--terminal] [--config FILE] [--data FOLDER]
```

- `--terminal`: console instead of the icon next to the clock (always outside Windows)
- `--config`: settings, default `cambridge.toml` next to `cambridge.py`
- `--data`: folder for everything written (uploads, black pictures, MediaMTX config, log);
  relative paths in the settings count from here. Default: folder of `cambridge.py`

Passwords are never in the settings, only the name of an environment variable (`password_env`).

## Release

On GitHub under Releases → "Draft a new release", create a new tag such as `v1.0` on `main`
and publish, or `git tag v1.0` and `git push origin v1.0`. GitHub then builds
(`.github/workflows/release.yml`) `cambridge-win-1.0.zip` and `cambridge-docker-1.0.zip`
with `make-zip.ps1` and attaches them to the release. The Docker zip contains everything
needed to build the image (program, Dockerfile, Compose file, templates).

Building the zips locally: `powershell -ExecutionPolicy Bypass -File make-zip.ps1` puts both
into `dist\`. Version: tag `v*` on the commit, otherwise the commit id, or `-Version 1.0`.
The script reports uncommitted changes.

## Tests

```
.venv\Scripts\python.exe -m unittest discover -s cambridge\tests -v
```

`test_config.py` needs nothing but Python (under 1 s). `test_bridge.py` starts real ffmpeg
and MediaMTX (about 20 s): an FTP upload with login and a stream clip with a simulated hub.
ffmpeg and MediaMTX are looked for in `win\ffmpeg`, `win\mediamtx` or the search path, or
given with `CAMBRIDGE_FFMPEG` and `CAMBRIDGE_MEDIAMTX`; if they are missing, `test_bridge.py`
is skipped. The tests use the ports 8591, 2191, 8599 and 50120-50130.

## License

cambridge is released under the [MIT License](LICENSE).

It uses other programs that are not part of this repository or of the release zips; they
are fetched on the user's system and keep their own licenses:

| Program | License | Comes from |
|---|---|---|
| [FFmpeg](https://ffmpeg.org) | GPL (gyan.dev build on Windows, Debian package in Docker) | `setup.bat` (Windows), Debian package (Docker) |
| [MediaMTX](https://github.com/bluenviron/mediamtx) | MIT | `setup.bat` (Windows), official image (Docker) |
| [reolink-aio](https://github.com/starkillerOG/reolink_aio) | MIT | pip |
| [pyftpdlib](https://github.com/giampaolo/pyftpdlib) | MIT | pip |
| [pystray](https://github.com/moses-palmer/pystray) | LGPLv3 | pip (Windows only) |
| [Pillow](https://python-pillow.org) | MIT-CMU | pip (Windows only) |

This project is not affiliated with, endorsed by or connected to Reolink or Blue Iris
(Perspective Software). Product names are used only to describe what the program works with.
