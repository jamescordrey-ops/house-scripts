from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import conveyor as c


def plan():
    return dict(input_commit='a'*40, brief='brief.md', inputs=['input.json'],
                fixtures=['tests/fix.json'], test_command='python -m unittest',
                acceptance='all tests pass', output_branch='six/example',
                output_folder='six-results/example')


def package(name):
    wo = dict(sandbox='workspace-write', brief_path='brief.md',
              brief_sha256='a'*64, result_paths=['RESULT.md'], dependencies=[])
    p = dict(package_id=name, consumer='six', driver='five', six_plan=plan(),
             state='queued', grade_follows=True, work_dir='/abs/test',
             sandbox='workspace-write', model='gpt-6.2-sol', effort='medium',
             machine='pc', seat_pool=[1, 2], timeout_s=90,
             work_orders=dict(build=wo.copy(), grade=wo.copy()))
    p['work_order_pin'] = c.work_order_pin(p)
    return p


class SixRepairTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / 'packages').mkdir()
        for arg, val in [('ROOT', self.root), ('remote', None)]:
            m = patch.object(c, arg, val) if arg == 'ROOT' else patch.object(
                c, arg, side_effect=AssertionError('remote must never run'))
            m.start()
            self.addCleanup(m.stop)

    def test_single_offer_ack_age_result_and_no_seat_drive(self):
        p, q = package('a'), package('b')
        c.validate(p, check_grade_folder=False)
        self.assertTrue(c.six_materialize(p, dict(**plan(), materialization_ref='verified offer'),
                                          records=[p, q], now=10))
        self.assertFalse(c.six_available(q, [p, q]))
        c.drive(p, set())
        bad = dict(package_id='a', attempt_id='wrong', ack_ref='verified ack')
        self.assertFalse(c.six_ack(p, bad, now=12))
        self.assertFalse(c.six_result(p, bad, now=12))
        self.assertTrue(c.six_observe(p, now=3610))
        self.assertEqual(p['six_offer']['waiting'], 'pending')
        self.assertTrue(c.six_observe(p, now=3611, timeout_ref='observed timeout'))
        self.assertEqual(p['state'], 'six-offered')
        self.assertEqual(p['six_offer']['waiting'], 'overdue')
        self.assertEqual(p['six_offer']['timeout_check']['disposition'], 'check-with-six')
        self.assertFalse(c.six_available(q, [p, q]))
        good = dict(bad, attempt_id=p['six_offer']['attempt_id'])
        self.assertTrue(c.six_ack(p, good, now=3612))
        self.assertFalse(c.six_available(q, [p, q]))
        result = dict(good, result_commit='b'*40, test_evidence='12 passed',
                      result_ref='verified result', output_branch=plan()['output_branch'],
                      output_folder=plan()['output_folder'])
        self.assertTrue(c.six_result(p, result, now=3620))
        self.assertEqual(p['state'], 'built')
        self.assertTrue(p['awaiting_five'])
        self.assertEqual(p['six_offer']['offer_to_ack_s'], 3602)
        self.assertEqual(p['six_offer']['ack_to_result_s'], 8)
        self.assertEqual(p['six_offer']['result_commit'], 'b'*40)
        self.assertTrue(c.six_available(q, [p, q]))
        self.assertFalse(c.six_result(p, result, now=3620))

    def test_cannot_alter_offer_or_drive_mistagged_consumer(self):
        p = package('a')
        p['six_plan']['output_branch'] = 'six/wrong'
        with self.assertRaisesRegex(ValueError, 'pin'):
            c.six_available(p, [p])
        p['driver'] = 'conveyor'
        c.drive(p, set())
        self.assertEqual(p['state'], 'queued')
        self.assertEqual(c.package_cycle_data(Path('a.json'), p), (set(), []))

    def test_repair_routes_bound_and_no_guessing(self):
        p = dict(package_id='a', state='blocked', needs_five=True)
        authored = dict(package_id='a', report_sha256='a'*64)
        self.assertIsNone(c.repair_route(p, None, seats_available=True))
        self.assertIsNone(c.repair_route(p, dict(authored, **{'class':'code'}), seats_available=True))
        cls = dict(authored, **{'class':'brief'})
        self.assertEqual(c.repair_route(p, cls, seats_available=True), 'sol')
        self.assertEqual(c.repair_route(p, cls, seats_available=False), 'six')
        self.assertEqual(c.repair_route(p, dict(authored, **{'class':'conveyor-design'}),
                                        seats_available=True), 'six')
        common = dict(parent_package_id='a', staging_manifest_sha256='b'*64,
                      staging_ref='verified materialization')
        self.assertTrue(c.repair_track(p, cls, dict(common, route='six', repair_package_id='a-r1'),
                                       seats_available=False))
        self.assertFalse(p.get('needs_five', False))
        c.drive(p, set())
        self.assertIsNone(c.repair_route(p, cls, seats_available=True))
        self.assertTrue(c.repair_outcome(p, dict(parent_package_id='a', repair_package_id='a-r1',
                                                 outcome='blocked', outcome_ref='verified block')))
        self.assertEqual(c.repair_route(p, cls, seats_available=True), 'astra')
        self.assertTrue(c.repair_track(p, cls, dict(common, route='astra', repair_package_id='a-r2'),
                                       seats_available=True))
        self.assertTrue(c.repair_outcome(p, dict(parent_package_id='a', repair_package_id='a-r2',
                        outcome='grade-failed', outcome_ref='verified grade',
                        builder_ref='astra', grader_ref='opus', independence_verified=True,
                        result_commit='b'*40)))
        self.assertEqual(p['state'], 'blocked')
        self.assertTrue(p['needs_five'])
        self.assertEqual([a['route'] for a in p['repair_attempts']], ['six', 'astra'])
        self.assertIsNone(c.repair_route(p, cls, seats_available=True))

    def test_repair_grade_and_audit_do_not_relaunch(self):
        p = dict(package_id='a', state='blocked')
        cls = dict(package_id='a', report_sha256='a'*64, **{'class':'staging'})
        common = dict(parent_package_id='a', repair_package_id='a-r1')
        self.assertTrue(c.repair_track(p, cls, dict(common, route='sol',
                        staging_manifest_sha256='b'*64, staging_ref='verified materialization'),
                                       seats_available=True))
        grade = dict(common, outcome='grade-passed', outcome_ref='verified grade',
                     builder_ref='sol', grader_ref='sol', independence_verified=True,
                     result_commit='b'*40)
        with self.assertRaisesRegex(ValueError,'independent'):
            c.repair_outcome(p, grade)
        self.assertTrue(c.repair_outcome(p, dict(grade, grader_ref='opus')))
        self.assertFalse(c.repair_audit(p, dict(common, audit_passed=True, result_commit='c'*40)))
        self.assertTrue(c.repair_audit(p, dict(common, audit_passed=True,
                                               result_commit='b'*40, audit_ref='Five audit')))
        self.assertEqual(p['state'], 'repair-audited-awaiting-Five')
        c.drive(p, set())
        self.assertEqual(len(list((self.root / 'packages').glob('*.json'))),1)
