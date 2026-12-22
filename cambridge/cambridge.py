r"""cambridge: make battery cameras look like normal RTSP cameras in Blue Iris.

MediaMTX shows a black picture on each camera's address. Two sources can fill it:
  ftp    the camera uploads clips to our FTP server, they are passed on to MediaMTX
  rtsp   the camera is on a Reolink Home Hub: on events the live stream is pulled from the
         hub (buffered first, see the settings) and sent to MediaMTX
Each camera entry has ONE source (upload_type = "ftp" or "rtsp") and its own address
rtsp://<this PC>:<rtsp_port>/<name>. To use both sources for one camera, make two entries.

Usage:  .venv\Scripts\python.exe cambridge.py [--terminal] [--config FILE] [--data FOLDER]
        --terminal  keep the console (default on Windows: hide it, icon next to the clock, see tray.py;
                    on other systems, e.g. in Docker, the console is always kept)
        --config    settings file (default: cambridge.toml in the folder of this script)
        --data      folder for everything that is written: ftp_upload, black_*.mp4,
                    mediamtx.generated.yml, log (default: folder of this script).
                    Relative paths in the settings (also ffmpeg, mediamtx_exe) count from here.
                    ffmpeg may also be a bare name like "ffmpeg": then it is searched in PATH.
Settings:  cambridge.toml (copy of cambridge.example.toml)     Log: see [global] log
Passwords: only the NAME of an environment variable is in the settings (password_env)
Test FTP:  curl.exe -T "some clip.mp4" ftp://127.0.0.1:2121/
"""
import asyncio
import json
import logging
import logging.handlers
import os
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
import warnings
from pathlib import Path
from urllib.parse import quote

BASE_DIR = Path(__file__).parent      # the program: cambridge.py, tray.py
DATA_DIR = BASE_DIR                      # everything written (set by --data)
NAME = "cambridge"
FFMPEG = FFPROBE = ""             # set from the settings in prepare()

EVENT_PUSH = 33                   # message number of motion / AI / visitor events
SLEEP_PUSH = 145                  # message number of the online / sleep status of the cameras
OPEN_RETRIES = 3                  # a camera stream that cannot be opened: new tries, 1 s apart
HOST_ADDRESS_ENV = "CAMBRIDGE_HOST_ADDRESS"   # Docker: address of the host (FTP passive, log)
RETRY_SECONDS = 30                # hub not reachable at the start: try again after this time

AUDIO_RATE, AUDIO_CHANNELS = 16000, 1      # like the cameras; black files and clips must match
SILENCE = f"anullsrc=r={AUDIO_RATE}:cl=mono"
ENCODERS = {"h264": "libx264", "h265": "libx265"}

# defaults for the times of a camera with stream = true (0 switches each of them off)
STREAM_DEFAULTS = {"buffer_seconds": 6, "follow_seconds": 4, "max_seconds": 60, "pause_seconds": 60}
DEFAULT_TYPES = ["people", "dog_cat"]


def log(text, name=None):
    logging.getLogger(NAME).info(f"{name}: {text}" if name else text)


class HideSecrets(logging.Formatter):
    """No password in the console or in the log file, whoever wrote the message."""

    secrets = ()

    def format(self, record):
        text = super().format(record)
        for secret in self.secrets:
            text = text.replace(secret, "***")
        return text


