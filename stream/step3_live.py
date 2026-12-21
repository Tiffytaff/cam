"""Stream version, step 3: on an event send the live stream to MediaMTX for a while.

When the camera wakes up or reports motion, the stream is pulled into a buffer. If an event
type from [events] of config.toml is there or follows within a few seconds, buffer and live stream are sent to MediaMTX,
otherwise the buffer is thrown away. (With "motion" in [events], motion sends at once.) Without an event MediaMTX shows the black picture.
Also shows when the camera sleeps or wakes.
Usage:  ..\\.venv\\Scripts\\python.exe step3_live.py [sub|main] [record]     (default: sub)
record: also save what a viewer gets (black and events) to samples\\viewer_<time>.mkv
and every thrown away buffer to samples\\discarded_<time>.mkv
Watch with VLC:  rtsp://127.0.0.1:8554/magic2
Starts MediaMTX if it is not running. Do not run together with cam_bridge.py. Stop with Ctrl+C.
"""
import asyncio
import socket
import subprocess
import sys
import time
from urllib.parse import quote

from reolink_aio.api import Host

from step1_events import EVENT_PUSH, active_events, load_config, log
from step2_probe import BASE_DIR, FFMPEG

SLEEP_PUSH = 145                  # message number of the online / sleep status of the cameras
MEDIAMTX = BASE_DIR.parent / "mediamtx" / "mediamtx.exe"
MEDIAMTX_CONFIG = BASE_DIR.parent / "mediamtx.yml"
MEDIAMTX_PORT = 8554
TARGET = f"rtsp://127.0.0.1:{MEDIAMTX_PORT}/magic2"
# defaults, can be changed in [stream] of config.toml; 0 switches each of them off
CONFIRM_SECONDS = 6               # wake-up or motion: wait this long for a wanted event
FOLLOW_SECONDS = 4                # keep the stream this long after the last wanted event
MAX_SECONDS = 60                  # never longer than this, saves the battery
PAUSE_SECONDS = 60                # no new clip for this long after one reached the limit
DEFAULT_TYPES = ["people", "dog_cat"]     # if config.toml has no [events] section


def port_is_open():
    with socket.socket() as sock:
        sock.settimeout(0.5)
        return sock.connect_ex(("127.0.0.1", MEDIAMTX_PORT)) == 0


async def start_mediamtx():
    """Start MediaMTX if it is not running. Return the process, or None if not started here."""
    if port_is_open():
        log("MediaMTX is already running")
        return None
    log("starting MediaMTX")
    # the paths in mediamtx.yml are relative to its folder
    process = subprocess.Popen([str(MEDIAMTX), str(MEDIAMTX_CONFIG)], cwd=MEDIAMTX_CONFIG.parent)
    for _ in range(50):
        if process.poll() is not None:
            sys.exit("MediaMTX has exited - see the message above")
        if port_is_open():
            return process
        await asyncio.sleep(0.2)
    process.kill()
    sys.exit("MediaMTX does not answer")


def start_recording():
    """Record what a viewer of MediaMTX gets, to look at it later."""
    target = BASE_DIR / "samples" / f"viewer_{time.strftime('%Y%m%d_%H%M%S')}.mkv"
    target.parent.mkdir(exist_ok=True)
    log(f"recording the viewer picture to {target.name}")
    return subprocess.Popen(
        [FFMPEG, "-loglevel", "error", "-y", "-rtsp_transport", "tcp", "-i", TARGET,
         "-c", "copy", str(target)],
        stdin=subprocess.PIPE,
    )


def stop_recording(process):
    try:
        process.communicate(b"q", timeout=5)     # asks ffmpeg to close the file cleanly
    except subprocess.TimeoutExpired:
        process.kill()


