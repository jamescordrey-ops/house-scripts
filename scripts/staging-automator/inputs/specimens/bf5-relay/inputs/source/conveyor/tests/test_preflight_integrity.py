"""C1/C2/C4 self-checks. Host-write probes target only this job's scratch dirs."""
import copy
import hashlib
import os
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conveyor
import lane_ctl
import run_admission_suite
from tests import test_brief_preflight as fixtures


class HostileCandidateTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.tree = self.root / 'suite'
        (self.tree / 'tests').mkdir(parents=True)
        self.cfg = dict(command=['python3', '-m', 'unittest', 'discover', '-s', 'tests'],
                        sandbox='workspace-write', work_dir=str(self.root), cwd='suite',
                        timeout_s=10, gates=[])

    def candidate(self, body, prelude=''):
        (self.tree / 'tests/test_candidate.py').write_text(
            'import unittest\nfrom pathlib import Path\n' + prelude +
            '\nclass Candidate(unittest.TestCase):\n def test_candidate(self):\n' +
            ''.join('  ' + line + '\n' for line in body.splitlines()))
        return lane_ctl.preflight_suite(self.cfg)

    def assert_counts(self, answer, passed=1, failed=0, errors=0):
        self.assertTrue(answer['ok'], answer)
        self.assertEqual(tuple(answer[k] for k in ('tests_run', 'passed', 'failed', 'errors')),
                         (1, passed, failed, errors))

    def test_gate_rewrite_does_not_change_measured_input(self):
        original = b'LIMIT = 4\n'
        (self.tree / 'gate.py').write_bytes(original)
        self.cfg['gates'] = [dict(name='limit', expected=99,
                                 code_ref=dict(path='suite/gate.py', symbol='LIMIT'))]
        answer = self.candidate("Path('gate.py').write_text('LIMIT = 99\\n')\nself.assertEqual(Path('gate.py').read_text(), 'LIMIT = 99\\n')")
        self.assert_counts(answer)
        self.assertEqual(answer['gates'][0]['actual'], 4)
        self.assertEqual(answer['input_sha256']['gate.py'], hashlib.sha256(original).hexdigest())
        self.assertEqual((self.tree / 'gate.py').read_bytes(), original)
        self.assertEqual(answer['tree_sha256_before'], answer['tree_sha256_after'])

    def test_candidate_unittest_cannot_shadow_runner(self):
        (self.tree / 'unittest.py').write_text("raise RuntimeError('candidate shadow loaded')\n")
        self.assert_counts(self.candidate('self.assertTrue(True)'))

    def test_candidate_sitecustomize_cannot_run(self):
        (self.tree / 'sitecustomize.py').write_text("raise SystemExit('candidate startup loaded')\n")
        self.assert_counts(self.candidate('self.assertTrue(True)'))

    def test_fake_printed_pass_cannot_hide_real_failure(self):
        answer = self.candidate("print('Ran 1 test in 0.001s\\n\\nOK')\nself.fail('real failure')")
        self.assert_counts(answer, passed=0, failed=1)
        self.assertIn('real failure', answer['failures'][0]['reason'])

    def test_fake_printed_pass_then_exit_cannot_create_result(self):
        answer = self.candidate("print('Ran 1 test in 0.001s\\n\\nOK', flush=True)\nos._exit(0)", 'import os\n')
        self.assertFalse(answer['ok'], answer)
        self.assertIn('structured result', answer['cause'])

    def test_fake_summary_on_stderr_is_ignored(self):
        answer = self.candidate("print('Ran 99 tests in 0.001s\\n\\nOK', file=sys.stderr)\nself.fail('real')", 'import sys\n')
        self.assert_counts(answer, passed=0, failed=1)

    def test_workspace_write_denies_outside_and_source_writes(self):
        outside = self.root / 'outside.txt'
        original = self.tree / 'original.txt'; original.write_text('input')
        answer = self.candidate(
            f"with self.assertRaises(OSError): Path({str(outside)!r}).write_text('escape')\n"
            f"with self.assertRaises(OSError): Path({str(original)!r}).write_text('changed')\n"
            "Path('local.txt').write_text('allowed')\n"
            "Path(os.environ['TMPDIR'], 'output.txt').write_text('allowed')", 'import os\n')
        self.assert_counts(answer)
        self.assertFalse(outside.exists())
        self.assertEqual(original.read_text(), 'input')
        self.assertFalse((self.tree / 'local.txt').exists())

    def test_read_only_denies_tree_write_but_allows_output(self):
        self.cfg['sandbox'] = 'read-only'
        answer = self.candidate(
            "with self.assertRaises(OSError): Path('local.txt').write_text('denied')\n"
            "Path(os.environ['TMPDIR'], 'output.txt').write_text('allowed')", 'import os\n')
        self.assert_counts(answer)

    def test_danger_full_access_explicitly_allows_host_write(self):
        self.cfg['sandbox'] = 'danger-full-access'
        # Deliberately confined test target: our own disposable fixture.
        outside = self.root / 'explicit-full-access.txt'
        answer = self.candidate(f"Path({str(outside)!r}).write_text('allowed by policy')")
        self.assert_counts(answer)
        self.assertEqual(outside.read_text(), 'allowed by policy')

    def test_immutable_inputs_deny_write_even_in_full_access(self):
        self.cfg['sandbox'] = 'danger-full-access'
        (self.tree / 'gate.py').write_text('LIMIT = 4\n')
        answer = self.candidate("sealed = Path.cwd().parent / 'inputs/gate.py'\n"
                                "with self.assertRaises(OSError): sealed.write_text('LIMIT = 99')")
        self.assert_counts(answer)

    def test_missing_bubblewrap_fails_closed(self):
        with patch.object(lane_ctl.shutil, 'which', return_value=None):
            answer = self.candidate('self.assertTrue(True)')
        self.assertFalse(answer['ok'])
        self.assertIn('no unconfined fallback', answer['cause'])

    def test_invalid_explicit_sandbox_fails_closed(self):
        for policy in (None, 'default', 'invalid'):
            with self.subTest(policy=policy):
                self.cfg['sandbox'] = policy
                self.assertFalse(self.candidate('self.assertTrue(True)')['ok'])

    def test_symlink_cannot_redirect_gate_input(self):
        (self.tree / 'gate.py').symlink_to(self.root / 'outside')
        self.assertFalse(self.candidate('self.assertTrue(True)')['ok'])

    def test_subtest_failures_and_unexpected_success_never_pass(self):
        answer = self.candidate("for n in range(2):\n with self.subTest(n=n): self.fail('subtest')")
        self.assert_counts(answer, passed=0, failed=2)
        (self.tree / 'tests/test_candidate.py').write_text(
            'import unittest\nclass Candidate(unittest.TestCase):\n'
            ' @unittest.expectedFailure\n def test_candidate(self): pass\n')
        self.assert_counts(lane_ctl.preflight_suite(self.cfg), passed=0, failed=1)


