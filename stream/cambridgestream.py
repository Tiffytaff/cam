"""cambridgestream: show a Reolink battery camera on a Home Hub as a normal RTSP camera.

Without an event MediaMTX shows a black picture. When the camera wakes up or reports motion,
the stream is pulled into a buffer. If an event type from [events] is there or follows within
a few seconds, buffer and live stream are sent to MediaMTX, otherwise the buffer is thrown away.

Usage:  .venv\\Scripts\\python.exe cambridgestream.py [--tray] [record]
        --tray: hide the console and show an icon next to the clock (see tray.py)
        record: also save the viewer picture and every thrown away buffer to samples\\
Settings:  cambridgestream.toml        Log:  cambridgestream.log
Address:   rtsp://127.0.0.1:8556/magic2
"""
import asyncio
import logging
import logging.handlers
import os
import socket
import subprocess
import sys
import threading
import time
import tomllib
from pathlib import Path
from urllib.parse import quote

from reolink_aio.api import Host

BASE_DIR = Path(__file__).parent
CONFIG = BASE_DIR / "cambridgestream.toml"
LOG_FILE = BASE_DIR / "cambridgestream.log"
FFMPEG = str(BASE_DIR / "ffmpeg" / "bin" / "ffmpeg.exe")
MEDIAMTX = BASE_DIR / "mediamtx" / "mediamtx.exe"
MEDIAMTX_CONFIG = BASE_DIR / "mediamtx.yml"
BLACK_FILE = BASE_DIR / "black_magic2.mp4"     # this name is also in mediamtx.yml
STREAM_PATH = "magic2"

EVENT_PUSH = 33                   # message number of motion / AI / visitor events
SLEEP_PUSH = 145                  # message number of the online / sleep status of the cameras
RETRY_SECONDS = 30                # hub not reachable at the start: try again after this time

# defaults, can be changed in cambridgestream.toml
SETTINGS = {
    "buffer_seconds": 6,          # [stream], 0 switches each of these off
    "follow_seconds": 4,
    "max_seconds": 60,
    "pause_seconds": 60,
}
DEFAULT_TYPES = ["people", "dog_cat"]          # [events] types
DEFAULT_PORT = 8556                            # [output] port
DEFAULT_VIDEO = {"width": 1920, "height": 1080, "fps": 15}    # [video], like the camera
BLACK_SECONDS = 30
BLACK_NOISE = 3                   # a completely still picture made Blue Iris reconnect
AUDIO_RATE = 16000                # like the camera: AAC, mono


def log(text):
    logging.getLogger("cambridgestream").info(text)


class HideSecrets(logging.Formatter):
    """No password in the console or in the log file, whoever wrote the message."""

    secrets = ()

    def format(self, record):
        text = super().format(record)
        for secret in self.secrets:
            text = text.replace(secret, "***")
        return text


def setup_logging():
    """All messages go to the console and to a log file (5 files of 5 MB at most)."""
    handlers = [
        logging.StreamHandler(),
        logging.handlers.RotatingFileHandler(LOG_FILE, maxBytes=5_000_000, backupCount=4, encoding="utf-8"),
    ]
    formatter = HideSecrets("%(asctime)s %(message)s", "%Y-%m-%d %H:%M:%S")
    for handler in handlers:
        handler.setFormatter(formatter)
    logging.basicConfig(level=logging.WARNING, handlers=handlers)
    logging.getLogger("cambridgestream").setLevel(logging.INFO)


def load_config():
    if not CONFIG.exists():
        sys.exit("cambridgestream.toml is missing - run setup.bat and fill it in")
    with open(CONFIG, "rb") as file:
        config = tomllib.load(file)
    if not config["hub"]["password"]:
        sys.exit("Please enter the password of the hub in cambridgestream.toml")
    return config


# ---------------------------------------------------------------- black picture and MediaMTX

