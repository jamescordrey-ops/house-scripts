"""Isolated download, VLC remux, and single-file HTTP serving for Shield v2.

Nest `with serve(media) as url:` inside `with stage(source_url, config) as media:`.
The spool root must already exist and be operator-controlled. Source URLs and
any supplied remux runner are trusted coordinator inputs. The coordinator owns
port selection, playback, and playlist state. This module publishes only after
both download and remux finish; it never advertises a growing file.
"""

from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from secrets import token_urlsafe
from socket import SHUT_RDWR
from threading import Event, Lock, Thread
import math
import os
import re
import shutil
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from time import monotonic, sleep
from typing import Callable, Iterator
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener


_CHUNK = 256 * 1024
_MIB = 1024**2
_EBML = b"\x1a\x45\xdf\xa3"
_SOURCE = "source.media"
_OUTPUT = "media.mkv"
RemuxRunner = Callable[[Path, Path, int], None]


class RemuxError(RuntimeError):
    """An expected staging or serving failure, without upstream URL details."""


class _RetryDownload(RemuxError):
    pass


@dataclass(frozen=True)
class RemuxConfig:
    spool_root: Path
    max_source_bytes: int
    reserve_bytes: int = 512 * _MIB
    socket_timeout: float = 15.0
    download_timeout: float = 3600.0
    remux_timeout: float = 3600.0
    vlc: str = "cvlc"

    def __post_init__(self) -> None:
        for value in (self.socket_timeout, self.download_timeout, self.remux_timeout):
            if not math.isfinite(value) or value <= 0:
                raise ValueError("timeouts must be finite and positive")
        if type(self.max_source_bytes) is not int or self.max_source_bytes <= 0:
            raise ValueError("max_source_bytes must be a positive integer")
        if type(self.reserve_bytes) is not int or self.reserve_bytes < 0:
            raise ValueError("reserve_bytes must be a nonnegative integer")


@dataclass(frozen=True)
class StagedMedia:
    path: Path
    size: int


