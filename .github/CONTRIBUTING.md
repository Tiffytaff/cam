# Contributing

Thanks for your interest in cambridge!

- **Bugs and ideas:** open an issue with one of the templates. Reports that a camera works
  via FTP are welcome too.
- **Security problems:** not as an issue, see [SECURITY.md](SECURITY.md).
- **Bigger changes:** please open an issue first, so we can agree on the approach before
  you spend time on it.

## Development

Python 3.15 on Windows (Docker for the container):

```
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r win\requirements.txt
.venv\Scripts\python.exe -m unittest discover -s cambridge\tests -v
```

`test_bridge.py` needs ffmpeg and MediaMTX; see "Tests" in the [README](../README.md#tests).
Please make sure all tests pass before opening a pull request.

## Rules

- Everything in the repository is in English: code, comments, READMEs, commit messages.
- No credentials in code or settings: passwords only via environment variables
  (`password_env`).
- The idea stays the same: the video software never connects to the cameras itself, and
  battery cameras are not streamed all the time.
