"""Isolated remux tests: no Shield, live paths, or external URLs."""

from contextlib import contextmanager
from dataclasses import replace
from http.client import HTTPConnection
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
import shutil
import socket
import subprocess
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

import remux


PAYLOAD = b"0123456789"
EBML = b"\x1a\x45\xdf\xa3"


@contextmanager
def running_server(handler):
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}"
        finally:
            server.shutdown()
            thread.join()


@contextmanager
def upstream(body=PAYLOAD, status=200, headers=None):
    requests = []
    fields = {"Content-Length": str(len(body))}
    fields.update(headers or {})

    class Origin(BaseHTTPRequestHandler):
        def do_GET(self):
            requests.append(dict(self.headers))
            self.send_response(status)
            for name, value in fields.items():
                if value is not None:
                    self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args):
            pass

    with running_server(Origin) as base:
        yield base + "/source", requests


def fixture_remux(source, destination, budget):
    """Test double for the VLC boundary, not an actual MKV encoder."""
    if budget < len(PAYLOAD) + len(EBML):
        raise AssertionError("test output exceeds budget")
    destination.write_bytes(EBML + source.read_bytes())


class StartupGateTests(unittest.TestCase):
    def test_banks_ten_minutes_at_average_bitrate_with_a_total_size_cap(self):
        self.assertEqual(remux.startup_gate_bytes(800_000_000, 8.0), 600_000_000)
        self.assertEqual(remux.startup_gate_bytes(100_000_000, 8.0), 100_000_000)

    def test_missing_or_invalid_bitrate_falls_back_to_whole_file(self):
        for rate in (None, 0, -1, float("inf"), float("nan")):
            with self.subTest(rate=rate):
                self.assertEqual(remux.startup_gate_bytes(100, rate), 100)


class StageTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.config = remux.RemuxConfig(self.root, max_source_bytes=100, reserve_bytes=0)

    def test_stages_exact_partial_response_covering_whole_source(self):
        with upstream(status=206, headers={"Content-Range": "bytes 0-9/10"}) as origin:
            url, requests = origin
            with remux.stage(url, self.config, fixture_remux) as media:
                self.assertEqual(media.path.read_bytes(), EBML + PAYLOAD)
                self.assertEqual(media.path.parent.stat().st_mode & 0o777, 0o700)
                self.assertEqual(list(media.path.parent.iterdir()), [media.path])
        self.assertEqual(list(self.root.iterdir()), [])
        self.assertEqual(requests[0]["Accept-Encoding"], "identity")
        self.assertEqual(requests[0]["Range"], "bytes=0-")
    def assert_rejected(self, url, message, config=None, runner=None):
        with self.assertRaisesRegex(remux.RemuxError, message):
            with remux.stage(url, config or self.config, runner or fixture_remux):
                self.fail("must not publish an incomplete artifact")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_rejects_inconsistent_partial_response(self):
        with upstream(status=206, headers={"Content-Range": "bytes 0-9/99"}) as (url, _):
            self.assert_rejected(url, "complete requested representation")

    def test_rejects_missing_length_or_encoded_download(self):
        cases = [({"Content-Length": None}, "Content-Length"),
                 ({"Content-Encoding": "gzip"}, "identity"),
                 ({"Transfer-Encoding": "chunked"}, "transfer framing")]
        for fields, message in cases:
            with self.subTest(fields=fields), upstream(headers=fields) as (url, requests):
                self.assert_rejected(url, message)
                self.assertEqual(len(requests), 1)

    def test_truncated_download_retries_once_and_leaves_no_artifact(self):
        with upstream(headers={"Content-Length": "20"}) as (url, requests):
            self.assert_rejected(url, "ended before Content-Length")
        self.assertEqual(len(requests), 2)

    def test_source_limit_is_enforced_before_runner(self):
        def unexpected(*_args):
            self.fail("remux must not run on over-limit input")

        with upstream() as (url, _):
            self.assert_rejected(url, "size limit", replace(self.config, max_source_bytes=9),
                                 unexpected)

    def test_refuses_insufficient_space(self):
        config = replace(self.config, reserve_bytes=shutil.disk_usage(self.root).free)
        with upstream() as (url, _):
            self.assert_rejected(url, "insufficient spool space", config)

    def test_invalid_output_is_not_published(self):
        def invalid(_source, destination, _budget):
            destination.write_bytes(b"not EBML")

        with upstream() as (url, _):
            self.assert_rejected(url, "no EBML header", runner=invalid)

    def test_missing_vlc_is_reported_without_a_download(self):
        config = replace(self.config, vlc=str(self.root / "missing-vlc"))
        with upstream() as (url, requests):
            with self.assertRaisesRegex(remux.RemuxError, "VLC executable not found"):
                with remux.stage(url, config):
                    self.fail("must not publish media")
        self.assertEqual(requests, [])

    def test_vlc_process_failure_is_reported(self):
        binary = shutil.which("false")
        if binary is None:
            self.skipTest("requires a local nonzero-exit executable")
        with upstream() as (url, _):
            with self.assertRaisesRegex(remux.RemuxError, "VLC remux failed"):
                with remux.stage(url, replace(self.config, vlc=binary)):
                    self.fail("must not publish media")
        self.assertEqual(list(self.root.iterdir()), [])

    def test_cleanup_when_consumer_raises(self):
        with upstream() as (url, _), self.assertRaisesRegex(RuntimeError, "consumer"):
            with remux.stage(url, self.config, fixture_remux):
                raise RuntimeError("consumer")
        self.assertEqual(list(self.root.iterdir()), [])


