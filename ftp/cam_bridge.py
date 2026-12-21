r"""cam_bridge: make battery cameras look like normal RTSP cameras.

All cameras upload clips to ONE FTP server (anonymous). The beginning of the file name
tells which camera it is. The clip is passed through to that camera's MediaMTX path
without re-encoding (or converted, if the camera has 'transcode = true'). While nothing is sent, MediaMTX loops a black file.

Usage:  python cam_bridge.py [config.toml] [--tray]   (default: cam_bridge.toml, needs the .venv)
        --tray: hide the console and show an icon next to the clock (see tray.py)
MediaMTX is started by this script if it is not running yet, and stopped with it.
Test:   curl.exe -T "some clip.mp4" ftp://127.0.0.1:2121/
"""
import logging
import logging.handlers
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
FFPROBE = str(BASE_DIR / "ffmpeg" / "bin" / "ffprobe.exe")
# audio format of the cameras; black files and clips must use the same
AUDIO_RATE, AUDIO_CHANNELS = 16000, 1
SILENCE = f"anullsrc=r={AUDIO_RATE}:cl=mono"
ENCODERS = {"h264": "libx264", "h265": "libx265"}


def log(text):
    logging.getLogger("cam_bridge").info(text)


def setup_logging(path):
    """All messages go to the console and to a log file (5 files of 5 MB at most)."""
    handlers = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(path, maxBytes=5_000_000, backupCount=4, encoding="utf-8"),
    ]
    # also catches the messages of pyftpdlib
    logging.basicConfig(level=logging.INFO, handlers=handlers,
                        format="%(asctime)s %(message)s", datefmt="%Y-%m-%d %H:%M:%S")


def forward_output(stream, name):
    """Own thread: write every line of another program into our log."""
    for line in stream:
        log(f"{name}: {line.rstrip()}")


def load_config(path):
    with open(path, "rb") as file:
        config = tomllib.load(file)
    for camera in config["camera"]:
        if camera["codec"] not in ENCODERS:
            sys.exit(f"{camera['name']}: codec must be h264 or h265")
    return config


