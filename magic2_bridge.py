#!/usr/bin/env python
"""Magic2-Bridge (Variante A, FTP).

Stellt eine Reolink-Akku-Kamera (am Home Hub) als Dauer-RTSP-Kamera dar:
  * Leerlauf  -> schwarze Bilder
  * FTP-Upload eines Clips (on_file_received) -> Clip-Bilder im selben Stream
  * danach wieder Schwarz

Ein einziger ffmpeg-Prozess codiert und veroeffentlicht an MediaMTX.
Clips werden von je einem kurzlebigen ffmpeg-Decoder in rohe Bilder
(feste Aufloesung/FPS) umgewandelt und in Echtzeit in den Encoder geschrieben.
"""
from __future__ import annotations

import argparse
import logging
import logging.handlers
import os
import queue
import re
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from pyftpdlib.authorizers import DummyAuthorizer
from pyftpdlib.handlers import FTPHandler
from pyftpdlib.servers import ThreadedFTPServer

log = logging.getLogger("magic2")

NO_WINDOW = 0
if os.name == "nt":
    # Eigene Prozessgruppe: Strg+C trifft nur uns, wir beenden ffmpeg selbst sauber.
    NO_WINDOW = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.CREATE_NO_WINDOW


# --------------------------------------------------------------------------- Konfiguration
@dataclass
class Config:
    ftp_host: str
    ftp_port: int
    ftp_user: str
    ftp_password: str
    passive_ports: tuple[int, int] | None
    upload_dir: Path
    archive_dir: Path
    log_file: Path
    camera_regex: re.Pattern
    video_exts: tuple[str, ...]
    rtsp_url: str
    width: int
    height: int
    fps: int
    crf: int
    after_processing: str
    max_queue: int
    cleanup_days: int
    max_clip_seconds: int
    gap_seconds: float
    ffmpeg: str
    ffprobe: str
    ffmpeg_log: Path


def load_config(path: Path) -> Config:
    with open(path, "rb") as f:
        d = tomllib.load(f)
    ftp, paths, flt = d.get("ftp", {}), d.get("paths", {}), d.get("filter", {})
    out, beh, tools = d.get("output", {}), d.get("behavior", {}), d.get("tools", {})

    password = os.environ.get("MAGIC2_FTP_PASSWORD") or ftp.get("password", "")
    user = os.environ.get("MAGIC2_FTP_USER") or ftp.get("user", "")
    if not user or not password:
        sys.exit("FTP-Benutzer/Passwort fehlen (config.toml [ftp] oder "
                 "Umgebungsvariablen MAGIC2_FTP_USER / MAGIC2_FTP_PASSWORD).")

    pp = ftp.get("passive_ports", "")
    passive = None
    if pp:
        a, b = str(pp).split("-")
        passive = (int(a), int(b))

    after = beh.get("after_processing", "archive")
    if after not in ("archive", "delete"):
        sys.exit("behavior.after_processing muss 'archive' oder 'delete' sein.")

    ffmpeg = tools.get("ffmpeg", "ffmpeg")
    ffprobe = tools.get("ffprobe", "")
    if not ffprobe:
        p = Path(ffmpeg)
        ffprobe = str(p.with_name("ffprobe" + p.suffix)) if p.parent != Path(".") else "ffprobe"

    base = path.parent
    def P(v: str) -> Path:
        p = Path(v)
        return p if p.is_absolute() else (base / p)

    return Config(
        ftp_host=ftp.get("host", "0.0.0.0"),
        ftp_port=int(ftp.get("port", 2121)),
        ftp_user=user,
        ftp_password=password,
        passive_ports=passive,
        upload_dir=P(paths.get("upload_dir", "ftp_upload")),
        archive_dir=P(paths.get("archive_dir", "archive")),
        log_file=P(paths.get("log_file", "magic2.log")),
        camera_regex=re.compile(flt.get("camera_regex", ""), re.I),
        video_exts=tuple(e.lower() for e in flt.get("video_extensions", [".mp4", ".mov", ".avi", ".mkv"])),
        rtsp_url=out.get("rtsp_url", "rtsp://127.0.0.1:8554/magic2"),
        width=int(out.get("width", 1280)),
        height=int(out.get("height", 720)),
        fps=int(out.get("fps", 15)),
        crf=int(out.get("crf", 26)),
        after_processing=after,
        max_queue=int(beh.get("max_queue", 5)),
        cleanup_days=int(beh.get("cleanup_days", 7)),
        max_clip_seconds=int(beh.get("max_clip_seconds", 180)),
        gap_seconds=float(beh.get("gap_seconds", 2)),
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        ffmpeg_log=P(paths.get("ffmpeg_log", "ffmpeg.log")),
    )


