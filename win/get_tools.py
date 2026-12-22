"""Download ffmpeg and MediaMTX for cambridge on Windows (called by setup.bat).

Fixed versions, checked against their SHA-256. A tool that is already there is left alone,
so own versions can be put in place by hand. Only the Python standard library is used.
"""

import hashlib
import shutil
import sys
import tempfile
import urllib.request
import zipfile
from pathlib import Path

HERE = Path(__file__).parent

TOOLS = [
    {
        "name": "ffmpeg 9.1 (essentials build, gyan.dev)",
        "url": "https://github.com/GyanD/codexffmpeg/releases/download/9.1/ffmpeg-9.1-essentials_build.zip",
        "sha256": "b9bbbb3acece000cbeec994f856649354e52c773807841e78908374b24d658fd",
        "folder": "ffmpeg",
        "check": "ffmpeg/bin/ffmpeg.exe",
        "strip": "ffmpeg-9.1-essentials_build/",  # top folder in the zip
    },
    {
        "name": "MediaMTX v1.22.1",
        "url": "https://github.com/bluenviron/mediamtx/releases/download/v1.22.1/mediamtx_v1.22.1_windows_amd64.zip",
        "sha256": "6e089bab90e6bc95ac1493665935c27c6f0c317df085785f14ed704c366b80a2",
        "folder": "mediamtx",
        "check": "mediamtx/mediamtx.exe",
        "strip": "",
    },
]


def download(url, target):
    """Load url into target, show progress, return the SHA-256."""
    digest = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as response, open(target, "wb") as out:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while chunk := response.read(1 << 20):
            out.write(chunk)
            digest.update(chunk)
            done += len(chunk)
            if total:
                print(f"\r  {done * 100 // total:3d} %  ({done >> 20} of {total >> 20} MB)", end="", flush=True)
    print()
    return digest.hexdigest()


def unpack(archive, folder, strip):
    """Extract archive into folder, dropping the top folder strip."""
    with zipfile.ZipFile(archive) as zf:
        for entry in zf.infolist():
            name = entry.filename
            if not name.startswith(strip) or name.endswith("/"):
                continue
            target = folder / name[len(strip):]
            # never write outside the folder
            if not target.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f"bad path in zip: {name}")
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(entry) as src, open(target, "wb") as dst:
                shutil.copyfileobj(src, dst)


def get(tool):
    if (HERE / tool["check"]).exists():
        print(f"{tool['name']}: already there ({tool['check']})")
        return True
    print(f"{tool['name']}: downloading")
    with tempfile.TemporaryDirectory(dir=HERE) as tmp:
        archive = Path(tmp) / "download.zip"
        try:
            sha = download(tool["url"], archive)
        except OSError as e:
            print(f"  FAILED: {e}")
            return False
        if sha != tool["sha256"]:
            print(f"  FAILED: wrong checksum {sha}, file not used")
            return False
        unpack(archive, HERE / tool["folder"], tool["strip"])
    print(f"  ok: {tool['check']}")
    return True


def main():
    results = [get(tool) for tool in TOOLS]
    if not all(results):
        print("Not everything could be loaded - see README.md, the files can also be put there by hand.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
