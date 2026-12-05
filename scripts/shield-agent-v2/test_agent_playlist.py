import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from agent_playlist import run_playlist
from cue import Evidence
from playback import Busy, Item, RunState, own


class Player:
    def __init__(self, samples=(), loads=(True,)):
        self.samples = iter(samples)
        self.loads = iter(loads)
        self.events = []
        self.loaded_sample = Evidence("First", 3, 0, 10)

    def idle(self):
        self.events.append("idle")

    def load(self, item, kind):
        self.events.append((item.media_id, kind))
        return next(self.loads)

    def snapshot(self, kind):
        self.events.append(("sample", kind))
        return next(self.samples)


def item(media_id="tt1", *, title=None, duration_ms=None):
    url = "https://example.invalid/video?private=fixture"
    return Item(media_id, url, title, duration_ms)


class AgentPlaylistTests(unittest.TestCase):
    def setUp(self):
        folder = self.enterContext(tempfile.TemporaryDirectory())
        self.state = RunState(Path(folder))

    def test_single_item_starts_once_after_idle_check(self):
        player = Player()
        result = run_playlist([item()], player, self.state, poll=0)
        self.assertEqual(player.events, ["idle", ("tt1", "jp")])
        self.assertEqual(result, {"phase": "queue-loaded", "loaded": 1, "total": 1})
        self.assertEqual(self.state.read(), result)

    def test_handoff_requires_fresh_expected_end_and_load_verification(self):
        samples = [
            Evidence("First", 3, 2990, 9),  # Older than confirmed load.
            Evidence("First", 1, 3000, 11),
            Evidence("First", 3, 2990, 12),
            Evidence("First", 2, 3000, 13),
            Evidence("First", 6, 3000, 14),
            None,
            Evidence("Other", 1, 3000, 15),
            Evidence("First", 1, 3000, 12),  # Same timestamp as playing.
            Evidence("First", 1, 3000, 16),
        ]
        player = Player(samples, loads=(True, False))
        items = [item(title="First", duration_ms=3000), item("tt2"), item("tt3")]
        result = run_playlist(items, player, self.state, poll=0)
        self.assertEqual(result, {"phase": "load-unverified", "loaded": 1, "total": 3})
        self.assertEqual(player.events, ["idle", ("tt1", "jp")]
                         + [("sample", "jp")] * len(samples) + [("tt2", "jp")])

    def test_idle_guard_refusal_never_loads(self):
        class Occupied(Player):
            def idle(self):
                raise Busy("occupied")

        player = Occupied()
        result = run_playlist([item()], player, self.state, poll=0)
        self.assertEqual(result, {"phase": "blocked", "loaded": 0, "total": 1})
        self.assertEqual(player.events, [])

    def cli(self, command, *args, payload=""):
        script = Path(__file__).with_name("agent_playlist.py")
        return subprocess.run(
            [sys.executable, "-B", str(script), command,
             "--state-dir", str(self.state.root), *args],
            input=payload, capture_output=True, text=True, timeout=5,
        )

    def test_stop_from_other_process_wins_over_pending_handoff(self):
        test = self

        class Stopping(Player):
            def snapshot(self, kind):
                if not self.events or self.events[-1] != ("sample", kind):
                    return super().snapshot(kind)
                status = test.cli("status")
                test.assertEqual(status.returncode, 0, status.stderr)
                test.assertEqual(json.loads(status.stdout)["phase"], "loaded")
                stop = test.cli("stop")
                test.assertEqual(stop.returncode, 0, stop.stderr)
                test.assertEqual(json.loads(stop.stdout)["phase"], "stopped")
                return Evidence("First", 1, 3000, 30)

        player = Stopping([Evidence("First", 3, 2990, 20)])
        items = [item(title="First", duration_ms=3000), item("tt2")]
        result = run_playlist(items, player, self.state, poll=0)
        self.assertEqual(result, {"phase": "stopped", "loaded": 1, "total": 2})
        self.assertNotIn(("tt2", "jp"), player.events)
        self.assertEqual(json.loads(self.cli("stop").stdout), result)
        with own(self.state.root):
            pass

    def test_handoff_loads_next_item_once_after_adb_recovers(self):
        class TemporaryAdbFailure(Player):
            lost = False

            def snapshot(self, kind):
                if not self.lost:
                    self.lost = True
                    raise Busy("ADB unavailable")
                return super().snapshot(kind)

        samples = [Evidence("First", 3, 2990, 20), Evidence("First", 1, 3000, 30)]
        player = TemporaryAdbFailure(samples, loads=(True, True))
        items = [item(title="First", duration_ms=3000), item("tt2")]
        result = run_playlist(items, player, self.state, poll=0)
        self.assertEqual(result, {"phase": "queue-loaded", "loaded": 2, "total": 2})
        self.assertEqual(player.events, ["idle", ("tt1", "jp"), ("sample", "jp"),
                                         ("sample", "jp"), ("tt2", "jp")])

    def test_missing_metadata_holds_without_polling_device_until_stopped(self):
        def stop_during_wait(_interval):
            status = self.cli("status")
            self.assertEqual(json.loads(status.stdout)["phase"], "holding-metadata")
            self.assertEqual(self.cli("stop").returncode, 0)

        player = Player()
        with patch("agent_playlist.time.sleep", side_effect=stop_during_wait):
            result = run_playlist([item(), item("tt2")], player, self.state)
        self.assertEqual(result, {"phase": "stopped", "loaded": 1, "total": 2})
        self.assertEqual(player.events, ["idle", ("tt1", "jp")])

    def test_competing_runner_cannot_replace_active_status(self):
        player = Player()
        self.state.publish("loaded", 1, 2)
        with own(self.state.root), self.assertRaises(Busy):
            run_playlist([item()], player, self.state, poll=0)
        self.assertEqual(player.events, [])
        self.assertEqual(
            self.state.read(), {"phase": "loaded", "loaded": 1, "total": 2}
        )

    def test_status_distinguishes_an_abandoned_run(self):
        self.state.publish("loaded", 1, 2)
        for command in ("status", "stop"):
            response = self.cli(command)
            self.assertEqual(response.returncode, 0, response.stderr)
            self.assertEqual(json.loads(response.stdout),
                             {"phase": "abandoned", "loaded": 1, "total": 2})
        self.assertEqual(self.state.read()["phase"], "loaded")

    def test_status_of_missing_state_does_not_create_directory(self):
        missing = self.state.root / "missing"
        for command in ("status", "stop"):
            response = self.cli(command, "--state-dir", str(missing))
            self.assertEqual(response.returncode, 0, response.stderr)
            self.assertEqual(json.loads(response.stdout), {"phase": "no-run"})
        self.assertFalse(missing.exists())

    def test_dry_run_validates_full_manifest_without_touching_state(self):
        rows = [{"media_id": "tt1", "url": item().url},
                {"media_id": "tt2:1:2", "url": item().url}]
        response = self.cli("run", "--dry-run", payload=json.dumps({"items": rows}))
        self.assertEqual(response.returncode, 0, response.stderr)
        self.assertEqual(
            json.loads(response.stdout), {"phase": "validated", "total": 2}
        )
        self.assertEqual(list(self.state.root.iterdir()), [])

    def test_invalid_complete_manifest_is_rejected_before_run_without_url_leak(self):
        rows = [{"media_id": "tt1", "url": item().url},
                {"media_id": "tt2", "url": "https://[secret-fixture"}]
        for payload in (json.dumps({"items": rows}), " " * 262145, "[" * 10000):
            response = self.cli("run", payload=payload)
            self.assertNotEqual(response.returncode, 0)
            self.assertEqual(json.loads(response.stdout), {"phase": "invalid-manifest"})
            self.assertNotIn("fixture", response.stdout + response.stderr)
            self.assertNotIn("Traceback", response.stderr)
        self.assertEqual(list(self.state.root.iterdir()), [])
