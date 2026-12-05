"""Buffer an existing Matroska remux for Just Player without changing its tracks.

The origin URL comes from trusted resolver JSON on stdin, never argv. A strong
ETag allows a leading bank and a tail bank to be staged before playback. Other
blocks are cached on demand so a seek need not wait for sequential downloading.
Without a usable validator, stage the whole file from one response instead.

Pipe the single-item resolver manifest to ``run --dry-run`` to check the route.
An approved live run needs ``--allow-lan --bind HOST_IP --shield-ip SHIELD_IP``
and a known duration for end detection. Send SIGINT or SIGTERM to cancel.
"""

import argparse
from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPException
from ipaddress import IPv4Address
import json
import logging
import math
import os
from pathlib import Path
import re
import signal
import subprocess
import sys
from tempfile import TemporaryFile
from threading import Event, Lock, Thread
from time import monotonic, sleep
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener

from cue import Cue, Step
from playback import Busy, Item, RunState, Shield, own, unpack
from remux import (
    RemuxError,
    StagedMedia,
    _MediaHandler,
    _MediaServer,
    _Redirects,
    _bind_address,
    _require_space,
    _source_size,
    _url_scheme,
)

MIB = 1024**2
ARCHIVE = Path("/srv/archive")
EBML = b"\x1a\x45\xdf\xa3"
TAG = re.compile(r'"[\x21\x23-\x7e\x80-\xff]*"')
PROBE = re.compile(r"bytes 0-0/([0-9]{1,20})")
LOG = logging.getLogger(__name__)


def should_buffer(size_bytes: int | None, bitrate_bps: int | None) -> bool:
    """House playback route. Unknown values are represented by None."""
    for value in (size_bytes, bitrate_bps):
        if value is not None and (type(value) is not int or value <= 0):
            raise ValueError("Size and bitrate must be positive integers when known.")
    if bitrate_bps is not None:
        return bitrate_bps > 40_000_000
    return size_bytes is not None and size_bytes > 20_000_000_000


@dataclass(frozen=True)
class BufferConfig:
    spool_root: Path
    max_source_bytes: int = 128 * 1024 * MIB
    reserve_bytes: int = 512 * MIB
    bank_seconds: int = 600
    minimum_head_bytes: int = 512 * MIB
    tail_bytes: int = 128 * MIB
    block_bytes: int = 8 * MIB
    socket_timeout: float = 10.0
    prepare_timeout: float = 3600.0
    block_timeout: float = 45.0

    def __post_init__(self):
        for n in (self.max_source_bytes, self.minimum_head_bytes, self.block_bytes):
            if type(n) is not int or n <= 0:
                raise ValueError("Buffer capacity and block sizes must be positive.")
        for n in (self.reserve_bytes, self.bank_seconds, self.tail_bytes):
            if type(n) is not int or n < 0:
                raise ValueError("Buffer reserve and bank parameters cannot be negative.")
        for n in (self.socket_timeout, self.prepare_timeout, self.block_timeout):
            if not math.isfinite(n) or n <= 0:
                raise ValueError("Buffer deadlines must be finite and positive.")


class _Transient(RemuxError):
    pass


def _retry(action):
    try:
        return action()
    except _Transient:
        return action()


def _headers(response, length):
    headers = response.headers
    if (headers.get_all("Content-Length") != [str(length)]
            or headers.get_all("Transfer-Encoding")
            or [e.lower() for e in headers.get_all("Content-Encoding", ["identity"])]
            != ["identity"]):
        raise RemuxError("Origin returned invalid byte framing.")


