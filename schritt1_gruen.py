"""Step 1: send a green picture as an RTSP stream using ffmpeg.

Start mediamtx.exe first, then open rtsp://127.0.0.1:8554/magic2 in VLC. Stop with Ctrl+C.
"""
import subprocess
import time
from pathlib import Path

# ffmpeg lives in the project folder: ffmpeg\bin\ffmpeg.exe
FFMPEG = str(Path(__file__).parent / "ffmpeg" / "bin" / "ffmpeg.exe")
URL = "rtsp://127.0.0.1:8554/magic2"
WIDTH, HEIGHT, FPS = 640, 360, 15


def build_command():
    """Return the ffmpeg command line."""
    return [
        FFMPEG,
        # Input: raw frames delivered by this script ("-" = stdin)
        "-f", "rawvideo",
        "-pix_fmt", "bgr24",
        "-s", f"{WIDTH}x{HEIGHT}",
        "-framerate", str(FPS),
        "-i", "-",
        # Output: H.264 via RTSP to MediaMTX
        "-c:v", "libx264",
        "-preset", "veryfast",
        "-tune", "zerolatency",   # send without buffering
        "-pix_fmt", "yuv420p",    # color format that practically every player supports
        "-g", str(FPS * 2),       # a keyframe every 2 s so players can join quickly
        "-f", "rtsp",
        "-rtsp_transport", "tcp",
        URL,
    ]


def main():
    # One frame = WIDTH x HEIGHT pixels with 3 bytes each (blue, green, red)
    green = bytes([0, 255, 0]) * (WIDTH * HEIGHT)

    ffmpeg = subprocess.Popen(build_command(), stdin=subprocess.PIPE)
    print(f"Sending green to {URL} - press Ctrl+C to stop")

    try:
        next_frame = time.monotonic()
        while True:
            ffmpeg.stdin.write(green)
            # Keep the pace: exactly FPS frames per second
            next_frame += 1 / FPS
            time.sleep(max(0, next_frame - time.monotonic()))
    except KeyboardInterrupt:
        print("Stopping ...")
    except OSError:
        print("ffmpeg has exited - see the message above (is MediaMTX running?)")
    finally:
        try:
            ffmpeg.stdin.close()
        except OSError:
            pass
        ffmpeg.wait()


if __name__ == "__main__":
    main()
