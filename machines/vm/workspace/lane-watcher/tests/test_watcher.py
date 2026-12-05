from concurrent.futures import ThreadPoolExecutor
import contextlib
import copy
import datetime as dt
import io
import json
import os
from pathlib import Path
import subprocess
import tempfile
from threading import Event
import unittest
from unittest.mock import Mock, call, patch
from zoneinfo import ZoneInfo

import lane_watcher as lw
import dispatch
import safety_net

NOW = dt.datetime(2026,11,16,22,tzinfo=ZoneInfo('America/New_York')).timestamp()


class WatcherTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.state = self.root/'state'
        self.now = NOW
        # Every test denies network/process commands unless a local stub is explicit.
        self.denial = patch('subprocess.run', side_effect=AssertionError('offline test: subprocess forbidden'))
        self.denial.start()
        self.addCleanup(self.denial.stop)

    def watcher(self, sources=None, reader=lw.read_source, **config):
        return lw.Watcher(self.state, dict(sources=sources or [], **config), reader=reader, clock=lambda:self.now)

    def log(self):
        return [json.loads(s) for s in (self.state/'events.jsonl').read_text().splitlines()]

    def wakes(self):
        return [r for r in self.log() if r['action']=='would-wake']

    def spec(self, kind, name='jobs'):
        path=self.root/name
        path.mkdir(exist_ok=True)
        return dict(id=name,kind=kind,path=str(path))

    def test_job_seed_finish_restart_and_repeat(self):
        spec=self.spec('jobs')
        old=Path(spec['path'])/'old'; old.mkdir(); (old/'status.txt').write_text('old')
        w=self.watcher([spec]); w.poll(); self.assertEqual([], self.wakes())
        new=Path(spec['path'])/'new'; new.mkdir(); (new/'status.txt').write_text('OK')
        w.poll(); self.assertEqual(1,len(self.wakes()))
        self.watcher([spec]).poll(); self.assertEqual(1,len(self.wakes()))

    def test_chief_changes(self):
        spec=self.spec('chief'); w=self.watcher([spec]); w.poll()
        p=Path(spec['path'])/'CHIEF-REPORT.md'; p.write_text('BLOCKED'); w.poll()
        os.utime(p,ns=(1,2)); w.poll(); w.poll()
        self.assertEqual(2,len(self.wakes()))
        self.assertEqual('chief-report',next(iter(self.wakes()[0]['events'].values()))['kind'])

    def test_grade_files(self):
        spec=self.spec('grade'); w=self.watcher([spec]); w.poll()
        (Path(spec['path'])/'PACKAGE-GRADE.md').write_text('ACCEPT'); w.poll()
        self.assertEqual('grade-file',next(iter(self.wakes()[0]['events'].values()))['kind'])

    def test_shipped_config_standalone_grade_seed_arrival_restart(self):
        config = json.loads((Path(__file__).resolve().parents[1]/'watcher-config.json').read_text())
        # Exercise the shipped source inventory with shadow-mode wake logging.
        config['shadow'] = True
        grades = [s for s in config['sources'] if s['kind'] == 'grade']
        self.assertEqual(
            {('handheld-ts', '/home/bazzite/agent-browser-prep'),
             ('pclinux-ts', '/home/bazzite/agent-browser-prep')},
            {(s['host'], s['path']) for s in grades})
        self.assertEqual(2, len(grades))
        for target in grades:
            with self.subTest(host=target['host']):
                fixture = self.root/target['host']
                state = fixture/'state'

                def folder(spec):
                    return fixture/spec.get('host', 'local')/spec['path'].lstrip('/')

                # Keep the shipped inventory; remap filesystem reads only.
                # There is deliberately no conveyor record for either grade.
                def reader(spec):
                    kind = spec['kind']
                    if kind in ('jobs', 'chief', 'grade'):
                        path = folder(spec)
                        path.mkdir(parents=True, exist_ok=True)
                        return lw.read_local(dict(spec, path=str(path)))
                    if kind == 'miss': return {'events': [], 'cutoff': self.now-120}
                    if kind == 'listener': return {'seeded': True, 'processed': {}}
                    if kind in ('conveyor', 'relay', 'alert'): return []
                    raise AssertionError(kind)

                histories = {}
                for spec in grades:
                    path = folder(spec)/'historical-package'/'grade'/'PACKAGE-GRADE.md'
                    path.parent.mkdir(parents=True)
                    path.write_text('ACCEPT history\n')
                    histories[spec['id']] = path
                w = lw.Watcher(state, config, reader=reader, clock=lambda: self.now)
                w.poll()
                def logs():
                    return [json.loads(line) for line in (state/'events.jsonl').read_text().splitlines()]
                def wakes():
                    return [row for row in logs() if row['action'] == 'would-wake']
                self.assertEqual([], wakes())
                for spec in grades:
                    event = lw.read_local(dict(spec, path=str(folder(spec))))[0]
                    self.assertEqual(str(histories[spec['id']]), event['path'])
                    self.assertIn(lw.digest([spec['id'], event]), w.state['seen'])
                    self.assertIn(spec['id'], w.state['sources'])

                arrival = folder(target)/'new-standalone-package'/'grade'/'PACKAGE-GRADE.md'
                arrival.parent.mkdir(parents=True)
                arrival.write_text('ACCEPT new arrival\n')
                w.poll()
                w.poll()
                self.assertEqual(1, len(wakes()))
                events = wakes()[0]['events']
                self.assertEqual(1, len(events))
                identity, event = next(iter(events.items()))
                self.assertEqual('grade-file', event['kind'])
                self.assertEqual(str(arrival), event['path'])
                self.assertEqual(target['id'], event['source'])
                self.assertEqual(lw.digest([target['id'], {k: v for k, v in event.items() if k != 'source'}]), identity)
                self.assertIn(identity, json.loads((state/'state.json').read_text())['seen'])
                restarted = lw.Watcher(state, config, reader=reader, clock=lambda: self.now)
                restarted.poll()
                restarted.poll()
                self.assertEqual(1, len(wakes()))
                self.assertIn(identity, restarted.state['seen'])
                self.assertFalse(any(row['action'] == 'source-unreadable' for row in logs()))
                self.assertFalse((state/'outbox').exists())

    def test_unreadable_source_no_seed_then_success_no_replay(self):
        spec=dict(id='bad',kind='jobs',path=str(self.root/'missing'))
        w=self.watcher([spec]); w.poll(); self.assertNotIn('bad',w.state['sources'])
        self.assertEqual('source-unreadable',self.log()[0]['action'])
        Path(spec['path']).mkdir(); (Path(spec['path'])/'status.txt').write_text('history')
        w.poll(); self.assertIn('bad',w.state['sources']); self.assertEqual([],self.wakes())

    def test_partial_failure_keeps_other_source_moving(self):
        good=self.spec('chief'); bad=dict(id='bad',kind='jobs',path=str(self.root/'absent'))
        w=self.watcher([good,bad]); w.poll()
        (Path(good['path'])/'CHIEF-REPORT.md').write_text('block'); w.poll()
        self.assertEqual(1,len(self.wakes())); self.assertNotIn('bad',w.state['sources'])

    def test_poll_read_retry_accepts_finish_in_same_poll(self):
        spec = self.spec('jobs')
        finish = dict(kind='build-finish', path='job/status.txt', version=1)
        reader = Mock(side_effect=[[], OSError('transport dropped'), [finish]])
        w = self.watcher([spec], reader=reader)
        w.poll()
        self.now += 30
        with patch.object(lw.time, 'sleep') as sleep:
            w.poll()

        sleep.assert_called_once_with(2)
        self.assertEqual([call(spec)] * 3, reader.call_args_list)
        identity = lw.digest([spec['id'], finish])
        self.assertEqual([{identity: dict(finish, source=spec['id'])}],
                         [row['events'] for row in self.wakes()])
        self.assertEqual(self.now, w.state['schedule'][spec['id']])
        self.assertIn(identity, w.state['seen'])
        self.assertFalse(any(row['action'] == 'source-unreadable' for row in self.log()))

    def test_poll_read_retry_exhaustion_preserves_baseline_and_cadence(self):
        spec = dict(id='six', kind='relay', interval=30)
        old = dict(id=10, slug='chatgpt-codex-connector')
        new = dict(id=11, slug='chatgpt-codex-connector')
        reader = Mock(side_effect=[[old], OSError(), OSError(), OSError(), [old, new]])
        w = self.watcher([spec], reader=reader)
        w.poll()
        baseline = copy.deepcopy(w.state)
        state_file = self.state/'state.json'
        persisted = state_file.read_bytes()
        self.now += 30
        with patch.object(lw.time, 'sleep') as sleep:
            w.poll()

        self.assertEqual([call(2), call(3)], sleep.call_args_list)
        self.assertEqual([call(spec)] * 4, reader.call_args_list)
        self.assertEqual(baseline, w.state)
        self.assertEqual(persisted, state_file.read_bytes())
        self.assertEqual([dict(time=self.now, action='source-unreadable', source='six',
                               error='OSError', retry=True)], self.log()[1:])

        self.now += 1  # The failed poll did not move the 30-second schedule.
        w.poll()
        self.assertEqual([call(spec)] * 5, reader.call_args_list)
        self.assertEqual(11, w.state['sources']['six']['last_seen'])
        self.assertEqual(['11'], [event['path'] for row in self.wakes()
                                  for event in row['events'].values()])

    def test_poll_read_retry_does_not_stack_slow_failures(self):
        spec = self.spec('jobs')
        reader = Mock(side_effect=OSError())
        with patch.object(lw.time, 'monotonic', side_effect=[0, 45]), \
             patch.object(lw.time, 'sleep') as sleep:
            self.watcher([spec], reader=reader).poll()
        reader.assert_called_once_with(spec)
        sleep.assert_not_called()
        self.assertEqual('source-unreadable', self.log()[0]['action'])

    def test_poll_conveyor_and_active_miss_checker_keep_single_attempt(self):
        specs = [dict(id='conveyor', kind='conveyor'), dict(id='miss', kind='miss')]
        reader = Mock(side_effect=OSError())
        with patch.object(lw.time, 'sleep') as sleep:
            self.watcher(specs, reader=reader, shadow=False).poll()
        sleep.assert_not_called()
        self.assertCountEqual([call(specs[0]), call(dict(id='miss', kind='miss-run', now=self.now))],
                              reader.call_args_list)
        self.assertEqual(['conveyor', 'miss'], [row['source'] for row in self.log()])

    def test_malformed_record_does_not_seed(self):
        spec=self.spec('conveyor'); (Path(spec['path'])/'bad.json').write_text('{')
        w=self.watcher([spec]); w.poll(); self.assertNotIn(spec['id'],w.state['sources'])

    def test_conveyor_isolates_followup_read_failures(self):
        spec = self.spec('conveyor', 'conveyor')
        old = self.now - 1000
        feed = '/srv/archive/windmill-stack/pilot/brief-feed-operator/stage-canary'
        records = []
        partial_grade = dict(kind='grade-file', path=feed + '/GRADE.md', version=1)

        def reader(source):
            if source == spec:
                return records
            if source['path'].startswith(feed):
                self.assertEqual('pclinux-ts', source['host'])
                if source['path'] == feed + '/readable-grade' and source['kind'] == 'grade':
                    return [partial_grade]
                raise FileNotFoundError(source['path'])
            self.assertEqual('quiet', source['kind'])
            return old

        watcher = self.watcher([spec], reader=reader)
        watcher.poll()  # Seed before adding records so healthy events drive a wake.
        records.extend([
            dict(package_id='healthy-before', state='grade-complete', machine='handheld',
                 updated_at=old, work_dir='/fixture/build'),
            dict(package_id='feed-grade', state='grading', machine='pc',
                 updated_at=old, work_dir=feed, grade_folder=feed + '/missing-grade'),
            dict(package_id='feed-quiet', state='grading', machine='pc',
                 updated_at=old, work_dir=feed, grade_folder=feed + '/readable-grade',
                 work_orders={'grade': {'work_dir': feed + '/missing-work'}}),
            dict(package_id='healthy-after', state='building', machine='handheld',
                 updated_at=old, work_dir='/fixture/build'),
        ])
        expected = [dict(kind='grade-complete', path='healthy-before', version=old),
                    partial_grade,
                    dict(kind='conveyor-stall', path='healthy-after', version=old)]
        with self.subTest(entry_point='conveyor'):
            self.assertEqual(expected, watcher.conveyor(spec, records))
        with self.subTest(entry_point='poll'):
            first_log = len(self.log())
            for _ in range(3):
                watcher.poll()
            rows = self.log()[first_log:]
            self.assertNotIn('conveyor', watcher.fail_streaks)
            self.assertEqual([], safety_net.inspect(self.state, self.now))
            self.assertFalse(any(row['action'] == 'source-unreadable' for row in rows))
            skipped = [(row['package_id'], row['error']) for row in rows
                       if row['action'] == 'conveyor-record-skipped']
            self.assertEqual([('feed-grade', 'FileNotFoundError'),
                              ('feed-grade', 'FileNotFoundError'),
                              ('feed-quiet', 'FileNotFoundError')] * 3, skipped)
            self.assertEqual(1, len(self.wakes()))
            self.assertCountEqual([dict(event, source='conveyor') for event in expected],
                                  self.wakes()[0]['events'].values())

    def test_conveyor_packages_read_failure_remains_unreadable(self):
        spec = self.spec('conveyor', 'conveyor')
        reader = Mock(side_effect=FileNotFoundError(spec['path']))
        watcher = self.watcher([spec], reader=reader)
        for _ in range(3):
            watcher.poll()
        self.assertEqual([call(spec)] * 3, reader.call_args_list)
        self.assertEqual({'conveyor': 3}, watcher.fail_streaks)
        self.assertEqual({'conveyor': 3}, json.loads((self.state / 'fail-streaks.json').read_text()))
        self.assertNotIn('conveyor', watcher.state['sources'])
        self.assertEqual([dict(time=self.now, action='source-unreadable', source='conveyor',
                               error='FileNotFoundError', retry=True)] * 3, self.log())
        self.assertEqual(['source had repeated read failures in last hour: conveyor'],
                         safety_net.inspect(self.state, self.now))

    def test_poll_refreshes_heartbeat_before_source_finishes(self):
        spec = self.spec('conveyor', 'conveyor')
        entered = Event()
        release = Event()

        def reader(source):
            entered.set()
            if not release.wait(timeout=10):
                raise TimeoutError('test did not release the source reader')
            return []

        watcher = self.watcher([spec], reader=reader)
        heartbeat = self.state / 'heartbeat.json'
        lw.atomic(heartbeat, dict(time=self.now - 179, shadow=True, pending=0))
        start = self.now
        with ThreadPoolExecutor(max_workers=1) as pool:
            poll = pool.submit(watcher.poll)
            try:
                self.assertTrue(entered.wait(timeout=10))
                self.now += 120
                self.assertFalse(poll.done())
                self.assertEqual(dict(time=start, shadow=True, pending=0),
                                 json.loads(heartbeat.read_text()))
                self.assertFalse(any('heartbeat' in issue
                                     for issue in safety_net.inspect(self.state, self.now)))
            finally:
                release.set()
                poll.result(timeout=10)
        self.assertEqual(dict(time=self.now, shadow=True, pending=0),
                         json.loads(heartbeat.read_text()))
        self.assertEqual({}, watcher.fail_streaks)

    def test_burst_is_one_batch(self):
        spec=self.spec('jobs'); w=self.watcher([spec]); w.poll()
        for i in range(4):
            path=Path(spec['path'])/str(i); path.mkdir(); (path/'status.txt').write_text('OK')
        w.poll(); w.poll(); self.assertEqual(1,len(self.wakes())); self.assertEqual(4,len(self.wakes()[0]['events']))

    def test_conveyor_grade_transition_and_quiet_stall(self):
        records=[]
        def reader(spec):
            return copy.deepcopy(records) if spec['kind']=='conveyor' else self.now-1000
        w=self.watcher([dict(id='c',kind='conveyor')],reader=reader); w.poll()
        records.append(dict(package_id='p',state='grading',updated_at=self.now-1000,work_dir='/fixture',machine='handheld',work_orders={'grade': {'state':'finished-unverified','finished_at':1}}))
        w.poll(); self.assertEqual({'grade-complete','conveyor-stall'}, {e['kind'] for e in self.wakes()[0]['events'].values()})
        records[0]['updated_at']=self.now; w.poll(); self.assertEqual(1,len(self.wakes()))

    def test_conveyor_moving_job_is_not_stall(self):
        w=self.watcher(reader=lambda s:self.now)
        rec=dict(package_id='p',state='building',updated_at=self.now-1000,work_dir='/fixture',machine='pc')
        self.assertEqual([],w.conveyor({},[rec]))

    def test_dynamic_grade_folder(self):
        spec=self.spec('conveyor'); folder=self.root/'grades'; folder.mkdir()
        rec=dict(package_id='p',state='grading',updated_at=self.now,work_dir='/fixture',machine='handheld',grade_folder=str(folder))
        (Path(spec['path'])/'p.json').write_text(json.dumps(rec))
        reader=lambda s: lw.read_local({k:v for k,v in s.items() if k!='host'})
        w=self.watcher([spec],reader=reader); w.poll(); (folder/'P-GRADE.md').write_text('NOT ACCEPT'); w.poll()
        self.assertEqual(1,len(self.wakes()))

    def test_alert_and_six_app_tag(self):
        alert=self.root/'alert'
        spec=dict(id='alert',kind='alert',path=str(alert))
        comments=[]
        def reader(s):
            return comments if s['kind']=='relay' else lw.read_local(s)
        w=self.watcher([spec,dict(id='six',kind='relay')],reader=reader); w.poll()
        alert.write_text('fresh alert\n'); comments.extend([dict(id=1,slug='meta-muse-ai'),dict(id=2,slug='chatgpt-codex-connector')])
        w.poll(); w.poll()
        self.assertEqual({'doorbell-alert','six-relay'},{e['kind'] for e in self.wakes()[0]['events'].values()})

    def test_shadow_never_calls_action_or_outbox(self):
        w=self.watcher(mechanical=True)
        with patch.object(lw,'production_action',side_effect=AssertionError('must not fire')):
            w.poll(); w.accept('s',[]); w.accept('s',[dict(kind='build-finish',path='a',version=1)]); w.flush()
        self.assertFalse((self.state/'outbox').exists()); self.assertTrue((self.state/'heartbeat.json').exists())

    def test_active_ownership_gate(self):
        w=self.watcher(shadow=False)
        w.accept('s',[]); w.accept('s',[dict(kind='chief-report',path='a',version=1)]); w.flush()
        self.assertTrue(w.state['pending']); self.assertFalse((self.state/'outbox').exists())

    def test_outbox_restart_claim_and_ack(self):
        w=self.watcher(shadow=False,hooks_transferred=True)
        lw.atomic(self.state/'runtime-config.json',w.config)
        w.accept('s',[]); w.accept('s',[dict(kind='chief-report',path='a',version=1)]); w.flush()
        payload=dispatch.prepare(self.state); self.assertEqual(1,len(payload['events']))
        self.assertIsNone(dispatch.prepare(self.state))
        self.assertTrue(any('uncertain' in issue for issue in safety_net.inspect(self.state,self.now)))
        dispatch.acknowledge(self.state,payload['batch_ids']); self.assertIsNone(dispatch.prepare(self.state))
        self.watcher(shadow=False,hooks_transferred=True).poll()
        self.assertEqual(1,len(list((self.state/'outbox').glob('*.json'))))

    def test_dispatcher_shadow_refuses_claim(self):
        w=self.watcher(); w.save(); lw.atomic(self.state/'runtime-config.json',{'shadow':True})
        self.assertIsNone(dispatch.prepare(self.state)); self.assertFalse((self.state/'receipts').exists())

    def budget_fixture(self,used=61,pc_used=60):
        pools=[]
        for label,value,sample in [('hh',used,20),('pc',pc_used,10)]:
            root=self.root/label; root.mkdir()
            self.write_budget_sample(root/'rollout.jsonl', value, sample)
            pools.append(dict(kind='pool',path=str(root)))
        allowance=self.root/'allowance.json'
        allowance.write_text(json.dumps(dict(date='2026-11-16',day_start_used=49,global_daily_cap=12,points_sub_budget=12)))
        return self.watcher(shadow=False,restock_enabled=True,cutover=True,pools=pools,allowance=dict(kind='json',path=str(allowance)))

    def write_budget_sample(self, path, value, sample):
        timestamp = dt.datetime.fromtimestamp(sample, dt.timezone.utc).isoformat()
        path.write_text(json.dumps({'timestamp': timestamp,
                                    'payload': {'rate_limits': {'primary': {'used_percent': value}}}}) + '\n')
        os.utime(path, (sample, sample))

    def test_real_fixture_rollout_cap_refusal(self):
        w=self.budget_fixture(); calls=[]
        self.assertFalse(w.restock(lambda *a:calls.append(a))); self.assertEqual([],calls)
        self.assertEqual('daily-cap',next(r for r in self.log() if r['action']=='pool-reading')['decision'])

    def test_under_cap_cycle_and_fresh_read_each_trigger(self):
        w=self.budget_fixture(60); calls=[]
        self.assertTrue(w.restock(lambda *a:calls.append(a)))
        self.now+=61
        self.write_budget_sample(self.root/'hh'/'rollout.jsonl', 61, 30)
        self.assertFalse(w.restock(lambda *a:calls.append(a))); self.assertEqual(1,len(calls))

    def test_freshest_machine_wins(self):
        w=self.budget_fixture(60,61)
        self.write_budget_sample(self.root/'pc'/'rollout.jsonl', 61, 30)
        self.assertFalse(w.restock(lambda *a:self.fail('cap must refuse')))

    def test_unreadable_pool_refuses_not_stale_fallback(self):
        w=self.budget_fixture(60); (self.root/'pc'/'rollout.jsonl').write_text('broken')
        self.assertFalse(w.restock(lambda *a:self.fail('unreadable must refuse')))

    def test_grades_only_latches_and_reset(self):
        allow=dict(date='2026-11-16',day_start_used=70,global_daily_cap=20,points_sub_budget=20)
        ok,why,latched=lw.budget_allowed(dict(used_percent=80),allow,'cycle',self.now)
        self.assertFalse(ok); self.assertEqual('grades-only',why); self.assertTrue(latched)
        self.assertTrue(lw.budget_allowed(dict(used_percent=80),allow,'grade',self.now,latched)[0])
        reset=dt.datetime(2026,11,20,13,tzinfo=ZoneInfo('America/New_York')).timestamp()
        allow.update(date='2026-11-20',day_start_used=0)
        self.assertEqual((True,'allowed',False),lw.budget_allowed(dict(used_percent=1),allow,'cycle',reset,True))

    def test_stale_allowance_and_subbudget_drift(self):
        allow=dict(date='old',day_start_used=49,global_daily_cap=12,points_sub_budget=12)
        self.assertEqual('stale-allowance',lw.budget_allowed(dict(used_percent=50),allow,'cycle',self.now)[1])
        allow.update(date='2026-11-16',points_sub_budget=1)
        self.assertEqual('allowance-drift',lw.budget_allowed(dict(used_percent=50),allow,'cycle',self.now)[1])

    def test_live_restock_requires_cutover(self):
        w=self.watcher(shadow=False,restock_enabled=True)
        self.assertFalse(w.restock(lambda *a:self.fail('sweep still live')))

    def test_miss_shadow_readonly_and_missing_watermark(self):
        root=self.root/'jobs'; root.mkdir(); job=root/'job'; job.mkdir(); finish=job/'status.txt'; finish.write_text('OK'); os.utime(finish,(self.now-200,self.now-200))
        watermark=self.root/'watermark'; watermark.write_text(str(self.now-500)); ring=self.root/'ring.log'; ring.write_text('')
        spec=dict(kind='miss',watermark=str(watermark),now=self.now,roots=[str(root)],names=['status.txt'],log=str(ring),label='hh')
        self.assertEqual(1,len(lw.read_local(spec)['events'])); self.assertEqual(str(self.now-500),watermark.read_text())
        ring.write_text(f'{int(self.now-199)}.000 00:00:00 RING hh file {finish}\n')
        self.assertEqual([],lw.read_local(spec)['events'])
        watermark.unlink()
        with self.assertRaises(FileNotFoundError): lw.read_local(spec)
        self.assertFalse(watermark.exists())

    def test_miss_cadence_and_retry(self):
        calls=[]
        def reader(s):
            calls.append(s); return {'events':[],'cutoff':self.now-120}
        w=self.watcher([dict(id='m',kind='miss',interval=900)],reader=reader)
        w.poll(); self.now+=30; w.poll(); self.assertEqual(1,len(calls)); self.now+=900; w.poll(); self.assertEqual(2,len(calls))
        self.assertIn('since',calls[-1])

    def test_listener_observation_no_extra_ring_cycle(self):
        w=self.watcher([dict(id='l',kind='listener')],reader=lambda s:{'processed':{'ring':1}})
        w.poll(); self.assertEqual([],self.wakes())

    def test_remote_reader_program_is_stdlib_offline(self):
        spec=self.spec('jobs'); (Path(spec['path'])/'status.txt').write_text('OK'); spec['host']='handheld-ts'
        def execute(spec,program):
            output=io.StringIO()
            with contextlib.redirect_stdout(output): exec(program,{})
            return output.getvalue()
        with patch.object(lw,'ssh',side_effect=execute):
            self.assertEqual(1,len(lw.read_source(spec)))

    def test_relay_pagination_via_pc_readonly(self):
        pages='[{"id":1}]\n[{"id":2,"performed_via_github_app":{"slug":"chatgpt-codex-connector"}}]'
        with patch.object(lw,'command',return_value=pages) as cmd:
            self.assertEqual(2,len(lw.relay({})))
            self.assertIn('--paginate',cmd.call_args.args[0][1]); self.assertIn('pclinux-ts-ssh',cmd.call_args.args[0][0])

    def test_corrupt_state_does_not_reset(self):
        self.state.mkdir(); (self.state/'state.json').write_text('{')
        with self.assertRaises(ValueError): self.watcher()
        self.assertEqual('{',(self.state/'state.json').read_text())

    def test_safety_net_stale_heartbeat(self):
        w=self.watcher(); w.poll()
        self.assertFalse(any('heartbeat' in i for i in safety_net.inspect(self.state,self.now)))
        self.assertTrue(any('heartbeat stale' in i for i in safety_net.inspect(self.state,self.now+181)))

    def test_synthetic_hour_fixture(self):
        fixture=json.loads((Path(__file__).resolve().parents[1]/'fixtures/synthetic-hour.json').read_text())
        specs=[self.spec(kind, kind) for kind in ('jobs','chief','grade')]
        w=self.watcher(specs)
        w.poll()
        for step in fixture['steps']:
            self.now=NOW+step['offset']
            path=self.root/step['source']/Path(step['event']['path']).name
            path.write_text(step['event']['kind'])
            w.poll()
        actual=sorted(e['kind'] for row in self.wakes() for e in row['events'].values())
        self.assertEqual(sorted(fixture['expected_kinds']),actual)
        self.assertEqual('synthetic; not recorded sweep evidence',fixture['provenance'])

