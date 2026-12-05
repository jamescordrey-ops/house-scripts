import unittest
from types import SimpleNamespace

from agent_resolve import build_manifest
from search import Resolution, ResolveError, Stream


class Fixture:
    def resolve_playlist(self, keys, *, quality):
        return [Resolution(key, Stream(key, 'https://example.invalid/video.mkv', 10, 20, quality == 'remux'))
                if key != 'tt2' else Resolution(key, error=ResolveError('no_stream', 'not found'))
                for key in keys]


class AgentResolveTest(unittest.TestCase):
    def test_playlist_preserves_order_and_metadata(self):
        specs = [{'media_id': 'tt1', 'title': 'First', 'duration_ms': 3000}, {'media_id': 'tt3'}]
        result = build_manifest(Fixture(), specs, 'direct')
        self.assertEqual([row['media_id'] for row in result['items']], ['tt1', 'tt3'])
        self.assertEqual(result['items'][0]['duration_ms'], 3000)
        self.assertEqual(result['items'][0]['title'], 'First')

    def test_no_partial_playlist_on_failure(self):
        with self.assertRaisesRegex(ResolveError, r'Item 2 .*no_stream'):
            build_manifest(Fixture(), [{'media_id': 'tt1'}, {'media_id': 'tt2'}], 'direct')

    def test_remux_carries_estimates(self):
        result = build_manifest(Fixture(), [{'media_id': 'tt1'}], 'remux')
        self.assertEqual((result['size_bytes'], result['bitrate_bps']), (10, 20))

    def test_bad_metadata_fails_before_resolving(self):
        with self.assertRaises(ResolveError):
            build_manifest(SimpleNamespace(), [{'media_id': 'tt1', 'duration_ms': True}], 'direct')
