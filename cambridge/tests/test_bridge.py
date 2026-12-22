"""Slow tests with real ffmpeg and MediaMTX (skipped if they are not found).

FTP:    a clip is uploaded (with login) and sent to MediaMTX.
Stream: a fake hub reports 'people'; the camera stream (a second MediaMTX with a test
        picture) appears only after a moment, so the retries are used; the clip is sent and
        stops after follow_seconds.
"""
import asyncio
import ftplib
import os
import subprocess
import sys
import threading
import time
import types
import unittest
from unittest import mock

from helpers import FFMPEG, FTP_BLOCK, MEDIAMTX, ProgramTest, camera_toml, cambridge, needs_binaries

RTSP_PORT, FTP_PORT, HUB_PORT = 8591, 2191, 8599


def global_toml():
    ffmpeg, mediamtx = (path.replace("\\", "/") for path in (FFMPEG, MEDIAMTX))
    return f'''
[global]
ffmpeg = "{ffmpeg}"
mediamtx_exe = "{mediamtx}"
rtsp_port = {RTSP_PORT}
rtsp_listen = "0.0.0.0"
keep_days = 0
[ftp]
port = {FTP_PORT}
passive_ports = "50120-50130"
upload_dir = "up"
[black]
noise = 0
'''


def make_clip(path, seconds=3):
    subprocess.run([FFMPEG, "-loglevel", "error", "-y",
                    "-f", "lavfi", "-i", "testsrc=size=640x360:rate=15",
                    "-f", "lavfi", "-i", f"sine=sample_rate={cambridge.AUDIO_RATE}",
                    "-t", str(seconds), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-ac", "1", str(path)], check=True)


class BridgeTest(ProgramTest):
    """Runs run_bridge in its own thread, like the program does in the main thread."""

    def start_bridge(self, config):
        cambridge.prepare(config)
        self.quit = threading.Event()
        self.failure = None

        def run():
            try:
                asyncio.run(cambridge.run_bridge(config, self.quit))
            except BaseException as error:     # shown by the test
                self.failure = error

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        self.addCleanup(self.stop_bridge)
        self.assertTrue(self.log.wait_for("ready - press Ctrl+C", 60), self.log.text())

    def stop_bridge(self):
        self.quit.set()
        self.thread.join(timeout=30)
        self.assertFalse(self.thread.is_alive(), "the program did not stop")
        self.assertIsNone(self.failure, repr(self.failure))
        self.assertTrue(self.log.wait_for("stopped", 1))

    def expect(self, text, timeout):
        self.assertTrue(self.log.wait_for(text, timeout), f"missing '{text}' in:\n{self.log.text()}")


@needs_binaries
class FtpPath(BridgeTest):

    def test_clip_with_login(self):
        text = global_toml().replace("[ftp]", '[ftp]\nuser = "cam"\npassword_env = "CAMBRIDGE_TEST_FTP"')
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_FTP": "secret"}):
            config = cambridge.load_config(self.write_config(text + camera_toml(block=FTP_BLOCK)))
        host = mock.patch.dict(os.environ, {cambridge.HOST_ADDRESS_ENV: "127.0.0.1"})
        host.start()
        self.addCleanup(host.stop)
        self.start_bridge(config)
        self.expect("FTP login: cam", 1)
        self.expect("FTP passive mode answers with 127.0.0.1 (CAMBRIDGE_HOST_ADDRESS)", 1)
        self.expect(f"address for Blue Iris on another PC: rtsp://127.0.0.1:{RTSP_PORT}/cam", 1)
        clip = self.folder / "Cam_00_test.mp4"
        make_clip(clip)

        with ftplib.FTP() as ftp:                      # anonymous is refused
            ftp.connect("127.0.0.1", FTP_PORT, timeout=10)
            with self.assertRaises(ftplib.error_perm):
                ftp.login()
        with ftplib.FTP() as ftp:                      # wrong password is refused
            ftp.connect("127.0.0.1", FTP_PORT, timeout=10)
            with self.assertRaises(ftplib.error_perm):
                ftp.login("cam", "wrong")
        with ftplib.FTP() as ftp, open(clip, "rb") as file:
            ftp.connect("127.0.0.1", FTP_PORT, timeout=10)
            ftp.login("cam", "secret")
            ftp.storbinary(f"STOR {clip.name}", file)
            file.seek(0)
            ftp.storbinary("STOR Other_00_test.mp4", file)

        self.expect("cam: received Cam_00_test.mp4", 10)
        self.expect("data connection PASV", 1)          # ftplib uses PASV with IPv4
        self.expect("ignored Other_00_test.mp4 (no camera matches this name)", 10)
        self.expect("cam: sending Cam_00_test.mp4", 10)
        self.expect("cam: done - black again", 20)
        self.assertNotIn("ffmpeg failed", self.log.text())
        self.assertNotIn("secret", self.log.text())


class FakeHub:
    """Stands in for reolink_aio's Host: the test switches the events with fire()."""

    events = set()
    channels = [1]
    loop = None
    callbacks = {}

    def __init__(self, *args):
        self.baichuan = self

    # Host
    async def get_host_data(self):
        FakeHub.loop = asyncio.get_running_loop()

    def camera_name(self, channel):
        return "fake"

    def motion_detected(self, channel):
        return False

    def visitor_detected(self, channel):
        return False

    def ai_supported_types(self, channel):
        return ["people", "dog_cat"]

    def ai_detected(self, kind, channel):
        return kind in FakeHub.events

    def sleeping(self, channel):
        return False

    async def logout(self):
        pass

    # baichuan
    def register_callback(self, name, callback, cmd_id, channel=None):
        FakeHub.callbacks[cmd_id] = callback

    async def subscribe_events(self):
        pass

    async def unsubscribe_events(self):
        pass

    @classmethod
    def fire(cls, events):
        """Like a push of the hub: new event state, callback in the program's loop."""
        cls.events = set(events)
        cls.loop.call_soon_threadsafe(cls.callbacks[cambridge.EVENT_PUSH])


@needs_binaries
class StreamPath(BridgeTest):

    def setUp(self):
        super().setUp()
        api = types.ModuleType("reolink_aio.api")
        api.Host = FakeHub
        patcher = mock.patch.dict(sys.modules, {"reolink_aio": types.ModuleType("reolink_aio"),
                                                "reolink_aio.api": api})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.processes = []
        self.addCleanup(self.stop_processes)

    def stop_processes(self):
        for process in self.processes:
            process.kill()
            process.wait()

    def start_camera_server(self):
        """The 'hub': a MediaMTX that accepts any path."""
        config = self.folder / "hub.yml"
        config.write_text(f"rtspAddress: 127.0.0.1:{HUB_PORT}\nrtspTransports: [tcp]\n"
                          "rtmp: no\nhls: no\nwebrtc: no\nsrt: no\nmoq: no\napi: no\n"
                          "paths:\n  all_others:\n")
        self.processes.append(subprocess.Popen([MEDIAMTX, str(config)], cwd=self.folder,
                                               stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))

    def start_camera_picture(self):
        """The camera stream: a test picture with sound on the hub."""
        self.processes.append(subprocess.Popen([
            FFMPEG, "-loglevel", "error", "-re", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=15",
            "-re", "-f", "lavfi", "-i", f"sine=sample_rate={cambridge.AUDIO_RATE}", "-t", "30",
            "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-g", "15", "-bf", "0",
            "-c:a", "aac", "-ac", "1", "-f", "rtsp", "-rtsp_transport", "tcp",
            f"rtsp://127.0.0.1:{HUB_PORT}/live"]))

    def test_event_sends_stream(self):
        block = f'''[camera.rtsp]
ip = "127.0.0.1"
user = "admin"
password_env = "CAMBRIDGE_TEST_PWD"
channel = 1
path = "/live"
port = {HUB_PORT}
buffer_seconds = 6
follow_seconds = 3
'''
        with mock.patch.dict(os.environ, {"CAMBRIDGE_TEST_PWD": "p@ss"}):
            config = cambridge.load_config(self.write_config(
                global_toml() + camera_toml(upload_type="rtsp", block=block)))
        self.start_camera_server()
        self.start_bridge(config)
        self.expect("ready - waiting for events of cam", 10)

        FakeHub.fire({"people"})
        time.sleep(1.5)                            # the camera stream is not there yet
        self.start_camera_picture()
        self.expect("cam: people START", 1)
        self.expect("could not open the camera stream - new try", 5)
        self.expect("cam: sending to MediaMTX", 15)
        time.sleep(3)
        FakeHub.fire(set())
        self.expect("cam: people end", 2)
        self.expect("camera stream stopped (3 s without event)", 10)
        self.assertNotIn("sending failed", self.log.text())
        self.assertNotIn("p@ss", self.log.text())
        self.assertNotIn("p%40ss", self.log.text())


if __name__ == "__main__":
    unittest.main()
