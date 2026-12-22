"""Shared helpers for the cambridge tests."""
import logging
import os
import shutil
import sys
import tempfile
import time
import unittest
from pathlib import Path

PROGRAM_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = PROGRAM_DIR.parent
sys.path.insert(0, str(PROGRAM_DIR))
sys.dont_write_bytecode = True

import cambridge  # noqa: E402

EXE = ".exe" if os.name == "nt" else ""


def find_binary(env_name, repo_path, name):
    """Path from an environment variable, else from win/ in the repository, else from PATH."""
    if os.environ.get(env_name):
        return os.environ[env_name]
    candidate = REPO_DIR / repo_path
    if candidate.is_file():
        return str(candidate)
    return shutil.which(name)


FFMPEG = find_binary("CAMBRIDGE_FFMPEG", f"win/ffmpeg/bin/ffmpeg{EXE}", "ffmpeg")
MEDIAMTX = find_binary("CAMBRIDGE_MEDIAMTX", f"win/mediamtx/mediamtx{EXE}", "mediamtx")
needs_binaries = unittest.skipUnless(
    FFMPEG and MEDIAMTX,
    "ffmpeg or mediamtx not found (set CAMBRIDGE_FFMPEG / CAMBRIDGE_MEDIAMTX)")


class LogCapture(logging.Handler):
    """Collects the messages of the program (after hiding secrets, like the real log)."""

    def __init__(self):
        super().__init__()
        self.lines = []
        self.setFormatter(cambridge.HideSecrets("%(message)s"))

    def emit(self, record):
        self.lines.append(self.format(record))

    def text(self):
        return "\n".join(self.lines)

    def wait_for(self, text, timeout):
        """Wait until a message contains text. Returns True if it came in time."""
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            if any(text in line for line in self.lines):
                return True
            time.sleep(0.2)
        return False


class ProgramTest(unittest.TestCase):
    """A fresh data folder and log capture per test; global state is put back afterwards."""

    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="cambridge_test_"))
        self.saved = (cambridge.DATA_DIR, cambridge.FFMPEG, cambridge.FFPROBE,
                      cambridge.HideSecrets.secrets)
        cambridge.DATA_DIR = self.folder
        self.log = LogCapture()
        logger = logging.getLogger(cambridge.NAME)
        logger.addHandler(self.log)
        logger.setLevel(logging.INFO)
        # cleanups run last to first: this one after those the tests add (e.g. stopping the program)
        self.addCleanup(self.restore)

    def restore(self):
        logging.getLogger(cambridge.NAME).removeHandler(self.log)
        (cambridge.DATA_DIR, cambridge.FFMPEG, cambridge.FFPROBE,
         cambridge.HideSecrets.secrets) = self.saved
        shutil.rmtree(self.folder, ignore_errors=True)

    def write_config(self, text, name="cambridge.toml"):
        path = self.folder / name
        path.write_text(text, encoding="utf-8")
        return path

    def assertExits(self, text, function, *args):
        """The program must stop (sys.exit) with a message that contains text."""
        with self.assertRaises(SystemExit) as caught:
            function(*args)
        self.assertIn(text, str(caught.exception.code))


def camera_toml(name="cam", upload_type="ftp", block="", width=640, height=360):
    return f'''
[[camera]]
name = "{name}"
width = {width}
height = {height}
fps = 15
codec = "h264"
black_seconds = 5
upload_type = "{upload_type}"
{block}
'''


FTP_BLOCK = '[camera.ftp]\nmatch = "Cam_"\ngap_seconds = 1\n'