def make_black_file(video):
    """Create the black file with the same parameters as the camera stream."""
    temp = BLACK_FILE.with_name("new_" + BLACK_FILE.name)
    command = [
        FFMPEG, "-loglevel", "error", "-y",
        "-f", "lavfi", "-i", f"color=c=black:s={video['width']}x{video['height']}:r={video['fps']}",
        "-f", "lavfi", "-i", f"anullsrc=r={AUDIO_RATE}:cl=mono",
        "-t", str(BLACK_SECONDS),
        "-vf", f"noise=alls={BLACK_NOISE}:allf=t",
        "-c:v", "libx264", "-preset", "veryfast", "-pix_fmt", "yuv420p",
        "-g", str(video["fps"] * 2), "-bf", "0",       # no B-frames, like the camera
        "-c:a", "aac", str(temp),
    ]
    result = subprocess.run(command, capture_output=True, text=True, errors="replace")
    if result.returncode != 0:
        sys.exit(f"Could not create {BLACK_FILE.name}: {result.stderr.strip()}")
    os.replace(temp, BLACK_FILE)
    log(f"{BLACK_FILE.name} created ({video['width']}x{video['height']}, {video['fps']} fps)")


def port_is_open(port):
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", port)) == 0


def forward_output(stream):
    """Own thread: write every line of MediaMTX into our log."""
    for line in stream:
        log(f"mtx: {line.rstrip()}")


def start_mediamtx(port):
    log("starting MediaMTX")
    process = subprocess.Popen(
        [str(MEDIAMTX), str(MEDIAMTX_CONFIG)],
        cwd=BASE_DIR,             # the paths in mediamtx.yml are relative to this folder
        env={**os.environ, "MTX_RTSPADDRESS": f"127.0.0.1:{port}"},
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace",
    )
    threading.Thread(target=forward_output, args=(process.stdout,), daemon=True).start()
    for _ in range(50):           # wait up to 10 seconds for the port
        if process.poll() is not None:
            sys.exit("MediaMTX has exited - see cambridgestream.log")
        if port_is_open(port):
            return process
        time.sleep(0.2)
    process.kill()
    sys.exit("MediaMTX did not open its port")


# ---------------------------------------------------------------- recordings for testing

def samples_file(prefix):
    target = BASE_DIR / "samples" / f"{prefix}_{time.strftime('%Y%m%d_%H%M%S')}.mkv"
    target.parent.mkdir(exist_ok=True)
    return target


def start_recording(address):
    """Record what a viewer of MediaMTX gets, to look at it later."""
    target = samples_file("viewer")
    log(f"recording the viewer picture to {target.name}")
    return subprocess.Popen(
        [FFMPEG, "-loglevel", "error", "-y", "-rtsp_transport", "tcp", "-i", address,
         "-c", "copy", str(target)],
        stdin=subprocess.PIPE,
    )


def stop_recording(process):
    try:
        process.communicate(b"q", timeout=5)     # asks ffmpeg to close the file cleanly
    except subprocess.TimeoutExpired:
        process.kill()


# ---------------------------------------------------------------- camera stream

async def stop_process(process):
    if process.returncode is not None:
        return
    try:
        process.stdin.write(b"q")     # asks ffmpeg to end cleanly
        await process.stdin.drain()
        await asyncio.wait_for(process.wait(), timeout=5)
    except (OSError, asyncio.TimeoutError):
        process.kill()
        await process.wait()


def log_ffmpeg(errors):
    for line in errors.decode(errors="replace").splitlines():
        log(f"ffmpeg: {line}")


