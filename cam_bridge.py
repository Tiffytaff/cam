r"""cam_bridge: make battery cameras look like normal RTSP cameras.

All cameras upload clips to ONE FTP server (anonymous). The beginning of the file name
tells which camera it is. The clip is passed through to that camera's MediaMTX path
without re-encoding. While nothing is sent, MediaMTX loops a black file.

Usage:  python cam_bridge.py [config.toml]     (default: cam_bridge.toml, needs the .venv)
MediaMTX is started by this script if it is not running yet, and stopped with it.
Test:   curl.exe -T "some clip.mp4" ftp://127.0.0.1:2121/
"""
import os
import queue
import socket
import subprocess
import sys
import threading
import time
import tomllib
import warnings
from pathlib import Path
from urllib.parse import urlparse

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

BASE_DIR = Path(__file__).parent
# ffmpeg lives in the project folder: ffmpeg\bin\ffmpeg.exe
FFMPEG = str(BASE_DIR / "ffmpeg" / "bin" / "ffmpeg.exe")
ENCODERS = {"h264": "libx264", "h265": "libx265"}


def log(text):
    print(f"{time.strftime('%H:%M:%S')} {text}")


def load_config(path):
    with open(path, "rb") as file:
        config = tomllib.load(file)
    for camera in config["camera"]:
        if camera["codec"] not in ENCODERS:
            sys.exit(f"{camera['name']}: codec must be h264 or h265")
    return config


def make_black_file(camera, seconds):
    """Create (or overwrite) the black file with the same parameters as the camera clips."""
    target = BASE_DIR / camera["black_file"]
    temp = target.with_name("new_" + target.name)
    command = [
        FFMPEG, "-loglevel", "error", "-y",
        "-f", "lavfi",
        "-i", f"color=c=black:s={camera['width']}x{camera['height']}:r={camera['fps']}",
        "-t", str(seconds),
        "-c:v", ENCODERS[camera["codec"]],
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-g", str(camera["fps"] * 2),
        "-bf", "0",               # no B-frames, like the cameras
        "-an",
    ]
    if camera["codec"] == "h265":
        command += ["-x265-params", "log-level=error"]   # x265 is very talkative
    command.append(str(temp))

    if subprocess.run(command).returncode != 0:
        sys.exit(f"Could not create {target.name} - see the message above")
    try:
        os.replace(temp, target)
    except OSError:
        temp.unlink(missing_ok=True)
        if not target.exists():
            sys.exit(f"Could not create {target.name}")
        # a running MediaMTX holds the file open
        log(f"{camera['name']}: {target.name} is in use, keeping the old file")
        return
    log(f"{camera['name']}: {target.name} ({camera['width']}x{camera['height']}, "
        f"{camera['fps']} fps, {camera['codec']})")


def port_is_open(url):
    """Is somebody already listening on the port of this RTSP address?"""
    address = urlparse(url)
    try:
        with socket.create_connection((address.hostname, address.port or 8554), timeout=1):
            return True
    except OSError:
        return False


def start_mediamtx(mediamtx, url):
    """Start MediaMTX if it is not running. Return the process, or None if not started here."""
    if port_is_open(url):
        log("MediaMTX is already running")
        return None
    log("starting MediaMTX")
    process = subprocess.Popen(
        [str(BASE_DIR / mediamtx["exe"]), str(BASE_DIR / mediamtx["config"])],
        cwd=BASE_DIR,             # the paths in mediamtx.yml are relative to this folder
    )
    for _ in range(50):           # wait up to 10 seconds for the port
        if process.poll() is not None:
            sys.exit("MediaMTX has exited - see the message above")
        if port_is_open(url):
            return process
        time.sleep(0.2)
    stop_mediamtx(process)
    sys.exit("MediaMTX did not open its port")


def stop_mediamtx(process):
    """Stop MediaMTX, but only the one this script has started."""
    if process is None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
    log("MediaMTX stopped")


def send_command(clip, url):
    """ffmpeg passes the video data of the file through to MediaMTX."""
    return [
        FFMPEG, "-loglevel", "error",
        "-re",                    # read in real time, not as fast as possible
        "-i", str(clip),
        "-an",                    # no audio (the black files have none either)
        "-c:v", "copy",           # passthrough: no decoding, no encoding
        "-f", "rtsp",
        "-rtsp_transport", "tcp",
        url,
    ]


def send_clips(camera, clips, gap_seconds):
    """One thread per camera: send its clips one after the other."""
    while True:
        clip = clips.get()        # waits here until a clip arrives
        log(f"{camera['name']}: sending {clip.name}")
        result = subprocess.run(send_command(clip, camera["url"]))
        if result.returncode != 0:
            log(f"{camera['name']}: ffmpeg failed - see the message above "
                "(MediaMTX running? clip values in the config correct?)")
        else:
            log(f"{camera['name']}: done - black again")
        time.sleep(gap_seconds)   # black between two clips


def find_camera(filename, cameras):
    """Return the camera whose 'match' text is the beginning of the file name."""
    for camera in cameras:
        if filename.lower().startswith(camera["match"].lower()):
            return camera
    return None


def create_server(ftp, cameras, queues):
    upload_dir = (BASE_DIR / ftp["upload_dir"]).resolve()
    upload_dir.mkdir(parents=True, exist_ok=True)

    class UploadHandler(FTPHandler):
        def on_file_received(self, file):
            """Called by pyftpdlib when an upload is complete."""
            clip = Path(file)
            if clip.suffix.lower() != ".mp4":
                log(f"ignored {clip.name} (not an mp4)")
                return
            camera = find_camera(clip.name, cameras)
            if camera is None:
                log(f"ignored {clip.name} (no camera matches this name)")
                return
            log(f"{camera['name']}: received {clip.name}")
            queues[camera["name"]].put(clip)   # returns at once, FTP is not blocked

        def on_incomplete_file_received(self, file):
            log(f"incomplete upload removed: {Path(file).name}")
            Path(file).unlink(missing_ok=True)

    authorizer = DummyAuthorizer()
    # Anonymous may only upload: e = change folder, l = list, m = create folder, w = store
    # (no download, delete or rename). pyftpdlib warns about "w", which is intended here.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        authorizer.add_anonymous(str(upload_dir), perm="elmw")

    first, last = ftp["passive_ports"].split("-")
    UploadHandler.authorizer = authorizer
    UploadHandler.passive_ports = range(int(first), int(last) + 1)
    log(f"FTP server on port {ftp['port']}, uploads go to {upload_dir}")
    return FTPServer(("0.0.0.0", ftp["port"]), UploadHandler)


def main():
    config = load_config(sys.argv[1] if len(sys.argv) > 1 else BASE_DIR / "cam_bridge.toml")
    cameras = config["camera"]

    queues = {}                   # one waiting line per camera
    for camera in cameras:
        make_black_file(camera, config["stream"]["black_seconds"])
        queues[camera["name"]] = queue.Queue()
        threading.Thread(
            target=send_clips,
            args=(camera, queues[camera["name"]], config["stream"]["gap_seconds"]),
            daemon=True,
        ).start()

    # after the black files, because MediaMTX needs them when it starts
    mediamtx = start_mediamtx(config["mediamtx"], cameras[0]["url"])
    try:
        server = create_server(config["ftp"], cameras, queues)
        log("ready - press Ctrl+C to stop")
        server.serve_forever(timeout=1)   # keeps the program running; Ctrl+C ends it
    finally:
        stop_mediamtx(mediamtx)


if __name__ == "__main__":
    main()