# --------------------------------------------------------------------------- Streamer
class Streamer(threading.Thread):
    """Besitzt den einen Encoder-ffmpeg und gibt im festen Takt Bilder aus."""

    def __init__(self, cfg: Config, clips: "queue.Queue[Path]", stop: threading.Event):
        super().__init__(name="streamer", daemon=True)
        self.cfg, self.clips, self.stop = cfg, clips, stop
        self.frame_size = cfg.width * cfg.height * 3
        self.black = bytes(self.frame_size)
        self.enc: subprocess.Popen | None = None
        self.dec: subprocess.Popen | None = None
        self.cur: Path | None = None
        self.cur_frames = 0
        self.cur_started = 0.0
        self.gap_left = 0
        self.test_mode = False  # Testmodus: Datei nicht verschieben/loeschen
        self.test_files: set[Path] = set()

    # -- Encoder
    def _start_encoder(self) -> None:
        c = self.cfg
        cmd = [c.ffmpeg, "-hide_banner", "-loglevel", "warning",
               "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{c.width}x{c.height}",
               "-framerate", str(c.fps), "-i", "-",
               "-c:v", "libx264", "-preset", "veryfast", "-tune", "zerolatency",
               "-crf", str(c.crf), "-pix_fmt", "yuv420p", "-g", str(c.fps * 2),
               "-bf", "0", "-an", "-f", "rtsp", "-rtsp_transport", "tcp", c.rtsp_url]
        c.ffmpeg_log.parent.mkdir(parents=True, exist_ok=True)
        self._enc_log = open(c.ffmpeg_log, "ab")
        self.enc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL,
                                    stderr=self._enc_log, creationflags=NO_WINDOW)
        log.info("Encoder-ffmpeg gestartet (pid %s) -> %s", self.enc.pid, c.rtsp_url)

    def _stop_encoder(self) -> None:
        if not self.enc:
            return
        try:
            self.enc.stdin.close()
        except Exception:
            pass
        try:
            self.enc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            self.enc.kill()
        self.enc = None
        try:
            self._enc_log.close()
        except Exception:
            pass

    def _write(self, frame: bytes) -> None:
        try:
            if self.enc is None or self.enc.poll() is not None:
                raise BrokenPipeError("ffmpeg laeuft nicht")
            self.enc.stdin.write(frame)
        except (BrokenPipeError, OSError, ValueError) as e:
            log.error("Encoder ausgefallen (%s) - Neustart in 2 s", e)
            self._stop_encoder()
            if not self.stop.wait(2):
                try:
                    self._start_encoder()
                except OSError as e2:
                    log.error("Encoder-Start fehlgeschlagen: %s", e2)

    # -- Clip-Decoder
    def _probe(self, path: Path) -> float:
        r = subprocess.run([self.cfg.ffprobe, "-v", "error", "-select_streams", "v:0",
                            "-show_entries", "format=duration", "-of", "default=nw=1:nk=1", str(path)],
                           capture_output=True, text=True, timeout=30, creationflags=NO_WINDOW)
        if r.returncode != 0:
            raise ValueError(r.stderr.strip() or "ffprobe fehlgeschlagen")
        try:
            return float(r.stdout.strip())
        except ValueError:
            raise ValueError("keine Dauer ermittelbar (Datei unvollstaendig/defekt?)")

    def _start_clip(self, path: Path) -> None:
        c = self.cfg
        if not path.exists():
            raise FileNotFoundError("Datei nicht mehr vorhanden")
        dur = self._probe(path)
        if dur <= 0:
            raise ValueError("Dauer 0")
        vf = (f"fps={c.fps},scale={c.width}:{c.height}:force_original_aspect_ratio=decrease,"
              f"pad={c.width}:{c.height}:(ow-iw)/2:(oh-ih)/2:black,setsar=1,format=bgr24")
        cmd = [c.ffmpeg, "-hide_banner", "-loglevel", "error", "-i", str(path),
               "-an", "-sn", "-vf", vf, "-t", str(c.max_clip_seconds), "-f", "rawvideo", "-"]
        self.dec = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                    bufsize=self.frame_size * 4, creationflags=NO_WINDOW)
        self.cur, self.cur_frames, self.cur_started = path, 0, time.monotonic()
        log.info("PLAY  %s  Dauer=%.1fs", path.name, dur)

    def _end_clip(self, error: str | None = None) -> None:
        path, dec = self.cur, self.dec
        self.cur = self.dec = None
        err_txt = ""
        if dec:
            try:
                dec.kill()
            except Exception:
                pass
            try:
                err_txt = dec.stderr.read().decode(errors="replace").strip()
                dec.stderr.close(); dec.stdout.close(); dec.wait(timeout=2)
            except Exception:
                pass
        if path is None:
            return
        if self.cur_frames == 0 and not error:
            error = f"keine Bilder dekodiert {err_txt[:200]}"
        if error:
            log.error("FEHLER %s: %s", path.name, error)
        else:
            log.info("FERTIG %s  Bilder=%d (%.1fs)", path.name, self.cur_frames, self.cur_frames / self.cfg.fps)
            self.gap_left = int(self.cfg.gap_seconds * self.cfg.fps)
        self._dispose(path, failed=bool(error))

    def _dispose(self, path: Path, failed: bool) -> None:
        if path in self.test_files:
            self.test_files.discard(path)
            return
        try:
            if failed or self.cfg.after_processing == "archive":
                dest_root = self.cfg.archive_dir / ("_failed" if failed else "")
                try:
                    rel = path.relative_to(self.cfg.upload_dir)
                except ValueError:
                    rel = Path(path.name)
                dest = dest_root / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                if dest.exists():
                    dest = dest.with_name(f"{dest.stem}_{int(time.time())}{dest.suffix}")
                shutil.move(str(path), str(dest))
            else:
                path.unlink(missing_ok=True)
        except OSError as e:
            log.error("Datei %s konnte nicht verschoben/geloescht werden: %s", path.name, e)

    def _next_frame(self) -> bytes:
        if self.cur is None:
            if self.gap_left > 0:
                self.gap_left -= 1
                return self.black
            try:
                path = self.clips.get_nowait()
            except queue.Empty:
                return self.black
            try:
                self._start_clip(path)
            except Exception as e:
                log.error("FEHLER %s: %s (uebersprungen)", path.name, e)
                self._dispose(path, failed=True)
                return self.black
        try:
            data = self.dec.stdout.read(self.frame_size)
        except Exception as e:
            self._end_clip(str(e))
            return self.black
        if len(data) < self.frame_size:  # EOF (ein Teilbild wird verworfen)
            self._end_clip()
            return self.black
        self.cur_frames += 1
        return data

    def run(self) -> None:
        try:
            self._start_encoder()
        except OSError as e:
            log.critical("ffmpeg nicht startbar (%s). Pfad in config.toml [tools] pruefen.", e)
            self.stop.set()
            return
        dt = 1.0 / self.cfg.fps
        nxt = time.monotonic()
        while not self.stop.is_set():
            self._write(self._next_frame())
            nxt += dt
            delay = nxt - time.monotonic()
            if delay > 0:
                self.stop.wait(delay)
            elif delay < -1.0:  # weit zurueck (z. B. Encoder-Neustart): neu synchronisieren
                nxt = time.monotonic()
        if self.cur:
            self._end_clip("Abbruch beim Beenden")
        self._stop_encoder()


