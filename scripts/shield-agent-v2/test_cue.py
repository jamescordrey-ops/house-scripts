import unittest

from cue import Cue, Evidence, Step, read_session


class CueTests(unittest.TestCase):
    def setUp(self):
        self.cue = Cue('clip-a', 60_000)

    def test_matches_player_block_not_first_state(self):
        dump = '''    other test (userId=0)
      package=other.app
      state=PlaybackState {state=3, position=9000, updated=100}
    active (userId=0)
      package=com.brouken.player
      state=PlaybackState {state=2, position=1800, updated=101, error=null}
      metadata: duration=60000, description=clip-a, null, null
'''
        self.assertEqual(read_session(dump, 'com.brouken.player'), Evidence('clip-a', 2, 1800, 101))

    def test_long_pause_buffering_and_missing_adb_are_not_end(self):
        self.cue.observe(Evidence('clip-a', 3, 2000, 100))
        for _ in range(100):
            for sample in (Evidence('clip-a', 2, 2000, 101), Evidence('clip-a', 6, 2000, 102), None):
                self.assertEqual(self.cue.observe(sample), Step.HOLD)

    def test_stopped_only_advances_with_fresh_matching_near_end(self):
        self.assertEqual(self.cue.observe(Evidence('clip-a', 3, 58000, 100)), Step.HOLD)
        self.assertEqual(self.cue.observe(Evidence('clip-a', 1, 60000, 100)), Step.HOLD)
        self.assertEqual(self.cue.observe(Evidence('clip-b', 1, 60000, 101)), Step.HOLD)
        self.assertEqual(self.cue.observe(Evidence('clip-a', 1, 60000, 102)), Step.ADVANCE)
        self.assertEqual(self.cue.observe(Evidence('clip-a', 1, 60000, 103)), Step.HOLD)

    def test_early_stop_and_end_position_pause_never_advance(self):
        self.cue.observe(Evidence('clip-a', 3, 30500, 100))
        self.assertEqual(self.cue.observe(Evidence('clip-a', 1, 31000, 101)), Step.HOLD)
        self.cue.observe(Evidence('clip-a', 3, 59800, 102))
        self.assertEqual(self.cue.observe(Evidence('clip-a', 2, 60000, 103)), Step.HOLD)

    def test_unknown_duration_and_ambiguous_sessions_fail_closed(self):
        cue = Cue('clip-a', None)
        cue.observe(Evidence('clip-a', 3, 58000, 100))
        self.assertEqual(cue.observe(Evidence('clip-a', 1, 60000, 101)), Step.HOLD)
        self.assertIsNone(read_session('package=com.brouken.player', 'com.brouken.player'))
