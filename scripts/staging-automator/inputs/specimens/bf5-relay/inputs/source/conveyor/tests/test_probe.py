import copy
import hashlib
import json
from unittest.mock import patch

import conveyor
from tests import test_conveyor as support


def digest(value=None, mtime=1):
    if value is None:
        return {'exists': False}
    return {'exists': True, 'size': len(value), 'sha256': value, 'mtime': mtime}


def evidence():
    return {'unit_state': 'failed', 'tmux_alive': False,
            'files': {'status.txt': digest('status'), 'result.txt': digest(),
                      'transcript.txt': digest('transcript')},
            'stage_result': digest(),
            'deliverables': {'contract.md': digest(), 'RESULTS.md': digest()},
            'rollout': {}}


class ProbeTests(support.Scratch):
    def package(self, grade=False):
        brief = self.root / 'probe-build-brief.md'
        brief.write_text('# readable probe fixture brief\n')
        work = {'brief_path': str(brief), 'brief_sha256': hashlib.sha256(brief.read_bytes()).hexdigest(),
                'dependencies': [], 'result_paths': ['contract.md', 'RESULTS.md'],
                'job': {'job_id': 'incident', 'seat': 1, 'launched_at': 0},
                'attempts': [{'seat': 1}], 'state': 'running'}
        p = self.record(state='building', grade_follows=grade, timeout_s=10000,
                        work_dir=str(self.root / 'work'), effort='medium', machine='handheld',
                        seat_pool=[1, 2, 3], model='gpt-6.2-sol',
                        events=[], work_orders={'build': work})
        if grade:
            p['work_orders']['grade'] = {'brief_path': '/tmp/grade', 'brief_sha256': 'b' * 64,
                                          'dependencies': [], 'result_paths': ['GRADE.md']}
        return p

    def probe(self, p, now, ev):
        stage = 'grade' if p['state'] == 'grading' else 'build'
        before = copy.deepcopy(p['work_orders'][stage].get('job'))
        with patch.object(conveyor.time, 'time', return_value=now), \
                patch.object(conveyor, 'remote', return_value=copy.deepcopy(ev)) as remote:
            conveyor.drive(p, set())
        remote.assert_called_once()
        self.assertEqual(remote.call_args.args[0]['op'], 'probe')
        self.assertEqual(remote.call_args.args[0]['job'], before)

    def open_window(self, p, ev):
        self.probe(p, 100, ev)
        self.probe(p, 145, ev)
        stage = 'grade' if p['state'] == 'grading' else 'build'
        self.assertEqual(p['work_orders'][stage]['suspect_since'], 145)

    def assert_clear(self, w):
        self.assertFalse(any(k.startswith('suspect_') for k in w))

    def test_incident_many_cycles_no_events(self):
        p, ev = self.package(), evidence()
        self.open_window(p, ev)
        for now in range(155, 745, 10):
            self.probe(p, now, ev)
            self.assertEqual(p['state'], 'building')
            self.assertEqual(p['events'], [])
        self.assertFalse((self.root / 'events.jsonl').exists())

    def test_incident_resolution_and_grade_binding(self):
        for grade in (False, True):
            with self.subTest(grade=grade):
                p, ev = self.package(grade), evidence()
                self.open_window(p, ev)
                ev['deliverables']['contract.md'] = digest('contract')
                self.probe(p, 152, ev)
                self.assert_clear(p['work_orders']['build'])
                ev['deliverables']['RESULTS.md'] = digest('results')
                ev['stage_result'] = digest('summary')
                self.probe(p, 237, ev)
                self.assertEqual(p['state'], 'built')
                self.assert_clear(p['work_orders']['build'])
                self.assertEqual(p['events'][-1]['event'], 'build-finished')
                if grade:
                    self.assertEqual(p['work_orders']['grade']['dependencies'],
                                     [{'path': n, 'sha256': d['sha256']} for n, d in ev['deliverables'].items()])
                else:
                    self.assertTrue(p['awaiting_five'])

    def test_terminal_blocks_once_at_full_window(self):
        p, ev = self.package(), evidence()
        self.open_window(p, ev)
        for now in (200, 500, 744):
            self.probe(p, now, ev)
            self.assertEqual(p['state'], 'building')
        ev['unit_state'] = 'inactive'
        self.probe(p, 745, ev)
        self.assertEqual(p['blocked_reason'], 'terminal failure or ambiguous live launch; no automatic work retry')
        self.assertEqual(len(p['events']), 1)
        with patch.object(conveyor, 'remote', side_effect=AssertionError('parked')):
            conveyor.drive(p, set())
        self.assertEqual(len(p['events']), 1)
        self.assertEqual(len((self.root / 'events.jsonl').read_text().splitlines()), 1)

    def test_live_unit_and_tmux_never_park(self):
        for unit, tmux in [('active', False), ('failed', True)]:
            with self.subTest(unit=unit, tmux=tmux):
                p, ev = self.package(), evidence()
                self.open_window(p, ev)
                ev.update(unit_state=unit, tmux_alive=tmux)
                ev['files']['status.txt'] = digest()
                for now in range(200, 2001, 50):
                    self.probe(p, now, ev)
                    self.assertEqual(p['state'], 'building')
                    self.assertEqual(p['events'], [])

    def test_deliverable_progress_requires_fresh_full_window(self):
        p, ev = self.package(), evidence()
        self.open_window(p, ev)
        ev['deliverables']['contract.md'] = digest('partial')
        self.probe(p, 400, ev)
        self.assert_clear(p['work_orders']['build'])
        ev['deliverables']['contract.md'] = digest()
        self.probe(p, 410, ev)
        self.assertEqual(p['work_orders']['build']['suspect_since'], 410)
        self.probe(p, 745, ev)
        self.probe(p, 1009, ev)
        self.assertEqual(p['state'], 'building')
        self.probe(p, 1010, ev)
        self.assertEqual(p['state'], 'blocked')

    def test_each_progress_source_clears_suspicion(self):
        for source in ('transcript', 'rollout', 'deliverable', 'staged', 'result'):
            with self.subTest(source=source):
                p, ev = self.package(), evidence()
                self.open_window(p, ev)
                if source == 'transcript':
                    ev['files']['transcript.txt'] = digest('new')
                elif source == 'rollout':
                    ev['rollout'] = {'session': {'size': 10, 'mtime': 200}}
                elif source == 'deliverable':
                    ev['deliverables']['contract.md'] = digest('new')
                elif source == 'staged':
                    ev['stage_result'] = digest('new')
                else:
                    ev['files']['result.txt'] = digest('new')
                self.probe(p, 200, ev)
                self.assert_clear(p['work_orders']['build'])

    def test_present_partial_prevents_suspect_park(self):
        p, ev = self.package(), evidence()
        ev['deliverables']['contract.md'] = digest('partial')
        self.open_window(p, ev)
        self.probe(p, 1000, ev)
        self.assertEqual(p['state'], 'building')

    def test_timeout_with_open_window_and_at_expiry(self):
        for now in (701, 745):
            with self.subTest(now=now):
                p, ev = self.package(), evidence()
                p['timeout_s'] = 100
                self.open_window(p, ev)
                self.probe(p, now, ev)
                self.assertEqual(p['blocked_reason'], 'timeout with unresolved evidence; never duplicate a job with results')

    def test_disappearing_status_does_not_retry_inside_window(self):
        p, ev = self.package(), evidence()
        self.open_window(p, ev)
        ev['files']['status.txt'] = digest()
        self.probe(p, 710, ev)
        self.assertEqual(p['state'], 'building')
        self.assertEqual(len(p['work_orders']['build']['attempts']), 1)
        self.probe(p, 745, ev)
        self.assertEqual(p['state'], 'blocked')

    def test_new_job_discards_old_suspicion(self):
        p, ev = self.package(), evidence()
        self.open_window(p, ev)
        w = p['work_orders']['build']
        w['job'] = {'job_id': 'replacement', 'seat': 2, 'launched_at': 200}
        ev['unit_state'] = 'active'
        self.probe(p, 201, ev)
        self.assert_clear(w)

    def test_grade_uses_own_window_and_finish_clears_it(self):
        p, ev = self.package(True), evidence()
        p['state'] = 'grading'
        w = p['work_orders']['grade']
        w.update(job={'job_id': 'grade', 'seat': 2, 'launched_at': 0}, state='running')
        self.open_window(p, ev)
        self.assertNotIn('suspect_since', p['work_orders']['build'])
        ev['stage_result'] = digest('summary')
        ev['deliverables'] = {'GRADE.md': digest('grade')}
        self.probe(p, 200, ev)
        self.assert_clear(w)
        self.assertTrue(p['awaiting_five'])
        self.assertEqual(p['events'][-1]['event'], 'grade-finished-awaiting-Five')

    def test_changed_existing_deliverable_and_mtime_clear_window(self):
        for updated in (digest('grown'), digest('partial', mtime=2)):
            with self.subTest(updated=updated):
                p, ev = self.package(), evidence()
                ev['deliverables']['contract.md'] = digest('partial')
                self.open_window(p, ev)
                ev['deliverables']['contract.md'] = updated
                self.probe(p, 400, ev)
                self.assert_clear(p['work_orders']['build'])

    def test_dead_launch_retry_then_second_dead_park_unchanged(self):
        p, ev = self.package(), evidence()
        ev['files']['status.txt'] = digest()
        self.probe(p, 100, ev)
        self.probe(p, 700, ev)
        w = p['work_orders']['build']
        self.assertIsNone(w['job'])
        self.assert_clear(w)
        self.assertEqual([e['event'] for e in p['events']],
                         ['dead-launch-detected', 'retry-pending-on-another-seat'])
        rec = {'ok': True, 'job_id': 'retry', 'seat': 2, 'launched_at': 701,
               'lane_key': 'handheld/codex/seat2', 'checks': []}
        with patch.object(conveyor.time, 'time', return_value=701), \
                patch.object(conveyor, 'remote', side_effect=self.with_brief(lambda cfg: rec)) as remote:
            conveyor.drive(p, set())
        self.assertEqual(remote.call_args.args[0]['op'], 'launch')
        self.assertEqual(remote.call_args.args[0]['seat'], 2)
        self.assert_clear(w)
        self.probe(p, 702, ev)
        self.probe(p, 1302, ev)
        self.assertEqual(p['blocked_reason'], 'second dead launch')
        self.assertEqual(len(w['attempts']), 2)
