from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import re
import shutil
from socket import create_connection
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.error import HTTPError
import unittest
from urllib.request import Request, urlopen


PAYLOAD = b"\x1a\x45\xdf\xa3" + bytes(range(256)) * 8


@contextmanager
def origin(payload=PAYLOAD, tag='"stable"', support_ranges=True, change_at=None):
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            selected = self.headers.get("Range")
            requests.append(selected)
            match = re.fullmatch(r"bytes=(\d+)-(\d*)", selected or "")
            if support_ranges and match:
                start = int(match[1])
                end = min(int(match[2] or len(payload) - 1), len(payload) - 1)
                self.send_response(206)
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(payload)}")
                body = payload[start : end + 1]
            else:
                self.send_response(200)
                body = payload
            self.send_header("Content-Length", str(len(body)))
            if tag:
                self.send_header("ETag", '"changed"' if selected == change_at else tag)
            self.end_headers()
            try:
                self.wfile.write(body)
            except ConnectionError:
                pass

        def log_message(self, *_args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, args=(0.01,))
        thread.start()
        try:
            yield f"http://127.0.0.1:{server.server_port}/fixture", requests
        finally:
            server.shutdown()
            thread.join()


class BufferTests(unittest.TestCase):
    def test_lan_requires_a_single_exact_peer_before_origin_io(self):
        from agent_remux import BufferConfig, buffered_remux
        from remux import RemuxError

        with TemporaryDirectory() as root, origin() as (source, upstream):
            config = BufferConfig(Path(root))
            with self.assertRaises(RemuxError):
                with buffered_remux(source, 50_000_000, config, allow_lan=True,
                                    address=("192.168.1.10", 8901)):
                    self.fail("LAN must require an exact Shield IP")
            self.assertEqual(upstream, [])

    def test_socket_peer_is_checked_and_listener_is_closed_on_exit(self):
        from agent_remux import BufferConfig, buffered_remux

        with TemporaryDirectory() as root, origin(support_ranges=False) as (source, _):
            config = BufferConfig(Path(root))
            with buffered_remux(source, 50_000_000, config, shield_ip="127.0.0.1") as url:
                port = int(url.split("/")[2].split(":")[1])
                with urlopen(url, timeout=2) as reply:
                    self.assertEqual(reply.read(), PAYLOAD)
                with create_connection(("127.0.0.1", port), timeout=2,
                                       source_address=("127.0.0.2", 0)) as client:
                    client.sendall(b"GET / HTTP/1.0\r\n\r\n")
                    try:
                        self.assertEqual(client.recv(1), b"")
                    except ConnectionResetError:
                        pass
            with self.assertRaises(ConnectionRefusedError):
                create_connection(("127.0.0.1", port), timeout=2)

    def buffered(self, url, root):
        from agent_remux import BufferConfig, buffered_remux

        config = BufferConfig(Path(root), 8192, reserve_bytes=0, block_bytes=128,
                              minimum_head_bytes=128, tail_bytes=128, bank_seconds=0)
        return buffered_remux(url, 40_000_001, config)

    def test_head_and_tail_ready_before_middle_is_downloaded(self):
        with TemporaryDirectory() as root, origin() as (source, upstream):
            with self.buffered(source, root) as url:
                self.assertNotIn("bytes=512-639", upstream)
                with urlopen(Request(url, method="HEAD"), timeout=2) as reply:
                    self.assertEqual(int(reply.headers["Content-Length"]), len(PAYLOAD))
                for value, expected in (("bytes=-5", PAYLOAD[-5:]),
                                        ("bytes=510-520", PAYLOAD[510:521])):
                    with urlopen(Request(url, headers={"Range": value}), timeout=2) as reply:
                        self.assertEqual(reply.status, 206)
                        self.assertEqual(reply.read(), expected)
                count = upstream.count("bytes=512-639")
                self.assertEqual(count, 1)
                with urlopen(url, timeout=2) as reply:
                    self.assertEqual(reply.read(), PAYLOAD)
                self.assertEqual(upstream.count("bytes=512-639"), count)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_origin_without_strong_range_validator_is_fully_staged(self):
        with TemporaryDirectory() as root, origin(tag=None) as (source, upstream):
            with self.buffered(source, root) as url:
                self.assertEqual(upstream, ["bytes=0-0", "bytes=0-"])
                with urlopen(url, timeout=2) as reply:
                    self.assertEqual(reply.read(), PAYLOAD)
                self.assertEqual(len(upstream), 2)

    def test_changed_origin_never_fills_a_cache_hole(self):
        from remux import RemuxError

        with TemporaryDirectory() as root, origin(change_at="bytes=512-639") as source:
            with self.assertRaisesRegex(RemuxError, "failed after playback"):
                with self.buffered(source[0], root) as url:
                    request = Request(url, headers={"Range": "bytes=512-520"})
                    with urlopen(request, timeout=2) as reply:
                        self.assertEqual(reply.read(9), b"")
                    with self.assertRaises(HTTPError) as rejected:
                        urlopen(url, timeout=2)
                    with rejected.exception as error:
                        self.assertEqual(error.code, 503)
            self.assertEqual(list(Path(root).iterdir()), [])

    def test_size_mismatch_leaves_no_spool(self):
        from agent_remux import BufferConfig, buffered_remux
        from remux import RemuxError

        with TemporaryDirectory() as root, origin() as (source, upstream):
            with self.assertRaisesRegex(RemuxError, "size differs"):
                with buffered_remux(source, 50_000_000, BufferConfig(Path(root)),
                                    size_bytes=len(PAYLOAD) + 1):
                    self.fail("a size mismatch must block publication")
            self.assertEqual(upstream, ["bytes=0-0"])
            self.assertEqual(list(Path(root).iterdir()), [])

    @unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"),
                         "FFmpeg and FFprobe are required for the real media fixture")
    def test_ffprobe_reads_real_matroska_through_progressive_cache(self):
        with TemporaryDirectory() as root:
            fixture = Path(root) / "fixture.mkv"
            subprocess.run([
                "ffmpeg", "-v", "error", "-f", "lavfi", "-i", "testsrc2=size=64x64:rate=10",
                "-f", "lavfi", "-i", "sine=frequency=440", "-t", "1", "-c:v", "mpeg4",
                "-c:a", "aac", str(fixture),
            ], check=True, timeout=20, capture_output=True)
            from agent_remux import BufferConfig, buffered_remux

            config = BufferConfig(Path(root), reserve_bytes=0, block_bytes=1024,
                                  minimum_head_bytes=1024, tail_bytes=1024, bank_seconds=0)
            with origin(fixture.read_bytes()) as (source, requests):
                with buffered_remux(source, 50_000_000, config) as url:
                    probe = subprocess.run([
                        "ffprobe", "-v", "error", "-count_packets", "-show_entries",
                        "stream=codec_name,nb_read_packets", "-of", "json", url,
                    ], check=True, timeout=20, capture_output=True)
                    streams = json.loads(probe.stdout)["streams"]
                    self.assertEqual({row["codec_name"] for row in streams}, {"mpeg4", "aac"})
                    self.assertTrue(all(int(row["nb_read_packets"]) > 0 for row in streams))
                    self.assertGreater(len(requests), 3)


