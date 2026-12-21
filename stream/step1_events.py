"""Stream version, step 1: only show the events of one camera on the Reolink hub.

No video. The hub pushes its events over a permanent connection, nothing is polled.
Usage:  ..\\.venv\\Scripts\\python.exe step1_events.py     (settings in config.toml)
Stop with Ctrl+C.
"""
import asyncio
import sys
import time
import tomllib
from pathlib import Path

from reolink_aio.api import Host

CONFIG = Path(__file__).with_name("cambridgestream.toml")
EVENT_PUSH = 33                   # message number of motion / AI / visitor events


def log(text):
    print(f"{time.strftime('%H:%M:%S')} {text}", flush=True)


def load_config():
    if not CONFIG.exists():
        sys.exit("cambridgestream.toml is missing - run setup.bat and fill it in")
    with open(CONFIG, "rb") as file:
        config = tomllib.load(file)
    if not config["hub"]["password"]:
        sys.exit("Please enter the password of the hub in stream\\cambridgestream.toml")
    return config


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


async def main():
    config = load_config()
    hub = config["hub"]
    host = Host(hub["ip"], hub["user"], hub["password"])
    try:
        log(f"connecting to the hub {hub['ip']} ...")
        await host.get_host_data()

        for ch in host.channels:
            log(f"channel {ch}: {host.camera_name(ch)} ({host.camera_model(ch)})")
        wanted = config["camera"]["name"]
        channel = next((ch for ch in host.channels if host.camera_name(ch) == wanted), None)
        if channel is None:
            log(f"no camera named '{wanted}' - enter one of the names above in config.toml")
            return
        log(f"{wanted} is channel {channel}, AI types: {', '.join(host.ai_supported_types(channel)) or 'none'}")

        last = active_events(host, channel)

        def on_event():
            nonlocal last
            now = active_events(host, channel)
            for event in sorted(now - last):
                log(f"{wanted}: {event} START")
            for event in sorted(last - now):
                log(f"{wanted}: {event} end")
            last = now

        host.baichuan.register_callback("step1", on_event, EVENT_PUSH, channel)
        await host.baichuan.subscribe_events()
        log("waiting for events - press Ctrl+C to stop")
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
