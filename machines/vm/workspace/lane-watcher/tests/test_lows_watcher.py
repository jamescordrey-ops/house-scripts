from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock

import grade_dispatcher
import grade_host


class WatcherLowTests(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = self.root / 'NOW.md'
        self.config = {'now_path': str(self.now)}
        self.launch = {'host': 'builder', 'seat': 3, 'job': 'job-1',
                       'unit': 'grade-unit-1', 'pool': {'used_percent': 25}}

    def test_sidecar_duplicate_input_keys_rejected(self):
        stream = self.root / 'package'
        stream.mkdir()
        (stream / 'grade-brief.md').write_text('Independent grade\n')
        (stream / 'RESULTS.md').write_text('Build results\n')
        (stream / 'first.py').write_text('first = True\n')
        (stream / 'second.py').write_text('second = True\n')
        inputs = stream / 'grade-inputs.json'
        inputs.write_text('{"candidate/code.py": "first.py", "candidate/code.py": "second.py", '
                          '"RESULTS.md": "RESULTS.md"}')
        grades = self.root / 'grades'
        staging = grades / 'package'
        args = {'stream': str(stream), 'staging_root': str(grades),
                'staging': str(staging), 'brief': 'grade-brief.md'}

        with self.assertRaisesRegex(grade_host.Hold, '^duplicate-json-field$'):
            grade_host.stage(args)
        self.assertFalse(staging.exists())

        inputs.write_text('{"candidate/code.py": "first.py", "candidate/./code.py": "second.py", '
                          '"RESULTS.md": "RESULTS.md"}')
        with self.assertRaisesRegex(grade_host.Hold, '^invalid-grade-input-selection$'):
            grade_host.stage(args)
        self.assertFalse(staging.exists())

    def test_bold_package_heading_receives_launch_note(self):
        heading = '## **package\n\n## **package**\n\nExisting note.\n\n## Other package\n'
        note = '- Independent grade launched on builder seat 3 (job `job-1`, unit `grade-unit-1`, pool 25%).'
        self.now.write_text(heading)
        grade_dispatcher.note_now(self.config, 'package', self.launch)
        expected = heading.replace('## **package**\n', f'## **package**\n\n{note}\n')
        self.assertEqual(expected, self.now.read_text())
        self.assertTrue(grade_dispatcher.note_now(self.config, 'package', self.launch))
        self.assertEqual(expected, self.now.read_text())

    def test_absent_package_heading_is_not_recorded_as_handled(self):
        board = '# Now\n\n## package-other\n'
        self.now.write_text(board)
        watcher = Mock(config={'grade_dispatch': self.config, 'sources': []})
        watcher.state = {}
        watcher.clock.return_value = 0
        dispatcher = grade_dispatcher.GradeDispatcher(
            watcher, capability_probe=lambda: {'mode': 'unavailable'})
        row = {'spec': {'package': 'package'}, 'attempts': [self.launch]}

        dispatcher.record_board(row)
        self.assertFalse(row.get('board_recorded', False))
        self.assertEqual(board, self.now.read_text())

        self.now.write_text(board + '\n## **package\n\n## `package**\n\n## package\n')
        dispatcher.record_board(row)
        self.assertTrue(row['board_recorded'])
        self.assertIn('## package\n\n- Independent grade launched', self.now.read_text())