def make_black_file(camera, seconds, audio, test_tone=False, noise=0):
    """Create (or overwrite) the black file with the same parameters as the camera clips."""
    target = BASE_DIR / camera["black_file"]
    # test_tone: audible beep instead of silence, only to check the sound path
    sound = f"sine=frequency=800:sample_rate={AUDIO_RATE}" if test_tone else SILENCE
    temp = target.with_name("new_" + target.name)
    command = [
        FFMPEG, "-loglevel", "error", "-y",
        "-f", "lavfi",
        "-i", f"color=c=black:s={camera['width']}x{camera['height']}:r={camera['fps']}",
        *(["-f", "lavfi", "-i", sound] if audio else []),
        "-t", str(seconds),
        # weak, changing noise: the picture is never exactly the same, so data keeps flowing
        *(["-vf", f"noise=alls={noise}:allf=t"] if noise > 0 else []),
        "-c:v", ENCODERS[camera["codec"]],
        "-preset", "veryfast",
        "-pix_fmt", "yuv420p",
        "-g", str(camera["fps"] * 2),
        "-bf", "0",               # no B-frames, like the cameras
        *(["-c:a", "aac"] if audio else []),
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
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    threading.Thread(target=forward_output, args=(process.stdout, "mtx"), daemon=True).start()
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


def audio_format(clip):
    """Return (codec, sample rate, channels) of the clip's audio, or None without audio."""
    result = subprocess.run(
        [FFPROBE, "-v", "error", "-select_streams", "a:0",
         "-show_entries", "stream=codec_name,sample_rate,channels", "-of", "default=nw=1", str(clip)],
        capture_output=True, text=True,
    )
    values = dict(line.split("=", 1) for line in result.stdout.split() if "=" in line)
    if not values:
        return None
    return values["codec_name"], int(values["sample_rate"]), int(values["channels"])


def send_command(clip, camera, audio):
    """ffmpeg sends the file to MediaMTX: unchanged, or converted if 'transcode' is set."""
    if camera.get("transcode", False):
        width, height, fps = camera["width"], camera["height"], camera["fps"]
        video = [
            # same size and frame rate as the black file, black bars if the shape differs
            "-vf", f"fps={fps},scale={width}:{height}:force_original_aspect_ratio=decrease,"
                   f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:black",
            "-c:v", ENCODERS[camera["codec"]],
            "-preset", "veryfast",
            "-tune", "zerolatency",
            "-pix_fmt", "yuv420p",
            "-g", str(fps),       # a keyframe every second
            "-bf", "0",
        ]
    else:
        video = ["-c:v", "copy"]  # passthrough: no decoding, no encoding

    silence = []                  # second input, only for a clip without audio
    if not audio:
        sound = ["-an"]
    else:
        found = audio_format(clip)
        encode = ["-c:a", "aac", "-ar", str(AUDIO_RATE), "-ac", str(AUDIO_CHANNELS)]
        if found is None:         # add silence, the stream always needs an audio track
            silence = ["-re", "-f", "lavfi", "-i", SILENCE]
            sound = ["-map", "0:v:0", "-map", "1:a:0", *encode, "-shortest"]
        elif found == ("aac", AUDIO_RATE, AUDIO_CHANNELS):
            sound = ["-map", "0:v:0", "-map", "0:a:0", "-c:a", "copy"]
        else:                     # another format: convert it
            sound = ["-map", "0:v:0", "-map", "0:a:0", *encode]
    return [
        FFMPEG, "-loglevel", "error",
        "-re",                    # read in real time, not as fast as possible
        "-i", str(clip),
        *silence,
        *video,
        *sound,
        "-f", "rtsp",
        "-rtsp_transport", "tcp",
        camera["url"],
    ]


def send_clips(camera, clips, gap_seconds, audio):
    """One thread per camera: send its clips one after the other."""
    while True:
        clip = clips.get()        # waits here until a clip arrives
        log(f"{camera['name']}: sending {clip.name}")
        result = subprocess.run(send_command(clip, camera, audio), capture_output=True,
                                text=True, encoding="utf-8", errors="replace")
        for line in result.stderr.splitlines():
            log(f"{camera['name']}: ffmpeg: {line}")
        if result.returncode != 0:
            log(f"{camera['name']}: ffmpeg failed - see the messages above "
                "(MediaMTX running? clip values in the config correct?)")
        else:
            log(f"{camera['name']}: done - black again")
        time.sleep(gap_seconds)   # black between two clips


def delete_old_files(folder, keep_days):
    """Delete all files below folder that were saved more than keep_days ago."""
    limit = time.time() - keep_days * 24 * 3600
    deleted = 0
    for path in folder.rglob("*"):
        try:
            if path.is_file() and path.stat().st_mtime < limit:
                path.unlink()
                deleted += 1
        except OSError as error:   # e.g. in use: try again next time
            log(f"cleanup: could not delete {path.name}: {error}")
    log(f"cleanup: {deleted} files older than {keep_days} days deleted")


def cleanup_loop(folder, keep_days):
    """Own thread: clean up at start and then once a day."""
    while True:
        delete_old_files(folder, keep_days)
        time.sleep(24 * 3600)


def start_cleanup(ftp, keep_days):
    if keep_days <= 0:             # 0 = never delete
        return
    folder = (BASE_DIR / ftp["upload_dir"]).resolve()
    # safety: never clean a folder that contains the project itself
    if BASE_DIR.resolve().is_relative_to(folder):
        sys.exit(f"upload_dir must not be {folder} - cleanup would delete the project")
    threading.Thread(target=cleanup_loop, args=(folder, keep_days), daemon=True).start()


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


def serve_with_tray(server, log_file):
    """Like serve_forever, but also ends with "Quit" in the menu of the icon."""
    import tray                   # only needed here (pystray, Pillow)
    quit_requested = tray.start(log_file, BASE_DIR)
    try:
        while not quit_requested.is_set():
            server.ioloop.loop(timeout=0.5, blocking=False)     # one round of the FTP server
    except KeyboardInterrupt:
        pass
    finally:
        tray.stop()
        server.close_all()


def run():
    """With --tray the console is hidden: show it again if something goes wrong."""
    if "--tray" not in sys.argv:
        main()
        return
    try:
        main()
    except (Exception, SystemExit) as error:
        if isinstance(error, SystemExit) and error.code in (None, 0):
            raise
        logging.getLogger("cam_bridge").error("stopped: %s", error, exc_info=not isinstance(error, SystemExit))
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 9)
        print(f"cam_bridge stopped: {error}")
        input("Press Enter to close")


def main():
    args = [a for a in sys.argv[1:] if a != "--tray"]
    use_tray = "--tray" in sys.argv
    config = load_config(args[0] if args else BASE_DIR / "cam_bridge.toml")
    cameras = config["camera"]
    log_file = BASE_DIR / config.get("log", {}).get("file", "cam_bridge.log")
    setup_logging(log_file)
    log("cam_bridge starting")

    queues = {}                   # one waiting line per camera
    for camera in cameras:
        make_black_file(camera, config["stream"]["black_seconds"], config["stream"]["audio"],
                        config["stream"].get("test_tone", False),
                        config["stream"].get("black_noise", 0))
        queues[camera["name"]] = queue.Queue()
        threading.Thread(
            target=send_clips,
            args=(camera, queues[camera["name"]], config["stream"]["gap_seconds"],
                  config["stream"]["audio"]),
            daemon=True,
        ).start()

    start_cleanup(config["ftp"], config["cleanup"]["keep_days"])

    # after the black files, because MediaMTX needs them when it starts
    mediamtx = start_mediamtx(config["mediamtx"], cameras[0]["url"])
    try:
        server = create_server(config["ftp"], cameras, queues)
        log("ready - press Ctrl+C to stop")
        if use_tray:
            serve_with_tray(server, log_file)
        else:
            server.serve_forever(timeout=1)   # keeps the program running; Ctrl+C ends it
    finally:
        stop_mediamtx(mediamtx)


if __name__ == "__main__":
    run()
