"""C2 self-checks. Only scratch homes, fake SSH and fake inhibit programs."""
import ast
import base64
import copy
import re
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests.test_conveyor import Scratch
from tests.test_core_hardening import record, launch, evidence

REAL_REMOTE = c.remote


class ReplayTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.home = Path(self.temp.name)
        self.work = self.home / 'work'
        self.work.mkdir()
        self.base = self.home / 'codex-jobs'
        self.base.mkdir()
        self.root = self.home / 'windmill-generalize/.conveyor'
        self.root.mkdir(parents=True)
        self.bin = self.home / 'bin'
        self.bin.mkdir()
        self.driver = self.home / 'house-scripts/scripts/codex-rc-job.sh'
        self.driver.parent.mkdir(parents=True)
        # This actual scratch driver records execution and creates its job dir.
        self.count = self.home / 'executions'
        self.driver.write_text('#!' + sys.executable + '\n' +
            'from pathlib import Path\nimport os, sys\n' +
            'p=Path(' + repr(str(self.count)) + ')\n' +
            'p.write_text(p.read_text()+"run\\n" if p.exists() else "run\\n")\n' +
            'Path(' + repr(str(self.base / 'fixture-job')) + ').mkdir(exist_ok=True)\n' +
            'sys.exit(int(os.environ.get("FAKE_DRIVER_RC", "0")))\n')
        self.driver.chmod(0o700)
        # Fake acquisition: exec the specified child, or fail before it starts.
        self.fake_inhibit = self.bin / 'systemd-inhibit'
        self.fake_inhibit.write_text('#!' + sys.executable + '\n' +
            'import os,sys\n' +
            'if os.environ.get("FAKE_INHIBIT_FAIL"): sys.exit(1)\n' +
            'a=sys.argv[sys.argv.index("--")+1:]\nos.execv(a[0],a)\n')
        self.fake_inhibit.chmod(0o700)
        brief = self.work / 'brief.md'
        brief.write_text('scratch brief')
        self.cfg = {'op': 'launch', 'machine': 'handheld', 'seat': 1,
                    'work_dir': str(self.work), 'brief_path': str(brief),
                    'brief_sha256': hashlib.sha256(brief.read_bytes()).hexdigest(),
                    'dependencies': [], 'result_paths': ['RESULTS.md'],
                    'work_order_id': 'test-build', 'attempt_id': 'test-build-1',
                    'model': 'gpt-6.2-sol', 'effort': 'medium', 'timeout_s': 10}
        self.launches = []
        real_run = subprocess.run

        def fake_run(argv, **kwargs):
            # No command outside the scratch fixture can execute.
            if argv[:3] == ['codex', 'login', 'status']:
                return subprocess.CompletedProcess(argv, 0, '', '')
            raise AssertionError(('unexpected subprocess', argv))

        def fake_lane_run(argv):
            if argv[0] == 'systemd-run':
                self.launches.append(argv)
                return real_run(argv[argv.index('--') + 1:], capture_output=True, text=True,
                                timeout=10, env={**os.environ, 'PATH': str(self.bin)})
            if argv[:3] == ['systemctl', '--user', 'is-system-running']:
                return subprocess.CompletedProcess(argv, 0, 'running', '')
            if argv[:3] == ['systemctl', '--user', 'is-active']:
                return subprocess.CompletedProcess(argv, 0, 'inactive', '')
            raise AssertionError(('unexpected lane command', argv))

        for ctx in (patch.object(lane.Path, 'home', return_value=self.home),
                    patch.object(lane.subprocess, 'run', side_effect=fake_run),
                    patch.object(lane, 'run', side_effect=fake_lane_run)):
            ctx.start()
            self.addCleanup(ctx.stop)

    def replay(self, results):
        first = lane.main(self.cfg)
        self.assertTrue(first['ok'])
        if results:
            (self.work / 'RESULTS.md').write_text('done')
            (Path(first['job_dir']) / 'result.txt').write_text('done')
        second = lane.main(copy.deepcopy(self.cfg))
        self.assertEqual(first, second)
        self.assertEqual(len(self.launches), 1)
        self.assertEqual(self.count.read_text().splitlines(), ['run'])
        return first

    def test_replay_with_results_exactly_one_execution(self):
        self.replay(True)

    def test_replay_without_results_exactly_one_execution(self):
        self.replay(False)

    def test_inhibit_wraps_driver_and_probe_reports_acquisition(self):
        rec = self.replay(False)
        self.assertEqual(rec['inhibit']['status'], 'acquired')
        argv = self.launches[0]
        self.assertEqual(argv[argv.index('--') + 1], sys.executable)
        self.assertIn('systemd-inhibit', argv[argv.index('-c') + 1])
        ev = lane.main({**self.cfg, 'op': 'probe', 'job': rec})
        self.assertEqual(ev['inhibit'], {'status': 'acquired', 'what': 'idle:sleep'})

    def test_inhibit_acquisition_failure_runs_once_and_records_failure(self):
        with patch.dict(os.environ, {'FAKE_INHIBIT_FAIL': '1'}):
            rec = self.replay(False)
        self.assertEqual(rec['inhibit']['status'], 'failed')
        self.assertEqual(rec['inhibit']['rc'], 1)
        ev = lane.main({**self.cfg, 'op': 'probe', 'job': rec})
        self.assertEqual(ev['inhibit'], rec['inhibit'])

    def test_missing_inhibit_runs_once_and_records_failure(self):
        self.fake_inhibit.unlink()
        rec = self.replay(False)
        self.assertEqual(rec['inhibit']['status'], 'failed')
        self.assertEqual(rec['inhibit']['reason'], 'FileNotFoundError')

    def test_driver_failure_after_acquisition_never_runs_twice(self):
        with patch.dict(os.environ, {'FAKE_DRIVER_RC': '9'}):
            rec = self.replay(False)
        self.assertEqual(rec['launch_rc'], 9)
        self.assertEqual(rec['inhibit']['status'], 'acquired')

    def test_inhibit_lifetime_includes_running_driver(self):
        started, release, active = [self.home / n for n in ('started', 'release', 'active')]
        self.driver.write_text('#!' + sys.executable + '\nimport time\nfrom pathlib import Path\n' +
            'Path(' + repr(str(started)) + ').touch()\n' +
            'while not Path(' + repr(str(release)) + ').exists(): time.sleep(.01)\n')
        # The fake inhibitor has an observable lifetime around its real child.
        self.fake_inhibit.write_text('#!' + sys.executable + '\nimport subprocess,sys\n' +
            'from pathlib import Path\np=Path(' + repr(str(active)) + ')\np.touch()\n' +
            'a=sys.argv[sys.argv.index("--")+1:]\nrc=subprocess.call(a)\n' +
            'p.unlink()\nsys.exit(rc)\n')
        proc = subprocess.Popen([sys.executable, '-c', lane.INHIBIT_RUNNER,
                                 str(self.root / 'lifetime.json'), lane.INHIBIT_CHILD,
                                 str(self.driver)], env={**os.environ, 'PATH': str(self.bin)})
        try:
            deadline = time.monotonic() + 5
            while not started.exists() and time.monotonic() < deadline:
                time.sleep(.01)
            self.assertTrue(started.exists(), 'scratch driver did not start')
            self.assertIsNone(proc.poll(), 'wrapper exited while driver was running')
            self.assertTrue(active.exists(), 'inhibitor exited while driver was running')
            self.assertEqual(json.loads((self.root / 'lifetime.json').read_text())['status'], 'acquired')
        finally:
            release.touch()
            proc.wait(timeout=10)
        self.assertEqual(proc.returncode, 0)
        self.assertFalse(active.exists(), 'inhibitor did not release after completion')