class Clip:
    """One stream from the camera: buffered first, sent to MediaMTX once it is wanted."""

    def __init__(self, url, secrets, publishing, wanted, keep_discarded):
        self.keep_discarded = keep_discarded
        self.url = url
        self.secrets = secrets
        self.publishing = publishing  # lock: only one clip at a time sends to MediaMTX
        self.active = wanted          # wanted events that are active right now
        self.confirmed = bool(wanted)
        self.collecting = True        # still reading from the camera
        self.limit_time = None        # when the clip was cut at MAX_SECONDS
        self.buffer = asyncio.Queue()     # pieces of the stream, None marks the end

    async def run(self):
        loop = asyncio.get_running_loop()
        started = loop.time()
        log(f"reading the stream{'' if self.confirmed else ' into the buffer'}")
        camera = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-rtsp_transport", "tcp", "-timeout", "15000000",
            "-i", self.url, "-c", "copy", "-f", "nut", "pipe:1",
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
                    if now - started >= CONFIRM_SECONDS:
                        log(f"buffer thrown away - no wanted event within {CONFIRM_SECONDS} s")
                        break
                else:
                    if sender is None:
                        log(f"sending to MediaMTX, {now - started:.1f} s after the start of reading")
                        sender = asyncio.create_task(self.send())
                    if self.active:
                        quiet_since = None
                    elif quiet_since is None:
                        quiet_since = now
                    if quiet_since is not None and now - quiet_since >= FOLLOW_SECONDS:
                        log(f"camera stream stopped ({FOLLOW_SECONDS} s without event)")
                        break
                    if MAX_SECONDS and now - started >= MAX_SECONDS:
                        log(f"camera stream stopped (limit of {MAX_SECONDS} s)")
                        if PAUSE_SECONDS:
                            log(f"pause: no new stream for {PAUSE_SECONDS} s")
                        self.limit_time = now
                        break
                await asyncio.wait([reader], timeout=0.2)
        finally:
            self.collecting = False
            await stop(camera)
            await reader
            self.report((await errors).decode(errors="replace"))
        if sender is None and self.confirmed:
            sender = asyncio.create_task(self.send())
        if sender is not None:
            await sender              # sends the rest of the buffer
        elif self.keep_discarded:
            await self.save_buffer()

    async def save_buffer(self):
        """Keep a thrown away buffer as a file, to see later what was on it."""
        pieces = []
        while (data := await self.buffer.get()) is not None:
            pieces.append(data)
        if not pieces:
            return
        target = BASE_DIR / "samples" / f"discarded_{time.strftime('%Y%m%d_%H%M%S')}.mkv"
        target.parent.mkdir(exist_ok=True)
        converter = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-y", "-f", "nut", "-i", "pipe:0", "-c", "copy", str(target),
            stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        _, errors = await converter.communicate(b"".join(pieces))
        self.report(errors.decode(errors="replace"))
        if target.exists():
            log(f"thrown away buffer saved as {target.name}")

    async def read(self, stream):
        while data := await stream.read(65536):
            self.buffer.put_nowait(data)
        self.buffer.put_nowait(None)

    async def send(self):
        async with self.publishing:
            data = await self.buffer.get()
            if data is None:
                return
            # -re: in normal speed, so the buffered part is not rushed through
            sender = await asyncio.create_subprocess_exec(
                FFMPEG, "-loglevel", "error", "-re", "-f", "nut", "-i", "pipe:0",
                "-c", "copy", "-f", "rtsp", "-rtsp_transport", "tcp", TARGET,
                stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            )
            errors = asyncio.create_task(sender.stderr.read())
            try:
                while data is not None:
                    sender.stdin.write(data)
                    await sender.stdin.drain()
                    data = await self.buffer.get()
                sender.stdin.close()
                await asyncio.wait_for(sender.wait(), timeout=MAX_SECONDS + 30)
            except (OSError, asyncio.TimeoutError) as error:
                log(f"sending failed: {type(error).__name__}")
            finally:
                if sender.returncode is None:
                    sender.kill()
                    await sender.wait()
                self.report((await errors).decode(errors="replace"))
            log("black again")

    def report(self, text):
        # never show the password, also not inside error messages
        for secret in self.secrets:
            text = text.replace(secret, "***")
        for line in text.splitlines():
            log(f"ffmpeg: {line}")


async def stop(process):
    if process.returncode is not None:
        return
    try:
        process.stdin.write(b"q")     # asks ffmpeg to end cleanly
        await process.stdin.drain()
        await asyncio.wait_for(process.wait(), timeout=5)
    except (OSError, asyncio.TimeoutError):
        process.kill()
        await process.wait()


