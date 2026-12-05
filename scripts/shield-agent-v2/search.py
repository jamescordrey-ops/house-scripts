"""Read-only PC-side AIOStreams resolver. No playback or shared URL file."""

from __future__ import annotations

import base64
import json
import math
import re
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field, replace
from email.message import Message
from http.client import HTTPException
from pathlib import Path
from time import sleep
from typing import Callable, ContextManager, Iterable, Protocol
from urllib.error import HTTPError
from urllib.parse import SplitResult, unquote, urlencode, urljoin, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

__all__ = ["Resolution", "ResolveError", "Resolver", "Stream"]

_MEDIA_ID = re.compile(r"tt[0-9]+(?::[0-9]+:[0-9]*[1-9][0-9]*)?")
_QUALITIES = {"direct", "remux", "1080p-remux", "2160p-remux"}
_MAX_JSON = 8 * 1024 * 1024
_MAX_PROBES = 5
_REDIRECTS = {301, 302, 303, 307, 308}
_NETWORK_ERRORS = (OSError, HTTPException)


class ResolveError(Exception):
    """Expected failure with a stable code and a credential-free message."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(frozen=True, slots=True)
class Stream:
    media_id: str
    url: str = field(repr=False)
    size_bytes: int | None
    bitrate_bps: int | None
    is_remux: bool


@dataclass(frozen=True, slots=True)
class Resolution:
    """A playlist item. Exactly one of stream or error is set by the resolver."""

    media_id: str
    stream: Stream | None = None
    error: ResolveError | None = None


class _Response(Protocol):
    @property
    def status(self) -> int: ...

    @property
    def headers(self) -> Message: ...

    def read(self, size: int = -1) -> bytes: ...


_Transport = Callable[[Request, float], ContextManager[_Response]]


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _open(request: Request, timeout: float) -> ContextManager[_Response]:
    return build_opener(_NoRedirect()).open(request, timeout=timeout)


def _web_url(value: object) -> SplitResult | None:
    if not isinstance(value, str) or re.search(r"[^!-~]|[\\#]", value):
        return None
    try:
        url = urlsplit(value)
        if url.port == 0 or url.username is not None or url.password is not None:
            return None
    except ValueError:
        return None
    if url.scheme in {"https", "http"} and url.hostname:
        return url
    return None


def _load_manifest(path: Path) -> tuple[str, str]:
    try:
        raw = path.read_text(encoding="utf-8").strip()
        if raw.startswith("stremio://"):
            raw = raw.replace("stremio://", "https://", 1)
        url = _web_url(raw)
        if url and url.scheme == "https" and not url.query:
            parts = url.path.rsplit("/", 3)
            if len(parts) == 4 and parts[-1] == "manifest.json":
                user, password = (unquote(p, errors="strict") for p in parts[-3:-1])
                if user and password and ":" not in user:
                    token = base64.b64encode(f"{user}:{password}".encode()).decode()
                    return f"https://{url.netloc}/api/v1/search", f"Basic {token}"
    except (OSError, UnicodeError):
        pass
    raise ResolveError("config", "Cannot read a valid HTTPS AIOStreams manifest URL.")


def _media_type(media_id: str) -> str:
    if not isinstance(media_id, str) or not _MEDIA_ID.fullmatch(media_id):
        raise ResolveError("invalid_id", "Expected ttNN or ttNN:season:episode.")
    return "series" if ":" in media_id else "movie"


def _check_quality(quality: str) -> None:
    if not isinstance(quality, str) or quality not in _QUALITIES:
        raise ResolveError("invalid_quality", "Unsupported stream quality.")


def _positive_int(value: object) -> int | None:
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,19}", value):
        value = int(value)
    return value if type(value) is int and 0 < value < 2**63 else None


def _rows(body: bytes) -> list[object]:
    try:
        envelope = json.loads(body) if len(body) <= _MAX_JSON else None
    except (ValueError, RecursionError):
        envelope = None
    if isinstance(envelope, dict) and envelope.get("success", True) is True:
        data = envelope.get("data")
        if isinstance(data, dict) and isinstance(data.get("results"), list):
            return data["results"]
    raise ResolveError("response", "AIOStreams did not return a valid search result.")


def _media_tags(row: dict, url: SplitResult) -> str:
    filename = row.get("filename")
    parsed = row.get("parsedFile")
    details = parsed if isinstance(parsed, dict) else {}
    tags = [details.get(key) for key in ("resolution", "quality", "encode")]
    tags.append(filename if isinstance(filename, str) and filename else unquote(url.path))
    return " ".join(tag.lower() for tag in tags if isinstance(tag, str))


def _compatibility(tags: str, quality: str) -> int | None:
    is_remux = bool(re.search(r"\bremux\b", tags))
    if is_remux != (quality != "direct"):
        return None
    if not re.search(r"\.(mkv|mp4|m4v|webm)(?:\s|$)", tags):
        return None
    resolution = next((p for p in ("2160p", "1080p", "720p", "480p") if p in tags), "")
    if quality == "direct":
        if re.search(r"\b(av1|av01|vvc|h[. ]?266|x266)\b", tags):
            return None
        return {"1080p": 0, "720p": 1, "480p": 2, "": 3, "2160p": 4}[resolution]
    if quality != "remux" and quality != f"{resolution}-remux":
        return None
    return {"2160p": 0, "1080p": 1, "720p": 2, "480p": 3, "": 4}[resolution]


@dataclass(frozen=True, slots=True)
class _Candidate:
    rank: tuple[int, bool]
    stream: Stream
    duration_ms: int | None

    def complete(self, head_size: int | None) -> Stream:
        size = self.stream.size_bytes or head_size
        bitrate = self.stream.bitrate_bps
        if bitrate is None and size and self.duration_ms:
            bitrate = size * 8000 // self.duration_ms or None
        return replace(self.stream, size_bytes=size, bitrate_bps=bitrate)


def _candidate(row: object, quality: str, media_id: str) -> _Candidate | None:
    if not isinstance(row, dict):
        return None
    service = row.get("service")
    cached = service.get("cached") if isinstance(service, dict) else None
    url = _web_url(row.get("url"))
    if url is None or cached is False or row.get("cached") is False:
        return None
    rank = _compatibility(_media_tags(row, url).replace("_", " "), quality)
    if rank is None:
        return None
    stream = Stream(
        media_id, row["url"], _positive_int(row.get("size")),
        _positive_int(row.get("bitrate")), quality != "direct",
    )
    unknown_cache = not (cached is True or row.get("cached") is True)
    return _Candidate((rank, unknown_cache), stream, _positive_int(row.get("duration")))


def _ranked(rows: list[object], quality: str, media_id: str) -> Iterable[_Candidate]:
    candidates = (_candidate(row, quality, media_id) for row in rows)
    eligible = (candidate for candidate in candidates if candidate is not None)
    ordered = sorted(eligible, key=lambda item: item.rank)
    seen: set[str] = set()
    for candidate in ordered:
        if quality == "remux" and candidate.rank[0] != ordered[0].rank[0]:
            return
        url = candidate.stream.url
        if url not in seen:
            seen.add(url)
            yield candidate
            if len(seen) >= _MAX_PROBES:
                return


def _probe_size(response: _Response) -> tuple[bool, int | None]:
    mime = response.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
    is_video = not mime or mime.startswith("video/") or mime == "application/octet-stream"
    length = response.headers.get("Content-Length")
    return is_video and length != "0", _positive_int(length)


def _redirect_target(url: str, location: str) -> str | None:
    if not location or re.search(r"[^!-~]|[\\#]", location):
        return None
    try:
        target = urljoin(url, location)
    except ValueError:
        return None
    parsed = _web_url(target)
    if parsed and not (url.startswith("https:") and parsed.scheme != "https"):
        return target
    return None


class Resolver:
    """Load the existing PC manifest; optional transport must be thread-safe."""

    def __init__(
        self,
        manifest_path: str | Path | None = None,
        *,
        timeout: float = 10.0,
        transport: _Transport | None = None,
    ) -> None:
        if type(timeout) not in (int, float) or not 0 < timeout < math.inf:
            raise ResolveError("config", "Timeout must be positive and finite.")
        path = (
            Path(manifest_path) if manifest_path is not None
            else Path.home() / "shield" / "aiostreams_url.txt"
        )
        self._endpoint, self._authorization = _load_manifest(path)
        self._timeout = timeout
        self._transport = _open if transport is None else transport

    def resolve(self, media_id: str, *, quality: str = "direct") -> Stream:
        """Return the first ranked candidate to pass HEAD, or raise ResolveError."""
        _check_quality(quality)
        for candidate in _ranked(self._search(media_id), quality, media_id):
            valid, length = self._probe(candidate.stream.url)
            if valid:
                return candidate.complete(length)
        raise ResolveError("no_stream", "No validated stream found for the requested quality.")

    def resolve_playlist(
        self, media_ids: Iterable[str], *, quality: str = "direct", workers: int = 4
    ) -> list[Resolution]:
        """Resolve distinct keys concurrently, preserving input order and failures."""
        _check_quality(quality)
        if type(workers) is not int or not 1 <= workers <= 8:
            raise ResolveError("invalid_workers", "Expected 1 to 8 playlist workers.")
        if isinstance(media_ids, (str, bytes)):
            raise ResolveError("invalid_id", "Pass an iterable of IMDb keys, not a string.")
        keys = list(media_ids)
        if any(not isinstance(key, str) for key in keys):
            raise ResolveError("invalid_id", "Playlist IMDb keys must be strings.")
        if not keys:
            return []

        def resolve_item(key: str) -> Resolution:
            try:
                return Resolution(key, stream=self.resolve(key, quality=quality))
            except ResolveError as exc:
                return Resolution(key, error=ResolveError(exc.code, str(exc)))

        distinct = list(dict.fromkeys(keys))
        with ThreadPoolExecutor(max_workers=min(workers, len(distinct))) as pool:
            by_id = dict(zip(distinct, pool.map(resolve_item, distinct)))
        return [by_id[key] for key in keys]

    def _request(self, request: Request, timeout: float) -> ContextManager[_Response]:
        try:
            return self._transport(request, timeout)
        except HTTPError as exc:
            return exc

    def _search(self, media_id: str) -> list[object]:
        query = urlencode({"type": _media_type(media_id), "id": media_id})
        # Match the existing AIOStreams helper's client header.
        request = Request(f"{self._endpoint}?{query}", headers={
            "Accept": "application/json", "User-Agent": "Mozilla/5.0",
        })
        request.add_unredirected_header("Authorization", self._authorization)
        for attempt in range(2):
            if attempt:
                sleep(0.1)
            try:
                with self._request(request, self._timeout) as response:
                    if response.status == 200:
                        return _rows(response.read(_MAX_JSON + 1))
                    if response.status not in {408, 429, 500, 502, 503, 504}:
                        break
            except _NETWORK_ERRORS:
                continue
        raise ResolveError("search", "AIOStreams search request failed.")

    def _probe(self, url: str) -> tuple[bool, int | None]:
        seen: set[str] = set()
        for _ in range(4):
            if url in seen:
                break
            seen.add(url)
            try:
                request = Request(url, method="HEAD", headers={"User-Agent": "Mozilla/5.0"})
                with self._request(request, min(self._timeout, 3.0)) as response:
                    if response.status == 200:
                        return _probe_size(response)
                    if response.status not in _REDIRECTS:
                        break
                    target = _redirect_target(url, response.headers.get("Location", ""))
            except _NETWORK_ERRORS:
                break
            if target is None:
                break
            url = target
        return False, None
