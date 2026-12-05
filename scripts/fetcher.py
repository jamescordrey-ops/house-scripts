#!/usr/bin/env python3
"""Shield fetcher: pull a heavy stream to the ThinkCentre, serve it to the
Shield while it is still downloading, and fire it in VLC once a
head-start cushion is banked.

Why: remote delivery into Just Player measured ~1.03x playback speed on a
~65 Mbps remux (buffer pinned ~10s, stalls). The ThinkCentre pulls the same
file at ~51 MB/s. Serving locally measured 1.3x (the player's buffer-policy
cap) with the buffer growing. This script removes the WAN from playback.

Usage:
  fetcher.py start --url-file <file> --name <slug> [--head-start-bytes N]
  fetcher.py status
  fetcher.py stop

The stream URL is read from a file and never logged or printed.
State is kept in /srv/shield-fetch/state.json; media in media/.
"""

import argparse
import json
import logging
import os
import re
import signal
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

BASE = Path("/srv/shield-fetch")
MEDIA = BASE / "media"
STATE_FILE = BASE / "state.json"
PID_FILE = BASE / "fetcher.pid"
LOG_FILE = BASE / "fetcher.log"
PORT = 8901
LAN_IP = "192.168.1.10"
ADB = ["/home/server/platform-tools/adb", "-s", "192.168.1.10:5555"]
FIRE_SCRIPT = "/srv/shield-cue/fire_first.sh"
MIX_PATH = Path("/tmp/mix.m3u")
GIB = 1024**3
STALL_LIMIT_S = 180
TAIL_BYTES = 128 * 1024**2  # tail cache size (2026-11-09)
MAX_SERVE_S = 6 * 3600

log = logging.getLogger("fetcher")


class Run:
    """Shared state for one fetch run."""

    def __init__(self, name: str, filename: str, total: int | None):
        self.name = name
        self.filename = filename
        self.path = MEDIA / filename
        self.total = total
        self.phase = "starting"
        self.download_done = False
        self.download_error = False
        self.curl: subprocess.Popen | None = None
        self.fired_at: float | None = None
        self.stop_requested = False
        self.rate_bps = 0.0
        self.tail_path: Path | None = None
        self.tail_start: int | None = None

    def downloaded(self) -> int:
        try:
            return self.path.stat().st_size
        except OSError:
            return 0


def write_state(run: Run) -> None:
    data = {
        "name": run.name,
        "file": run.filename,
        "phase": run.phase,
        "total_bytes": run.total,
        "downloaded_bytes": run.downloaded(),
        "rate_mbps": round(run.rate_bps * 8 / 1e6, 1),
        "download_done": run.download_done,
        "pid": os.getpid(),
        "updated": time.strftime("%Y-%m-%d %H:%M:%S"),
    }
    tmp = STATE_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=1))
    tmp.replace(STATE_FILE)