class Clip:
    """One stream from the camera: buffered first, sent to MediaMTX once it is wanted."""

    def __init__(self, clips, wanted):
        self.clips = clips
        self.active = wanted          # wanted events that are active right now
        self.confirmed = bool(wanted)
        self.collecting = True        # still reading from the camera
        self.limit_time = None        # when the clip was cut at max_seconds
        self.buffer = asyncio.Queue()     # pieces of the stream, None marks the end

    async def run(self):
        loop = asyncio.get_running_loop()
        times = self.clips.times
        started = loop.time()
        log(f"reading the stream{'' if self.confirmed else ' into the buffer'}")
        camera = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-rtsp_transport", "tcp", "-timeout", "15000000",
            "-i", self.clips.camera_url, "-c", "copy", "-f", "nut", "pipe:1",
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        reader = asyncio.create_task(self.read(camera.stdout))
        errors = asyncio.create_task(camera.stderr.read())
        sender = None
        quiet_since = None
        try:
            while not reader.done():
                now = loop.time()
                if not self.confirmed:
                    if now - started >= times["buffer_seconds"]:
                        log(f"buffer thrown away - no wanted event within {times['buffer_seconds']} s")
                        break
                else:
                    if sender is None:
                        log(f"sending to MediaMTX, {now - started:.1f} s after the start of reading")
                        sender = asyncio.create_task(self.send())
                    if self.active:
                        quiet_since = None
                    elif quiet_since is None:
                        quiet_since = now
                    if quiet_since is not None and now - quiet_since >= times["follow_seconds"]:
                        log(f"camera stream stopped ({times['follow_seconds']} s without event)")
                        break
                    if times["max_seconds"] and now - started >= times["max_seconds"]:
                        log(f"camera stream stopped (limit of {times['max_seconds']} s)")
                        if times["pause_seconds"]:
                            log(f"pause: no new stream for {times['pause_seconds']} s")
                        self.limit_time = now
                        break
                await asyncio.wait([reader], timeout=0.2)
        finally:
            self.collecting = False
            await stop_process(camera)
            await reader
            log_ffmpeg(await errors)
        if sender is None and self.confirmed:
            sender = asyncio.create_task(self.send())
        if sender is not None:
            await sender              # sends the rest of the buffer
        elif self.clips.record:
            await self.save_buffer()

    async def read(self, stream):
        while data := await stream.read(65536):
            self.buffer.put_nowait(data)
        self.buffer.put_nowait(None)

    async def send(self):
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
                log(f"sending failed: {type(error).__name__}")
            finally:
                if sender.returncode is None:
                    sender.kill()
                    await sender.wait()
                log_ffmpeg(await errors)
            log("black again")

    async def save_buffer(self):
        """Keep a thrown away buffer as a file, to see later what was on it."""
        pieces = []
        while (data := await self.buffer.get()) is not None:
            pieces.append(data)
        if not pieces:
            return
        target = samples_file("discarded")
        converter = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-y", "-f", "nut", "-i", "pipe:0", "-c", "copy", str(target),
            stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        _, errors = await converter.communicate(b"".join(pieces))
        log_ffmpeg(errors)
        if target.exists():
            log(f"thrown away buffer saved as {target.name}")


class Clips:
    """Decides on each event whether a new clip starts or the running one goes on."""

    def __init__(self, camera_url, address, types, times, record):
        self.camera_url = camera_url
        self.address = address
        self.types = types
        self.times = times
        self.record = record
        self.publishing = asyncio.Lock()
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
                log(f"pause for another {left:.0f} s - nothing sent")
                return
        self.clip = Clip(self, wanted)
        task = asyncio.create_task(self.clip.run())
        self.tasks.add(task)
        task.add_done_callback(self.finished)

    def finished(self, task):
        self.tasks.discard(task)
        if not task.cancelled() and task.exception() is not None:
            log(f"clip failed: {task.exception()!r}")
            if self.clip is not None:
                self.clip.collecting = False      # the next event starts a new one

    async def close(self):
        for task in self.tasks:
            task.cancel()
        await asyncio.gather(*self.tasks, return_exceptions=True)


# ---------------------------------------------------------------- events of the hub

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


async def connect(hub, quit_requested):
    """Connect to the hub. After a reboot the network may not be ready yet, so try again."""
    while not quit_requested.is_set():
        host = Host(hub["ip"], hub["user"], hub["password"])
        try:
            log(f"connecting to the hub {hub['ip']} ...")
            await host.get_host_data()
            return host
        except Exception as error:
            log(f"no connection: {error} - next try in {RETRY_SECONDS} s")
            try:
                await host.logout()
            except Exception:
                pass
        for _ in range(RETRY_SECONDS * 2):
            if quit_requested.is_set():
                break
            await asyncio.sleep(0.5)
    return None