# --------------------------------------------------------------------------- FTP
def make_ftp_server(cfg: Config, enqueue) -> ThreadedFTPServer:
    class Handler(FTPHandler):
        def on_file_received(self, file: str) -> None:  # Upload vollstaendig
            enqueue(Path(file))

        def on_incomplete_file_received(self, file: str) -> None:
            log.warning("Unvollstaendiger Upload verworfen: %s", file)
            try:
                os.remove(file)
            except OSError:
                pass

    cfg.upload_dir.mkdir(parents=True, exist_ok=True)
    auth = DummyAuthorizer()
    auth.add_user(cfg.ftp_user, cfg.ftp_password, str(cfg.upload_dir), perm="elradfmwM")
    Handler.authorizer = auth
    Handler.banner = "magic2-bridge"
    if cfg.passive_ports:
        Handler.passive_ports = range(cfg.passive_ports[0], cfg.passive_ports[1] + 1)
    return ThreadedFTPServer((cfg.ftp_host, cfg.ftp_port), Handler)


# --------------------------------------------------------------------------- Aufraeumen
def cleanup_loop(cfg: Config, stop: threading.Event) -> None:
    while not stop.is_set():
        if cfg.cleanup_days > 0:
            limit = time.time() - cfg.cleanup_days * 86400
            removed = 0
            for root in (cfg.archive_dir, cfg.upload_dir):
                if not root.exists():
                    continue
                for p in root.rglob("*"):
                    try:
                        if p.is_file() and p.stat().st_mtime < limit:
                            p.unlink(); removed += 1
                    except OSError:
                        pass
                for d in sorted((x for x in root.rglob("*") if x.is_dir()), reverse=True):
                    try:
                        d.rmdir()  # nur leere Ordner
                    except OSError:
                        pass
            if removed:
                log.info("Aufraeumen: %d alte Dateien (> %d Tage) geloescht", removed, cfg.cleanup_days)
        stop.wait(3600)


