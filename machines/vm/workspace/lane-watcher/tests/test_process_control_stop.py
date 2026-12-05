from contextlib import suppress
import fcntl
import json
import os
from pathlib import Path
import signal
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import lane_watcher
import process_control


class ProcessControlStopTests(unittest.TestCase):
    TREE = Path(__file__).resolve().parents[1]
    PID = 12345

    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = root / 'state'
        self.state.mkdir()
        self.stopped = self.state / 'STOPPED'
        self.env = {
            'LANE_WATCH_STATE': str(self.state),
            'LANE_WATCH_DIR': str(self.TREE),
        }
        self.enterContext(patch.dict(os.environ, self.env))

    def run_keepalive(self):
        with patch.object(sys, 'argv', ['process_control.py', 'keepalive']):
            process_control.main()

    def test_stop_marker_during_term_wait_prevents_restart(self):
        record = self.state / 'process.json'
        record.write_text(json.dumps({'pid': self.PID}))
        cmdline = b'\0'.join((b'python3', os.fsencode(self.TREE / 'lane_watcher.py'), b'--follow',
                              b'--state-dir', os.fsencode(self.state)))

        def finish_shutdown(_delay):
            self.stopped.touch()
            record.unlink()

        with patch.object(Path, 'read_bytes', return_value=cmdline), \
                patch.object(os, 'kill') as terminate, \
                patch.object(process_control.time, 'sleep', side_effect=finish_shutdown) as wait, \
                patch.object(subprocess, 'Popen') as launch:
            self.run_keepalive()

        terminate.assert_called_once_with(self.PID, signal.SIGTERM)
        wait.assert_called_once_with(0.1)
        self.assertTrue(self.stopped.is_file())
        launch.assert_not_called()
        self.assertFalse((self.state / 'keepalive.json').exists())

    def test_keepalive_with_existing_stop_marker_is_noop(self):
        self.stopped.touch()
        with patch.object(os, 'kill') as terminate, patch.object(subprocess, 'Popen') as launch:
            self.run_keepalive()

        terminate.assert_not_called()
        launch.assert_not_called()
        self.assertFalse((self.state / 'keepalive.json').exists())

    def test_keepalive_restarts_dead_follower_without_stop_marker(self):
        (self.state / 'process.json').write_text(json.dumps({'pid': self.PID}))
        with patch.object(Path, 'read_bytes', side_effect=FileNotFoundError), \
                patch.object(os, 'kill') as terminate, patch.object(subprocess, 'Popen') as launch:
            self.run_keepalive()

        terminate.assert_not_called()
        launch.assert_called_once()
        self.assertEqual(([str(self.TREE / 'run-watcher.sh')],), launch.call_args.args)
        self.assertTrue((self.state / 'keepalive.json').is_file())

    def test_shipped_wrappers_share_keepalive_lock(self):
        # If a wrapper misses the lock, any launch still stays in the fixture.
        watch_dir = self.state.parent / 'watcher'
        watch_dir.mkdir()
        (watch_dir / 'process_control.py').symlink_to(self.TREE / 'process_control.py')
        (watch_dir / 'lane_watcher.py').symlink_to(self.TREE / 'lane_watcher.py')
        runner = watch_dir / 'run-watcher.sh'
        runner.write_text('#!/bin/sh\nexit 0\n')
        runner.chmod(0o700)
        env = dict(os.environ, **self.env, PYTHONDONTWRITEBYTECODE='1')
        env['LANE_WATCH_DIR'] = str(watch_dir)
        with (self.state / 'keepalive.lock').open('a') as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with subprocess.Popen([self.TREE / 'stop-watcher.sh'], env=env) as stop:
                try:
                    with self.assertRaises(subprocess.TimeoutExpired):
                        stop.wait(timeout=0.5)
                    self.assertFalse(self.stopped.exists())
                    subprocess.run([self.TREE / 'keepalive.sh'], env=env, check=True, timeout=5)
                    self.assertFalse((self.state / 'keepalive.json').exists())
                finally:
                    fcntl.flock(lock, fcntl.LOCK_UN)
                    try:
                        stop.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        stop.kill()
                        raise

        self.assertEqual(0, stop.returncode)
        self.assertTrue(self.stopped.is_file())

    def test_follower_honors_stop_marker_before_publishing_pid(self):
        self.stopped.touch()
        config = self.state.parent / 'config.json'
        config.write_text('{}')
        argv = ['lane_watcher.py', '--config', str(config), '--state-dir', str(self.state), '--follow']
        with patch.object(sys, 'argv', argv), patch.object(os, 'umask'), patch.object(
                lane_watcher.Watcher, 'poll', side_effect=SystemExit) as poll, suppress(SystemExit):
            lane_watcher.main()

        self.assertFalse((self.state / 'process.json').exists())
        poll.assert_not_called()
