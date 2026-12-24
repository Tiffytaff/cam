# Development

For users: installation is in [win/README.md](win/README.md) and
[docker/README.md](docker/README.md). This page is for working on cambridge itself.

## Folders

| Folder | Contents |
|---|---|
| `cambridge/` | The program, once for all environments: `cambridge.py`, `tray.py` (icon next to the clock, Windows only), `cambridge.example.toml` (all settings explained), `tests/` |
| `win/` | Windows: `setup.bat`, `start.bat`, `get_tools.py`. Instructions in [win/README.md](win/README.md) |
| `docker/` | Docker: `Dockerfile`, `docker-compose.yml`. Instructions in [docker/README.md](docker/README.md) |
| `sampleclips/` | Sample clips for testing, not in Git |

## Tests

```
.venv\Scripts\python.exe -m unittest discover -s cambridge\tests -v
```

`test_config.py` needs nothing but Python (under 1 s). `test_bridge.py` starts real ffmpeg
and MediaMTX (about 20 s): an FTP upload with login and a stream clip with a simulated hub.
ffmpeg and MediaMTX are looked for in `win\ffmpeg`, `win\mediamtx` or the search path, or
given with `CAMBRIDGE_FFMPEG` and `CAMBRIDGE_MEDIAMTX`; if they are missing, `test_bridge.py`
is skipped. The tests use the ports 8591, 2191, 8599 and 50120-50130.

## Release

On GitHub under Releases → "Draft a new release", create a new tag such as `v1.0` on `main`
and publish, or `git tag v1.0` and `git push origin v1.0`. GitHub then builds
(`.github/workflows/release.yml`) `cambridge-win-1.0.zip` and `cambridge-docker-1.0.zip`
with `make-zip.ps1` and attaches them to the release. The Docker zip contains everything
needed to build the image (program, Dockerfile, Compose file, templates).

Building the zips locally: `powershell -ExecutionPolicy Bypass -File make-zip.ps1` puts both
into `dist\`. Version: tag `v*` on the commit, otherwise the commit id, or `-Version 1.0`.
The script reports uncommitted changes.