def setup_logging(path):
    """All messages go to the console and to a log file (5 files of 5 MB at most)."""
    handlers = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(path, maxBytes=5_000_000, backupCount=4, encoding="utf-8"),
    ]
    formatter = HideSecrets("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=logging.WARNING, handlers=handlers)
    logging.getLogger(NAME).setLevel(logging.INFO)
    logging.getLogger("pyftpdlib").setLevel(logging.INFO)


# ---------------------------------------------------------------- settings

def read_toml(path):
    """utf-8-sig: a BOM at the start (PowerShell 5.1, some editors) is ignored."""
    return tomllib.loads(Path(path).read_text(encoding="utf-8-sig"))


def load_config(path):
    path = Path(path)
    if not path.exists():
        sys.exit(f"{path} is missing - copy cambridge.example.toml to it and fill it in")
    config = read_toml(path)
    config.setdefault("global", {})
    config.setdefault("black", {})
    config["camera"] = [c for c in config.get("camera", []) if c.get("enabled", True)]
    if not config["camera"]:
        sys.exit("no enabled camera in the settings")
    names = set()
    for camera in config["camera"]:
        name = camera.get("name", "?")
        if name in names:
            sys.exit(f"camera name '{name}' is used twice")
        names.add(name)
        if camera.get("codec") not in ENCODERS:
            sys.exit(f"{name}: codec must be h264 or h265")
        if not re.fullmatch(r"[A-Za-z0-9_-]+", name):
            sys.exit(f"camera name '{name}': only letters, digits, - and _ (it is part of the address)")
        for key in ("width", "height", "fps"):
            if key not in camera:
                sys.exit(f"{name}: '{key}' is missing")
        # everything else follows from the name: address for Blue Iris and black file
        camera["url"] = f"rtsp://127.0.0.1:{config['global'].get('rtsp_port', 8554)}/{name}"
        camera["black_file"] = f"black_{name}.mp4"
        camera.setdefault("black_seconds", 30)
        kind = camera.get("upload_type")
        if kind not in ("ftp", "rtsp"):
            sys.exit(f"{name}: upload_type must be \"ftp\" or \"rtsp\"")
        block = camera.pop(kind, None)
        if not isinstance(block, dict):
            sys.exit(f"{name}: upload_type is \"{kind}\" but the block [camera.{kind}] is missing")
        for other in {"ftp", "rtsp"} - {kind}:
            camera.pop(other, None)           # the block that is not used is ignored
        if kind == "ftp":
            if not block.get("match"):
                sys.exit(f"{name}: [camera.ftp] needs 'match'")
            camera["match"] = block["match"]
            camera["gap_seconds"] = block.get("gap_seconds", 2)
            camera["transcode"] = block.get("transcode", False)
        else:
            for key in ("ip", "user", "password_env", "path"):
                if key not in block:
                    sys.exit(f"{name}: [camera.rtsp] needs '{key}'")
            camera["password"] = os.environ.get(block["password_env"], "")
            if not camera["password"]:
                sys.exit(f"{name}: the environment variable {block['password_env']} is empty "
                         "or not set (after 'setx' open a new window or log in again)")
            camera["ip"], camera["user"] = block["ip"], block["user"]
            camera["channel"] = block.get("channel", 0)
            camera["hub_path"], camera["hub_port"] = block["path"], block.get("port", 554)
            camera["types"] = set(block.get("types", DEFAULT_TYPES))
            camera["times"] = {key: block.get(key, value) for key, value in STREAM_DEFAULTS.items()}
    ftp = config.setdefault("ftp", {})
    ftp.setdefault("user", "anonymous")       # "anonymous" = no login (default)
    if ftp["user"] != "anonymous":
        if not ftp.get("password_env"):
            sys.exit("[ftp]: 'user' needs 'password_env' (the NAME of an environment variable)")
        ftp["password"] = os.environ.get(ftp["password_env"], "")
        if not ftp["password"]:
            sys.exit(f"[ftp]: the environment variable {ftp['password_env']} is empty "
                     "or not set (after 'setx' open a new window or log in again)")
    HideSecrets.secrets = tuple(
        secret for c in [*config["camera"], ftp] if c.get("password")
        for secret in (c["password"], quote(c["password"], safe="")))
    return config


def find_program(name, what):
    """A program from the settings: a path (relative to the data folder) or a bare name in PATH."""
    path = DATA_DIR / name
    if path.is_file():
        return path
    bare = Path(name).name == name
    found = shutil.which(name) if bare else None
    if found is None:
        sys.exit(f"{what} not found: {path}" + (" (nor in PATH)" if bare else ""))
    return Path(found)


def prepare(config):
    """Set the ffmpeg paths."""
    global FFMPEG, FFPROBE
    exe = find_program(config["global"].get("ffmpeg", "ffmpeg/bin/ffmpeg.exe"), "ffmpeg")
    # ffprobe lies next to ffmpeg and has the same ending (ffmpeg.exe -> ffprobe.exe)
    probe = exe.with_name(exe.name.replace("ffmpeg", "ffprobe"))
    if not probe.is_file():
        sys.exit(f"ffprobe not found: {probe}")
    FFMPEG, FFPROBE = str(exe), str(probe)


# ---------------------------------------------------------------- black pictures and MediaMTX

def make_black_file(camera, black):
    """Create (or overwrite) the black file with the same parameters as the camera clips."""
    target = DATA_DIR / camera["black_file"]
    audio = black.get("audio", True)
    noise = black.get("noise", 0)
    # test_tone: audible beep instead of silence, only to check the sound path
    sound = f"sine=frequency=800:sample_rate={AUDIO_RATE}" if black.get("test_tone") else SILENCE
    temp = target.with_name("new_" + target.name)
    command = [
        FFMPEG, "-loglevel", "error", "-y",
        "-f", "lavfi",
        "-i", f"color=c=black:s={camera['width']}x{camera['height']}:r={camera['fps']}",
        *(["-f", "lavfi", "-i", sound] if audio else []),
        "-t", str(camera["black_seconds"]),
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

    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        sys.exit(f"Could not create {target.name}: {result.stderr.strip()}")
    try:
        os.replace(temp, target)
    except OSError:
        temp.unlink(missing_ok=True)
        if not target.exists():
            sys.exit(f"Could not create {target.name}")
        # a running MediaMTX holds the file open
        log(f"{target.name} is in use, keeping the old file", camera["name"])
        return
    log(f"{target.name} ({camera['width']}x{camera['height']}, {camera['fps']} fps, "
        f"{camera['codec']})", camera["name"])


def port_is_open(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def local_address():
    """The IP address of this PC in the network (the one used to reach the outside)."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        try:
            sock.connect(("192.0.2.1", 9))        # no data is sent
            return sock.getsockname()[0]
        except OSError:
            return socket.gethostname()


def forward_output(stream):
    """Own thread: write every line of MediaMTX into our log (until MediaMTX has ended)."""
    with stream:                  # closed at the end, not left to the garbage collector
        for line in stream:
            log(f"mtx: {line.rstrip()}")


def write_mediamtx_config(cameras, listen, port, extra):
    """One path per camera: the black file loops as long as nothing is sent.

    extra = the [mediamtx] section of the settings: each key replaces our default of the same
    name (so no key appears twice); the paths are always ours."""
    options = {
        "logLevel": "info",
        "writeQueueSize": 4096,          # bigger buffer per reader, against 'reader is too slow'
        "rtsp": True,
        "rtspAddress": f"{listen}:{port}",
        "rtspTransports": ["tcp"],
        **{protocol: False for protocol in ("rtmp", "hls", "webrtc", "srt", "moq", "api")},
    }
    if "paths" in extra:
        sys.exit("[mediamtx]: 'paths' is made by cambridge, remove it")
    options.update(extra)
    # JSON values are valid YAML (strings quoted, true/false, lists)
    lines = ["# generated by cambridge.py at every start - do not edit, use [mediamtx] in the settings"]
    lines += [f"{key}: {json.dumps(value)}" for key, value in options.items()]
    lines.append("paths:")
    for camera in cameras:
        lines += [f"  {camera['name']}:", "    source: publisher", "    alwaysAvailable: true",
                  f"    alwaysAvailableFile: ./{camera['black_file']}"]
    target = DATA_DIR / "mediamtx.generated.yml"
    target.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return target


def start_mediamtx(settings, cameras, extra):
    """Start MediaMTX if it is not running. Return the process, or None if not started here."""
    port = settings.get("rtsp_port", 8554)
    listen = settings.get("rtsp_listen", "127.0.0.1")
    if port_is_open(port):
        log("MediaMTX is already running")
        return None
    exe = find_program(settings.get("mediamtx_exe", "mediamtx/mediamtx.exe"), "MediaMTX")
    log(f"starting MediaMTX on {listen}:{port}")
    config_file = write_mediamtx_config(cameras, listen, port, extra)
    process = subprocess.Popen(
        [str(exe), str(config_file)],
        cwd=DATA_DIR,             # the paths in the config are relative to this folder
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    threading.Thread(target=forward_output, args=(process.stdout,), daemon=True).start()
    for _ in range(50):           # wait up to 10 seconds for the port
        if process.poll() is not None:
            sys.exit("MediaMTX has exited - see the log")
        if port_is_open(port):
            return process
        time.sleep(0.2)
    process.kill()
    sys.exit("MediaMTX did not open its port")


def stop_mediamtx(process):
    """Stop MediaMTX, but only the one this program has started."""
    if process is None:
        return
    process.terminate()
    try:
        process.wait(timeout=5)
    except subprocess.TimeoutExpired:
        process.kill()
    log("MediaMTX stopped")


async def stop_process(process):
    """Ask ffmpeg to end cleanly (it reads "q" from its input), kill it if it does not."""
    if process.returncode is not None:
        return
    try:
        process.stdin.write(b"q")
        await process.stdin.drain()
        await asyncio.wait_for(process.wait(), timeout=5)
    except (OSError, asyncio.TimeoutError):
        process.kill()
        await process.wait()


def log_ffmpeg(errors, name):
    for line in errors.decode(errors="replace").splitlines():
        log(f"ffmpeg: {line}", name)


# ---------------------------------------------------------------- source 1: FTP clips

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


def send_command(clip, camera, audio, found):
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


async def send_ftp_clips(camera, clips, publishing, audio):
    """One task per camera: send its FTP clips one after the other."""
    name = camera["name"]
    gap = camera.get("gap_seconds", 2)
    while True:
        clip = await clips.get()              # waits here until a clip arrives
        async with publishing:                # not while a stream clip of this camera is sending
            log(f"sending {clip.name}", name)
            found = await asyncio.to_thread(audio_format, clip) if audio else None
            sender = await asyncio.create_subprocess_exec(
                *send_command(clip, camera, audio, found),
                stdin=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.PIPE)
            try:
                _, errors = await sender.communicate()
            finally:
                if sender.returncode is None:
                    sender.kill()
            log_ffmpeg(errors, name)
            if sender.returncode != 0:
                log("ffmpeg failed - see the messages above "
                    "(MediaMTX running? clip values in the config correct?)", name)
            else:
                log("done - black again", name)
            await asyncio.sleep(gap)          # black between two clips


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


def start_cleanup(upload_dir, keep_days):
    if keep_days <= 0:             # 0 = never delete
        return
    # safety: never clean a folder that contains the program or the data folder itself
    for folder in (BASE_DIR, DATA_DIR):
        if folder.resolve().is_relative_to(upload_dir):
            sys.exit(f"upload_dir must not be {upload_dir} - cleanup would delete {folder}")
    threading.Thread(target=cleanup_loop, args=(upload_dir, keep_days), daemon=True).start()


def find_camera(filename, cameras):
    """Return the camera whose 'match' text is the beginning of the file name."""
    for camera in cameras:
        if filename.lower().startswith(camera["match"].lower()):
            return camera
    return None


def create_ftp_server(ftp, upload_dir, cameras, deliver):
    """FTP server for the uploads. deliver(camera, clip) is called for each finished clip."""
    from pyftpdlib.authorizers import DummyAuthorizer
    from pyftpdlib.handlers import FTPHandler
    from pyftpdlib.servers import FTPServer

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
            log(f"received {clip.name}", camera["name"])
            deliver(camera, clip)             # returns at once, FTP is not blocked

        # how the camera opens the data connection: helps with new cameras and with Docker
        # (PASV needs the right address, EPSV uses the address of the control connection)
        def ftp_PASV(self, line):
            log(f"FTP {self.remote_ip}: data connection PASV (passive, address from the server)")
            return super().ftp_PASV(line)

        def ftp_EPSV(self, line):
            log(f"FTP {self.remote_ip}: data connection EPSV (passive, address of the connection)")
            return super().ftp_EPSV(line)

        def ftp_PORT(self, line):
            log(f"FTP {self.remote_ip}: data connection PORT (active)")
            return super().ftp_PORT(line)

        def ftp_EPRT(self, line):
            log(f"FTP {self.remote_ip}: data connection EPRT (active)")
            return super().ftp_EPRT(line)

        def on_incomplete_file_received(self, file):
            log(f"incomplete upload removed: {Path(file).name}")
            Path(file).unlink(missing_ok=True)

    authorizer = DummyAuthorizer()
    # Only uploading: e = change folder, l = list, m = create folder, w = store
    # (no download, delete or rename). pyftpdlib warns about "w", which is intended here.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        if ftp["user"] == "anonymous":
            authorizer.add_anonymous(str(upload_dir), perm="elmw")
        else:
            authorizer.add_user(ftp["user"], ftp["password"], str(upload_dir), perm="elmw")
    log(f"FTP login: {ftp['user']}")

    first, last = ftp.get("passive_ports", "50000-50010").split("-")
    UploadHandler.authorizer = authorizer
    UploadHandler.passive_ports = range(int(first), int(last) + 1)
    host = os.environ.get(HOST_ADDRESS_ENV)
    if host:
        # address for the passive data connections, as the cameras see it (the Docker host)
        UploadHandler.masquerade_address = host
        log(f"FTP passive mode answers with {host} ({HOST_ADDRESS_ENV})")
    port = ftp.get("port", 2121)
    log(f"FTP server on port {port}, uploads go to {upload_dir}")
    return FTPServer(("0.0.0.0", port), UploadHandler)


def serve_ftp(server, stop):
    """Own thread: like serve_forever, but ends when 'stop' is set."""
    try:
        while not stop.is_set():
            server.ioloop.loop(timeout=0.5, blocking=False)     # one round of the FTP server
    finally:
        server.close_all()


# ---------------------------------------------------------------- source 2: stream from the hub

class Clip:
    """One stream from the camera: buffered first, sent to MediaMTX once it is wanted."""

    def __init__(self, clips, wanted):
        self.clips = clips
        self.active = wanted          # wanted events that are active right now
        self.confirmed = bool(wanted)
        self.collecting = True        # still reading from the camera
        self.limit_time = None        # when the clip was cut at max_seconds
        self.buffer = asyncio.Queue()     # pieces of the stream, None marks the end
        self.received = 0             # bytes read from the camera so far

    async def run(self):
        loop = asyncio.get_running_loop()
        name = self.clips.name
        times = self.clips.times
        started = loop.time()
        sender = None
        quiet_since = None
        failures = 0
        while True:
            log(f"reading the stream{'' if self.confirmed else ' into the buffer'}", name)
            camera = await asyncio.create_subprocess_exec(
                FFMPEG, "-loglevel", "error", "-rtsp_transport", "tcp", "-timeout", "15000000",
                "-i", self.clips.camera_url, "-c", "copy", "-f", "nut", "pipe:1",
                stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            reader = asyncio.create_task(self.read(camera.stdout))
            errors = asyncio.create_task(camera.stderr.read())
            stopped = False           # True: we ended it, False: the camera stream ended by itself
            try:
                while not reader.done():
                    now = loop.time()
                    if not self.confirmed:
                        if now - started >= times["buffer_seconds"]:
                            log(f"buffer thrown away - no wanted event within {times['buffer_seconds']} s", name)
                            stopped = True
                            break
                    else:
                        if sender is None:
                            log(f"sending to MediaMTX, {now - started:.1f} s after the start of reading", name)
                            sender = asyncio.create_task(self.send())
                        if self.active:
                            quiet_since = None
                        elif quiet_since is None:
                            quiet_since = now
                        if quiet_since is not None and now - quiet_since >= times["follow_seconds"]:
                            log(f"camera stream stopped ({times['follow_seconds']} s without event)", name)
                            stopped = True
                            break
                        if times["max_seconds"] and now - started >= times["max_seconds"]:
                            log(f"camera stream stopped (limit of {times['max_seconds']} s)", name)
                            if times["pause_seconds"]:
                                log(f"pause: no new stream for {times['pause_seconds']} s", name)
                            self.limit_time = now
                            stopped = True
                            break
                    await asyncio.wait([reader], timeout=0.2)
            finally:
                if stopped or self.received:
                    self.collecting = False     # a new event starts a new clip
                await stop_process(camera)
                await reader
                log_ffmpeg(await errors, name)
            # the hub sometimes refuses a stream that is opened right after another one ended
            # (454 Session Not Found): nothing was received, so try again a moment later
            if stopped or self.received or failures >= OPEN_RETRIES:
                break
            if not self.confirmed and loop.time() - started >= times["buffer_seconds"]:
                break                 # nobody wanted it in time
            failures += 1
            log(f"could not open the camera stream - new try {failures} of {OPEN_RETRIES} in 1 s", name)
            await asyncio.sleep(1)
        self.collecting = False
        self.buffer.put_nowait(None)  # marks the end for the sender
        if sender is None and self.confirmed:
            sender = asyncio.create_task(self.send())
        if sender is not None:
            await sender              # sends the rest of the buffer

    async def read(self, stream):
        while data := await stream.read(65536):
            self.received += len(data)
            self.buffer.put_nowait(data)

    async def send(self):
        name = self.clips.name
        async with self.clips.publishing:     # only one clip at a time sends to MediaMTX
            data = await self.buffer.get()
            if data is None:
                return
            # -re: in normal speed, so the buffered part is not rushed through
            sender = await asyncio.create_subprocess_exec(
                FFMPEG, "-loglevel", "error", "-re", "-f", "nut", "-i", "pipe:0",
                "-c", "copy", "-f", "rtsp", "-rtsp_transport", "tcp", self.clips.address,
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            errors = asyncio.create_task(sender.stderr.read())
            try:
                while data is not None:
                    sender.stdin.write(data)
                    await sender.stdin.drain()
                    data = await self.buffer.get()
                sender.stdin.close()
                await asyncio.wait_for(sender.wait(), timeout=90)
            except (OSError, asyncio.TimeoutError) as error:
                log(f"sending failed: {type(error).__name__}", name)
            finally:
                if sender.returncode is None:
                    sender.kill()
                    await sender.wait()
                log_ffmpeg(await errors, name)
            log("black again", name)


class Clips:
    """Decides on each event whether a new clip starts or the running one goes on."""

    def __init__(self, camera, camera_url, publishing):
        self.name = camera["name"]
        self.camera_url = camera_url
        self.address = camera["url"]
        self.types = camera["types"]
        self.times = camera["times"]
        self.publishing = publishing
        self.clip = None
        self.tasks = set()

    def update(self, active, new):
        wanted = active & self.types
        if self.clip is not None and self.clip.collecting:
            self.clip.active = wanted
            if new & self.types:
                self.clip.confirmed = True
        elif new & self.types or "motion" in new:
            self.start(wanted)

    def wake(self, active):
        """The camera has just woken up."""
        if self.clip is None or not self.clip.collecting:
            self.start(active & self.types)

    def start(self, wanted):
        if not wanted and not self.times["buffer_seconds"]:
            return                    # buffer switched off: only events from the list start a clip
        if self.clip is not None and self.clip.limit_time is not None:
            left = self.clip.limit_time + self.times["pause_seconds"] - asyncio.get_running_loop().time()
            if left > 0:
                log(f"pause for another {left:.0f} s - nothing sent", self.name)
                return
        self.clip = Clip(self, wanted)
        task = asyncio.create_task(self.clip.run())
        self.tasks.add(task)
        task.add_done_callback(self.finished)

    def finished(self, task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log(f"clip failed: {task.exception()!r}", self.name)
            if self.clip is not None:
                self.clip.collecting = False      # the next event starts a new one

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)


def active_events(host, channel):
    """Names of all events that are active on this channel right now."""
    events = set()
    if host.motion_detected(channel):
        events.add("motion")
    if host.visitor_detected(channel):
        events.add("visitor")
    for kind in host.ai_supported_types(channel):     # e.g. people, vehicle, dog_cat
        if host.ai_detected(kind, channel):
            events.add(kind)
    return events


async def connect(ip, user, password, quit_requested):
    """Connect to a hub. After a reboot the network may not be ready yet, so try again."""
    from reolink_aio.api import Host
    while not quit_requested.is_set():
        host = Host(ip, user, password)
        try:
            log(f"connecting to {ip} ...")
            await host.get_host_data()
            return host
        except Exception as error:
            log(f"no connection to {ip}: {error} - next try in {RETRY_SECONDS} s")
            try:
                await host.logout()
            except Exception:
                pass
        for _ in range(RETRY_SECONDS * 2):
            if quit_requested.is_set():
                break
            await asyncio.sleep(0.5)
    return None


def watch(host, camera, clips):
    """Register the event callbacks of one camera. Returns the function to call after subscribing."""
    name, channel = camera["name"], camera["channel"]
    if channel not in host.channels:
        names = ", ".join(f"{ch} = {host.camera_name(ch)}" for ch in host.channels)
        raise RuntimeError(f"{name}: no channel {channel} on {camera['ip']} - it has: {names}")

    last = active_events(host, channel)
    asleep = None
    stale = set()                 # still reported although the camera went to sleep

    def on_event():
        nonlocal last, stale
        reported = active_events(host, channel)
        stale &= reported         # valid again as soon as its end has arrived
        now = reported - stale
        new, gone = now - last, last - now
        last = now
        for event in sorted(gone):
            log(f"{event} end", name)
        for event in sorted(new):
            note = "" if event in clips.types else " (buffer only)" if event == "motion" else " (ignored)"
            log(f"{event} START{note}", name)
        clips.update(now, new)

    def on_sleep():
        nonlocal asleep, last, stale
        state = host.sleeping(channel)
        if state == asleep:
            return
        woke_up = asleep is True and not state     # not for the state found at the start
        asleep = state
        log("sleeping" if state else "awake", name)
        if woke_up:
            clips.wake(last)
        elif state and last:
            # a sleeping camera sees nothing: do not wait for an end that may never come
            stale |= last
            for event in sorted(last):
                log(f"{event} end (camera sleeps)", name)
            last = set()
            clips.update(last, set())

    host.baichuan.register_callback(f"events_{name}", on_event, EVENT_PUSH, channel)
    host.baichuan.register_callback(f"sleep_{name}", on_sleep, SLEEP_PUSH, channel)
    return on_sleep


async def run_hub(ip, user, password, cameras, clips_by_name, quit_requested):
    """One task per hub: all stream cameras with the same ip, user and password share it."""
    host = await connect(ip, user, password, quit_requested)
    if host is None:
        return
    try:
        starts = [watch(host, camera, clips_by_name[camera["name"]]) for camera in cameras]
        await host.baichuan.subscribe_events()
        for start in starts:
            start()
        log(f"ready - waiting for events of {', '.join(c['name'] for c in cameras)}")
        while not quit_requested.is_set():
            await asyncio.sleep(0.5)
    finally:
        try:
            await host.baichuan.unsubscribe_events()
            await host.logout()
        except Exception as error:
            log(f"logout of {ip} failed: {error}")


# ---------------------------------------------------------------- main

async def run_bridge(config, quit_requested):
    settings, cameras = config["global"], config["camera"]
    audio = config["black"].get("audio", True)
    ftp_cameras = [c for c in cameras if c["upload_type"] == "ftp"]
    stream_cameras = [c for c in cameras if c["upload_type"] == "rtsp"]

    for camera in cameras:
        make_black_file(camera, config["black"])
    mediamtx = start_mediamtx(settings, cameras, config.get("mediamtx", {}))

    publishing = {c["name"]: asyncio.Lock() for c in cameras}    # one clip at a time per camera
    tasks, ftp_stop, ftp_thread, clips_list = [], threading.Event(), None, []
    loop = asyncio.get_running_loop()
    try:
        if ftp_cameras:
            ftp = config.get("ftp", {})
            upload_dir = (DATA_DIR / ftp.get("upload_dir", "ftp_upload")).resolve()
            upload_dir.mkdir(parents=True, exist_ok=True)
            start_cleanup(upload_dir, settings.get("keep_days", 14))
            queues = {c["name"]: asyncio.Queue() for c in ftp_cameras}
            for camera in ftp_cameras:
                tasks.append(asyncio.create_task(
                    send_ftp_clips(camera, queues[camera["name"]], publishing[camera["name"]], audio)))
            server = create_ftp_server(
                ftp, upload_dir, ftp_cameras,
                lambda camera, clip: loop.call_soon_threadsafe(queues[camera["name"]].put_nowait, clip))
            ftp_thread = threading.Thread(target=serve_ftp, args=(server, ftp_stop), daemon=True)
            ftp_thread.start()

        clips_by_name = {}
        hubs = {}                     # (ip, user, password) -> cameras
        for camera in stream_cameras:
            password = quote(camera["password"], safe="")     # special characters must be encoded in a URL
            camera_url = (f"rtsp://{quote(camera['user'], safe='')}:{password}@{camera['ip']}:"
                          f"{camera['hub_port']}{camera['hub_path']}")
            clips = Clips(camera, camera_url, publishing[camera["name"]])
            clips_by_name[camera["name"]] = clips
            clips_list.append(clips)
            hubs.setdefault((camera["ip"], camera["user"], camera["password"]), []).append(camera)
            log("sending on: {}; buffer {buffer_seconds} s, follow {follow_seconds} s, "
                "max {max_seconds} s, pause {pause_seconds} s".format(
                    ", ".join(sorted(camera["types"])), **camera["times"]), camera["name"])
        for (ip, user, password), group in hubs.items():
            tasks.append(asyncio.create_task(
                run_hub(ip, user, password, group, clips_by_name, quit_requested)))

        listen = settings.get("rtsp_listen", "127.0.0.1")
        if listen in ("0.0.0.0", "::"):           # other PCs may connect: show our own address
            # in Docker local_address() is the container's; the host's comes from outside
            host = os.environ.get(HOST_ADDRESS_ENV) or local_address()
            for camera in cameras:
                log(f"address for Blue Iris on another PC: "
                    f"rtsp://{host}:{settings.get('rtsp_port', 8554)}/{camera['name']}", camera["name"])
        for camera in cameras:
            log(f"address for Blue Iris / VLC on this PC: {camera['url']}", camera["name"])
        log("ready - press Ctrl+C to stop")
        while not quit_requested.is_set():
            for task in tasks:
                if task.done() and not task.cancelled() and task.exception() is not None:
                    raise task.exception()
            if ftp_thread is not None and not ftp_thread.is_alive():
                raise RuntimeError("the FTP server has stopped - see the log")
            await asyncio.sleep(0.5)
    finally:
        quit_requested.set()          # lets the hub tasks log out
        ftp_stop.set()
        hub_tasks = [t for t in tasks if t.get_coro().__name__ == "run_hub"]
        if hub_tasks:
            await asyncio.wait(hub_tasks, timeout=15)
        for task in tasks:
            task.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        for clips in clips_list:
            await clips.close()
        if ftp_thread is not None:
            ftp_thread.join(timeout=5)
        stop_mediamtx(mediamtx)
        log("stopped")


def parse_arguments():
    import argparse
    parser = argparse.ArgumentParser(prog="cambridge", description="Battery cameras as RTSP cameras.")
    parser.add_argument("--terminal", action="store_true",
                        help="keep the console (default on Windows: icon next to the clock)")
    parser.add_argument("--config", type=Path, default=None,
                        help="settings file (default: cambridge.toml in the script folder)")
    parser.add_argument("--data", type=Path, default=None,
                        help="folder for uploads, black files, generated config and log "
                             "(default: script folder)")
    args = parser.parse_args()
    args.tray = os.name == "nt" and not args.terminal
    return args


def main(args):
    global DATA_DIR
    if args.data is not None:
        DATA_DIR = args.data.resolve()
        DATA_DIR.mkdir(parents=True, exist_ok=True)
    config_file = args.config or BASE_DIR / "cambridge.toml"
    # the log file name is in the settings: read them quietly first
    log_name = "cambridge.log"
    if config_file.exists():
        log_name = read_toml(config_file).get("global", {}).get("log", log_name)
    log_file = DATA_DIR / log_name
    setup_logging(log_file)
    log("cambridge starting")
    config = load_config(config_file)
    prepare(config)

    quit_requested = threading.Event()
    tray = None
    if args.tray:
        sys.path.insert(0, str(BASE_DIR))
        import tray               # only needed here (pystray, Pillow)
        quit_requested = tray.start(NAME, log_file, DATA_DIR)
    # docker stop (and service managers) send SIGTERM: stop cleanly, log out of the hubs
    signal.signal(signal.SIGTERM, lambda *_: (log("SIGTERM - stopping"), quit_requested.set()))
    try:
        asyncio.run(run_bridge(config, quit_requested))
    except KeyboardInterrupt:
        pass
    finally:
        if tray is not None:
            tray.stop()


def run():
    """In tray mode the console is hidden: show it again if something goes wrong."""
    args = parse_arguments()
    if not args.tray:
        main(args)
        return
    try:
        main(args)
    except (Exception, SystemExit) as error:
        if isinstance(error, SystemExit) and error.code in (None, 0):
            raise
        logging.getLogger(NAME).error("stopped: %s", error, exc_info=not isinstance(error, SystemExit))
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 9)
        print(f"cambridge stopped: {error}")
        input("Press Enter to close")


if __name__ == "__main__":
    run()
