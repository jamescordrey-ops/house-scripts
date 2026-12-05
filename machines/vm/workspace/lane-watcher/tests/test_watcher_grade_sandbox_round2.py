"""Check pinning of preplaced and interrupted grade publications."""

from pathlib import Path
import shutil
import tempfile
import unittest
from unittest.mock import patch

import grade_host as host


class WatcherGradeSandboxRound2Tests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        grades = root / 'grades'
        self.stage = grades / 'package'
        self.stream = root / 'stream'
        self.brief = 'grade-brief.md'
        for name, content in {
            self.brief: b'Independent grade',
            'RESULTS.md': b'Build results',
            'candidate/first.py': b'first candidate file',
            'candidate/second.py': b'second candidate file',
        }.items():
            path = self.stream / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(content)
        self.args = dict(staging_root=str(grades), staging=str(self.stage),
                         brief=self.brief, stream=str(self.stream),
                         inputs={'RESULTS.md': 'RESULTS.md', 'candidate': 'candidate'})
        self.pin = self.stage / host.PIN
        self.marker = host.publication_marker(self.stage)

    def test_unjournaled_partial_preplacement_is_refused(self):
        (self.stage / 'candidate').mkdir(parents=True)
        for name in (self.brief, 'RESULTS.md', 'candidate/first.py'):
            shutil.copyfile(self.stream / name, self.stage / name)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.pin.exists())

        # The alternate host can see the stage but has no builder stream.
        args = dict(self.args, stream=str(self.stream.with_name('unavailable-stream')))
        self.assertEqual({'present': True}, host.staging_probe(args))
        result = host.respond('stage', args)

        self.assertFalse(self.pin.exists(), 'partial preplacement received a pin')
        self.assertEqual({'error': 'grade-input-inventory-missing'}, result)

        probe = host.staging_probe(dict(self.args, include_source_inventory=True))
        inventory = probe['source_inventory']
        result = host.respond('stage', dict(args, inputs=inventory['inputs'],
                                            source_hashes=inventory['hashes']))
        self.assertFalse(self.pin.exists())
        self.assertEqual({'error': 'staging-hash-mismatch'}, result)

    def test_unjournaled_complete_preplacement_still_pins(self):
        shutil.copytree(self.stream, self.stage)
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.pin.exists())

        result = host.stage(self.args)

        self.assertTrue(self.pin.is_file())
        self.assertEqual(result['pin'], host.verify(self.stage))

    def test_journaled_publication_still_protected(self):
        self.stage.mkdir(parents=True)
        shutil.copyfile(self.stream / self.brief, self.stage / self.brief)

        # Stop an in-place publication after copying all inputs, before its pin.
        with patch.object(host.os, 'link', side_effect=OSError('publisher stopped')):
            with self.assertRaisesRegex(OSError, '^publisher stopped$'):
                host.stage(self.args)

        self.assertTrue(self.marker.is_file())
        self.assertEqual(host.manifest(self.stream), host.manifest(self.stage))
        self.assertEqual({'present': False}, host.staging_probe(self.args))
        with self.assertRaisesRegex(host.Hold, '^grade-staging-already-populated$'):
            host.stage(self.args)
        self.assertFalse(self.pin.exists())
