"""Step 3: send black by default and play a real video clip from time to time.

Start mediamtx.exe first, then open rtsp://127.0.0.1:8554/magic2 in VLC. Stop with Ctrl+C.
Usage: python schritt3_clip.py [video file]   (default: clip.mp4 in the project folder)
"""
import subprocess
import sys
import time
from pathlib import Path

# ffmpeg lives in the project folder: ffmpeg\bin\ffmpeg.exe
FFMPEG = str(Path(__file__).parent / "ffmpeg" / "bin" / "ffmpeg.exe")
URL = "rtsp://127.0.0.1:8554/magic2"
WIDTH, HEIGHT, FPS = 1920, 1080, 15   # full resolution of the Magic 2 clip
FRAME_SIZE = WIDTH * HEIGHT * 3   # 3 bytes per pixel (blue, green, red)
BLACK_SECONDS = 10                # black before every playback of the clip


def build_encoder_command():
    """ffmpeg no. 1: raw frames in, RTSP stream out. Runs all the time."""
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


def build_decoder_command(clip):
    """ffmpeg no. 2: video file in, raw frames out. Runs once per playback."""
    # Bring every clip to our frame rate and size, with black bars if the shape differs
    video_filter = (
        f"fps={FPS},"
        f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
        f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:black"
    )
    return [
        FFMPEG, "-loglevel", "error",
        "-i", str(clip),
        "-an",                    # no audio
        "-vf", video_filter,
        "-f", "rawvideo", "-pix_fmt", "bgr24", "-",
    ]


def clip_frames(clip):
    """Deliver the frames of the clip one after the other."""
    decoder = subprocess.Popen(build_decoder_command(clip), stdout=subprocess.PIPE)
    try:
        while True:
            frame = decoder.stdout.read(FRAME_SIZE)
            if len(frame) < FRAME_SIZE:   # end of the clip
                break
            yield frame
    finally:
        decoder.kill()
        decoder.wait()


def all_frames(clip):
    """Endless sequence: black, clip, black, clip, ..."""
    black = bytes(FRAME_SIZE)
    while True:
        print("black")
        for _ in range(BLACK_SECONDS * FPS):
            yield black
        print("clip")
        yield from clip_frames(clip)


def main():
    clip = Path(sys.argv[1]) if len(sys.argv) > 1 else Path(__file__).parent / "clip.mp4"
    if not clip.is_file():
        sys.exit(f"Video file not found: {clip}")

    encoder = subprocess.Popen(build_encoder_command(), stdin=subprocess.PIPE)
    print(f"Sending to {URL} - press Ctrl+C to stop")

    try:
        next_frame = time.monotonic()
        for frame in all_frames(clip):
            encoder.stdin.write(frame)
            # Keep the pace: exactly FPS frames per second (= playback in real time)
            next_frame += 1 / FPS
            time.sleep(max(0, next_frame - time.monotonic()))
    except KeyboardInterrupt:
        print("Stopping ...")
    except OSError:
        print("ffmpeg has exited - see the message above (is MediaMTX running?)")
    finally:
        try:
            encoder.stdin.close()
        except OSError:
            pass
        encoder.wait()


if __name__ == "__main__":
    main()