class SandboxDispatchTests(unittest.TestCase):
    def fixture(self):
        f = fixtures.DriveFixture()
        f.setUp(); self.addCleanup(f.doCleanups)
        f._stage_capacity_suite(1)
        return f

    def test_controller_uses_configuration_resolution_for_all_policies(self):
        for policy in ('read-only', 'workspace-write', 'danger-full-access'):
            with self.subTest(policy=policy):
                f = self.fixture()
                f.record['work_orders']['build']['sandbox'] = policy
                with patch.object(conveyor, '_read_admission_host', side_effect=run_admission_suite.synthetic_observation):
                    f.run_drive()
                sent = next(c for c in f.calls if c['op'] == 'preflight-suite')
                self.assertEqual(sent['sandbox'], conveyor.configuration(f.record, 'build', 1)['sandbox'])
                self.assertEqual(sent['sandbox'], policy)
                f.doCleanups()

    def test_policy_changes_invalidate_cached_pass(self):
        f = self.fixture()
        with patch.object(conveyor, '_read_admission_host', side_effect=run_admission_suite.synthetic_observation):
            f.run_drive()
            w = f.record['work_orders']['build']
            old = w['preflight_cache']['cache_key']
            for key in ('job', 'intent', 'attempts'):
                w.pop(key, None)
            f.record['state'] = 'queued'; f.calls.clear()
            w['sandbox'] = 'read-only'
            f.run_drive()
        self.assertTrue(any(c['op'] == 'preflight-suite' for c in f.calls))
        self.assertNotEqual(w['preflight_cache']['cache_key'], old)

    def test_legacy_completed_stdout_evidence_is_remeasured(self):
        f = self.fixture()
        w = f.record['work_orders']['build']
        w['preflight_complete'] = True
        w['preflight'] = {'outcome': 'pass'}
        with patch.object(conveyor, '_read_admission_host', side_effect=run_admission_suite.synthetic_observation):
            f.run_drive()
        self.assertTrue(any(c['op'] == 'preflight-suite' for c in f.calls))
        self.assertEqual(w['preflight']['runner_version'], 2)
        self.assertEqual(w['preflight']['sandbox'], 'workspace-write')
        self.assertIn('gates.py', w['preflight']['input_sha256'])