FFMPEG = shutil.which("ffmpeg")
FFPROBE = shutil.which("ffprobe")
VLC = shutil.which("cvlc") or shutil.which("vlc")


@unittest.skipUnless(FFMPEG and FFPROBE, "requires FFmpeg and FFprobe")
class MediaIntegrationTests(unittest.TestCase):
    def check_pipeline(self, runner=None, vlc="cvlc"):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            mp4 = root / "original.mp4"
            subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-f", "lavfi",
                            "-i", "sine=frequency=440:duration=1", "-c:a", "aac", str(mp4)],
                           check=True, timeout=15)
            config = remux.RemuxConfig(root, 1024**2, reserve_bytes=0, vlc=vlc,
                                       remux_timeout=15)
            with upstream(mp4.read_bytes()) as (url, _):
                with remux.stage(url, config, runner) as media, remux.serve(media) as served:
                    probe = subprocess.run(
                        [FFPROBE, "-v", "error", "-show_entries", "stream=codec_name",
                         "-of", "csv=p=0", served], check=True, timeout=15,
                        capture_output=True, text=True,
                    )
                    self.assertEqual(probe.stdout.strip(), "aac")
                    response = request(served, headers={"Range": "bytes=0-3"})
                    self.assertEqual((response[0], response[2]), (206, EBML))
            self.assertEqual(list(root.iterdir()), [mp4])

    def test_http_download_real_ffmpeg_stream_copy_and_http_probe(self):
        def copy(source, destination, _budget):
            subprocess.run([FFMPEG, "-hide_banner", "-loglevel", "error", "-i", str(source),
                            "-c", "copy", str(destination)], check=True, timeout=15)

        self.check_pipeline(copy)

    @unittest.skipUnless(VLC, "VLC is not installed")
    def test_http_download_real_vlc_remux_and_http_probe(self):
        self.check_pipeline(vlc=VLC)


def request(url, method="GET", headers=None, target=None):
    authority, path = url.removeprefix("http://").split("/", 1)
    connection = HTTPConnection(authority, timeout=2)
    try:
        connection.request(method, target or "/" + path, headers=headers or {})
        response = connection.getresponse()
        return response.status, response.headers, response.read()
    finally:
        connection.close()


class ServeTests(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "media.mkv"
        self.path.write_bytes(PAYLOAD)
        self.media = remux.StagedMedia(self.path, len(PAYLOAD))

    def test_get_and_head_have_matching_representation_headers(self):
        with remux.serve(self.media) as url:
            full, head = request(url), request(url, "HEAD")
        self.assertEqual((full[0], head[0]), (200, 200))
        self.assertEqual((full[2], head[2]), (PAYLOAD, b""))
        for key, value in (("Content-Type", "video/x-matroska"),
                           ("Content-Length", "10"), ("Accept-Ranges", "bytes")):
            self.assertEqual((full[1][key], head[1][key]), (value, value))

    def test_single_byte_ranges(self):
        cases = {"2-4": (2, 4), "7-": (7, 9), "-3": (7, 9),
                 "8-999": (8, 9), "-999": (0, 9), "0-0": (0, 0)}
        with remux.serve(self.media) as url:
            for value, (start, end) in cases.items():
                with self.subTest(value=value):
                    status, headers, body = request(url, headers={"Range": f"bytes={value}"})
                    self.assertEqual(status, 206)
                    self.assertEqual(headers["Content-Range"], f"bytes {start}-{end}/10")
                    self.assertEqual(headers["Content-Length"], str(end - start + 1))
                    self.assertEqual(body, PAYLOAD[start:end + 1])

    def test_unsatisfiable_and_unsupported_byte_ranges(self):
        with remux.serve(self.media) as url:
            for value in ("10-", "5-3", "-0", "-", "1-2,4-5", "a-b"):
                with self.subTest(value=value):
                    status, headers, body = request(url, headers={"Range": f"bytes={value}"})
                    self.assertEqual((status, body), (416, b""))
                    self.assertEqual(headers["Content-Range"], "bytes */10")

    def test_head_ignores_range_and_get_ignores_unmatched_if_range(self):
        with remux.serve(self.media) as url:
            head = request(url, "HEAD", {"Range": "bytes=2-4"})
            get = request(url, headers={"Range": "bytes=2-4", "If-Range": '"old"'})
        self.assertEqual((head[0], head[1]["Content-Length"], head[2]), (200, "10", b""))
        self.assertEqual((get[0], get[2]), (200, PAYLOAD))

    def test_only_generated_route_is_exposed(self):
        (self.path.parent / "secret").write_bytes(b"not public")
        with remux.serve(self.media) as url:
            for target in ("/", "/media.mkv", "/secret", "/../secret", "/%2e%2e/secret"):
                with self.subTest(target=target):
                    self.assertEqual(request(url, target=target)[0], 404)
        with self.assertRaises(OSError):
            request(url)

    def test_context_exit_closes_an_idle_client(self):
        with remux.serve(self.media) as url:
            port = int(url.split(":", 2)[-1].split("/", 1)[0])
            client = socket.create_connection(("127.0.0.1", port), timeout=1)
            self.addCleanup(client.close)
            client.sendall(b"GET / HTTP/1.1\r\n")
            self.assertEqual(request(url)[0], 200)
        self.assertEqual(client.recv(1), b"")

    def test_wildcard_bind_is_refused(self):
        with self.assertRaisesRegex(remux.RemuxError, "private|loopback"):
            with remux.serve(self.media, ("0.0.0.0", 0)):
                self.fail("must not bind wildcard listener")


if __name__ == "__main__":
    unittest.main()
