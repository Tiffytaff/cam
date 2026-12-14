r"""Step 4: send only the clip, without re-encoding. MediaMTX shows black in between.

Start mediamtx.exe from the project folder first (.\mediamtx\mediamtx.exe .\mediamtx.yml),
then open rtsp://127.0.0.1:8554/magic2 in VLC. Stop with Ctrl+C.
Usage: python schritt4_passthrough.py [video file]   (default: Magic2.mp4 in the project folder)
"""
import subprocess
import sys
import time
from pathlib import Path

# ffmpeg lives in the project folder: ffmpeg\bin\ffmpeg.exe
FFMPEG = str(Path(__file__).parent / "ffmpeg" / "bin" / "ffmpeg.exe")
URL = "rtsp://127.0.0.1:8554/magic2"
PAUSE_SECONDS = 10   # black (from MediaMTX) before every playback of the clip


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


def main():
    clip = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "Magic2.mp4"
    if not clip.is_file():
        sys.exit(f"Video file not found: {clip}")

    print(f"Sending to {URL} - press Ctrl+C to stop")
    try:
        while True:
            print("pause (black)")
            time.sleep(PAUSE_SECONDS)
            print("clip")
            result = subprocess.run(build_command(clip))
            if result.returncode != 0:
                print("ffmpeg failed - see the message above (is MediaMTX running?)")
    except KeyboardInterrupt:
        print("Stopping ...")


if __name__ == "__main__":
    main()
