"""Local chief fixtures only; this module starts no process or network call."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
import subprocess
import time

import conveyor as c
import lane_ctl as lane
from tests.test_core_hardening import record


class ChiefOfferTests(unittest.TestCase):
    def setUp(self):
        self.package = record(grade=True)
        self.package['chief_eligible'] = True
        for order in self.package['work_orders'].values():
            order['sandbox'] = 'workspace-write'
        self.package['work_order_pin'] = c.work_order_pin(self.package)
        self.sent = []
        self.events = []
        self.now = 100
        self.admit = (None, {'used_percent': 52})
        self.room = {'seven': {'ok': True, 'loaded': False}, 'eight': {'ok': True, 'loaded': False}}
        self.observation = {'ok': True, 'status': None, 'accepted': False,
                            'liveness': 'none', 'activity': 'a' * 64}

    def run_step(self, mode='enabled'):
        def transport(cfg):
            self.sent.append(cfg['op'])
            if cfg['op'] == 'chief-offer-stage':
                return {'ok': True}
            if cfg['op'] == 'chief-offer-observe':
                return self.observation
            return self.room[cfg['chief']]

        def event(p, state, name, **detail):
            self.events.append((name, detail))
            p['state'] = state

        def park(p, reason, **detail):
            event(p, 'blocked', 'needs-Five', reason=reason, **detail)

        return c.chief_pre_drive(self.package, mode=mode, admission=lambda stage: self.admit,
                                 transport=transport, emit=event, park=park, now=self.now)

    def test_disabled_legacy_unchanged_then_explicit_offer(self):
        before = json.dumps(self.package)
        self.assertFalse(self.run_step(mode='disabled'))
        self.assertEqual(before, json.dumps(self.package))
        self.assertEqual([], self.sent)
        self.assertTrue(self.run_step())
        self.assertEqual(['chief-offer-intent','package-offered'], [name for name,_ in self.events])
        self.assertEqual('seven', self.package['chief_assignment']['chief'])
        self.assertEqual('queued', self.package['chief_assignment']['pre_offer_state'])

    def test_fallback_load_unreadability_and_small(self):
        self.room['seven'] = {'ok': False}
        self.room['eight']['loaded'] = True
        self.assertFalse(self.run_step())
        self.assertEqual(('chief-direct-fallback', {'reason':'all-chiefs-loaded', 'unreadable':['seven']}),
                         self.events[-1])

    def test_admission_hold_is_not_offer_or_launch_intent(self):
        self.admit = ('pool-cap', {'used_percent': 61})
        self.assertTrue(self.run_step())
        self.assertNotIn('chief_assignment', self.package)
        self.assertNotIn('intent', self.package['work_orders']['build'])
        self.assertNotIn('chief-offer-stage', self.sent)
        self.assertEqual('admission-held', self.events[-1][0])

    def test_stall_reclaim_once_and_fallback(self):
        self.run_step()
        self.run_step()
        self.now += c.CHIEF_STALL_TIMEOUT_S
        self.assertTrue(self.run_step())
        self.assertEqual('eight', self.package['chief_assignment']['chief'])
        self.assertEqual(1, self.package['chief_reoffer_count'])
        self.run_step()
        self.now += c.CHIEF_STALL_TIMEOUT_S
        self.assertFalse(self.run_step())
        self.assertEqual(self.package['state'], 'queued')
        self.assertEqual(self.package['chief_fallback'], 're-offers-exhausted')

    def test_block_with_no_live_jobs_reoffers_immediately(self):
        self.run_step()
        self.observation.update(status='BLOCKED', report='/scratch/CHIEF-REPORT.md')
        self.assertTrue(self.run_step())
        self.assertIn('chief-blocked-returned', [name for name,_ in self.events])
        self.assertEqual('eight', self.package['chief_assignment']['chief'])

    def test_unverified_completion_or_reclaim_parks_and_never_overwrites(self):
        for status, live in [('COMPLETE', 'none'), ('BLOCKED', 'unknown'), (None, 'unknown')]:
            with self.subTest(status=status):
                self.setUp()
                self.run_step()
                self.observation.update(status=status, liveness=live)
                self.run_step()
                self.assertEqual('blocked', self.package['state'])
                self.assertIn('chief_assignment', self.package)
                self.assertNotIn('deliverable_manifest', self.package)


class ChiefLaneFixtureTests(unittest.TestCase):
    def test_staging_uses_verified_seven_home_and_checks_hash(self):
        with TemporaryDirectory() as td:
            base = Path(td)
            home = base / 'chief-seven'
            home.mkdir()
            work = base / 'work'
            work.mkdir()
            brief = work / 'build.md'
            raw = b'# scoped synthetic brief\n'
            brief.write_bytes(raw)
            day = time.strftime('%Y-%m-%d')
            (home / 'allowance-seven.json').write_text(json.dumps(
                dict(date=day, max_concurrent=2, seats=[1,4], points_sub_budget=12)))
            (home / 'state-seven.json').write_text(json.dumps(
                dict(day=day, running=[], attributed=0, last_reading=49)))
            (home / 'launches.jsonl').touch()
            homes = {('handheld','seven'):(str(home),'seven')}
            cfg = dict(op='chief-offer-stage', machine='handheld', chief='seven', package_id='x',
                       work_dir=str(work), brief_path=str(brief), brief_sha256=hashlib.sha256(raw).hexdigest(),
                       sandbox='workspace-write', orders={'build':{'sandbox':'workspace-write'}},
                       work_order_pin='a'*64, dependencies=[], result_paths=['RESULT.md'], pool=49)
            first = lane.chief_offer_action(cfg, homes)
            self.assertTrue(first['ok'])
            path = home / 'conveyor-offer-x' / 'chief-brief.md'
            content = path.read_bytes()
            self.assertTrue(content.endswith(raw))
            self.assertTrue(lane.chief_offer_action(cfg, homes)['ok'])
            self.assertEqual(content,path.read_bytes())
            self.assertFalse(lane.chief_offer_action({**cfg,'brief_sha256':'b'*64},homes)['ok'])
            evidence_cfg = {**cfg,'op':'chief-offer-observe'}
            responses = [subprocess.CompletedProcess([],0,'',''),
                         subprocess.CompletedProcess([],1,'','no server running on fixture')]
            with patch.object(lane.subprocess,'run',side_effect=responses):
                first = lane.chief_offer_action(evidence_cfg, homes)
            self.assertEqual(first['liveness'],'none')
            self.assertFalse(first['accepted'])
            (path.parent/'CHIEF-REPORT.md').write_text('STREAM conveyor-offer-x: BLOCKED\n')
            with patch.object(lane.subprocess,'run',side_effect=responses):
                report = lane.chief_offer_action(evidence_cfg, homes)
            self.assertEqual(report['status'],'BLOCKED')
