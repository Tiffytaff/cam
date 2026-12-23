# cambridge

Turns cameras that cannot or should not stream all the time (e.g. battery cameras) into
ordinary RTSP cameras for Blue Iris (other RTSP software should work too, untested). Each
camera gets a permanent RTSP address that shows a black picture; when something happens,
the recording is played in.

The picture comes one of two ways, chosen per camera:

### FTP: any camera that uploads clips

Many cameras, doorbells and NVRs can upload a video clip via FTP when they detect
motion. cambridge is the FTP server for them, recognizes the camera by the start of the
file name and plays the clip into its stream, converting it (e.g. H.265 to H.264) if
needed. Nothing here is brand-specific: whatever uploads MP4 files via FTP works.

### Stream: Reolink cameras with events

cambridge listens to the events of a Reolink device (person, animal, vehicle, ...):
a camera or doorbell connected directly, or a Home Hub or NVR with cameras behind it
(e.g. battery cameras). On an event it fetches the live stream and passes it on until
the event is over. The picture is there about 2 seconds after the event, instead of
after the recording and the upload as with FTP. The device only has to report events
and deliver an RTSP stream when asked; it does not need to stream all the time. This
way only works with Reolink, and so far it is only tested with the Home Hub.

Either way, the video software never connects to the camera itself, so battery cameras
only wake up when there is something to see.

Tested with: Reolink Argus MagiCam on the Home Hub (FTP and stream), Reolink doorbell
(FTP, H.265), Blue Iris.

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

## Usage

```
cambridge.py [--terminal] [--config FILE] [--data FOLDER]
```

- `--terminal`: console instead of the icon next to the clock (always outside Windows)
- `--config`: settings, default `cambridge.toml` next to `cambridge.py`
- `--data`: folder for everything written (uploads, black pictures, MediaMTX config, log);
  relative paths in the settings count from here. Default: folder of `cambridge.py`

Passwords are never in the settings, only the name of an environment variable (`password_env`).

## Security

cambridge is meant for the home network. **Never forward its ports in the router**
(RTSP 8554, FTP 2121 and 50000-50010): there is nothing in it that is made for the internet.

- **FTP is anonymous by default**, because many cameras can only upload that way. Any
  device in the network can then list the clip names (not download them), upload files
  and fill the disk until `keep_days` cleans up. Whatever is uploaded with a matching name
  is shown as that camera's picture. If the camera supports it, use a login
  (`[ftp] user` and `password_env` in the settings).
- **FTP is not encrypted**, the login included. Most cameras support nothing else, so
  cambridge offers plain FTP only.
- **RTSP has no password.** With the default `rtsp_listen = "127.0.0.1"` only the same PC
  can watch; with `"0.0.0.0"` every device in the network can.
- **Hub and camera passwords** are only read from environment variables and are hidden in
  the log.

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
