from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from grade_dispatcher import note_now


class WatcherLowsRoundTwoTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.now = Path(folder.name) / 'NOW.md'
        self.config = {'now_path': str(self.now)}
        self.launch = {'host': 'builder', 'seat': 3, 'job': 'job-1',
                       'unit': 'grade-unit-1', 'pool': {'used_percent': 25}}

    def assert_note_written(self, heading):
        before = '# Now\n\n## **package-other — Ready**\n\n'
        after = '\n\nExisting note.\n\n## Next package\n'
        note = '- Independent grade launched on builder seat 3 (job `job-1`, unit `grade-unit-1`, pool 25%).'
        self.now.write_text(before + heading + after)

        self.assertTrue(note_now(self.config, 'package', self.launch))
        expected = before + heading + '\n\n' + note + after
        self.assertEqual(expected, self.now.read_text())
        self.assertTrue(note_now(self.config, 'package', self.launch))
        self.assertEqual(expected, self.now.read_text())

    def test_note_written_for_em_dash_suffix_heading(self):
        self.assert_note_written('## **package — Ready**')

    def test_note_written_for_colon_suffix_heading(self):
        self.assert_note_written('## **package: Ready**')

    def test_longer_package_name_still_does_not_match(self):
        board = '# Now\n\n## **package-other — Ready**\n\n## **packageother: Ready**\n'
        self.now.write_text(board)

        self.assertFalse(note_now(self.config, 'package', self.launch))
        self.assertEqual(board, self.now.read_text())