class RouteTests(unittest.TestCase):
    def setUp(self):
        self.ctx = patch.object(c, 'BREAKER', {})
        self.ctx.start()
        self.addCleanup(self.ctx.stop)

    def run_routes(self, outcomes):
        self.calls = []
        def ssh(argv, **kwargs):
            self.calls.append(argv)
            pin_path = next(x.split('=', 1)[1] for x in argv if x.startswith('UserKnownHostsFile='))
            self.assertEqual(Path(pin_path).read_text().split()[1:], c.KNOWN.split()[1:])
            rc = outcomes[len(self.calls) - 1]
            if rc == 'timeout':
                raise subprocess.TimeoutExpired(argv, kwargs['timeout'])
            return subprocess.CompletedProcess(argv, rc, '{"ok": true}', 'fixture failure')
        with patch.object(c.subprocess, 'run', side_effect=ssh):
            return c.run_program('fake program')

    def test_lan_success_never_calls_tailscale(self):
        rec = self.run_routes([0])
        self.assertEqual(len(self.calls), 1)
        self.assertIn(c.LAN_HOSTS['handheld'], self.calls[0])
        self.assertEqual(rec['transport']['route'], 'lan')

    def test_lan_down_tailscale_success_records_both(self):
        for failure in (255, 'timeout'):
            rec = self.run_routes([failure, 0])
            self.assertIn(c.TAILSCALE_HOSTS['handheld'], self.calls[1])
            self.assertEqual(rec['transport']['route'], 'tailscale')
            self.assertEqual([x['route'] for x in rec['transport']['routes']], ['lan', 'tailscale'])
            self.assertEqual(c.BREAKER['handheld']['failures'], 0)

    def test_both_routes_down_feed_breaker_once(self):
        for outcomes in ([255, 255], ['timeout', 'timeout'], [255, 'timeout'], ['timeout', 255]):
            c.BREAKER.clear()
            with self.assertRaises(c.TransportError):
                self.run_routes(outcomes)
            self.assertEqual(len(self.calls), 2)
            self.assertEqual(c.BREAKER['handheld']['failures'], 1)

    def test_lane_failure_does_not_retry_or_feed_breaker(self):
        for outcomes in ([7], [255, 7]):
            c.BREAKER.clear()
            with self.assertRaises(RuntimeError) as err:
                self.run_routes(outcomes)
            self.assertNotIsInstance(err.exception, c.TransportError)
            self.assertEqual(len(self.calls), len(outcomes))
            self.assertEqual(c.BREAKER, {})