class _Buffer:
    def __init__(self, url, config, file, cancelled=lambda: False):
        self.url = url
        self.cfg = config
        self.file = file
        self.size = 0
        self.tag = None
        self.complete = False
        self.cached = set()
        self.lock = Lock()
        self.stop = Event()
        self.failed = Event()
        self.cancelled = cancelled

    def _open(self, value, deadline):
        remaining = deadline - monotonic()
        if remaining <= 0 or self.stop.is_set() or self.cancelled():
            raise RemuxError("Buffer stopped or reached its deadline.")
        headers = {"Range": value, "Accept-Encoding": "identity", "User-Agent": "Mozilla/5.0"}
        if self.tag is not None:
            headers["If-Match"] = self.tag
        try:
            return build_opener(_Redirects()).open(
                Request(self.url, headers=headers),
                timeout=min(remaining, self.cfg.socket_timeout),
            )
        except HTTPError as exc:
            exc.close()
            if exc.code in (408, 429, 500, 502, 503, 504):
                raise _Transient("Temporary HTTP failure from remux origin.") from None
            raise RemuxError("Remux origin rejected the request.") from None
        except (URLError, OSError, HTTPException):
            raise _Transient("Remux origin connection failed.") from None
        except ValueError:
            raise RemuxError("Invalid remux origin request.") from None

    def _copy(self, response, length, deadline):
        while length:
            if self.stop.is_set() or monotonic() >= deadline or self.cancelled():
                raise RemuxError("Buffer stopped or reached its deadline.")
            try:
                chunk = response.read1(min(length, 256 * 1024))
            except (OSError, HTTPException):
                raise _Transient("Remux origin transfer interrupted.") from None
            if not chunk:
                raise _Transient("Remux origin ended before the advertised length.")
            if self.stop.is_set() or monotonic() >= deadline:
                raise RemuxError("Buffer stopped or reached its deadline.")
            self.file.write(chunk)
            length -= len(chunk)
        self.file.flush()

    def _reserve(self, size, expected):
        if not 4 < size <= self.cfg.max_source_bytes:
            raise RemuxError("Origin size is empty or outside the configured byte cap.")
        if expected is not None and size != expected:
            raise RemuxError("Origin size differs from the manifest.")
        if not self.size:
            _require_space(self.cfg.spool_root, size + self.cfg.reserve_bytes)
            os.posix_fallocate(self.file.fileno(), 0, size)
            self.size = size
        elif self.size != size:
            raise RemuxError("Origin size changed while staging.")

    def _whole(self, response, expected, deadline):
        size = _source_size(response, self.cfg.max_source_bytes)
        self._reserve(size, expected)
        self.file.seek(0)
        self._copy(response, size, deadline)
        self.complete = True

    def _probe(self, expected, deadline):
        with self._open("bytes=0-0", deadline) as response:
            if response.status == 200:
                self._whole(response, expected, deadline)
                return
            values = response.headers.get_all("Content-Range", [])
            match = PROBE.fullmatch(values[0]) if len(values) == 1 else None
            if response.status != 206 or not match:
                raise RemuxError("Origin did not return the requested probe range.")
            _headers(response, 1)
            self._reserve(int(match[1]), expected)
            self.url = response.geturl()
            tags = response.headers.get_all("ETag", [])
            if len(tags) == 1 and TAG.fullmatch(tags[0]):
                self.tag = tags[0]

    def _fetch(self, block, deadline):
        start = block * self.cfg.block_bytes
        end = min(start + self.cfg.block_bytes, self.size) - 1
        with self._open(f"bytes={start}-{end}", deadline) as response:
            length = end - start + 1
            _headers(response, length)
            if (response.status != 206 or response.geturl() != self.url
                    or response.headers.get_all("ETag") != [self.tag]
                    or response.headers.get_all("Content-Range")
                    != [f"bytes {start}-{end}/{self.size}"]):
                raise RemuxError("Origin did not return a matching validated range.")
            self.file.seek(start)
            self._copy(response, length, deadline)
        self.cached.add(block)

    def _whole_request(self, deadline):
        with self._open("bytes=0-", deadline) as response:
            self._whole(response, self.size, deadline)

    def prepare(self, bitrate, expected):
        deadline = monotonic() + self.cfg.prepare_timeout
        _retry(lambda: self._probe(expected, deadline))
        if not self.complete and (self.tag is None or bitrate is None):
            self.tag = None
            _retry(lambda: self._whole_request(deadline))
        if not self.complete:
            self._bank(bitrate, deadline)
        if os.pread(self.file.fileno(), len(EBML), 0) != EBML:
            raise RemuxError("Origin is not an EBML media file.")

    def _bank(self, bitrate, deadline):
        step = self.cfg.block_bytes
        head = max(self.cfg.minimum_head_bytes, (bitrate * self.cfg.bank_seconds + 7) // 8)
        head = max(len(EBML), min(self.size, head))
        tail = max(0, self.size - self.cfg.tail_bytes)
        for start, end in ((0, head), (tail, self.size)):
            if start == end:
                continue
            for block in range(start // step, (end + step - 1) // step):
                if block not in self.cached:
                    _retry(lambda: self._fetch(block, deadline))

    def read(self, start, length):
        step = self.cfg.block_bytes
        block = start // step
        if not self.complete:
            deadline = monotonic() + self.cfg.block_timeout
            if not self.lock.acquire(timeout=self.cfg.block_timeout):
                if not self.stop.is_set():
                    self.failed.set()
                raise RemuxError("Timed out waiting for a buffer block.")
            try:
                if self.stop.is_set() or self.failed.is_set():
                    raise RemuxError("Remux cache is no longer available.")
                if block not in self.cached:
                    _retry(lambda: self._fetch(block, deadline))
            except (RemuxError, OSError):
                if not self.stop.is_set():
                    self.failed.set()
                raise
            finally:
                self.lock.release()
        return os.pread(self.file.fileno(), min(length, step - start % step), start)


class _Handler(_MediaHandler):
    def _serve_media(self):
        if self.path != self.server.route or self.server.stopping.is_set():
            self._headers(404, 0)
            return
        if self.server.buffer.failed.is_set():
            self._headers(503, 0)
            return
        self._send_media(None, self.server.buffer.size)

    def _stream(self, _source, start, length):
        while length and not self.server.stopping.is_set():
            try:
                data = self.server.buffer.read(start, min(length, 256 * 1024))
            except (OSError, RemuxError):
                # Headers were already sent. Close short rather than serve unverified bytes.
                self.close_connection = True
                return
            if not data:
                return
            self.wfile.write(data)
            start += len(data)
            length -= len(data)


def _approved_address(address, allow_lan, shield_ip):
    host, port = _bind_address(address)
    loopback = IPv4Address(host).is_loopback
    peer = _bind_address((shield_ip, 0))[0] if shield_ip is not None else None
    if not loopback and not (allow_lan and port == 8901 and peer and peer != host):
        raise RemuxError("LAN needs approval, --allow-lan, port 8901 and --shield-ip.")
    if peer and IPv4Address(peer).is_loopback != loopback:
        raise RemuxError("Shield peer must be on the same address scope as the bind.")
    return (host, port), peer


class _PeerServer(_MediaServer):
    def __init__(self, address, cache, peer):
        self.buffer = cache
        self.peer = peer
        super().__init__(address, StagedMedia(cache.cfg.spool_root, cache.size))
        self.RequestHandlerClass = _Handler

    def verify_request(self, _request, client_address):
        return self.peer is None or client_address[0] == self.peer


@contextmanager
def _serve(cache, endpoint):
    address, peer = endpoint
    with _PeerServer(address, cache, peer) as server:
        thread = Thread(target=server.serve_forever, args=(0.05,))
        thread.start()
        try:
            host, port = server.server_address
            yield f"http://{host}:{port}{server.route}", cache.failed.is_set
            if cache.failed.is_set():
                raise RemuxError("Remux origin failed after playback was started.")
        finally:
            cache.stop.set()
            server.stopping.set()
            server.shutdown()
            server.disconnect_clients()
            thread.join()


@contextmanager
def buffered_remux(url, bitrate_bps, config, *, size_bytes=None,
                   address=("127.0.0.1", 0), allow_lan=False, shield_ip=None):
    """Yield an ephemeral buffered-media URL. Exit closes the server and the spool."""
    endpoint = _approved_address(address, allow_lan, shield_ip)
    with _buffered_session(url, (size_bytes, bitrate_bps), config, endpoint) as (local, _):
        yield local


@contextmanager
def _buffered_session(url, metadata, config, endpoint, cancelled=lambda: False):
    size_bytes, bitrate_bps = metadata
    if not should_buffer(size_bytes, bitrate_bps):
        raise RemuxError("Source is below the buffering threshold; use direct playback.")
    _url_scheme(url)
    with TemporaryFile(dir=config.spool_root) as file:
        cache = _Buffer(url, config, file, cancelled)
        cache.prepare(bitrate_bps, size_bytes)
        with _serve(cache, endpoint) as session:
            yield session


def _manifest(args):
    payload = sys.stdin.buffer.read(262145)
    if len(payload) > 262144:
        raise ValueError("Manifest is too large.")
    manifest = json.loads(payload)
    item, = unpack(manifest, remux=True)
    if args.media_id is not None and args.media_id != item.media_id:
        raise ValueError("Manifest media ID does not match --media-id.")
    size, bitrate = manifest.get("size_bytes"), manifest.get("bitrate_bps")
    duration = item.duration_ms
    if args.duration_seconds is not None:
        if not 0 < args.duration_seconds <= 12 * 3600:
            raise ValueError("Duration must be positive and at most 12 hours.")
        duration = round(args.duration_seconds * 1000)
        if not duration:
            raise ValueError("Duration must be at least one millisecond.")
    return Item(item.media_id, item.url, item.title, duration), size, bitrate


def _wait(shield, item, cache_failed, cancelled=lambda: False):
    cue = Cue(shield.loaded_sample.item, item.duration_ms)
    cue.observe(shield.loaded_sample)
    deadline = monotonic() + 12 * 3600
    while monotonic() < deadline:
        if cancelled():
            return
        if cache_failed():
            raise RemuxError("Remux origin failed after playback was started.")
        try:
            sample = shield.snapshot("jp")
        except Busy:
            sample = None
        if cue.observe(sample) == Step.ADVANCE:
            return
        sleep(0.5)
    raise RemuxError("Playback hold limit reached without confirmed completion.")


def _run(args, media):
    from agent_playlist import _control
    item, size, bitrate = media
    endpoint = _approved_address((args.bind, 8901), args.allow_lan, args.shield_ip)
    if item.duration_ms is None:
        raise RemuxError("Provide --duration-seconds or a manifest duration_ms.")
    spool = args.spool.resolve(strict=True)
    if not ARCHIVE.is_mount() or ARCHIVE not in spool.parents:
        raise RemuxError("Use a dedicated spool directory on the mounted /srv/archive.")
    config = BufferConfig(spool, args.max_source_bytes)
    state = RunState(args.state_dir)
    shield = Shield(args.adb, args.serial)
    with own(state.root):
        shield.idle()
        with _control(state):
            state.publish("buffering", 0, 1)
        loaded = 0
        cancelled = lambda: state.read().get('phase') == 'stopping'

        def finish(phase):
            with _control(state):
                stopped = cancelled()
                state.publish('stopped' if stopped else phase, loaded, 1)
                return stopped

        try:
            with _buffered_session(item.url, (size, bitrate), config, endpoint, cancelled) as session:
                url, cache_failed = session
                with _control(state):
                    if not cancelled():
                        shield.idle()
                        selected = Item(item.media_id, url, item.title, item.duration_ms)
                        if shield.load(selected, "jp"):
                            loaded = 1
                            state.publish("buffered-playing", 1, 1)
                if loaded:
                    _wait(shield, selected, cache_failed, cancelled)
            if finish('ended' if loaded else 'load-unverified'):
                return 0
            return 0 if loaded else 1
        except KeyboardInterrupt:
            finish('interrupted')
            raise
        except (Busy, RemuxError, OSError, subprocess.SubprocessError):
            if finish('blocked'):
                return 0
            raise
    return 0


def _args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run", help="Read one resolver item from stdin")
    run.add_argument("--dry-run", action="store_true")
    run.add_argument("--media-id")
    run.add_argument("--duration-seconds", type=float)
    run.add_argument("--spool", type=Path, default=ARCHIVE / "shield-agent-remux")
    run.add_argument("--max-source-bytes", type=int, default=BufferConfig.max_source_bytes)
    run.add_argument("--bind", help="Explicit approved private LAN IPv4 address")
    run.add_argument("--shield-ip", help="Exact permitted Shield client IPv4 address")
    run.add_argument("--allow-lan", action="store_true", help="Use only with James's approval")
    run.add_argument("--state-dir", type=Path, default=Path.home() / ".shield-v2")
    run.add_argument("--adb", default="/home/server/platform-tools/adb")
    run.add_argument("--serial", default="192.168.1.10:5555")
    return parser.parse_args(argv)


def main(argv=None):
    args = _args(argv)
    try:
        media = _manifest(args)
        item, size, bitrate = media
        route = "buffered" if should_buffer(size, bitrate) else "direct"
        if args.dry_run or route == "direct":
            print(json.dumps({"media_id": item.media_id, "route": route}))
            return 0 if args.dry_run else 2
        if not args.bind or not args.allow_lan or IPv4Address(args.bind).is_loopback:
            raise RemuxError("Live playback needs an approved LAN address and --allow-lan.")
        return _run(args, media)
    except KeyboardInterrupt:
        return 130
    except RemuxError as exc:
        LOG.error("Buffered playback blocked: %s", exc)
    except (Busy, OSError, RecursionError, ValueError, subprocess.SubprocessError):
        LOG.error("Buffered playback blocked. Check the manifest, spool, and Shield state.")
    return 1


def _interrupt(_signum, _frame):
    raise KeyboardInterrupt


if __name__ == "__main__":
    signal.signal(signal.SIGTERM, _interrupt)
    sys.exit(main())
