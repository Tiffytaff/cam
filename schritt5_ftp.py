r"""Step 5: FTP server (anonymous). Every uploaded clip is sent to MediaMTX once.

Start mediamtx.exe from the project folder first (.\mediamtx\mediamtx.exe .\mediamtx.yml),
then open rtsp://127.0.0.1:8554/magic2 in VLC. Stop with Ctrl+C.
Usage: python schritt5_ftp.py        (needs the .venv because of pyftpdlib)
Test:  curl.exe -T Magic2.mp4 ftp://127.0.0.1:2121/
"""
import queue
import subprocess
import threading
import warnings
from pathlib import Path

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import FTPServer

# ffmpeg lives in the project folder: ffmpeg\bin\ffmpeg.exe
FFMPEG = str(Path(__file__).parent / "ffmpeg" / "bin" / "ffmpeg.exe")
URL = "rtsp://127.0.0.1:8554/magic2"
UPLOAD_DIR = Path(__file__).parent / "ftp_upload"
FTP_PORT = 2121
PASSIVE_PORTS = range(50000, 50011)   # ports for the data connections

# Clips wait here until the sender thread has time for them
clips = queue.Queue()


def build_command(clip):
    """ffmpeg passes the H.264 data of the file through to MediaMTX."""
    return [
        FFMPEG, "-loglevel", "error",
        "-re",                    # read in real time, not as fast as possible
        "-i", str(clip),
        "-an",                    # no audio (schwarz.mp4 has none either)
        "-c:v", "copy",           # passthrough: no decoding, no encoding
        "-f", "rtsp",
        "-rtsp_transport", "tcp",
        URL,
    ]


def send_clips():
    """Runs in its own thread: send one clip after the other."""
    while True:
        clip = clips.get()        # waits here until a clip arrives
        print(f"sending {clip.name}")
        result = subprocess.run(build_command(clip))
        if result.returncode != 0:
            print(f"ffmpeg failed for {clip.name} - see the message above (is MediaMTX running?)")
        else:
            print(f"done {clip.name} - black again")


class UploadHandler(FTPHandler):
    def on_file_received(self, file):
        """Called by pyftpdlib when an upload is complete."""
        clip = Path(file)
        if clip.suffix.lower() != ".mp4":
            print(f"ignored {clip.name} (not an mp4)")
            return
        clips.put(clip)           # returns at once, so the FTP server is not blocked

    def on_incomplete_file_received(self, file):
        print(f"incomplete upload removed: {Path(file).name}")
        Path(file).unlink(missing_ok=True)


def create_server():
    UPLOAD_DIR.mkdir(exist_ok=True)

    authorizer = DummyAuthorizer()
    # Anonymous may only upload: e = change folder, l = list, m = create folder, w = store
    # (no download, delete or rename). pyftpdlib warns about "w", which is intended here.
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", RuntimeWarning)
        authorizer.add_anonymous(str(UPLOAD_DIR), perm="elmw")

    UploadHandler.authorizer = authorizer
    UploadHandler.passive_ports = PASSIVE_PORTS
    return FTPServer(("0.0.0.0", FTP_PORT), UploadHandler)


def main():
    threading.Thread(target=send_clips, daemon=True).start()
    server = create_server()
    print(f"FTP server on port {FTP_PORT}, uploads go to {UPLOAD_DIR} - press Ctrl+C to stop")
    server.serve_forever(timeout=1)   # keeps the program running; Ctrl+C ends it


if __name__ == "__main__":
    main()