if __name__=='__main__': unittest.main()

class AdditionalContractTests(unittest.TestCase):
    def test_active_checker_uses_seeded_state_and_parses_misses(self):
        with tempfile.TemporaryDirectory() as tmp:
            watermark=Path(tmp)/'watermark'; watermark.write_text('100')
            spec=dict(kind='miss-run',watermark=str(watermark),checker='/fixture/checker.py',label='pc',roots=['/fixture/jobs'],names=['status.txt'],log='/fixture/ring.log',now=NOW)
            with patch.object(lw,'command',return_value='MISS pc job /fixture/jobs/job/status.txt\nCHECKED 1 MISSES 1\n') as run:
                self.assertEqual('doorbell-miss',lw.read_local(spec)[0]['kind'])
                self.assertIn('--state',run.call_args.args[0])
            watermark.unlink()
            with patch.object(lw,'command') as run:
                with self.assertRaises(FileNotFoundError): lw.read_local(spec)
                run.assert_not_called()

    def test_relay_backfilled_old_id_is_not_new(self):
        with tempfile.TemporaryDirectory() as tmp:
            values=[{'id':100,'slug':'chatgpt-codex-connector'}]
            w=lw.Watcher(tmp,{'sources':[{'id':'six','kind':'relay'}]},reader=lambda s:values,clock=lambda:NOW)
            w.poll(); values.append({'id':50,'slug':'chatgpt-codex-connector'}); w.poll()
            logs=[json.loads(line) for line in (Path(tmp)/'events.jsonl').read_text().splitlines()]
            self.assertFalse(any(r['action']=='would-wake' for r in logs))

    def test_cycle_transport_is_existing_outbound_api(self):
        with patch.object(lw,'command',return_value='') as command:
            lw.production_action('cycle',{'source':'lane-watcher','epoch':NOW})
            argv=command.call_args.args[0]
            self.assertEqual('ssh',argv[0]); self.assertEqual('thinkcentre-ts',argv[-2])
            self.assertIn('api_ctl.py cycle',argv[-1]); self.assertNotIn('start ',argv[-1])