def probe_total(url: str) -> int | None:
    """Total size after redirects, or None if the source will not say."""
    try:
        out = subprocess.run(
            ["curl", "-sIL", "--max-time", "30", url],
            capture_output=True, text=True, timeout=40,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    sizes = re.findall(r"(?im)^content-length:\s*(\d+)", out)
    return int(sizes[-1]) if sizes else None


def fetch_tail(url: str, run: Run) -> None:
    """Pre-fetch the last TAIL_BYTES of the file into a side cache.

    Players read the tail (MKV cues/index) while loading, long before
    a sequential download reaches it. The serve handler answers tail
    reads from this cache, so the player never waits on the frontier
    for them (the wait stalled VLC at 3:51 on the Maverick run,
    2026-11-09). Any failure leaves the cache off and serving behaves
    exactly as it did before this existed.
    """
    if not run.total or run.total <= TAIL_BYTES:
        return
    tail_path = MEDIA / f"{run.filename}.tail"
    start = run.total - TAIL_BYTES
    try:
        rc = subprocess.run(
            ["curl", "-sL", "--max-time", "180",
             "-r", f"{start}-{run.total - 1}",
             "-o", str(tail_path), url],
            capture_output=True, timeout=200,
        ).returncode
        if rc == 0 and tail_path.stat().st_size == TAIL_BYTES:
            run.tail_path = tail_path
            run.tail_start = start
            log.info("tail cache ready: last %d bytes", TAIL_BYTES)
        else:
            tail_path.unlink(missing_ok=True)
            log.error("tail fetch failed (rc=%s); serving without it", rc)
    except (subprocess.SubprocessError, OSError) as exc:
        log.error("tail fetch error %s; serving without it", exc)


def make_handler(run: Run):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the log clean
            pass

        def _headers(self, start: int, end: int, code: int) -> None:
            total = run.total if run.total is not None else run.downloaded()
            self.send_response(code)
            if code == 206:
                self.send_header(
                    "Content-Range", f"bytes {start}-{end}/{total}"
                )
            self.send_header("Content-Type", "video/x-matroska")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            self.end_headers()

        def _serve(self, send_body: bool) -> None:
            name = self.path.split("?")[0].lstrip("/")
            if name != run.filename:
                self.send_error(404)
                return
            total = run.total if run.total is not None else run.downloaded()
            start, end, code = 0, total - 1, 200
            rng = self.headers.get("Range")
            if rng:
                m = re.match(r"bytes=(\d+)-(\d*)", rng)
                if m:
                    start = int(m.group(1))
                    if m.group(2):
                        end = min(int(m.group(2)), total - 1)
                    code = 206
            if (
                not run.download_done
                and run.tail_path is not None
                and run.tail_start is not None
                and start >= run.tail_start
            ):
                # Tail cache hit: real bytes for the player's index
                # reads at the file tail (see fetch_tail).
                self._headers(start, end, 206)
                if not send_body:
                    return
                try:
                    with open(run.tail_path, "rb") as tfh:
                        tfh.seek(start - run.tail_start)
                        left = end - start + 1
                        while left > 0:
                            data = tfh.read(min(1 << 20, left))
                            if not data:
                                return
                            try:
                                self.wfile.write(data)
                            except (BrokenPipeError, ConnectionResetError):
                                return
                            left -= len(data)
                except OSError:
                    return
                return
            if not run.download_done and start > run.downloaded():
                # Past-frontier probe: the player seeks to the
                # file tail to read the MKV index. Answer at once
                # with an empty 206 (instant EOF). An error code
                # here is fatal to ExoPlayer (416 proved it in its
                # log, 2026-11-09) and the old 180 s stall made it
                # time out and load nothing; EOF sends the
                # extractor back to the bytes that exist. This
                # check must precede the start >= total check:
                # while the total is still being probed, `total`
                # above stands in as downloaded(), which would
                # 416 exactly this probe. James approved this
                # fix 2026-11-09.
                real_total = (
                    run.total if run.total is not None else start + 1
                )
                self.send_response(206)
                self.send_header(
                    "Content-Range",
                    f"bytes {start}-{start}/{real_total}",
                )
                self.send_header("Content-Type", "video/x-matroska")
                self.send_header("Accept-Ranges", "bytes")
                self.send_header("Content-Length", "0")
                self.end_headers()
                return
            if start >= total:
                self.send_error(416)
                return
            self._headers(start, end, code)
            if not send_body:
                return
            pos = start
            remaining = end - start + 1
            stalled_since: float | None = None
            with open(run.path, "rb") as fh:
                fh.seek(pos)
                while remaining > 0:
                    if run.stop_requested:
                        return
                    available = run.downloaded() - pos
                    if available <= 0:
                        if run.download_done:
                            return  # file shorter than promised; bail
                        if run.download_error:
                            return
                        now = time.monotonic()
                        if stalled_since is None:
                            stalled_since = now
                        elif now - stalled_since > STALL_LIMIT_S:
                            return
                        time.sleep(0.3)
                        continue
                    stalled_since = None
                    chunk = fh.read(min(1 << 20, available, remaining))
                    if not chunk:
                        time.sleep(0.2)
                        continue
                    try:
                        self.wfile.write(chunk)
                    except (BrokenPipeError, ConnectionResetError):
                        return
                    pos += len(chunk)
                    remaining -= len(chunk)

        def do_GET(self):
            self._serve(send_body=True)

        def do_HEAD(self):
            self._serve(send_body=False)

    return Handler


def player_state() -> int | None:
    """The player's playback state (3 playing, 2 paused/loaded), or None.

    Both players count: Just Player (playlists and the direct route)
    and VLC (the fetch route fires into it since 2026-11-09). Watching
    only Just Player made _serve_finished end a VLC serve mid-movie
    that same day: VLC playing never registered, so the player read
    as absent for the full 10 minutes.
    dumpsys records can freeze; callers treat this as advisory only.
    """
    try:
        out = subprocess.run(
            ADB + ["shell", "dumpsys", "media_session"],
            capture_output=True, text=True, timeout=20,
        ).stdout
    except (subprocess.SubprocessError, OSError):
        return None
    if "com.brouken.player" not in out and "org.videolan.vlc" not in out:
        return None
    for state in (3, 2):
        if f"state=PlaybackState {{state={state}," in out:
            return state
    return None


def player_playing() -> bool:
    return player_state() == 3


def fire(run: Run) -> bool:
    """Fire the local URL; True when the player shows it loaded.

    A loaded-but-paused player (state 2) counts as landed: the skill's own
    rule is that a paused player may be James. The window is generous
    because a growing file can take minutes to open. A False return is
    NOT fatal; the caller keeps serving regardless (2026-11-08 lesson:
    tearing the server down on a verify miss kills a movie that is
    actually starting).
    """
    local_url = f"http://{LAN_IP}:{PORT}/{run.filename}"
    try:
        MIX_PATH.write_text(f"#EXTM3U\n#EXTINF:-1,{run.name}\n{local_url}\n")
        result = subprocess.run(
            ["/bin/bash", FIRE_SCRIPT, "vlc"], capture_output=True, timeout=60
        )
    except (OSError, subprocess.SubprocessError) as exc:
        log.error("fire command could not run: %s", type(exc).__name__)
        return False
    if result.returncode:
        log.error("fire command failed: exit %s", result.returncode)
        return False
    log.info("fired %s via fire_first.sh", run.filename)
    for _ in range(48):  # up to ~4 minutes for the player to come up
        if player_state() in (2, 3):
            return True
        time.sleep(5)
    return False


def read_pid() -> int:
    pid = int(PID_FILE.read_text().strip())
    if not 0 < pid <= 2**31 - 1:
        raise ValueError("invalid fetcher PID")
    return pid


def cmd_start(args: argparse.Namespace) -> int:
    try:
        pid = read_pid()
    except FileNotFoundError:
        pass
    except (OSError, ValueError):
        log.error("cannot read a valid fetcher PID")
        return 2
    else:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            PID_FILE.unlink(missing_ok=True)
        except OSError:
            log.error("cannot confirm that the existing fetcher stopped")
            return 2
        else:
            log.error("a fetcher run is already active; stop it first")
            return 2
    try:
        with Path(args.url_file).open() as file:
            url = file.readline().strip()
    except (OSError, UnicodeError) as exc:
        log.error("cannot read URL file: %s", type(exc).__name__)
        return 2
    if not url:
        log.error("url file is empty")
        return 2
    slug = re.sub(r"[^a-z0-9-]+", "-", args.name.lower()).strip("-") or "movie"
    ext = "mkv"
    m = re.search(r"\.(mkv|mp4|avi|ts)(?:\?|$)", urlsplit(url).path, re.I)
    if m:
        ext = m.group(1).lower()
    run = Run(slug, f"{slug}.{ext}", probe_total(url))
    MEDIA.mkdir(parents=True, exist_ok=True)
    PID_FILE.write_text(str(os.getpid()))
    log.info(
        "start name=%s host=%s total=%s",
        slug, urlsplit(url).hostname, run.total,
    )

    fetch_tail(url, run)

    def _term(_sig, _frame):
        run.stop_requested = True

    signal.signal(signal.SIGTERM, _term)
    signal.signal(signal.SIGINT, _term)

    run.phase = "downloading"
    write_state(run)
    run.curl = subprocess.Popen(
        [
            "curl", "-sL", "-C", "-", "--retry", "3", "--retry-delay", "5",
            "-o", str(run.path), url,
        ]
    )
    try:
        server = ThreadingHTTPServer(("0.0.0.0", PORT), make_handler(run))
    except OSError as exc:
        run.phase = "error"
        write_state(run)
        log.error("cannot bind port %d: %s", PORT, exc)
        if run.curl.poll() is None:
            run.curl.terminate()
        PID_FILE.unlink(missing_ok=True)
        return 1
    threading.Thread(target=server.serve_forever, daemon=True).start()
    log.info("serving on port %d", PORT)

    if args.head_start_bytes > 0:
        threshold = args.head_start_bytes
    elif args.mbps > 0:
        # Bank 10 minutes of content. The pull runs several times faster
        # than playback, so the cushion only grows; 10 minutes absorbs
        # any realistic dip (James's call, 2026-11-08).
        threshold = max(GIB // 2, int(args.mbps * 1e6 / 8 * 600))
    elif run.total:
        threshold = max(GIB, int(run.total * 0.20))
    else:
        threshold = None  # unknown size: wait for the full download
    log.info("head-start threshold: %s bytes", threshold)

    last_size, last_tick = 0, time.monotonic()
    fired = False
    while not run.stop_requested:
        rc = run.curl.poll()
        if rc is not None:
            run.download_done = rc == 0
            run.download_error = rc != 0
            if run.download_error:
                run.phase = "error"
                write_state(run)
                log.error("curl exited %d", rc)
                break
            if run.download_done and run.tail_path is not None:
                try:
                    run.tail_path.unlink(missing_ok=True)
                except OSError:
                    pass
                run.tail_path = None
                run.tail_start = None
        now = time.monotonic()
        size = run.downloaded()
        if now > last_tick:
            run.rate_bps = (size - last_size) / (now - last_tick)
            last_size, last_tick = size, now
        if not fired:
            run.phase = "downloading" if run.download_done is False else "banked"
            ready = run.download_done or (
                threshold is not None and size >= threshold
            )
            write_state(run)
            if ready:
                run.phase = "firing"
                write_state(run)
                if args.no_fire:
                    run.phase = "serving"
                    log.info("no-fire test mode: skipping the fire")
                elif fire(run):
                    run.phase = "serving"
                    log.info("playback verified")
                else:
                    run.phase = "serving-unverified"
                    log.error(
                        "fire issued but playback did not verify; "
                        "continuing to serve (never tear down on a miss)"
                    )
                run.fired_at = time.time()
                fired = True
        else:
            write_state(run)
            if run.download_done and _serve_finished(run):
                run.phase = "done"
                write_state(run)
                log.info("serve finished; exiting")
                break
        time.sleep(2)

    if run.stop_requested:
        run.phase = "stopped"
        write_state(run)
        log.info("stopped on request")
    if run.curl and run.curl.poll() is None:
        run.curl.terminate()
    server.shutdown()
    PID_FILE.unlink(missing_ok=True)
    return 0 if run.phase in ("done", "stopped", "serving") else 1


def _serve_finished(run: Run) -> bool:
    """Serve ends when the player has been absent 10 minutes (sustained,
    so one bad dumpsys read cannot kill a movie) or the cap hits."""
    if run.fired_at and time.time() - run.fired_at > MAX_SERVE_S:
        return True
    if player_playing():
        run._absent_since = None
        return False
    if getattr(run, "_absent_since", None) is None:
        run._absent_since = time.time()
    return time.time() - run._absent_since > 600


def cmd_status(_args: argparse.Namespace) -> int:
    if not STATE_FILE.exists():
        print("no fetcher run recorded")
        return 0
    data = json.loads(STATE_FILE.read_text())
    alive = False
    if PID_FILE.exists():
        try:
            os.kill(read_pid(), 0)
            alive = True
        except PermissionError:
            alive = True
        except (OSError, ValueError):
            alive = False
    total = data.get("total_bytes")
    done = data.get("downloaded_bytes", 0)
    pct = f"{done * 100 // total}%" if total else "?"
    print(
        f"{data.get('name')} phase={data.get('phase')} alive={alive} "
        f"downloaded={done} of {total} ({pct}) "
        f"rate={data.get('rate_mbps')} Mbps updated={data.get('updated')}"
    )
    return 0


def cmd_stop(_args: argparse.Namespace) -> int:
    try:
        pid = read_pid()
    except FileNotFoundError:
        print("no fetcher pid file")
        return 0
    except (OSError, ValueError):
        print("cannot read a valid fetcher PID", file=sys.stderr)
        return 2
    try:
        os.kill(pid, signal.SIGTERM)
        print(f"sent stop to {pid}")
    except ProcessLookupError:
        print(f"pid {pid} not running")
    except OSError:
        print(f"cannot stop pid {pid}", file=sys.stderr)
        return 1
    return 0


def main() -> int:
    BASE.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=str(LOG_FILE),
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    parser = argparse.ArgumentParser(description="Shield fetcher")
    sub = parser.add_subparsers(dest="cmd", required=True)
    p_start = sub.add_parser("start")
    p_start.add_argument("--url-file", required=True)
    p_start.add_argument("--name", required=True)
    p_start.add_argument("--head-start-bytes", type=int, default=0)
    p_start.add_argument(
        "--mbps", type=float, default=0,
        help="pick's average bitrate; head-start banks 10 minutes of it",
    )
    p_start.add_argument("--no-fire", action="store_true")
    p_start.set_defaults(fn=cmd_start)
    sub.add_parser("status").set_defaults(fn=cmd_status)
    sub.add_parser("stop").set_defaults(fn=cmd_stop)
    args = parser.parse_args()
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())
