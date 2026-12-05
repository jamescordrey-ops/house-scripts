from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capture_hold
import housenode


class FrameCacheTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.frame = Path(directory) / "frame.png"
        revision = object()
        self.enterContext(patch.multiple(housenode, FRAME_FILE=self.frame,
                                         _input_revision=revision, _cached_input_revision=revision))
        self.enterContext(patch.object(housenode, "session_env", return_value={}))
        self.captures = 0
        self.click = {"actions": [{"do": "click"}]}

    def command(self, argv, **kwargs):
        if argv[0] == "spectacle":
            self.captures += 1
            self.frame.write_bytes(str(self.captures).encode())
        return subprocess.CompletedProcess(argv, 0, stderr="")

    def test_reuse_until_input_then_refresh_once(self):
        with patch.object(housenode.subprocess, "run", side_effect=self.command):
            capture = housenode._capture_spectacle_frame_allowed
            self.assertEqual(capture(), b"1")
            self.assertEqual(capture(), b"1")
            housenode.run_input(self.click)
            self.assertEqual(capture(), b"2")
            self.assertEqual(capture(), b"2")

    def test_input_during_capture_requires_another_shot(self):
        def overlap(argv, **kwargs):
            if argv[0] == "spectacle" and self.captures == 0:
                housenode.run_input(self.click)
            return self.command(argv, **kwargs)

        with patch.object(housenode.subprocess, "run", side_effect=overlap):
            self.assertEqual(housenode._capture_spectacle_frame_allowed(), b"1")
            self.assertEqual(housenode._capture_spectacle_frame_allowed(), b"2")

    def test_capture_hold_also_excludes_a_warm_frame(self):
        self.frame.write_bytes(b"cached")
        with patch.object(capture_hold, "STATE", self.frame.parent), \
                patch.object(housenode.subprocess, "run") as run:
            record = capture_hold.take()
            try:
                with self.assertRaisesRegex(ValueError, "capture hold is on"):
                    housenode.capture_frame()
            finally:
                capture_hold.release(record)
            run.assert_not_called()