async def watch(host, name, clips, quit_requested):
    """Listen to the events of one camera until "Quit" or Ctrl+C."""
    channel = next((ch for ch in host.channels if host.camera_name(ch) == name), None)
    if channel is None:
        names = ", ".join(host.camera_name(ch) for ch in host.channels)
        sys.exit(f"no camera named '{name}' - the hub has: {names}")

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
            log(f"{name}: {event} end")
        for event in sorted(new):
            note = "" if event in clips.types else " (buffer only)" if event == "motion" else " (ignored)"
            log(f"{name}: {event} START{note}")
        clips.update(now, new)

    def on_sleep():
        nonlocal asleep, last, stale
        state = host.sleeping(channel)
        if state == asleep:
            return
        woke_up = asleep is True and not state     # not for the state found at the start
        asleep = state
        log(f"{name}: {'sleeping' if state else 'awake'}")
        if woke_up:
            clips.wake(last)
        elif state and last:
            # a sleeping camera sees nothing: do not wait for an end that may never come
            stale |= last
            for event in sorted(last):
                log(f"{name}: {event} end (camera sleeps)")
            last = set()
            clips.update(last, set())

    host.baichuan.register_callback("events", on_event, EVENT_PUSH, channel)
    host.baichuan.register_callback("sleep", on_sleep, SLEEP_PUSH, channel)
    await host.baichuan.subscribe_events()
    on_sleep()
    log(f"ready - waiting for events of {name}")
    while not quit_requested.is_set():
        await asyncio.sleep(0.5)


async def run_bridge(config, quit_requested):
    hub, rtsp = config["hub"], config["rtsp"]
    password = quote(hub["password"], safe="")     # special characters must be encoded in a URL
    HideSecrets.secrets = (hub["password"], password)
    camera_url = f"rtsp://{quote(hub['user'], safe='')}:{password}@{hub['ip']}:{rtsp['port']}{rtsp['sub']}"
    types = set(config.get("events", {}).get("types", DEFAULT_TYPES))
    times = {key: config.get("stream", {}).get(key, value) for key, value in SETTINGS.items()}
    port = config.get("output", {}).get("port", DEFAULT_PORT)
    address = f"rtsp://127.0.0.1:{port}/{STREAM_PATH}"
    record = "record" in sys.argv

    if port_is_open(port):
        sys.exit(f"port {port} is in use - is cambridgestream already running?")
    make_black_file({**DEFAULT_VIDEO, **config.get("video", {})})
    mediamtx = start_mediamtx(port)
    recording = start_recording(address) if record else None
    clips = Clips(camera_url, address, types, times, record)
    host = None
    try:
        log(f"address for Blue Iris / VLC: {address}")
        log(f"sending on: {', '.join(sorted(types))}")
        log("buffer {buffer_seconds} s, follow {follow_seconds} s, max {max_seconds} s, "
            "pause {pause_seconds} s".format(**times))
        host = await connect(hub, quit_requested)
        if host is not None:
            await watch(host, config["camera"]["name"], clips, quit_requested)
    finally:
        await clips.close()
        if host is not None:
            try:
                await host.baichuan.unsubscribe_events()
                await host.logout()
            except Exception as error:
                log(f"logout failed: {error}")
        if recording is not None:
            stop_recording(recording)
        mediamtx.terminate()
        log("stopped")


def main():
    setup_logging()
    log("cambridgestream starting")
    config = load_config()
    quit_requested = threading.Event()
    tray = None
    if "--tray" in sys.argv:
        import tray               # only needed here (pystray, Pillow)
        quit_requested = tray.start("cambridgestream", LOG_FILE, BASE_DIR)
    try:
        asyncio.run(run_bridge(config, quit_requested))
    except KeyboardInterrupt:
        pass
    finally:
        if tray is not None:
            tray.stop()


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
        logging.getLogger("cambridgestream").error(
            "stopped: %s", error, exc_info=not isinstance(error, SystemExit))
        import ctypes
        ctypes.windll.user32.ShowWindow(ctypes.windll.kernel32.GetConsoleWindow(), 9)
        print(f"cambridgestream stopped: {error}")
        input("Press Enter to close")


if __name__ == "__main__":
    run()