class Clips:
    """Decides on each event whether a new clip starts or the running one goes on."""

    def __init__(self, url, secrets, types, keep_discarded):
        self.keep_discarded = keep_discarded
        self.url = url
        self.secrets = secrets
        self.types = types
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
        if not wanted and not CONFIRM_SECONDS:
            return                    # buffer switched off: only events from the list start a clip
        if self.clip is not None and self.clip.limit_time is not None:
            left = self.clip.limit_time + PAUSE_SECONDS - asyncio.get_running_loop().time()
            if left > 0:
                log(f"pause for another {left:.0f} s - nothing sent")
                return
        self.clip = Clip(self.url, self.secrets, self.publishing, wanted, self.keep_discarded)
        task = asyncio.create_task(self.clip.run())
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)


async def main():
    global CONFIRM_SECONDS, FOLLOW_SECONDS, MAX_SECONDS, PAUSE_SECONDS
    args = sys.argv[1:]
    record = "record" in args
    args = [a for a in args if a != "record"]
    quality = args[0] if args else "sub"
    if quality not in ("sub", "main"):
        sys.exit("Usage: step3_live.py [sub|main] [record]")
    config = load_config()
    hub, rtsp = config["hub"], config["rtsp"]
    password = quote(hub["password"], safe="")     # special characters must be encoded in a URL
    url = f"rtsp://{quote(hub['user'], safe='')}:{password}@{hub['ip']}:{rtsp['port']}{rtsp[quality]}"

    times = config.get("stream", {})
    CONFIRM_SECONDS = times.get("buffer_seconds", CONFIRM_SECONDS)
    FOLLOW_SECONDS = times.get("follow_seconds", FOLLOW_SECONDS)
    MAX_SECONDS = times.get("max_seconds", MAX_SECONDS)
    PAUSE_SECONDS = times.get("pause_seconds", PAUSE_SECONDS)

    mediamtx = await start_mediamtx()
    recording = start_recording() if record else None
    host = Host(hub["ip"], hub["user"], hub["password"])
    try:
        log(f"connecting to the hub {hub['ip']} ...")
        await host.get_host_data()
        wanted = config["camera"]["name"]
        channel = next((ch for ch in host.channels if host.camera_name(ch) == wanted), None)
        if channel is None:
            log(f"no camera named '{wanted}' - check config.toml")
            return

        types = set(config.get("events", {}).get("types", DEFAULT_TYPES))
        log(f"sending on: {', '.join(sorted(types))}")
        log(f"buffer {CONFIRM_SECONDS} s, follow {FOLLOW_SECONDS} s, max {MAX_SECONDS} s, pause {PAUSE_SECONDS} s")
        clips = Clips(url, (password, hub["password"]), types, record)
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
                log(f"{wanted}: {event} end")
            for event in sorted(new):
                log(f"{wanted}: {event} START{'' if event in types else ' (buffer only)' if event == 'motion' else ' (ignored)'}")
            clips.update(now, new)

        def on_sleep():
            nonlocal asleep, last, stale
            state = host.sleeping(channel)
            if state == asleep:
                return
            woke_up = asleep is True and not state     # not for the state found at the start
            asleep = state
            log(f"{wanted}: {'sleeping' if state else 'awake'}")
            if woke_up:
                clips.wake(last)
            elif state and last:
                # a sleeping camera sees nothing: do not wait for an end that may never come
                stale |= last
                for event in sorted(last):
                    log(f"{wanted}: {event} end (camera sleeps)")
                last = set()
                clips.update(last, set())

        host.baichuan.register_callback("step3_events", on_event, EVENT_PUSH, channel)
        host.baichuan.register_callback("step3_sleep", on_sleep, SLEEP_PUSH, channel)
        await host.baichuan.subscribe_events()
        on_sleep()
        log(f"{wanted} is channel {channel} - waiting for events, press Ctrl+C to stop")
        log(f"watch with VLC: {TARGET}")
        while True:
            await asyncio.sleep(3600)
    finally:
        try:
            await host.baichuan.unsubscribe_events()
            await host.logout()
        except Exception as error:
            log(f"logout failed: {error}")
        if recording is not None:
            stop_recording(recording)
        if mediamtx is not None:
            mediamtx.terminate()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