# --------------------------------------------------------------------------- Main
def check_rtsp_port(url: str) -> bool:
    u = urlparse(url)
    try:
        with socket.create_connection((u.hostname, u.port or 554), timeout=2):
            return True
    except OSError:
        return False


def main() -> None:
    ap = argparse.ArgumentParser(description="Magic2 FTP->RTSP Bridge")
    ap.add_argument("-c", "--config", default=str(Path(__file__).with_name("config.toml")))
    ap.add_argument("--test", nargs="?", const="", metavar="DATEI",
                    help="Beispieldatei einspeisen (ohne Hub-Upload); ohne Angabe: erste Videodatei in upload_dir")
    args = ap.parse_args()

    cfg_path = Path(args.config)
    if not cfg_path.exists():
        sys.exit(f"{cfg_path} fehlt - config.example.toml nach config.toml kopieren und anpassen.")
    cfg = load_config(cfg_path)

    cfg.log_file.parent.mkdir(parents=True, exist_ok=True)
    fmt = logging.Formatter("%(asctime)s %(levelname)-7s %(message)s", "%Y-%m-%d %H:%M:%S")
    for h in (logging.StreamHandler(),
              logging.handlers.RotatingFileHandler(cfg.log_file, maxBytes=5_000_000, backupCount=5, encoding="utf-8")):
        h.setFormatter(fmt)
        log.addHandler(h)
    log.setLevel(logging.INFO)

    if shutil.which(cfg.ffmpeg) is None and not Path(cfg.ffmpeg).exists():
        sys.exit(f"ffmpeg nicht gefunden: {cfg.ffmpeg} (config.toml [tools] ffmpeg)")
    if not check_rtsp_port(cfg.rtsp_url):
        log.warning("RTSP-Port von %s nicht erreichbar - laeuft MediaMTX? "
                    "(ffmpeg-Encoder startet trotzdem und wird bei Ausfall neu gestartet)", cfg.rtsp_url)

    stop = threading.Event()
    clips: "queue.Queue[Path]" = queue.Queue(maxsize=cfg.max_queue)
    streamer = Streamer(cfg, clips, stop)

    def enqueue(path: Path) -> None:
        try:
            rel = path.relative_to(cfg.upload_dir).as_posix()
        except ValueError:
            rel = path.name
        log.info("EMPFANGEN %s (%s Bytes)", rel, path.stat().st_size if path.exists() else "?")
        if path.suffix.lower() not in cfg.video_exts:
            log.info("  ignoriert (kein Video)")
            return
        if not cfg.camera_regex.search(rel):
            log.info("  ignoriert (anderes Geraet, camera_regex passt nicht)")
            return
        try:
            clips.put_nowait(path)
        except queue.Full:
            log.warning("  Warteschlange voll (%d) - Clip verworfen: %s", cfg.max_queue, rel)
            streamer._dispose(path, failed=False)
        else:
            log.info("  eingereiht (Warteschlange: %d)", clips.qsize())

    signal.signal(signal.SIGINT, lambda *_: stop.set())
    if hasattr(signal, "SIGBREAK"):
        signal.signal(signal.SIGBREAK, lambda *_: stop.set())

    ftp = make_ftp_server(cfg, enqueue)
    threading.Thread(target=ftp.serve_forever, kwargs={"handle_exit": False}, name="ftp", daemon=True).start()
    log.info("FTP-Server auf %s:%d, Ordner %s", cfg.ftp_host, cfg.ftp_port, cfg.upload_dir)
    threading.Thread(target=cleanup_loop, args=(cfg, stop), name="cleanup", daemon=True).start()
    streamer.start()

    if args.test is not None:
        src = Path(args.test) if args.test else next(
            (p for p in sorted(cfg.upload_dir.rglob("*")) if p.suffix.lower() in cfg.video_exts), None)
        if not src or not src.exists():
            log.error("Testmodus: keine Beispieldatei gefunden (--test DATEI angeben)")
        else:
            def feed() -> None:
                log.info("Testmodus: Schwarz-Vorlauf 8 s, dann %s", src.name)
                if not stop.wait(8):
                    streamer.test_files.add(src)  # Datei bleibt unangetastet
                    clips.put(src)
            threading.Thread(target=feed, daemon=True).start()

    log.info("Bereit. Strg+C zum Beenden.")
    try:
        while not stop.is_set():
            stop.wait(0.5)
    finally:
        stop.set()
        log.info("Beende ...")
        ftp.close_all()
        streamer.join(timeout=8)


if __name__ == "__main__":
    main()
