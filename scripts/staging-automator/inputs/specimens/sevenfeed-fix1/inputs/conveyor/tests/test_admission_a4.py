"""A4 contract tests: synthetic source files and mocked SSH only."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import subprocess
import unittest
from unittest.mock import patch

import conveyor as c
from run_admission_suite import synthetic_observation
from tests import test_core_hardening as fixtures
from tests import test_conveyor

REAL_READ_ADMISSION_HOST = c._read_admission_host
NOW = datetime(2026, 11, 17, 15, tzinfo=timezone.utc).timestamp()


class AdmissionTests(test_conveyor.Scratch):
    def setUp(self):
        super().setUp()
        fake_wall = patch.object(c.time, 'time', return_value=NOW)
        fake_wall.start()
        self.addCleanup(fake_wall.stop)
        real_atomic = c.atomic

        def atomic(path, data):
            if path == Path('/shadow/conveyor-latest.json'):
                path = self.root / 'shadow.json'
            self.assertTrue(path.is_relative_to(self.root))
            return real_atomic(path, data)

        ctx = patch.object(c, 'atomic', side_effect=atomic)
        ctx.start()
        self.addCleanup(ctx.stop)

    def source(self, machine, challenge, used=25.0, **overrides):
        return dict(synthetic_observation(machine, challenge), used_percent=used, **overrides)

    def put(self, record):
        path = self.root / 'packages' / (record['package_id'] + '.json')
        path.write_text(json.dumps(record))
        return path

    def cycle(self, records, readings):
        paths = [self.put(record) for record in records]
        dispatches = []

        def transport(cfg):
            dispatches.append(cfg)
            if cfg['op'] == 'probe':
                return fixtures.evidence()
            self.assertEqual(cfg['op'], 'launch')
            return fixtures.launch(cfg, NOW)

        def telemetry(machine, challenge):
            return self.source(machine, challenge, next(readings))

        with patch.object(c, '_read_admission_host', side_effect=telemetry) as provider:
            with patch.object(c, 'remote', side_effect=self.with_brief(transport)):
                c.cycle()
        return [json.loads(path.read_text()) for path in paths], dispatches, provider.call_args_list

    def test_cap_crosses_between_two_decisions_one_cycle(self):
        rows, calls, seen = self.cycle([fixtures.record('a', grade=False), fixtures.record('b', grade=False)],
                                       iter([25.0, 25.0, 32.0, 32.0]))
        self.assertEqual([item.args[0] for item in seen], ['handheld', 'pc'] * 2)
        self.assertEqual(len({item.args[1] for item in seen}), 4)
        self.assertEqual(len(calls), 1)
        self.assertEqual(rows[0]['state'], 'building')
        self.assertEqual(rows[0]['events'][-1]['evidence']['admission']['used_percent'], 25.0)
        w = rows[1]['work_orders']['build']
        self.assertEqual(w['waiting_reason'], 'pool-cap')
        self.assertFalse({'intent', 'attempts', 'job'} & w.keys())
        self.assertEqual(rows[1]['events'][-1]['event'], 'admission-held')

    def test_default_provider_failure_is_closed_and_does_not_reset_breaker(self):
        p = fixtures.record('p', grade=False)
        path = self.put(p)
        breaker = {'handheld': {'opened_at': NOW - 200, 'failures': 2}}
        with patch.object(c, 'BREAKER', breaker):
            with patch.object(c, 'remote', side_effect=self.with_brief(lambda _: self.fail('dispatch not permitted'))):
                with patch.object(c.subprocess, 'run', side_effect=OSError('synthetic secret')) as ssh:
                    with patch.object(c, '_read_admission_host', REAL_READ_ADMISSION_HOST):
                        c.cycle()
        self.assertEqual(ssh.call_count, 2)
        row = json.loads(path.read_text())
        self.assertEqual(row['events'][-1]['evidence']['reason'], 'pool-reading-unavailable')
        self.assertNotIn('synthetic secret', repr(row))
        self.assertEqual(breaker['handheld']['failures'], 2)

    def test_ssh_route_is_pinned_without_dispatch_breaker_mutation(self):
        fake = subprocess.CompletedProcess([], 0, 'null\n', '')
        def check(argv, **opts):
            self.assertIn(c.LAN_HOSTS['pc'], argv)
            self.assertIn('StrictHostKeyChecking=yes', argv)
            path = next(item.split('=', 1)[1] for item in argv if item.startswith('UserKnownHostsFile='))
            self.assertTrue(Path(path).read_text().endswith(c.ROUTES['pc'][2].split(' ', 1)[1]))
            self.assertIn('CHALLENGE = ', opts['input'])
            return fake
        with patch.object(c.subprocess, 'run', side_effect=check), patch.object(c, 'BREAKER', {}) as breaker:
            self.assertIsNone(REAL_READ_ADMISSION_HOST('pc', 'synthetic challenge'))
            self.assertEqual(breaker, {})

    def test_older_idle_host_does_not_mask_fresh_peer(self):
        def source(machine, challenge):
            if machine == 'handheld':
                return self.source(machine, challenge, 24.0) | {'sample_at': NOW - 7200, 'sample_mtime': NOW - 7200}
            return self.source(machine, challenge, 32.1)
        with patch.object(c, '_read_admission_host', side_effect=source):
            reason, evidence = c.admission_decision('grade')
        self.assertEqual(reason, 'pool-cap')
        self.assertEqual(evidence['observed_at'], NOW - 10)

    def test_either_host_missing_skewed_expired_replayed_or_reset_holds(self):
        faults = [None, {'scan_start': NOW + 40}, {'sample_at': NOW - 240, 'sample_mtime': NOW - 240},
                  {'resets_at': int(NOW - 1)}, {'challenge': 'old-challenge'}, {'global_daily_cap': 13}]
        for side in ('pc', 'handheld'):
            for fault in faults:
                with self.subTest(side=side, fault=fault):
                    expired = fault and 'sample_at' in fault
                    def source(machine, challenge):
                        normal = self.source(machine, challenge)
                        if expired:  # Both observed samples are genuinely stale.
                            return normal | fault
                        if machine != side:
                            return normal
                        return None if fault is None else normal | fault
                    with patch.object(c, '_read_admission_host', side_effect=source):
                        self.assertEqual(c.admission_decision('build')[0], 'pool-reading-unavailable')

    def test_busy_fallback_and_preexisting_unresolved_intent_recheck(self):
        p = fixtures.record('a', grade=False)
        transport = self.with_brief(lambda cfg: {'ok': False, 'error_class': 'busy'})
        initial_reads = iter([25.0, 25.0, 32.0, 32.0])
        with patch.object(c, 'remote', side_effect=transport) as dispatch:
            with patch.object(c, '_read_admission_host',
                              side_effect=lambda m, n: self.source(m, n, next(initial_reads))) as probes:
                c.drive(p, set())
        self.assertEqual(probes.call_count, 4)
        self.assertEqual([r.args[0]['op'] for r in dispatch.call_args_list],
                         ['preflight-brief', 'launch'])
        w = p['work_orders']['build']
        self.assertNotIn('intent', w)
        p['work_orders']['build']['intent'] = prior = c.configuration(p, 'build', 2)
        prior['attempt_id'] = 'a-build-1'
        with patch.object(c, 'remote', side_effect=AssertionError('must not replay launch')) as dispatch:
            with patch.object(c, '_read_admission_host', side_effect=lambda m, n: self.source(m, n, 32.0)):
                c.drive(p, set())
        self.assertIs(w['intent'], prior)
        dispatch.assert_not_called()

    def test_grade_first_and_running_grade_not_gated(self):
        pending = fixtures.record('z')
        pending['state'] = 'built'
        rows, calls, _ = self.cycle([fixtures.record('a', grade=False), pending],
                                     iter([25.0, 25.0, 32.0, 32.0]))
        self.assertEqual([cfg['work_order_id'] for cfg in calls], ['z-grade'])
        self.assertEqual(rows[1]['state'], 'grading')
        self.assertEqual(rows[0]['work_orders']['build']['waiting_reason'], 'pool-cap')
        (self.root / 'packages/a.json').unlink()
        _, calls, obs = self.cycle([rows[1]], iter([]))
        self.assertEqual([cfg['op'] for cfg in calls], ['probe'])
        self.assertFalse(obs)

    def test_pending_grade_headroom_when_grade_cannot_launch(self):
        grade = fixtures.record('z')
        grade['state'] = 'built'
        with patch.object(c, 'MACHINE_CONCURRENCY_CAP', {'handheld': 0, 'pc': 5}):
            rows, calls, _ = self.cycle([fixtures.record('a', 'pc', False), grade], iter([25.0, 25.0]))
        self.assertFalse(calls)
        self.assertEqual(rows[0]['work_orders']['build']['waiting_reason'], 'pending-grade-headroom')

    def test_producer_reads_primary_last_snapshot_and_rejects_moving_or_missing_controls(self):
        namespace = {'__name__': 'admission_fixture'}
        exec(compile(c._ADMISSION_PAYLOAD, 'telemetry-payload', 'exec'), namespace)
        home = self.scratch_root / 'fixture-device'
        tree = home / '.codex/sessions/2026/11/17'
        tree.mkdir(parents=True)
        path = tree / 'rollout.jsonl'
        interval = int(NOW + 120 * 60)
        def row(used, timestamp):
            return {'type': 'event_msg', 'timestamp': timestamp,
                    'payload': {'rate_limits': {'primary': {'used_percent': used,
                                                           'resets_at': interval,
                                                           'window_minutes': 10080},
                                                'secondary': {'used_percent': 99}}}}
        path.write_text(''.join(json.dumps(item) + '\n' for item in
                                [row(31.0, '2026-11-17T14:58:00Z'), row(32.0, '2026-11-17T14:59:59Z')]))
        os.utime(path, (NOW-1, NOW-1))
        controls = home / 'chief/allowance-pc.json'
        controls.parent.mkdir()
        controls.write_text(json.dumps({'date': '2026-11-17', 'written_by': 'Five',
                                        'day_start_used': 26.0, 'global_daily_cap': 12.0}))
        os.utime(controls, (NOW-60, NOW-60))
        got = namespace['collect'](home, 'pc', 'fixture')
        self.assertEqual(got['used_percent'], 32.0)
        self.assertEqual(got['sample_at'], NOW-1)
        self.assertEqual(got['day_start_used'], 26.0)
        # A later, incomplete write must not silently reuse the old row.
        path.write_bytes(path.read_bytes() + b'{')
        with self.assertRaises(ValueError):
            namespace['collect'](home, 'pc', 'fixture')
        path.write_text(json.dumps(row(33.0, '2026-11-17T14:59:59Z')) + '\n')
        controls.unlink()
        with self.assertRaises(ValueError):
            namespace['collect'](home, 'pc', 'fixture')
