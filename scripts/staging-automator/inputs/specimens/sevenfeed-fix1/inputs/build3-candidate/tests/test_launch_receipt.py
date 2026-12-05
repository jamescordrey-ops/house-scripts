"""Offline C3 regression evidence: scratch receipts, real probes, no launches."""
import copy
import datetime
import hashlib
import json
import os
from pathlib import Path
import subprocess
import time
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests import test_conveyor as fixtures
from tests import test_core_hardening as core


class ReceiptTests(fixtures.Scratch):
    def setUp(self):
        super().setUp()
        self.home = self.root / 'home'
        self.base = self.home / 'codex-jobs'
        self.work = self.root / 'work'
        self.markers = self.root / 'markers'
        for path in (self.base, self.work, self.markers):
            path.mkdir(parents=True)
        self.start = int(time.time()) - 10000
        self.now = self.start + 1000
        self.brief = self.work / 'brief.md'
        self.brief.write_text('Receipt fixture brief\n')
        self.rec = {'ok': True, 'job_id': None, 'job_dir': None, 'seat': 1,
                    'attempt_id': 'pkg-build-1', 'unit': 'windmill-conveyor-pkg-build-1.service',
                    'lane_key': 'handheld/codex/seat1', 'machine': 'handheld',
                    'launched_at': self.start + .25, 'work_dir': str(self.work),
                    'checks': [{'path': str(self.brief), 'expected_sha256':
                                hashlib.sha256(self.brief.read_bytes()).hexdigest()}],
                    'discovery_before': []}
        self.rec['inhibit_evidence_path'] = str(self.markers / 'pkg-build-1.inhibit.json')
        self.rec['driver_argv'] = ['systemd-run', '--user', '--unit=windmill-conveyor-pkg-build-1',
                                  '--', 'python3', '-c', lane.INHIBIT_RUNNER, self.rec['inhibit_evidence_path'],
                                  lane.INHIBIT_CHILD, str(self.home / 'house-scripts/scripts/codex-rc-job.sh'),
                                  '--brief', str(self.brief), '--dir', str(self.work)]
        self.marker = self.markers / 'pkg-build-1.json'
        self.save_marker()
        self.cfg = {'op': 'launch', 'machine': 'handheld', 'seat': 1,
                    'attempt_id': self.rec['attempt_id'], 'work_dir': str(self.work),
                    'result_paths': ['RESULTS.md', 'artifact']}
        self.calls = []
        self.guard = patch.object(lane.subprocess, 'run', side_effect=AssertionError('no processes'))
        self.guard.start()
        self.addCleanup(self.guard.stop)
        self.lane_run = patch.object(lane, 'run', side_effect=self.command)
        self.lane_run.start()
        self.addCleanup(self.lane_run.stop)

    def save_marker(self):
        self.marker.write_text(json.dumps(self.rec, indent=2) + '\n')

    def jobdir(self, offset=1, pid=123, base=None, metadata=True):
        name = datetime.datetime.fromtimestamp(self.start + offset).strftime('%Y%m%d-%H%M%S') + '-' + str(pid)
        path = (base or self.base) / name
        path.mkdir(parents=True)
        if metadata:
            (path / 'stage-dir.txt').write_text(str(self.work / ('.codex-rc-' + name)) + '\n')
            (path / 'brief.txt').write_bytes(self.brief.read_bytes())
        return path

    def command(self, argv):
        self.assertEqual(argv[:3], ['systemctl', '--user', 'is-active'])
        return subprocess.CompletedProcess(argv, 0, 'inactive', '')

    def replay(self):
        return lane.action(self.cfg, self.home, self.markers)

    def probe(self, rec=None):
        return lane.action({**self.cfg, 'op': 'probe', 'job': rec or self.rec}, self.home, self.markers)

    def package(self, intent=False):
        p = core.record(grade=False)
        p['work_dir'] = str(self.work)
        p['state'] = 'building'
        w = p['work_orders']['build']
        w['brief_path'] = str(self.brief)
        w['brief_sha256'] = hashlib.sha256(self.brief.read_bytes()).hexdigest()
        w['dependencies'] = []
        w['preflight_complete'] = True
        if intent:
            w['intent'] = {**c.configuration(p, 'build', 1), 'attempt_id': self.rec['attempt_id']}
        else:
            w.update(job=copy.deepcopy(self.rec), attempts=[copy.deepcopy(self.rec)],
                     state='running', last_growth_at=self.start)
        p['work_order_pin'] = c.work_order_pin(p)
        return p

    def drive(self, p):
        def remote(cfg):
            self.calls.append(cfg['op'])
            self.assertIn(cfg['op'], ('probe', 'launch'))
            return lane.action(cfg, self.home, self.markers)
        with patch.object(c, 'remote', side_effect=remote), \
                patch.object(c.time, 'time', return_value=self.now), \
                patch.object(c, 'admission_decision', return_value=(None, {})):
            reserved = set()
            c.drive(p, reserved)
            return reserved

    def test_null_marker_replay_reconciles_real_terminal_probe(self):
        job = self.jobdir()
        (job / 'status.txt').write_text('STATUS FAIL\n')
        (job / 'result.txt').write_text('BLOCKED: fixture dependency missing\n')
        result = self.replay()
        self.assertEqual((result['job_id'], result['job_dir']), (job.name, str(job)))
        self.assertEqual(json.loads(self.marker.read_text()), result)
        ev = self.probe()  # stale controller receipt must re-read the now complete marker
        self.assertEqual(ev['job'], result)
        self.assertEqual(ev['files']['result.txt']['first_line'], 'BLOCKED: fixture dependency missing')
        self.assertTrue(ev['files']['status.txt']['exists'])

    def test_probe_alone_reconciles_and_controller_blocks_without_retry(self):
        job = self.jobdir()
        (job / 'result.txt').write_text('BLOCKED: fixture dependency missing\n')
        (job / 'status.txt').write_text('STATUS FAIL\n')
        (job / 'transcript.txt').write_text('terminal\n')
        (self.work / 'RESULTS.md').write_text('partial artifact\n')
        p = self.package()
        self.drive(p)
        self.now += 46
        self.drive(p)
        self.assertEqual(p['state'], 'blocked')
        self.assertEqual(p['blocked_reason'], 'BLOCKED: fixture dependency missing')
        w = p['work_orders']['build']
        self.assertEqual(w['job']['job_dir'], str(job))
        self.assertEqual(w['attempts'][0]['job_id'], job.name)
        self.assertEqual(len(w['attempts']), 1)
        self.assertFalse(w.get('dead_attempts'))
        self.assertEqual(self.calls, ['probe', 'probe'])
        self.assertEqual(c.work_order_pin(p), p['work_order_pin'])

    def test_no_candidate_replay_holds_intent_and_never_launches(self):
        p = self.package(intent=True)
        for _ in range(3):
            reserved = self.drive(p)
            self.now += 10000
            self.assertEqual(reserved, {('handheld', 1)})
            self.assertEqual(p['state'], 'building')
            w = p['work_orders']['build']
            self.assertIn('intent', w)
            self.assertFalse(w.get('attempts'))
            self.assertEqual(w['evidence']['receipt_state'], 'incomplete')
        self.assertEqual(self.replay()['receipt_reason'], 'no-candidate')

    def test_no_candidate_probe_unknown_even_with_partial_blocked_artifacts(self):
        (self.work / 'RESULTS.md').write_text('BLOCKED: unrelated partial\n')
        p = self.package()
        for _ in range(3):
            self.drive(p)
            self.now += 10000
        self.assertEqual(p['state'], 'building')
        w = p['work_orders']['build']
        self.assertEqual(w['evidence']['outcome'], 'unknown')
        self.assertEqual(c.observe(w, w['evidence'], self.now), 'unknown')
        self.assertFalse(w.get('dead_attempts'))
        self.assertEqual(len(w['attempts']), 1)
        self.assertEqual(self.calls, ['probe'] * 3)
        self.assertEqual(c.package_cycle_data(self.root / 'packages/pkg.json', p)[0], {('handheld', 1)})

    def test_ambiguous_window_replay_and_probe_hold_unknown(self):
        self.jobdir(pid=123)
        self.jobdir(pid=456)
        result = self.replay()
        self.assertEqual(result['receipt_reason'], 'ambiguous-candidates')
        self.assertEqual(result['receipt_candidates'], 2)
        self.assertIsNone(result['job_dir'])
        p = self.package()
        self.drive(p)
        self.now += 10000
        self.drive(p)
        self.assertEqual(p['state'], 'building')
        self.assertEqual(p['work_orders']['build']['evidence']['outcome'], 'unknown')
        self.assertEqual(self.calls, ['probe', 'probe'])

    def test_block_persists_needs_five_for_both_incomplete_receipt_shapes(self):
        for op, intent in (('probe', False), ('launch', True)):
            with self.subTest(op=op):
                p = self.package(intent=intent)
                p['package_id'] = 'held-' + op
                self.drive(p)
                w = p['work_orders']['build']
                self.assertEqual(w['evidence']['receipt_state'], 'incomplete')
                self.assertNotIn('unit_state', w['evidence'])
                held_state = w.get('state')
                reason = 'fixture guard blocked held package'
                c.block(p, reason)

                snapshot = json.loads((self.root / 'packages' / (p['package_id'] + '.json')).read_text())
                self.assertEqual(snapshot['state'], 'blocked')
                self.assertTrue(snapshot['needs_five'])
                self.assertEqual(snapshot['work_orders']['build'].get('state'), held_state)
                recorded = snapshot['events'][-1]
                self.assertEqual(recorded['event'], 'needs-Five')
                self.assertEqual(recorded['evidence']['reason'], reason)
                self.assertEqual(json.loads((self.root / 'events.jsonl').read_text().splitlines()[-1]), recorded)

    def test_complete_marker_replays_byte_identical(self):
        job = self.jobdir()
        self.rec.update(job_id=job.name, job_dir=str(job))
        self.save_marker()
        before = self.marker.read_bytes()
        with patch.object(lane, 'reconcile_launch', wraps=lane.reconcile_launch), \
                patch.object(lane.Path, 'iterdir', side_effect=AssertionError('complete must not scan')):
            self.assertEqual(self.replay(), self.rec)
        self.assertEqual(self.marker.read_bytes(), before)

    def test_legacy_receipt_recovers_using_name_stage_and_brief(self):
        self.rec.pop('discovery_before')
        self.save_marker()
        job = self.jobdir()
        # Directory mtime changes on terminal writes. Name time remains binding.
        os.utime(job, (self.now, self.now))
        self.assertEqual(self.replay()['job_dir'], str(job))

    def test_legacy_without_binding_files_holds_unknown(self):
        self.rec.pop('discovery_before')
        self.save_marker()
        self.jobdir(metadata=False)
        self.assertEqual(self.replay()['receipt_state'], 'incomplete')

    def test_snapshot_excludes_preexisting_even_in_window(self):
        old = self.jobdir()
        self.rec['discovery_before'] = [old.name]
        self.save_marker()
        job = self.jobdir(offset=2)
        self.assertEqual(self.replay()['job_dir'], str(job))

    def test_fixed_window_excludes_old_late_and_other_seat(self):
        self.jobdir(offset=-5)
        self.jobdir(offset=61)
        self.jobdir(base=self.home / 'codex-jobs-seat2')
        self.assertEqual(self.replay()['receipt_reason'], 'no-candidate')
        self.now += 100000
        self.assertEqual(self.replay()['receipt_reason'], 'no-candidate')

    def test_seat_two_recovers_own_base(self):
        self.rec['seat'] = 2
        self.rec['driver_argv'] = [x.replace('codex-rc-job.sh', 'codex-rc-job-seat2.sh') for x in self.rec['driver_argv']]
        self.save_marker()
        self.jobdir()
        job = self.jobdir(base=self.home / 'codex-jobs-seat2')
        self.assertEqual(self.replay()['job_dir'], str(job))

    def test_failed_inhibit_still_recovers_driver_job(self):
        self.rec['inhibit'] = {'status': 'failed', 'rc': 1}
        self.save_marker()
        job = self.jobdir()
        self.assertEqual(self.replay()['job_dir'], str(job))

    def test_missing_argv_first_intent_window_holds_unknown(self):
        self.rec.pop('driver_argv')
        self.save_marker()
        self.jobdir()
        self.assertEqual(self.replay()['receipt_reason'], 'missing-launch-evidence')

    def test_wrong_work_or_brief_metadata_never_selected(self):
        job = self.jobdir()
        (job / 'brief.txt').write_text('other brief')
        self.assertEqual(self.replay()['receipt_reason'], 'no-candidate')
        (job / 'brief.txt').write_bytes(self.brief.read_bytes())
        (job / 'stage-dir.txt').write_text('/other/work/.codex-rc-' + job.name)
        self.assertEqual(self.replay()['receipt_reason'], 'no-candidate')

    def test_incomplete_can_resolve_on_later_probe(self):
        p = self.package()
        self.drive(p)
        job = self.jobdir()
        self.drive(p)
        w = p['work_orders']['build']
        self.assertEqual(w['job']['job_dir'], str(job))
        self.assertNotIn('waiting_reason', w)
        self.assertEqual(self.calls, ['probe', 'probe'])