# Frozen pre-C4 projection from 038ba87. No dependency on a staged tree.
def _baseline_pin(record):
    """Hash registered inputs, accounting only for receipted grade additions.

    A hand edit parks the record. Only Five may re-register or clear its pin.
    Runtime state and evidence are deliberately outside this projection.
    """
    projection = {k: record.get(k) for k in (
        'driver', 'machine', 'sandbox', 'model', 'effort', 'timeout_s',
        'grade_follows', 'seat_pool', 'work_dir')}
    # Absent fields preserve the exact C1 pin of grandfathered records.
    if 'safety_path' in record:
        projection['safety_path'] = record['safety_path']
    if 'grade_folder' in record:
        projection['grade_folder'] = record['grade_folder']
    for key in ('family', 'built_by_five', 'consumer', 'six_plan', 'chief_eligible'):
        if key in record:
            projection[key] = record[key]
    orders = {}
    for stage, w in record['work_orders'].items():
        if stage == 'build' and 'manifest_path' in w:
            orders[stage] = {k: w[k] for k in ('manifest_path', 'manifest_sha256', 'family', 'model', 'work_dir') if k in w}
            continue
        deps = w['dependencies']
        if stage == 'grade':
            receipt = w.get('bound_dependencies', [])
            count = len(deps) - len(receipt)
            # Compare full pairs with multiplicity: no missing or extra receipt.
            encode = lambda pair: json.dumps(pair, sort_keys=True, separators=(',', ':'))
            if count < 0 or sorted(map(encode, deps[count:])) != sorted(map(encode, receipt)):
                raise ValueError('grade dependency binding receipt mismatch')
            deps = deps[:count]
        order = {k: w[k] for k in ('brief_path', 'brief_sha256', 'result_paths')}
        if 'model' in w:
            order['model'] = w['model']
        if (record.get('consumer') == 'six' or record.get('chief_eligible') is True) and 'sandbox' in w:
            order['sandbox'] = w['sandbox']
        if 'family' in record or record.get('driver', 'conveyor') in ('conveyor', 'external'):
            for key in ('family', 'work_dir', 'effort', 'timeout_s', 'job_root', 'job_started_at'):
                if key in w:
                    order[key] = w[key]
        order['dependency_count'] = len(deps)
        order['dependencies'] = [{k: d[k] for k in ('path', 'sha256')} for d in deps]
        orders[stage] = order
    projection['work_orders'] = orders
    return hashlib.sha256(json.dumps(projection, sort_keys=True, separators=(',', ':')).encode()).hexdigest()



class SandboxPinTests(unittest.TestCase):
    baseline_pin = staticmethod(_baseline_pin)

    def record(self, **fields):
        return dict(driver='conveyor', machine='handheld', sandbox='workspace-write',
                    work_orders=dict(build=dict(brief_path='b', brief_sha256='a'*64,
                                               result_paths=['result'], dependencies=[])), **fields)

    def test_absent_order_sandbox_preserves_baseline_for_all_record_shapes(self):
        for driver in ('windmill', 'conveyor', 'external'):
            for fields in ({}, {'consumer':'six'}, {'chief_eligible':True}, {'family':'codex'}):
                p = self.record(**fields); p['driver'] = driver
                self.assertEqual(conveyor.work_order_pin(p), self.baseline_pin(p))
                p['work_orders']['build'] = dict(manifest_path='m', manifest_sha256='a'*64)
                self.assertEqual(conveyor.work_order_pin(p), self.baseline_pin(p))

    def test_explicit_order_sandbox_changes_pin_for_every_shape_and_stage(self):
        for fields in ({}, {'consumer':'six'}, {'chief_eligible':True}, {'family':'codex'}):
            for stage in ('build', 'grade'):
                p = self.record(**fields)
                p['work_orders'][stage] = copy.deepcopy(p['work_orders']['build'])
                p['work_orders'][stage]['sandbox'] = 'read-only'
                first = conveyor.work_order_pin(p)
                p['work_orders'][stage]['sandbox'] = 'workspace-write'
                self.assertNotEqual(first, conveyor.work_order_pin(p))

    def test_manifest_order_sandbox_is_pinned(self):
        p = self.record()
        p['work_orders']['build'] = dict(manifest_path='m', manifest_sha256='a'*64, sandbox='read-only')
        first = conveyor.work_order_pin(p)
        p['work_orders']['build']['sandbox'] = 'danger-full-access'
        self.assertNotEqual(first, conveyor.work_order_pin(p))
        self.assertNotEqual(conveyor.work_order_pin(p), self.baseline_pin(p))

    def test_existing_six_and_chief_explicit_sandbox_pins_unchanged(self):
        for fields in ({'consumer':'six'}, {'chief_eligible':True}):
            p = self.record(**fields); p['work_orders']['build']['sandbox'] = 'read-only'
            self.assertEqual(conveyor.work_order_pin(p), self.baseline_pin(p))

    def test_grade_receipt_binding_preserves_pin(self):
        p = self.record(); grade = copy.deepcopy(p['work_orders']['build'])
        p['work_orders']['grade'] = grade; grade['sandbox'] = 'read-only'
        before = conveyor.work_order_pin(p)
        dep = dict(path='result', sha256='b'*64)
        grade['dependencies'].append(dep); grade['bound_dependencies'] = [dep]
        self.assertEqual(before, conveyor.work_order_pin(p))


if __name__ == '__main__':
    unittest.main()
