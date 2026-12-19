"""Stream version, step 3 (test): record the stream when the camera wakes up or on an event.

Measures what a pre-roll could gain: how early is the first picture if the stream is
pulled at wake-up already, and when does the person show up? Compare the time shown in the
first picture with the FTP clip. MediaMTX and Blue Iris are not involved.
Usage:  ..\\.venv\\Scripts\\python.exe step3_compare.py [sub|main]     (default: sub)
Files in the folder "samples": wake_<time>.mkv (started by the wake-up) or
event_<time>.mkv (event while the camera was already awake). Stop with Ctrl+C.
"""
import asyncio
import sys
import time
from urllib.parse import quote

from reolink_aio.api import Host

from step1_events import EVENT_PUSH, active_events, load_config, log
from step2_probe import BASE_DIR, FFMPEG
from step3_live import DEFAULT_TYPES, SLEEP_PUSH

SECONDS = 20


class Recorder:
    """Records one file at a time and tells whether a wanted event happened meanwhile."""

    def __init__(self, url, secrets):
        self.url = url
        self.secrets = secrets
        self.task = None
        self.started = 0.0
        self.found = False            # a wanted event during the current recording

    def running(self):
        return self.task is not None and not self.task.done()

    def start(self, trigger, found):
        if self.running():            # only one recording at a time
            return
        self.found = found
        self.started = time.monotonic()
        self.task = asyncio.create_task(self.record(trigger))

    def event(self):
        """A wanted event has started while recording."""
        if not self.found:
            self.found = True
            log(f"  ... that is {time.monotonic() - self.started:.1f} s after the recording started")

    async def record(self, trigger):
        target = BASE_DIR / "samples" / f"{trigger}_{time.strftime('%Y%m%d_%H%M%S')}.mkv"
        target.parent.mkdir(exist_ok=True)
        log(f"recording {SECONDS} s to {target.name}")
        process = await asyncio.create_subprocess_exec(
            FFMPEG, "-loglevel", "error", "-y", "-rtsp_transport", "tcp", "-i", self.url,
            "-t", str(SECONDS), "-c", "copy", str(target),
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            _, errors = await asyncio.wait_for(process.communicate(), timeout=SECONDS + 45)
        except asyncio.TimeoutError:
            process.kill()
            await process.wait()
            log("recording failed: ffmpeg did not finish in time")
            return

        # never show the password, also not inside error messages
        text = errors.decode(errors="replace")
        for secret in self.secrets:
            text = text.replace(secret, "***")
        for line in text.splitlines():
            log(f"ffmpeg: {line}")
        if process.returncode != 0 or not target.exists():
            log("recording failed")
            return
        log(f"saved {target.name}{'' if self.found else ' - NO wanted event in this recording'}")


async def main():
    quality = sys.argv[1] if len(sys.argv) > 1 else "sub"
    if quality not in ("sub", "main"):
        sys.exit("Usage: step3_compare.py [sub|main]")
    config = load_config()
    hub, rtsp = config["hub"], config["rtsp"]
    password = quote(hub["password"], safe="")     # special characters must be encoded in a URL
    url = f"rtsp://{quote(hub['user'], safe='')}:{password}@{hub['ip']}:{rtsp['port']}{rtsp[quality]}"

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
        log(f"wanted events: {', '.join(sorted(types))}")
        recorder = Recorder(url, (password, hub["password"]))
        last = active_events(host, channel)
        asleep = None                 # unknown until the first status

        def on_event():
            nonlocal last
            now = active_events(host, channel)
            new, gone = now - last, last - now
            last = now
            for event in sorted(gone):
                log(f"{wanted}: {event} end")
            for event in sorted(new):
                log(f"{wanted}: {event} START{'' if event in types else ' (ignored)'}")
            if new & types:
                if recorder.running():
                    recorder.event()
                else:
                    recorder.start("event", found=True)

        def on_sleep():
            nonlocal asleep
            state = host.sleeping(channel)
            if state == asleep:
                return
            woke_up = asleep is True and not state     # not for the state found at the start
            asleep = state
            log(f"{wanted}: {'sleeping' if state else 'awake'}")
            if woke_up:
                recorder.start("wake", found=bool(last & types))

        host.baichuan.register_callback("step3_events", on_event, EVENT_PUSH, channel)
        host.baichuan.register_callback("step3_sleep", on_sleep, SLEEP_PUSH, channel)
        await host.baichuan.subscribe_events()
        on_sleep()
        log(f"{wanted} is channel {channel} - waiting, press Ctrl+C to stop")
        while True:
            await asyncio.sleep(3600)
    finally:
        try:
            await host.baichuan.unsubscribe_events()
            await host.logout()
        except Exception as error:
            log(f"logout failed: {error}")


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except KeyboardInterrupt:
        print("Stopped.")
