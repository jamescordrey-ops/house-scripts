import unittest

from shield_agent import route


class RouteTests(unittest.TestCase):
    def test_playlist_stays_direct_even_when_large(self):
        self.assertEqual(route('playlist', {'size_bytes': 91_000_000_000}), 'direct')

    def test_remux_uses_bitrate_before_file_size(self):
        self.assertEqual(route('remux', {'bitrate_bps': 40_000_000, 'size_bytes': 91_000_000_000}), 'direct')
        self.assertEqual(route('remux', {'bitrate_bps': 40_000_001}), 'buffered')
        self.assertEqual(route('remux', {'size_bytes': 20_000_000_001}), 'buffered')