class CliTests(unittest.TestCase):
    def test_direct_exit_never_fetches_or_prints_the_url(self):
        with origin() as (source, requests):
            manifest = {"items": [{"media_id": "tt1", "url": source}],
                        "size_bytes": 80_000_000_000, "bitrate_bps": 40_000_000}
            cli = Path(__file__).with_name("agent_remux.py")
            result = subprocess.run([sys.executable, "-B", str(cli), "run"],
                                    input=json.dumps(manifest), text=True,
                                    capture_output=True, timeout=5)
            self.assertEqual(result.returncode, 2)
            self.assertEqual(json.loads(result.stdout), {"media_id": "tt1", "route": "direct"})
            self.assertEqual(result.stderr, "")
            self.assertEqual(requests, [])


class RouteTests(unittest.TestCase):
    def test_house_threshold_uses_bitrate_when_known(self):
        from agent_remux import should_buffer

        self.assertFalse(should_buffer(90_000_000_000, 40_000_000))
        self.assertTrue(should_buffer(1, 40_000_001))

    def test_unknown_bitrate_uses_size(self):
        from agent_remux import should_buffer

        self.assertFalse(should_buffer(20_000_000_000, None))
        self.assertTrue(should_buffer(20_000_000_001, None))
        self.assertFalse(should_buffer(None, None))
