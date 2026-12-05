"""Offline tests for the PC-side resolver; all credentials and URLs are fixtures."""

import io
import json
import unittest
from email.message import Message
from threading import Barrier, Lock
from unittest.mock import patch
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlsplit

from search import ResolveError, Resolver

MANIFEST = "stremio://duck.example/stremio/example-uuid/example%3Apassword/manifest.json"
DIRECT = "https://media.example/episode.mkv?ticket=sample"


class Response(io.BytesIO):
    def __init__(self, payload=None, *, status=200, headers=None):
        super().__init__(b"" if payload is None else json.dumps(payload).encode())
        self.status = status
        self.headers = Message()
        for key, value in (headers or {}).items():
            self.headers[key] = value


def result(url=DIRECT, filename="Example.1080p.WEB-DL.H264.mkv", **fields):
    return {"filename": filename, "url": url, **fields}


def search_response(*rows):
    return Response({"success": True, "data": {"results": list(rows)}})


def resolver(transport):
    with patch("search.Path.read_text", return_value=MANIFEST + "\n"):
        return Resolver(transport=transport)


class ResolveTests(unittest.TestCase):
    def test_resolves_exact_episode_with_separate_authenticated_search_and_probe(self):
        seen = []

        def transport(request, timeout):
            seen.append((request, timeout))
            if request.get_method() == "GET":
                return search_response(result(size=3_000_000_000, duration=2_400_000))
            return Response(headers={"Content-Type": "video/x-matroska"})

        stream = resolver(transport).resolve("tt0123456:01:03")
        self.assertEqual((stream.url, stream.size_bytes), (DIRECT, 3_000_000_000))
        self.assertEqual(stream.bitrate_bps, 10_000_000)
        self.assertNotIn(DIRECT, repr(stream))
        (get, search_timeout), (head, probe_timeout) = seen
        parsed = urlsplit(get.full_url)
        self.assertEqual((parsed.scheme, parsed.netloc), ("https", "duck.example"))
        self.assertEqual(parsed.path, "/api/v1/search")
        self.assertEqual(parse_qs(parsed.query), {"type": ["series"], "id": ["tt0123456:01:03"]})
        self.assertEqual(get.get_header("Authorization"), "Basic ZXhhbXBsZS11dWlkOmV4YW1wbGU6cGFzc3dvcmQ=")
        self.assertEqual(get.get_header("User-agent"), "Mozilla/5.0")
        self.assertEqual(head.get_method(), "HEAD")
        self.assertEqual(head.full_url, DIRECT)
        self.assertIsNone(head.get_header("Authorization"))
        self.assertGreater(search_timeout, 0)
        self.assertGreater(probe_timeout, 0)

    def test_direct_skips_remux_av1_and_uncached_then_prefers_1080p(self):
        rows = [
            result("https://media.example/remux", "Movie.2160p.BluRay.REMUX.mkv"),
            result("https://media.example/av1", "Movie.1080p.AV1.mkv"),
            result("https://media.example/uncached", cached=False),
            result("https://media.example/720p", "Movie.720p.H264.mp4"),
            result(),
        ]

        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(*rows)
            self.assertEqual(request.full_url, DIRECT)
            return Response(headers={"Content-Length": "12345"})

        stream = resolver(transport).resolve("tt1234567")
        self.assertEqual(stream.size_bytes, 12345)
        self.assertIsNone(stream.bitrate_bps)
        self.assertFalse(stream.is_remux)

    def test_remux_does_not_downgrade_to_direct_or_wrong_resolution(self):
        tested = []

        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(
                    result(),
                    result("https://media.example/1080", "Movie.1080p.REMUX.mkv"),
                    result("https://media.example/2160", "Movie.2160p.REMUX.mkv"),
                )
            tested.append(request.full_url)
            return Response(status=403)

        with self.assertRaises(ResolveError) as raised:
            resolver(transport).resolve("tt1234567", quality="2160p-remux")
        self.assertEqual(raised.exception.code, "no_stream")
        self.assertEqual(tested, ["https://media.example/2160"])

    def test_generic_remux_keeps_highest_available_resolution_if_probe_fails(self):
        seen = []

        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(
                    result("https://media.example/1080", "Movie.1080p.REMUX.mkv"),
                    result("https://media.example/2160", "Movie.2160p.REMUX.mkv"),
                )
            seen.append(request.full_url)
            return Response(status=404)

        with self.assertRaises(ResolveError) as raised:
            resolver(transport).resolve("tt1", quality="remux")
        self.assertEqual(raised.exception.code, "no_stream")
        self.assertEqual(seen, ["https://media.example/2160"])

    def test_generic_remux_returns_remux_metadata(self):
        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(
                    result(),
                    result(filename="Movie.2160p.REMUX.HEVC.mkv", bitrate=50_000_000),
                )
            return Response(headers={"Content-Type": "application/octet-stream"})

        stream = resolver(transport).resolve("tt1234567", quality="remux")
        self.assertTrue(stream.is_remux)
        self.assertEqual(stream.bitrate_bps, 50_000_000)

    def test_probe_follows_redirects_with_head_and_keeps_original_url(self):
        seen = []

        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(result())
            seen.append(request.full_url)
            self.assertEqual(request.get_method(), "HEAD")
            self.assertIsNone(request.get_header("Authorization"))
            if request.full_url == DIRECT:
                redirect = Response(status=302, headers={"Location": "https://cdn.example/a"})
                raise HTTPError(DIRECT, 302, "Found", redirect.headers, redirect)
            return Response(headers={"Content-Type": "video/mp4"})

        self.assertEqual(resolver(transport).resolve("tt1").url, DIRECT)
        self.assertEqual(seen, [DIRECT, "https://cdn.example/a"])

    def test_probe_skips_html_downgrades_and_duplicates(self):
        html = "https://media.example/html"
        downgrade = "https://media.example/insecure"
        seen = []

        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(result(html), result(html), result(downgrade), result())
            seen.append(request.full_url)
            if request.full_url == html:
                return Response(headers={"Content-Type": "text/html; charset=UTF-8"})
            if request.full_url == downgrade:
                return Response(status=302, headers={"Location": "http://cdn.example/a"})
            return Response()

        self.assertEqual(resolver(transport).resolve("tt1").url, DIRECT)
        self.assertEqual(seen, [html, downgrade, DIRECT])

    def test_search_retries_transient_failures_but_not_auth_errors(self):
        calls = []

        def transport(request, timeout):
            calls.append(request.get_method())
            if len(calls) == 1:
                raise URLError("fixture private reason")
            return Response(status=401)

        with self.assertRaises(ResolveError) as raised:
            resolver(transport).resolve("tt1")
        self.assertEqual(raised.exception.code, "search")
        self.assertNotIn("fixture private reason", str(raised.exception))
        self.assertEqual(calls, ["GET", "GET"])

    def test_auth_search_does_not_follow_redirects(self):
        seen = []

        def transport(request, timeout):
            seen.append(request.full_url)
            return Response(status=302, headers={"Location": DIRECT})

        with self.assertRaises(ResolveError) as raised:
            resolver(transport).resolve("tt1")
        self.assertEqual(raised.exception.code, "search")
        self.assertEqual(len(seen), 1)

    def test_invalid_keys_and_quality_never_make_requests(self):
        fail = lambda *_: self.fail("invalid input made a request")
        client = resolver(fail)
        for key in ("tt1:2", "tt1:1:0", "tt1:1:-1", " tt1", "tt1&foo=1"):
            with self.subTest(key=key), self.assertRaises(ResolveError) as raised:
                client.resolve(key)
            self.assertEqual(raised.exception.code, "invalid_id")
        with self.assertRaises(ResolveError) as raised:
            client.resolve("tt1", quality="unknown")
        self.assertEqual(raised.exception.code, "invalid_quality")

    def test_malformed_response_is_distinct_from_empty_search(self):
        for payload, code in (({"data": {}}, "response"),
                              ({"success": True, "data": {"results": []}}, "no_stream")):
            with self.subTest(code=code), self.assertRaises(ResolveError) as raised:
                resolver(lambda *_: Response(payload)).resolve("tt1")
            self.assertEqual(raised.exception.code, code)

    def test_service_cached_false_is_skipped_even_when_url_would_validate(self):
        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(
                    result("https://media.example/not-cached", service={"cached": False}),
                    result(service={"cached": True}),
                )
            self.assertEqual(request.full_url, DIRECT)
            return Response()

        self.assertEqual(resolver(transport).resolve("tt1").url, DIRECT)

    def test_bitrate_can_use_head_size_when_search_provides_duration_only(self):
        def transport(request, timeout):
            if request.get_method() == "GET":
                return search_response(result(duration=2_400_000))
            return Response(headers={"Content-Length": "3000000000"})

        self.assertEqual(resolver(transport).resolve("tt1").bitrate_bps, 10_000_000)

    def test_invalid_manifest_does_not_expose_url_or_make_requests(self):
        with patch("search.Path.read_text", return_value="http://duck.example/private"):
            with self.assertRaises(ResolveError) as raised:
                Resolver(transport=lambda *_: self.fail("invalid manifest made a request"))
        self.assertEqual(raised.exception.code, "config")
        self.assertNotIn("duck.example", str(raised.exception))

    def test_probe_budget_limits_failed_candidates(self):
        heads = []

        def transport(request, timeout):
            if request.get_method() == "GET":
                rows = [result(f"https://media.example/{i}") for i in range(10)]
                return search_response(*rows)
            heads.append(request.full_url)
            return Response(status=404)

        with self.assertRaises(ResolveError) as raised:
            resolver(transport).resolve("tt1")
        self.assertEqual(raised.exception.code, "no_stream")
        self.assertEqual(len(heads), 5)

    def test_playlist_is_concurrent_bounded_ordered_and_keeps_partial_success(self):
        barrier = Barrier(2, timeout=3)
        lock = Lock()
        active = peak = 0
        fetched = []

        def transport(request, timeout):
            nonlocal active, peak
            if request.get_method() == "HEAD":
                return Response()
            key = parse_qs(urlsplit(request.full_url).query)["id"][0]
            with lock:
                fetched.append(key)
                active += 1
                peak = max(peak, active)
            try:
                barrier.wait()
                return search_response() if key == "tt3" else search_response(result())
            finally:
                with lock:
                    active -= 1

        keys = ["tt4", "tt2", "tt3", "tt1", "tt4"]
        outcomes = resolver(transport).resolve_playlist(keys, workers=2)
        self.assertEqual(peak, 2)
        self.assertCountEqual(fetched, set(keys))
        self.assertEqual([item.media_id for item in outcomes], keys)
        self.assertEqual([item.stream is not None for item in outcomes], [True, True, False, True, True])
        self.assertEqual(outcomes[2].error.code, "no_stream")
        self.assertIsNone(outcomes[0].error)

