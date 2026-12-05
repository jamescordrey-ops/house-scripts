import tempfile
import unittest
from pathlib import Path

from cue import Evidence
from playback import Busy, Item, Queue, RunState, own, unpack, watch


class Player:
    def __init__(self, result=True):
        self.calls = []
        self.result = result

    def load(self, item, player):
        self.calls.append((item.media_id, player))
        return self.result


class PlaybackTests(unittest.TestCase):
    def test_failed_handoff_does_not_advance_or_refire(self):
        queue = Queue([Item('tt12', 'https://example.com/a')])
        player = Player(False)
        self.assertFalse(queue.next(player))
        self.assertEqual(queue.loaded, 0)
        self.assertFalse(queue.next(player))
        self.assertEqual(player.calls, [('tt12', 'jp')])

    def test_verified_items_advance_in_order(self):
        queue = Queue([Item('tt12', 'https://example.com/a'), Item('tt34', 'https://example.com/b')])
        player = Player()
        self.assertTrue(queue.next(player))
        self.assertTrue(queue.next(player))
        self.assertFalse(queue.next(player))
        self.assertEqual(queue.loaded, 2)
        self.assertEqual(player.calls, [('tt12', 'jp'), ('tt34', 'jp')])

    def test_manifest_rejects_unsafe_urls(self):
        for url in ('file:///etc/passwd', "https://example.com/a'b", 'https://example.com/a\nq'):
            with self.assertRaises(ValueError):
                unpack({'items': [{'media_id': 'tt12', 'url': url}]}, remux=False)

    def test_watch_advances_after_fresh_end_but_not_end_pause(self):
        class Probe(Player):
            loaded_sample = Evidence('fixture', 3, 0, 10)

            def __init__(self):
                super().__init__()
                self.samples = iter([
                    Evidence('fixture', 3, 11900, 20),
                    Evidence('fixture', 2, 12000, 30),
                    Evidence('fixture', 1, 12000, 40),
                ])
                self.reads = 0

            def snapshot(self, kind):
                self.reads += 1
                return next(self.samples)

        with tempfile.TemporaryDirectory() as folder:
            state = RunState(Path(folder))
            player = Probe()
            queue = Queue([Item('tt12', 'https://example.com/a', 'fixture', 12000),
                           Item('tt34', 'https://example.com/b')])
            self.assertEqual(watch(player, queue, state, poll=0), 0)
            self.assertEqual(player.reads, 3)
            self.assertEqual(player.calls, [('tt12', 'jp'), ('tt34', 'jp')])
            self.assertEqual(state.read(), {'phase': 'loaded', 'loaded': 2, 'total': 2})

    def test_ownership_and_private_state(self):
        with tempfile.TemporaryDirectory() as folder:
            state = RunState(Path(folder))
            with own(state.root):
                with self.assertRaises(Busy):
                    with own(state.root):
                        self.fail('competing process acquired playback')
                state.publish('loaded', 1, 2)
                self.assertNotIn('url', state.read())
                self.assertEqual(state.read()['loaded'], 1)
            with own(state.root):
                pass
