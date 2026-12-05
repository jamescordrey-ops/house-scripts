import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from agent_playlist import _inspect_state, run_playlist
from agent_remux import _Buffer, BufferConfig, RemuxError
from cue import Evidence
from playback import RunState, own
from test_agent_playlist import Player, item


class WatcherCoverageTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = RunState(self.root)

    def test_direct_final_item_monitored_and_cancellable(self):
        def stop(interval):
            self.assertEqual(_inspect_state(self.root, 'status')['phase'], 'watching-final')
            _inspect_state(self.root, 'stop')
        with patch('agent_playlist.time.sleep', side_effect=stop):
            outcome = run_playlist([item()], Player(), self.state, watch_final=True)
        self.assertEqual(outcome['phase'], 'stopped')

    def test_direct_final_item_ends_without_next_intent(self):
        p = Player([Evidence('First', 1, 3000, 11)])
        result = run_playlist([item()], p, self.state, watch_final=True, poll=0)
        self.assertEqual(result['phase'], 'ended')
        self.assertEqual(p.events.count(('tt1','jp')), 1)

    def test_buffered_watch_is_visible_and_stop_is_requested(self):
        with own(self.root):
            self.state.publish('buffering', 0, 1)
            self.assertEqual(_inspect_state(self.root, 'status')['phase'], 'buffering')
            self.assertEqual(_inspect_state(self.root, 'stop')['phase'], 'stopping')
            self.assertEqual(self.state.read()['phase'], 'stopping')

    def test_cancelled_buffer_does_not_open_origin(self):
        cache = _Buffer('https://example.invalid/', BufferConfig(self.root), None, cancelled=lambda: True)
        with self.assertRaises(RemuxError), patch('agent_remux.build_opener') as opener:
            cache.prepare(50_000_000, 1000)
        opener.assert_not_called()
