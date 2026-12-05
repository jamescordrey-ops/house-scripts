import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import grade_host


class GradeHostManifestTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pin = self.root / 'GRADE-INPUTS.sha256'
        self.alpha_hash = self.write_input('alpha.txt', b'alpha\n')
        self.beta_hash = self.write_input('beta.txt', b'beta\n')

    def write_input(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return hashlib.sha256(content).hexdigest()

    def pin_lines(self, prefix=''):
        return [f'{self.alpha_hash}  {prefix}alpha.txt\n',
                f'{self.beta_hash}  {prefix}beta.txt\n']

    def write_pin(self, lines):
        payload = ''.join(lines).encode()
        self.pin.write_bytes(payload)
        return hashlib.sha256(payload).hexdigest()

    def assert_pin_refused(self, expected=None):
        with self.assertRaisesRegex(grade_host.Hold, '^staging-hash-mismatch$'):
            grade_host.verify(self.root, expected)

    def test_manifest_keeps_host_lines_and_omits_root_metadata(self):
        self.write_input('STAGING-PASS.json', b'opaque receipt')
        self.write_pin(self.pin_lines('./'))
        self.assertEqual(''.join(self.pin_lines('./')).encode(),
                         grade_host.manifest(self.root))

    def test_unpinned_root_receipt_verifies_in_both_formats_without_reading_it(self):
        receipt = self.root / 'STAGING-PASS.json'
        receipt.write_bytes(b'\xff opaque receipt')
        read_bytes = Path.read_bytes

        def read_input(path):
            self.assertNotEqual(receipt, path)
            return read_bytes(path)

        with patch.object(Path, 'read_bytes', read_input):
            for prefix in ('./', ''):
                pin_hash = self.write_pin(self.pin_lines(prefix))
                self.assertEqual(pin_hash, grade_host.verify(self.root))

    def test_matching_host_and_automator_pins_return_their_own_digest(self):
        host_hash = self.write_pin(self.pin_lines('./'))
        self.assertEqual(host_hash, grade_host.verify(self.root, host_hash))

        automator_hash = self.write_pin(self.pin_lines())
        self.assertNotEqual(host_hash, automator_hash)
        self.assertEqual(automator_hash, grade_host.verify(self.root, automator_hash))
        self.assert_pin_refused(expected=host_hash)

    def test_reordered_entries_verify(self):
        pin_hash = self.write_pin(reversed(self.pin_lines('./')))
        self.assertEqual(pin_hash, grade_host.verify(self.root))

    def test_nested_receipt_requires_a_pin_entry(self):
        name = 'nested/STAGING-PASS.json'
        receipt_hash = self.write_input(name, b'ordinary nested input')
        for prefix in ('./', ''):
            with self.subTest(prefix=prefix):
                lines = self.pin_lines(prefix)
                self.write_pin(lines)
                self.assert_pin_refused()
                pin_hash = self.write_pin([*lines, f'{receipt_hash}  {prefix}{name}\n'])
                self.assertEqual(pin_hash, grade_host.verify(self.root))

    def test_file_content_change_is_refused(self):
        self.write_pin(self.pin_lines())
        (self.root / 'alpha.txt').write_bytes(b'Alpha\n')
        self.assert_pin_refused()

    def test_missing_tree_file_is_refused(self):
        self.write_pin(self.pin_lines())
        (self.root / 'alpha.txt').unlink()
        self.assert_pin_refused()

    def test_extra_tree_file_is_refused(self):
        self.write_pin(self.pin_lines())
        self.write_input('extra.txt', b'extra')
        self.assert_pin_refused()

    def test_malformed_lines_are_refused(self):
        digest = self.alpha_hash
        malformed = (
            f'{digest[:-1]}  alpha.txt\n',
            f'g{digest[1:]}  alpha.txt\n',
            f'{digest} alpha.txt\n',
            f'{digest}   alpha.txt\n',
            f'{digest}\talpha.txt\n',
            f'{digest}  \n',
            f'{digest}  ./\n',
            f'{digest}  /alpha.txt\n',
            f'{digest}  .//alpha.txt\n',
            f'{digest}  ../alpha.txt\n',
            f'{digest}  nested/../alpha.txt\n',
            f'{digest}  ././alpha.txt\n',
        )
        _, beta = self.pin_lines()
        for line in malformed:
            with self.subTest(line=line):
                self.write_pin([line, beta])
                self.assert_pin_refused()

    def test_duplicate_normalized_path_is_refused(self):
        self.write_pin([*self.pin_lines(), self.pin_lines('./')[0]])
        self.assert_pin_refused()

    def test_uppercase_digest_verifies(self):
        _, beta = self.pin_lines()
        pin_hash = self.write_pin([f'{self.alpha_hash.upper()}  alpha.txt\n', beta])
        self.assertEqual(pin_hash, grade_host.verify(self.root))
