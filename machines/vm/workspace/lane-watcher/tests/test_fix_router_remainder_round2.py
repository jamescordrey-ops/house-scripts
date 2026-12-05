"""Exercise the fix router with parent snapshots from the normal grade stager."""
import json
import unittest

import grade_dispatcher
import grade_host
from test_fix_router import MARK, PROOF
import test_fix_router


class FixRouterRound2Tests(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture = test_fix_router.RouterTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

    def stage_parent(self, inputs):
        f = self.fixture
        grade = f.grades / 'parent-grade'
        (f.parent / 'RESULTS.md').write_text('Parent landing packet\n')
        follow_on = f.parent / 'follow-on.json'
        order = json.loads(follow_on.read_bytes())
        order['grade_inputs'] = dict(inputs, **{'RESULTS.md': 'RESULTS.md'})
        follow_on.write_text(json.dumps(order))
        spec = grade_dispatcher.parse_spec(follow_on.read_text(), 2, f.grades)
        pin = grade_host.stage(dict(spec, stream=str(f.parent), staging_root=str(f.grades)))['pin']
        self.assertEqual(pin, grade_host.verify(grade, pin))
        return grade

    def assert_opened_once(self, grade, paths):
        f = self.fixture
        graded = {dest: (grade / source).read_bytes() for dest, source in paths.items()}
        f.finish(verdict=PROOF + MARK)
        f.watcher = f.start_watcher()
        f.watcher.poll()
        self.assertEqual(1, len(f.launch_commands()), f.wakes('fix-route-parked'))
        claim = f.watcher.state['fix_dispatch']['parent']
        self.assertEqual('opened', claim['phase'])
        self.assertEqual(1, len(f.wakes('fix-round-opened')))
        receipt = f.grades / '.fix-attempts' / (claim['unit'] + '.json')
        self.assertEqual('submitted', json.loads(receipt.read_bytes())['status'])

        fix = f.packages / 'parent-fix1'
        baseline = fix / 'baseline'
        actual = {file.relative_to(baseline).as_posix(): file.read_bytes()
                  for file in baseline.rglob('*') if file.is_file()}
        self.assertEqual(graded, actual)
        lines = (fix / 'BASELINE.sha256').read_text().splitlines()
        self.assertCountEqual([f'{grade_host.sha(data)}  baseline/{name}'
                               for name, data in graded.items()],
                              [line for line in lines if '  baseline/' in line])

    def test_package_json_layout_opens_fix_round(self):
        source = self.fixture.parent / 'candidate/package.json'
        source.write_bytes(b'{"name":"graded-fixture"}\n')
        grade = self.stage_parent({
            'candidate/package.json': 'candidate/package.json',
            'candidate/file.txt': 'candidate/file.txt',
        })
        source.write_bytes(b'{"name":"live-edit"}\n')
        self.assert_opened_once(grade, {'package.json': 'candidate/package.json',
                                       'file.txt': 'candidate/file.txt'})

    def test_flat_map_layout_opens_fix_round(self):
        grade = self.stage_parent({
            'renamed.txt': 'candidate/file.txt',
            'mapped/model.py': 'candidate/test/module.py',
        })
        self.assertFalse((grade / 'candidate').exists())
        self.assert_opened_once(grade, {'renamed.txt': 'renamed.txt',
                                       'mapped/model.py': 'mapped/model.py'})

    def test_unverified_grade_still_parks(self):
        f = self.fixture
        grade = self.stage_parent({'candidate/file.txt': 'candidate/file.txt'})
        (grade / 'candidate/file.txt').write_bytes(b'bytes changed after grading\n')
        with self.assertRaisesRegex(grade_host.Hold, '^staging-hash-mismatch$'):
            grade_host.verify(grade)
        f.finish(verdict=PROOF + MARK)
        f.assert_parked('staging-hash-mismatch')
        claim = f.watcher.state['fix_dispatch']['parent']
        self.assertEqual('parked', claim['phase'])
        self.assertNotIn('submitted_at', claim)
        self.assertFalse(f.launch_commands())
        self.assertFalse((f.grades / '.fix-attempts').exists())
        self.assertFalse((f.packages / 'parent-fix1').exists())
