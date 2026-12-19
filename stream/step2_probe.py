"""Stream version, step 2: record a few seconds of the live stream and show its format.

Wakes the camera and uses battery, so it only records once and stops.
Usage:  ..\\.venv\\Scripts\\python.exe step2_probe.py [sub|main] [fast]     (default: sub)
fast: ffmpeg examines the stream only very shortly before it starts.
The recording is saved in the folder "samples" and can be watched with VLC.
"""
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import quote

from step1_events import load_config, log

BASE_DIR = Path(__file__).parent
FFMPEG = str(BASE_DIR.parent / "ffmpeg" / "bin" / "ffmpeg.exe")
FFPROBE = str(BASE_DIR.parent / "ffmpeg" / "bin" / "ffprobe.exe")
SECONDS = 5


def main():
    args = sys.argv[1:]
    fast = "fast" in args
    args = [a for a in args if a != "fast"]
    quality = args[0] if args else "sub"
    if quality not in ("sub", "main"):
        sys.exit("Usage: step2_probe.py [sub|main] [fast]")
    config = load_config()
    hub, rtsp = config["hub"], config["rtsp"]
    password = quote(hub["password"], safe="")     # special characters must be encoded in a URL
    url = f"rtsp://{quote(hub['user'], safe='')}:{password}@{hub['ip']}:{rtsp['port']}{rtsp[quality]}"

    target = BASE_DIR / "samples" / f"sample_{quality}{'_fast' if fast else ''}.mkv"
    target.parent.mkdir(exist_ok=True)
    target.unlink(missing_ok=True)

    log(f"recording {SECONDS} s of {rtsp[quality]} from {hub['ip']}{' (fast)' if fast else ''} ...")
    started = time.monotonic()
    # fast: read only 32 kB and do not wait to analyze the stream (the default is several seconds)
    quick = ["-probesize", "32768", "-analyzeduration", "0", "-fflags", "nobuffer"] if fast else []
    command = [FFMPEG, "-loglevel", "error", *quick, "-rtsp_transport", "tcp", "-i", url,
               "-t", str(SECONDS), "-c", "copy", str(target)]
    try:
        result = subprocess.run(command, capture_output=True, text=True, errors="replace", timeout=60)
    except subprocess.TimeoutExpired:
        sys.exit("no answer within 60 s")
    elapsed = time.monotonic() - started

    # never show the password, also not inside error messages
    for line in result.stderr.replace(password, "***").replace(hub["password"], "***").splitlines():
        log(f"ffmpeg: {line}")
    if result.returncode != 0 or not target.exists():
        sys.exit("recording failed")

    log(f"done after {elapsed:.1f} s (about {max(0, elapsed - SECONDS):.1f} s until the picture came)")
    probe = subprocess.run(
        [FFPROBE, "-v", "error", "-show_entries",
         "stream=codec_name,profile,width,height,avg_frame_rate,has_b_frames,sample_rate,channels",
         "-of", "compact=p=0", str(target)],
        capture_output=True, text=True,
    )
    print(probe.stdout.strip())
    print(f"saved as {target}")


if __name__ == "__main__":
    main()
