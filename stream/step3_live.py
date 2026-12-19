"""Stream version, step 3: on an event send the live stream to MediaMTX for a while.

Only the event types in [events] of config.toml start it.
Without an event MediaMTX shows the black picture. Also shows when the camera sleeps or wakes.
Usage:  ..\\.venv\\Scripts\\python.exe step3_live.py [sub|main] [record]     (default: sub)
record: also save what a viewer gets (black and events) to samples\\viewer_<time>.mkv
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
FOLLOW_SECONDS = 5                # keep sending this long after the last event has ended
MAX_SECONDS = 60                  # never longer than this, saves the battery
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


class Sender:
    """Sends the camera stream to MediaMTX as long as there are events."""

    def __init__(self, url, secrets):
        self.url = url
        self.secrets = secrets
        self.active = set()           # events that are active right now
        self.starts = 0               # counts the event starts
        self.task = None

    def update(self, active, new):
        self.active = active
        if new:
            self.starts += 1
            if self.task is None or self.task.done():
                self.task = asyncio.create_task(self.run())

    async def run(self):
        while True:
            starts = await self.send()
            if starts == self.starts:     # no new event while ffmpeg was stopping
                return

    async def send(self):
        """Run ffmpeg once. Return the number of event starts at the time of stopping."""
        loop = asyncio.get_running_loop()
        log("sending the stream to MediaMTX")
        process = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-rtsp_transport", "tcp", "-timeout", "15000000",
            "-i", self.url, "-c", "copy", "-f", "rtsp", "-rtsp_transport", "tcp", TARGET,
            stdin=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
        errors = asyncio.create_task(process.stderr.read())
        started = loop.time()
        quiet_since = None
        reason = "ffmpeg ended by itself"
        try:
            while process.returncode is None:
                now = loop.time()
                if self.active:
                    quiet_since = None
                elif quiet_since is None:
                    quiet_since = now
                if quiet_since is not None and now - quiet_since >= FOLLOW_SECONDS:
                    reason = f"{FOLLOW_SECONDS} s without event"
                    break
                if now - started >= MAX_SECONDS:
                    reason = f"limit of {MAX_SECONDS} s reached"
                    break
                await asyncio.wait([errors], timeout=0.2)
                if errors.done():
                    await process.wait()
        finally:
            starts = self.starts
            await self.stop(process)

        # never show the password, also not inside error messages
        text = (await errors).decode(errors="replace")
        for secret in self.secrets:
            text = text.replace(secret, "***")
        for line in text.splitlines():
            log(f"ffmpeg: {line}")
        log(f"black again after {loop.time() - started:.0f} s ({reason})")
        return starts

    async def stop(self, process):
        if process.returncode is not None:
            return
        try:
            process.stdin.write(b"q")     # asks ffmpeg to end cleanly
            await process.stdin.drain()
            await asyncio.wait_for(process.wait(), timeout=5)
        except (OSError, asyncio.TimeoutError):
            process.kill()
            await process.wait()


async def main():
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
        sender = Sender(url, (password, hub["password"]))
        last = active_events(host, channel)
        asleep = None

        def on_event():
            nonlocal last
            now = active_events(host, channel)
            new, gone = now - last, last - now
            last = now
            for event in sorted(gone):
                log(f"{wanted}: {event} end")
            for event in sorted(new):
                log(f"{wanted}: {event} START{'' if event in types else ' (ignored)'}")
            sender.update(now & types, new & types)

        def on_sleep():
            nonlocal asleep
            if host.sleeping(channel) != asleep:
                asleep = host.sleeping(channel)
                log(f"{wanted}: {'sleeping' if asleep else 'awake'}")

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
