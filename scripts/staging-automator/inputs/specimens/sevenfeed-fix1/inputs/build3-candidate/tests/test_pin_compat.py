"""Carried-pin self-checks: actual registration, scratch queue, fixture transport."""
import copy
import hashlib
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import conveyor as c
from tests.test_conveyor import Scratch
from tests.test_core_hardening import record, launch, evidence


def pre_c3_pin(p):
    """Independent pre-C3 projection for fresh, unbound submissions."""
    projection = {k: p.get(k) for k in (
        'driver', 'machine', 'sandbox', 'model', 'effort', 'timeout_s',
        'grade_follows', 'seat_pool', 'work_dir')}
    orders = {}
    for stage, w in p['work_orders'].items():
        order = {k: w[k] for k in ('brief_path', 'brief_sha256', 'result_paths')}
        if 'model' in w:
            order['model'] = w['model']
        order['dependency_count'] = len(w['dependencies'])
        order['dependencies'] = [{k: d[k] for k in ('path', 'sha256')} for d in w['dependencies']]
        orders[stage] = order
    projection['work_orders'] = orders
    return hashlib.sha256(json.dumps(projection, sort_keys=True, separators=(',', ':')).encode()).hexdigest()


class PinCompatibilityTests(Scratch):
    def register(self, p):
        submission = self.root / 'submission.json'
        submission.write_text(json.dumps(p))
        source = Path(c.__file__).with_name('register.py').read_text()
        source = source.replace("root = Path('/srv/archive/windmill-stack/pilot/conveyor')",
                                'root = Path(' + repr(str(self.root)) + ')')
        with patch('sys.argv', ['register.py', str(submission)]), patch('builtins.print'):
            exec(compile(source, 'register.py', 'exec'), {})
        return json.loads((self.root / 'packages' / (p['package_id'] + '.json')).read_text())

    def test_legacy_carried_pin_accepted(self):
        p = record()
        p['work_order_pin'] = pre_c3_pin(p)
        saved = self.register(p)
        self.assertEqual(saved['state'], 'queued')
        self.assertEqual(saved['work_orders'], p['work_orders'])

    def test_altered_carried_pins_rejected_without_record(self):
        for projection in ('legacy', 'c3'):
            with self.subTest(projection=projection):
                p = record()
                if projection == 'c3':
                    p['grade_folder'] = p['work_dir'] + '-grade-pkg'
                p['work_order_pin'] = pre_c3_pin(p) if projection == 'legacy' else c.work_order_pin(p)
                p['timeout_s'] += 1
                with self.assertRaisesRegex(ValueError, 'work_order_pin mismatch'):
                    self.register(p)
                self.assertFalse(self.path.exists())

    def test_stored_pin_includes_grade_folder(self):
        p = record()
        p['work_order_pin'] = pre_c3_pin(p)
        saved = self.register(p)
        self.assertEqual(saved['grade_folder'], '/scratch/work-grade-pkg')
        self.assertEqual(saved['work_order_pin'], c.work_order_pin(saved))
        self.assertNotEqual(saved['work_order_pin'], p['work_order_pin'])
        changed = copy.deepcopy(saved)
        changed['grade_folder'] += '-altered'
        self.assertNotEqual(saved['work_order_pin'], c.work_order_pin(changed))
        with patch.object(c, 'remote', side_effect=AssertionError('altered folder must not launch')):
            c.drive(changed, set())
        self.assertEqual(changed['state'], 'blocked')
        self.assertIn('work_order_pin mismatch', changed['blocked_reason'])

    def test_unpinned_registration_preserved(self):
        for grade in (True, False):
            with self.subTest(grade=grade):
                p = record('unpinned-' + str(grade), grade=grade)
                saved = self.register(p)
                expected = copy.deepcopy(p)
                if grade:
                    expected['grade_folder'] = p['work_dir'] + '-grade-' + p['package_id']
                expected['work_order_pin'] = c.work_order_pin(expected)
                self.assertEqual(saved, expected)

    def test_legacy_driving_completes_without_new_fields(self):
        for pinned in (True, False):
            with self.subTest(pinned=pinned):
                p = record('legacy-' + str(pinned))
                if pinned:
                    p['work_order_pin'] = pre_c3_pin(p)
                original_pin = p.get('work_order_pin')
                def transport(cfg):
                    if cfg['op'] == 'launch':
                        return launch(cfg, 100)
                    if cfg['op'] == 'rehash-grade':
                        return {'ok': True, 'outcome': 'match', 'checks': []}
                    self.assertEqual(cfg['op'], 'probe')
                    ev = evidence(True)
                    receipt = ev['deliverables']['RESULTS.md']
                    ev['deliverables'] = {name: dict(receipt, mtime=cfg['job']['launched_at'])
                                          for name in cfg['result_paths']}
                    return ev
                with patch.object(c, 'remote', side_effect=self.with_brief(transport)) as remote:
                    for now in (100, 101, 147, 148, 149, 195):
                        with patch.object(c.time, 'time', return_value=now):
                            c.drive(p, set())
                self.assertEqual(p['state'], 'grading')
                self.assertTrue(p['awaiting_five'])
                self.assertEqual(p.get('work_order_pin'), original_pin)
                self.assertNotIn('grade_folder', p)
                build_receipts = evidence(True)['deliverables']
                self.assertEqual(p['deliverable_manifest'],
                                 {name: build_receipts[name]['sha256']
                                  for name in p['work_orders']['build']['result_paths']})
                self.assertEqual(p['deliverable_rehash']['outcome'], 'match')
                self.assertEqual([call.args[0]['op'] for call in remote.call_args_list],
                                 ['preflight-brief', 'launch', 'probe', 'probe', 'launch', 'probe', 'probe', 'rehash-grade'])

    def test_c3_carried_pin_accepted(self):
        p = record()
        p['grade_folder'] = p['work_dir'] + '-grade-pkg'
        p['work_order_pin'] = c.work_order_pin(p)
        self.assertEqual(self.register(p), p)


if __name__ == '__main__':
    unittest.main()