class CapTests(Scratch):
    def setUp(self):
        super().setUp()
        self.calls = []
        real_atomic = c.atomic
        def atomic(path, value):
            if path == Path('/shadow/conveyor-latest.json'):
                path = self.root / 'shadow.json'
            self.assertTrue(path.is_relative_to(self.root))
            real_atomic(path, value)
        for ctx in (patch.object(c, 'atomic', side_effect=atomic),
                    patch.object(c, 'BREAKER', {}),
                    patch.object(c, 'ROUTE_ENABLED', {'handheld': True, 'pc': True}),
                    patch.object(c, 'MACHINE_CONCURRENCY_CAP', {'handheld': 2, 'pc': 5})):
            ctx.start()
            self.addCleanup(ctx.stop)
        previous = os.umask(0o007)
        self.addCleanup(os.umask, previous)

    def save(self, p):
        c.atomic(self.root / 'packages' / (p['package_id'] + '.json'), p)

    def transport(self, cfg):
        self.calls.append(copy.deepcopy(cfg))
        return launch(cfg) if cfg['op'] == 'launch' else evidence()

    def test_defaults_equal_seat_counts(self):
        namespace = {'__file__': c.__file__}
        exec(compile(Path(c.__file__).read_text(), c.__file__, 'exec'), namespace)
        self.assertEqual(namespace['MACHINE_CONCURRENCY_CAP'], {'handheld': 5, 'pc': 5})

    def test_cycle_cap_defers_without_attempt_and_other_machine_runs(self):
        for name in ('a', 'b', 'c', 'd'):
            self.save(record(name, grade=False))
        self.save(record('z', 'pc', False))
        with patch.object(c, 'remote', side_effect=self.with_brief(self.transport)):
            c.cycle()
        states = {f.stem: json.loads(f.read_text()) for f in (self.root / 'packages').glob('*.json')}
        self.assertEqual([(x['machine'], x['seat']) for x in self.calls],
                         [('handheld', 1), ('handheld', 2), ('pc', 1)])
        self.assertEqual([states[n]['state'] for n in ('a', 'b', 'c', 'd', 'z')],
                         ['building', 'building', 'queued', 'queued', 'building'])
        for name in ('c', 'd'):
            w = states[name]['work_orders']['build']
            self.assertFalse(w.get('attempts'))
            self.assertNotIn('intent', w)
            self.assertEqual(w['waiting_reason'], 'machine concurrency cap')
        self.assertEqual(sum(len(p['work_orders']['build'].get('attempts', [])) for p in states.values()), 3)
        # After one completes, a later cycle launches exactly one queued job.
        done = states['a']
        done['state'] = 'accepted'
        done['work_orders']['build']['state'] = 'finished-unverified'
        self.save(done)
        self.calls.clear()
        with patch.object(c, 'remote', side_effect=self.with_brief(self.transport)):
            c.cycle()
        self.assertEqual(len([x for x in self.calls if x['op'] == 'launch']), 1)

    def test_running_jobs_probe_even_when_cap_lowered_to_zero(self):
        p = record(grade=False)
        with patch.object(c, 'remote', side_effect=self.with_brief(self.transport)):
            c.drive(p, set())
            c.MACHINE_CONCURRENCY_CAP['handheld'] = 0
            self.calls.clear()
            c.drive(p, {('handheld', 1)})
        self.assertEqual([x['op'] for x in self.calls], ['probe'])

    def test_unresolved_intent_counts_at_cap_and_can_reconcile(self):
        for name in ('a', 'b', 'c'):
            self.save(record(name, grade=False))
        def uncertain(cfg):
            if cfg['work_order_id'].startswith('a-'):
                raise RuntimeError('lost response after remote launch')
            return self.transport(cfg)
        with patch.object(c, 'remote', side_effect=self.with_brief(uncertain)):
            c.cycle()
        a = json.loads((self.root / 'packages/a.json').read_text())
        b = json.loads((self.root / 'packages/b.json').read_text())
        d = json.loads((self.root / 'packages/c.json').read_text())
        self.assertEqual(b['work_orders']['build']['job']['seat'], 2)
        self.assertEqual(d['state'], 'queued')
        self.assertFalse(d['work_orders']['build'].get('attempts'))
        original = a['work_orders']['build']['intent']['attempt_id']
        self.calls.clear()
        with patch.object(c, 'remote', side_effect=self.with_brief(self.transport)):
            c.cycle()
        self.assertEqual(self.calls[0]['attempt_id'], original)
        self.assertEqual(len([x for x in self.calls if x['op'] == 'launch']), 1)

    def test_route_evidence_persists_on_attempt_and_outage_consumes_none(self):
        for down in (False, True):
            p = record('down' if down else 'fallback', grade=False)
            calls = []
            def ssh(argv, **kwargs):
                calls.append(argv)
                cfg = json.loads(base64.b64decode(ast.literal_eval(
                    re.search(r"base64.b64decode\(([^)]+)\)", kwargs['input']).group(1))))
                rc = 255 if len(calls) == 1 or down else 0
                return subprocess.CompletedProcess(argv, rc, json.dumps(launch(cfg)), 'fixture')
            c.BREAKER.clear()
            self.save(p)
            with patch.object(c, 'remote', side_effect=self.with_brief(REAL_REMOTE)), \
                    patch.object(c.subprocess, 'run', side_effect=ssh):
                c.cycle()
            p = json.loads((self.root / 'packages' / (p['package_id'] + '.json')).read_text())
            w = p['work_orders']['build']
            self.assertEqual(len(calls), 2)
            if down:
                self.assertEqual(p['state'], 'queued')
                self.assertFalse(w.get('attempts'))
                self.assertFalse(w.get('dead_attempts'))
                self.assertEqual(c.BREAKER['handheld']['failures'], 1)
                self.assertIn('both routes', p['probe_error'])
            else:
                self.assertEqual(len(w['attempts']), 1)
                self.assertEqual(w['attempts'][0]['transport']['route'], 'tailscale')
                self.assertEqual(p['events'][-1]['evidence']['launch']['transport']['route'], 'tailscale')
            # Isolate the next scenario's cycle.
            (self.root / 'packages' / (p['package_id'] + '.json')).unlink()

    def test_zero_cap_defers_all_new_launches(self):
        p = record(grade=False)
        c.MACHINE_CONCURRENCY_CAP['handheld'] = 0
        with patch.object(c, 'remote', side_effect=self.with_brief(lambda cfg: self.fail('must defer launch or probe'))):
            c.drive(p, set())
        self.assertEqual(p['state'], 'queued')
        self.assertFalse(p['work_orders']['build'].get('attempts'))
