import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

import grade_host


BASELINE = b'fake baseline manifest\n'
BASELINE_SHA = hashlib.sha256(BASELINE).hexdigest()
UNIT = 'lane-grade-' + 'a' * 32 + '-1'


def sha(content):
    return hashlib.sha256(content).hexdigest()


class BoundDepsTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.base = Path(folder.name)
        self.grades = self.base / 'grades'
        self.root = self.grades / 'pkg-grade'
        self.root.mkdir(parents=True)
        self.write('grade-brief.md', b'# Grade pkg\n')
        self.write('follow-on.json', b'{}\n')
        self.write('candidate.txt', b'candidate\n')
        self.write('RESULTS.md', b'results\n')

    def write(self, name, content):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
        return sha(content)

    def seal(self):
        payload = grade_host.manifest(self.root)
        (self.root / grade_host.PIN).write_bytes(payload)
        return grade_host.sha(payload)

    def stage_pass(self):
        payload = json.dumps({'manifest': 'BASELINE.sha256',
                              'manifest_sha256': BASELINE_SHA}).encode()
        self.write('EVIDENCE-build-staging-pass.json', payload)

    def args(self, pin, **extra):
        result = {'staging_root': str(self.grades), 'staging': str(self.root),
                  'brief': 'grade-brief.md', 'pin': pin, 'seat': 5,
                  'model': 'gpt-6.2-sol', 'effort': 'medium',
                  'sandbox': 'danger-full-access', 'unit': UNIT,
                  'home': str(self.base / 'home'), 'helper': 'pass'}
        result.update(extra)
        return result

    def fake_home(self):
        home = self.base / 'home'
        driver = home / 'house-scripts/scripts/codex-rc-job-seat5.sh'
        driver.parent.mkdir(parents=True)
        driver.write_text('#!/bin/sh\ntouch "$BOUND_TEST_MARKER"\nexit 0\n')
        driver.chmod(0o755)
        (home / 'codex-jobs-seat5').mkdir(parents=True)
        return home

    def receipt(self):
        path = self.grades / '.dispatch-attempts' / (UNIT + '.json')
        return json.loads(path.read_text())

    # (a) A staging missing a pinned file refuses and names it.

    def test_missing_bound_dep_is_named(self):
        pin = self.seal()
        args = self.args(pin, bound_deps=[{'path': 'BASELINE.sha256',
                                           'sha256': BASELINE_SHA}])
        self.assertEqual(grade_host.bound_dep_problems(self.root, args),
                         ['missing:BASELINE.sha256'])
        with self.assertRaisesRegex(
                grade_host.Hold,
                '^grade-bound-deps-incomplete: missing:BASELINE.sha256$'):
            grade_host.enforce_bound_deps(self.root, args)

    def test_missing_build_manifest_derived_from_staging_pass(self):
        self.stage_pass()
        pin = self.seal()
        args = self.args(pin)
        self.assertEqual(grade_host.bound_dep_problems(self.root, args),
                         ['missing:BASELINE.sha256'])

    def test_mismatched_bound_dep_is_named(self):
        self.write('BASELINE.sha256', b'other bytes\n')
        pin = self.seal()
        args = self.args(pin, bound_deps=[{'path': 'BASELINE.sha256',
                                           'sha256': BASELINE_SHA}])
        self.assertEqual(grade_host.bound_dep_problems(self.root, args),
                         ['mismatch:BASELINE.sha256'])

    def test_launch_refuses_before_submission(self):
        pin = self.seal()
        args = self.args(pin, bound_deps=[{'path': 'BASELINE.sha256',
                                           'sha256': BASELINE_SHA}])
        with self.assertRaisesRegex(
                grade_host.Hold,
                '^grade-bound-deps-incomplete: missing:BASELINE.sha256$'):
            grade_host.launch(args)
        attempts = self.grades / '.dispatch-attempts'
        self.assertFalse((attempts / (UNIT + '.json')).exists())

    def test_run_grade_refuses_without_invoking_the_driver(self):
        self.fake_home()
        (self.grades / '.dispatch-attempts').mkdir()
        pin = self.seal()
        marker = self.base / 'driver-ran'
        os.environ['BOUND_TEST_MARKER'] = str(marker)
        self.addCleanup(os.environ.pop, 'BOUND_TEST_MARKER')
        args = self.args(pin, bound_deps=[{'path': 'BASELINE.sha256',
                                           'sha256': BASELINE_SHA}])
        grade_host.run_grade(args)
        self.assertEqual(self.receipt(),
                         {'status': 'bound-deps-incomplete',
                          'problems': ['missing:BASELINE.sha256']})
        self.assertFalse(marker.exists())

    # (b) A complete staging passes and the launch proceeds.

    def test_complete_staging_passes_and_run_grade_proceeds(self):
        self.write('BASELINE.sha256', BASELINE)
        self.stage_pass()
        pin = self.seal()
        self.fake_home()
        (self.grades / '.dispatch-attempts').mkdir()
        marker = self.base / 'driver-ran'
        os.environ['BOUND_TEST_MARKER'] = str(marker)
        self.addCleanup(os.environ.pop, 'BOUND_TEST_MARKER')
        args = self.args(pin, bound_deps=[
            {'path': 'BASELINE.sha256', 'sha256': BASELINE_SHA},
            {'path': 'follow-on.json', 'sha256': sha(b'{}\n')},
            {'path': 'grade-brief.md', 'sha256': sha(b'# Grade pkg\n')}])
        self.assertEqual(grade_host.bound_dep_problems(self.root, args), [])
        grade_host.enforce_bound_deps(self.root, args)
        grade_host.run_grade(args)
        self.assertEqual(self.receipt()['status'], 'exited')
        self.assertEqual(self.receipt()['code'], 0)
        self.assertTrue(marker.exists())

    # (c) Exempt launch artifacts never false-refuse.

    def test_exempt_artifacts_do_not_refuse(self):
        pin = self.seal()
        wrong = '0' * 64
        args = self.args(pin, bound_deps=[
            {'path': 'GRADE-INPUTS.sha256', 'sha256': wrong},
            {'path': 'STAGING-PASS.json', 'sha256': wrong},
            {'path': '.codex-rc-20260101-000000-1/brief.txt', 'sha256': wrong},
            {'path': 'status.txt', 'sha256': wrong},
            {'path': 'result.txt', 'sha256': wrong},
            {'path': 'build-status.txt', 'sha256': wrong}])
        self.assertEqual(grade_host.bound_dep_problems(self.root, args), [])
        grade_host.enforce_bound_deps(self.root, args)


if __name__ == '__main__':
    unittest.main()
