"""Exercise flat grades that map files from both parent source locations."""
import unittest

import test_fix_router_remainder_round2 as round2


class FixRouterRound3Tests(unittest.TestCase):
    def setUp(self):
        self.layout = round2.FixRouterRound2Tests()
        self.addCleanup(self.layout.doCleanups)
        self.layout.setUp()
        self.fixture = self.layout.fixture

    def stage_mixed_parent(self):
        parent = self.fixture.parent
        (parent / 'application.py').write_bytes(b'root_value = 3\n')
        inputs = {
            'renamed.py': 'application.py',
            'mapped/model.py': 'candidate/test/module.py',
        }
        grade = self.layout.stage_parent(inputs)
        self.assertFalse((grade / 'candidate').exists())
        for destination, source in inputs.items():
            self.assertEqual((parent / source).read_bytes(),
                             (grade / destination).read_bytes())
        return grade

    def test_mixed_source_flat_map_stages_complete(self):
        f = self.fixture
        grade = self.stage_mixed_parent()
        (f.parent / 'application.py').write_bytes(b'root_value = 4\n')
        (f.parent / 'candidate/test/module.py').write_bytes(b'test = 2\n')
        self.layout.assert_opened_once(grade, {
            'renamed.py': 'renamed.py',
            'mapped/model.py': 'mapped/model.py',
        })

    def test_destination_missing_from_both_origins_refuses(self):
        f = self.fixture
        grade = self.stage_mixed_parent()
        (f.parent / 'application.py').unlink()
        self.assertFalse((f.parent / 'candidate/application.py').exists())
        (grade / 'renamed.py').unlink()

        f.finish()
        f.assert_parked('staging-hash-mismatch')
        claim = f.watcher.state['fix_dispatch']['parent']
        self.assertEqual('parked', claim['phase'])
        self.assertTrue(claim['pin_refused'])
        self.assertNotIn('submitted_at', claim)
        self.assertFalse(f.launch_commands())
        self.assertFalse((f.grades / '.fix-attempts').exists())
        self.assertFalse((f.packages / 'parent-fix1').exists())
