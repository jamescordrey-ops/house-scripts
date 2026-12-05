"""Focused F1 tests; only synthetic chief transport/staffing in scratch."""
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

import conveyor as c
from run_admission_suite import synthetic_observation
from tests.test_core_hardening import launch, record


class ChiefGradeIndependenceTests(unittest.TestCase):
    def setUp(self):
        scratch = TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root / 'packages').mkdir()
        self.package = record()
        self.package.update(state='built', chief_offer_history=['seven'])
        self.package['work_orders']['build']['attempts'] = [{'seat': 3}]
        self.package['work_order_pin'] = c.work_order_pin(self.package)
        self.calls = []
        self.grader = 'independent-fixture'
        self.workers = ('worker-fixture',)
        self.source = {'state_mark': [1, 6, 'a' * 64], 'launches_mark': [1, 12, 'b' * 64],
                       'launches': [dict(chief='seven', unit='chief-seven-s1-20261116-120000',
                                         seat=1, ts=1, dir='/scratch/work/worker-input'),
                                    dict(chief='seven', unit='chief-seven-s2-20261116-120001',
                                         seat=2, ts=2, dir='/home/bazzite/chief-seven/unrelated')]}
        for target, change in (
                ('ROOT', patch.object(c, 'ROOT', self.root)),
                ('remote', patch.object(c, 'remote', side_effect=self.transport)),
                ('telemetry', patch.object(c, '_read_admission_host', side_effect=synthetic_observation))):
            change.start()
            self.addCleanup(change.stop)

    def transport(self, cfg):
        self.calls.append(dict(cfg))
        if cfg['op'] == 'chief-stream-read':
            self.assertEqual(cfg, dict(op='chief-stream-read', machine='handheld', chief='seven'))
            return {'snapshot': deepcopy(self.source)}
        if cfg['op'] == 'launch':
            return launch(cfg)
        self.fail(f'unexpected offline operation: {cfg["op"]}')

    def staffing(self, p, seat, context):
        self.assertEqual(context['chiefs'], ('seven',))
        self.assertEqual(context['seats'], {1})
        return dict(package_id=p['package_id'], work_order_pin=p['work_order_pin'],
                    machine=p['machine'], seat=seat, work_dir=context['work_dir'],
                    chiefs=context['chiefs'], grader=self.grader,
                    build_workers=self.workers)

    def drive_with_verified_fixture(self):
        with patch.object(c, '_verified_chief_grade_staffing', side_effect=self.staffing):
            c.drive(self.package, set())

    def require_refusal(self, reason):
        self.assertEqual(self.package['state'], 'blocked')
        self.assertIn(reason, self.package['blocked_reason'])
        self.assertEqual(['chief-stream-read'], [cfg['op'] for cfg in self.calls])
        order = self.package['work_orders']['grade']
        self.assertFalse(order.get('attempts'))
        self.assertNotIn('job', order)
        self.assertNotIn('launch-intent', [e['event'] for e in self.package['events']])

    def test_commanding_chief_refused_even_on_other_seat(self):
        self.grader = 'seven'
        self.drive_with_verified_fixture()
        self.require_refusal('commanding chief')

    def test_build_worker_refused_even_on_other_seat(self):
        self.grader = 'worker-fixture'
        self.drive_with_verified_fixture()
        self.require_refusal('chief build worker')

    def test_chief_build_seat_excluded_and_independent_grade_passes(self):
        self.drive_with_verified_fixture()
        self.assertEqual(self.package['state'], 'grading')
        self.assertEqual(['chief-stream-read', 'launch'], [cfg['op'] for cfg in self.calls])
        self.assertEqual(2, self.calls[-1]['seat'])  # seat 1 touched build; other stream seat 2 did not
        self.assertEqual(2, self.package['work_orders']['grade']['attempts'][0]['seat'])

    def test_chief_build_seat_denies_replay_before_telemetry(self):
        cfg = c.configuration(self.package, 'grade', 1)
        cfg.update(attempt_id='pkg-grade-1', prior_jobs=[])
        self.package['work_orders']['grade']['intent'] = deepcopy(cfg)
        self.drive_with_verified_fixture()
        self.require_refusal('chief build launch seat excluded')
        self.assertEqual(cfg, self.package['work_orders']['grade']['intent'])
        c._read_admission_host.assert_not_called()

    def test_absent_identity_cannot_be_overridden_by_record_data(self):
        self.package['chief_grade_staffing'] = {'grader': 'independent-fixture'}
        c.drive(self.package, set())
        self.require_refusal('staffing provenance unavailable')
        c._read_admission_host.assert_not_called()

    def test_wrong_staffing_scope_cannot_authorize(self):
        def bad(p, seat, context):
            return {**self.staffing(p, seat, context), 'work_dir': '/another/work'}
        with patch.object(c, '_verified_chief_grade_staffing', side_effect=bad):
            c.drive(self.package, set())
        self.require_refusal('does not match')

    def test_invalid_chief_launch_provenance_cannot_authorize(self):
        self.source['launches'][0]['chief'] = 'eight'
        with patch.object(c, '_verified_chief_grade_staffing', side_effect=self.staffing) as identity:
            c.drive(self.package, set())
        identity.assert_not_called()
        self.require_refusal('launch provenance unavailable')

    def test_active_assignment_preserves_no_launch_gate(self):
        self.package['chief_assignment'] = {'chief': 'seven'}
        self.drive_with_verified_fixture()
        self.assertEqual([], self.calls)
        self.assertEqual('built', self.package['state'])


if __name__ == '__main__':
    unittest.main()