def startup_gate_bytes(total_bytes: int, average_mbps: float | None = None) -> int:
    """Calculate a 600-second byte target for coordinator estimates only.

    Use decimal megabits per second and fall back to the entire representation
    if the average rate is unknown or invalid. This is not a readiness signal:
    stage() still requires a completed file.
    """
    if type(total_bytes) is not int or total_bytes <= 0:
        raise ValueError("total_bytes must be a positive integer")
    if average_mbps is None or not math.isfinite(average_mbps) or average_mbps <= 0:
        return total_bytes
    rate, denominator = average_mbps.as_integer_ratio()
    return min(total_bytes, (rate * 75_000_000 + denominator - 1) // denominator)


def _url_scheme(url: str) -> str:
    try:
        parsed = urlsplit(url)
        if (
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and parsed.username is None
            and (parsed.port is None or parsed.port > 0)
        ):
            return parsed.scheme
    except ValueError:
        pass
    raise RemuxError("source must be an HTTP(S) URL without userinfo")


class _Redirects(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _url_scheme(newurl) == "http" and req.type == "https":
            raise RemuxError("refusing an HTTPS-to-HTTP redirect")
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _source_size(response, maximum: int) -> int:
    lengths = response.headers.get_all("Content-Length", [])
    if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,20}", lengths[0]):
        raise RemuxError("source must have one valid Content-Length")
    size = int(lengths[0])
    if not 0 < size <= maximum:
        raise RemuxError("source is empty or exceeds the configured size limit")
    encodings = response.headers.get_all("Content-Encoding", ["identity"])
    if [encoding.lower() for encoding in encodings] != ["identity"]:
        raise RemuxError("source did not return identity content encoding")
    if response.headers.get_all("Transfer-Encoding"):
        raise RemuxError("source returned ambiguous transfer framing")
    ranges = response.headers.get_all("Content-Range", [])
    if response.status == 206 and ranges == [f"bytes 0-{size - 1}/{size}"]:
        return size
    if response.status == 200 and not ranges:
        return size
    raise RemuxError("source did not return the complete requested representation")


def _output_budget(size: int) -> int:
    return size + max(_MIB, size // 10)


def _require_space(root: Path, required: int) -> None:
    if shutil.disk_usage(root).free < required:
        raise RemuxError("insufficient spool space for source, output, and reserve")


def _source_response(url: str, timeout: float):
    request = Request(url, headers={"Accept-Encoding": "identity", "Range": "bytes=0-"})
    try:
        return build_opener(_Redirects()).open(request, timeout=timeout)
    except HTTPError as exc:
        exc.close()
        retryable = exc.code in {408, 429, 500, 502, 503, 504}
        error = _RetryDownload if retryable else RemuxError
        raise error(f"source HTTP request failed ({exc.code})") from None
    except (URLError, HTTPException, OSError):
        raise _RetryDownload("source connection failed") from None
    except ValueError:
        raise RemuxError("invalid source HTTP request") from None


def _copy_source(response, target, remaining: int, deadline: float) -> None:
    while remaining:
        if monotonic() >= deadline:
            raise _RetryDownload("source download deadline exceeded")
        try:
            chunk = response.read1(min(_CHUNK, remaining))
        except (OSError, HTTPException):
            raise _RetryDownload("source interrupted during download") from None
        if not chunk:
            raise _RetryDownload("source ended before Content-Length bytes arrived")
        if monotonic() >= deadline:
            raise _RetryDownload("source download deadline exceeded")
        target.write(chunk)
        remaining -= len(chunk)


def _download_once(url: str, source: Path, config: RemuxConfig) -> int:
    deadline = monotonic() + config.download_timeout
    timeout = min(config.socket_timeout, config.download_timeout)
    with _source_response(url, timeout) as response:
        size = _source_size(response, config.max_source_bytes)
        budget = _output_budget(size)
        _require_space(source.parent, size + budget + config.reserve_bytes)
        with source.open("xb") as target:
            _copy_source(response, target, size, deadline)
    return budget


def _download(url: str, source: Path, config: RemuxConfig) -> int:
    for attempt in range(2):
        try:
            return _download_once(url, source, config)
        except _RetryDownload as exc:
            if attempt:
                raise RemuxError(str(exc)) from None
            source.unlink(missing_ok=True)
            sleep(0.25)
    raise AssertionError("unreachable")


# Apply a hard file-size limit in a fresh child, not a threaded parent's preexec_fn.
_LIMIT_AND_EXEC = (
    "import os,resource,sys; n=int(sys.argv[1]); "
    "resource.setrlimit(resource.RLIMIT_FSIZE,(n,n)); "
    "os.execv(sys.argv[2],sys.argv[2:])"
)


def _vlc_runner(config: RemuxConfig) -> RemuxRunner:
    binary = shutil.which(config.vlc)
    if binary is None:
        raise RemuxError("configured VLC executable not found")
    executable = str(Path(binary).resolve())

    def run(source: Path, output: Path, max_bytes: int) -> None:
        command = [
            sys.executable, "-I", "-B", "-c", _LIMIT_AND_EXEC, str(max_bytes),
            executable, "--intf=dummy", "--ignore-config", "--no-one-instance",
            "--play-and-exit", "--sout-all",
            f"--sout=#std{{access=file,mux=avformat{{mux=matroska}},dst={output.name}}}",
            source.as_uri(),
        ]
        env = dict(os.environ)
        for kind in ("CACHE", "CONFIG", "DATA", "STATE"):
            env[f"XDG_{kind}_HOME"] = str(output.parent / kind.lower())
        try:
            subprocess.run(
                command, cwd=output.parent, env=env, timeout=config.remux_timeout,
                stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL, check=True,
            )
        except subprocess.TimeoutExpired:
            raise RemuxError("VLC remux timed out") from None
        except subprocess.CalledProcessError as exc:
            raise RemuxError(f"VLC remux failed (exit {exc.returncode})") from None

    return run


def _completed(path: Path, budget: int) -> StagedMedia:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or not len(_EBML) < info.st_size < budget:
        raise RemuxError("remux output is missing, empty, or reached its size cap")
    with path.open("rb") as output:
        if output.read(len(_EBML)) != _EBML:
            raise RemuxError("remux output has no EBML header")
    return StagedMedia(path, info.st_size)


@contextmanager
def stage(url: str, config: RemuxConfig,
          runner: RemuxRunner | None = None) -> Iterator[StagedMedia]:
    """Own one private spool directory, deleting it on context exit or failure.

    A trusted runner must synchronously produce an MKV at the given output path
    and honor the provided byte budget; by default VLC runs with a hard limit.
    """
    _url_scheme(url)
    remux = _vlc_runner(config) if runner is None else runner
    try:
        spool = TemporaryDirectory(prefix="shield-remux-", dir=config.spool_root)
    except OSError:
        raise RemuxError("could not create private spool directory") from None
    with spool as temp:
        try:
            root = Path(temp).resolve()
            source, output = root / _SOURCE, root / _OUTPUT
            budget = _download(url, source, config)
            _require_space(root, budget + config.reserve_bytes)
            remux(source, output, budget)
            media = _completed(output, budget)
            source.unlink()
        except OSError:
            raise RemuxError("spool I/O failed or remux output is missing") from None
        yield media


_BYTE_RANGE = re.compile(r"bytes=([0-9]*)-([0-9]*)", re.IGNORECASE)
_LAN_NETWORKS = tuple(
    IPv4Network(network) for network in ("10.0.0.0/8", "172.16.0.0/12", "192.168.1.10/16")
)


def _capped_decimal(digits: str, cap: int) -> int:
    value = digits.lstrip("0") or "0"
    return min(int(value), cap) if len(value) <= len(str(cap)) else cap


def _range(value: str, size: int) -> tuple[int, int]:
    match = _BYTE_RANGE.fullmatch(value)
    if not match or not any(match.groups()):
        raise ValueError("unsupported byte range")
    first, last = match.groups()
    if not first:
        suffix = _capped_decimal(last, size)
        if suffix:
            return size - suffix, size - 1
    else:
        start = _capped_decimal(first, size)
        end = _capped_decimal(last, size - 1) if last else size - 1
        if start <= end:
            return start, end
    raise ValueError("unsatisfiable byte range")


class _MediaServer(ThreadingHTTPServer):
    daemon_threads = False

    def __init__(self, address: tuple[str, int], media: StagedMedia):
        self.media = media
        self.route = f"/{token_urlsafe(24)}/{_OUTPUT}"
        self.stopping = Event()
        self._clients = set()
        self._clients_lock = Lock()
        super().__init__(address, _MediaHandler)

    def get_request(self):
        client, address = super().get_request()
        with self._clients_lock:
            self._clients.add(client)
        return client, address

    def close_request(self, request):
        with self._clients_lock:
            self._clients.discard(request)
        super().close_request(request)

    def disconnect_clients(self) -> None:
        with self._clients_lock:
            for client in self._clients:
                try:
                    client.shutdown(SHUT_RDWR)
                except OSError:
                    continue  # The peer or worker already closed the socket.


class _MediaHandler(BaseHTTPRequestHandler):
    timeout = 10.0
    server: _MediaServer

    def log_message(self, *_args) -> None:
        # The per-server URL is a capability; never log request targets.
        pass

    def handle(self) -> None:
        try:
            super().handle()
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def do_GET(self) -> None:
        self._serve_media()

    def do_HEAD(self) -> None:
        self._serve_media()

    def _headers(self, status, length, content_range=None) -> None:
        self.send_response(status)
        self.send_header("Content-Length", str(length))
        self.send_header("Accept-Ranges", "bytes")
        self.send_header("Cache-Control", "no-store")
        if status in (200, 206):
            self.send_header("Content-Type", "video/x-matroska")
        if content_range is not None:
            self.send_header("Content-Range", content_range)
        self.end_headers()

    def _selection(self, size: int) -> tuple[int, int] | None:
        if self.command != "GET" or self.headers.get("If-Range") is not None:
            return None
        values = self.headers.get_all("Range", [])
        if len(values) > 1:
            raise ValueError("multiple Range headers")
        if values and values[0].partition("=")[0].strip().lower() == "bytes":
            return _range(values[0], size)
        return None

    def _serve_media(self) -> None:
        if self.path != self.server.route or self.server.stopping.is_set():
            self._headers(404, 0)
            return
        media = self.server.media
        try:
            with media.path.open("rb") as source:
                info = os.fstat(source.fileno())
                if not stat.S_ISREG(info.st_mode) or info.st_size != media.size:
                    self._headers(404, 0)
                    return
                self._send_media(source, media.size)
        except (FileNotFoundError, PermissionError):
            self._headers(404, 0)
        except (ConnectionError, TimeoutError):
            self.close_connection = True

    def _send_media(self, source, size: int) -> None:
        try:
            selected = self._selection(size)
        except ValueError:
            self._headers(416, 0, f"bytes */{size}")
            return
        if selected is None:
            start, length = 0, size
            self._headers(200, length)
        else:
            start, end = selected
            length = end - start + 1
            self._headers(206, length, f"bytes {start}-{end}/{size}")
        if self.command == "GET":
            self._stream(source, start, length)

    def _stream(self, source, start: int, length: int) -> None:
        source.seek(start)
        while length and not self.server.stopping.is_set():
            chunk = source.read(min(length, _CHUNK))
            if not chunk:
                break
            self.wfile.write(chunk)
            length -= len(chunk)


def _bind_address(address: tuple[str, int]) -> tuple[str, int]:
    host, port = address
    try:
        ip = IPv4Address(host)
    except ValueError:
        raise RemuxError("bind must be a private or loopback IPv4 address") from None
    if not (ip.is_loopback or any(ip in network for network in _LAN_NETWORKS)):
        raise RemuxError("bind must be a private or loopback IPv4 address")
    if type(port) is not int or not 0 <= port <= 65535:
        raise RemuxError("invalid HTTP port")
    return str(ip), port


@contextmanager
def serve(media: StagedMedia,
          address: tuple[str, int] = ("127.0.0.1", 0)) -> Iterator[str]:
    """Start a temporary single-file server and yield its unguessable HTTP URL.

    Bind defaults to a loopback ephemeral port. A coordinator can explicitly
    supply a private LAN address and an existing approved port.
    """
    if media.size <= 0:
        raise RemuxError("cannot serve empty staged media")
    try:
        server = _MediaServer(_bind_address(address), media)
    except OSError:
        raise RemuxError("could not bind staged-media HTTP server") from None
    with server:
        thread = Thread(target=server.serve_forever, args=(0.05,), daemon=True)
        thread.start()
        try:
            host, port = server.server_address
            yield f"http://{host}:{port}{server.route}"
        finally:
            server.stopping.set()
            server.shutdown()
            server.disconnect_clients()
            thread.join()
