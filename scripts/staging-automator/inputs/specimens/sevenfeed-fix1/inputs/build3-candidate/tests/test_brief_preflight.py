import ast
import base64
import hashlib
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import conveyor
import lane_ctl
import ops
import brief_preflight


class ClaimsTests(unittest.TestCase):
    def test_assembled_driver_sends_self_contained_lane_baseline_program(self):
        source = Path(conveyor.__file__).absolute().parent
        deployer = source / 'deploy_conveyor.py'
        functions = [node for node in ast.parse(deployer.read_text()).body
                     if isinstance(node, ast.FunctionDef) and node.name == 'assemble_driver']
        assembler = {}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(deployer), 'exec'), assembler)
        uploaded = {}
        exec(compile(assembler['assemble_driver'](source), 'uploaded.py', 'exec'), uploaded)

        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / 'suite').mkdir()
            (work / 'checks.py').write_text('from policy import LIMIT\n')
            policy = work / 'suite/policy.py'
            policy.write_text('LIMIT = 1\n')
            pin = hashlib.sha256(policy.read_bytes()).hexdigest()
            cfg = {'op': 'preflight-baseline', 'machine': 'pc', 'work_dir': str(work),
                   'cwd': 'suite', 'dependencies': [{'path': str(policy), 'sha256': pin}],
                   'screen_claims': {'frozen_tests': ['checks.py'], 'behavior_changes': [
                       {'id': 'change', 'code_paths': ['suite/policy.py'], 'affected_tests': []}]}}

            def invoke_lane(program, machine):
                self.assertEqual(machine, 'pc')
                result = subprocess.run([sys.executable, '-I', '-S', '-B', '-'], input=program,
                                        cwd=work, text=True, capture_output=True, timeout=10)
                self.assertEqual(result.returncode, 0, result.stderr)
                return dict(json.loads(result.stdout), transport={'route': 'fixture'})

            uploaded['run_program'] = invoke_lane
            paths = sorted(work.rglob('*'))
            reply, cause = uploaded['acquire_preflight_baseline'](cfg, cfg['dependencies'])
            self.assertIsNone(cause)
            self.assertEqual(reply['tree_sha256'], lane_ctl.tree_hash(work / 'suite'))
            self.assertEqual(reply['dependency_sha256'], [pin])
            self.assertEqual(reply['screen_hits'][0]['test'], 'checks.py')
            self.assertEqual(sorted(work.rglob('*')), paths)

    def test_lane_baseline_is_read_only_and_reports_missing_dependency_and_unsafe_screen(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            (work / 'suite').mkdir()
            (work / 'fake-home').mkdir()
            cfg = {'op': 'preflight-baseline', 'machine': 'handheld', 'work_dir': str(work),
                   'cwd': 'suite', 'dependencies': [{'path': 'suite/missing.py', 'sha256': '0' * 64}],
                   'screen_claims': {'frozen_tests': ['../outside.py'], 'behavior_changes': [
                       {'id': 'change', 'code_paths': ['suite/policy.py'], 'affected_tests': []}]}}
            paths = sorted(work.rglob('*'))
            with patch.object(Path, 'home', return_value=work / 'fake-home'):
                absent = lane_ctl.main(cfg)
                outside = lane_ctl.main(dict(cfg, dependencies=[]))
            self.assertEqual(absent['cause'], 'scratch setup: registered dependency 1 missing or not a file')
            self.assertEqual(outside['cause'], 'scratch setup: baseline path outside work folder')
            self.assertEqual(sorted(work.rglob('*')), paths)

    def test_lane_conflict_screen_reports_unreadable_frozen_file(self):
        with tempfile.TemporaryDirectory() as temp:
            work = Path(temp)
            suite = work / 'suite'
            suite.mkdir()
            frozen = work / 'checks.py'
            frozen.touch()
            cfg = {'work_dir': str(work), 'cwd': 'suite', 'dependencies': [],
                   'screen_claims': {'frozen_tests': ['checks.py'], 'behavior_changes': [
                       {'id': 'change', 'code_paths': ['suite/policy.py'], 'affected_tests': []}]}}
            with patch.object(Path, 'read_text', side_effect=PermissionError('filesystem detail')):
                reply = lane_ctl.preflight_baseline(cfg)
            self.assertEqual(reply, {'ok': False, 'outcome': 'unavailable',
                                     'cause': 'scratch setup: PermissionError'})

    def test_lane_baseline_reports_suite_traversal_error(self):
        with tempfile.TemporaryDirectory() as temp:
            suite = Path(temp) / 'suite'
            suite.mkdir()
            cfg = {'work_dir': temp, 'cwd': 'suite', 'dependencies': [],
                   'screen_claims': {'frozen_tests': [], 'behavior_changes': []}}

            def denied(root, *, onerror):
                self.assertEqual(root, suite.resolve())
                onerror(PermissionError('cannot traverse a suite directory'))

            with patch.object(lane_ctl.os, 'walk', side_effect=denied):
                reply = lane_ctl.preflight_baseline(cfg)
            self.assertEqual(reply, {'ok': False, 'outcome': 'unavailable',
                                     'cause': 'scratch setup: PermissionError'})

    def test_production_runner_reports_clean_and_single_failure_exactly(self):
        with tempfile.TemporaryDirectory(dir='/tmp', prefix='conveyor-runner-regression-') as td:
            root = Path(td); suite = root/'source/conveyor'; tests = suite/'tests'; tests.mkdir(parents=True)
            fixture = tests/'test_fixture.py'
            fixture.write_text('import unittest\nclass Fixture(unittest.TestCase):\n def test_clean(self): self.assertTrue(True)\n')
            cfg = {'command':['python3','-m','unittest','discover','-s','tests'],
                   'work_dir':td,'cwd':'source/conveyor','timeout_s':10,'gates':[]}
            clean = lane_ctl.preflight_suite(cfg)
            self.assertTrue(clean['ok'], clean)
            self.assertEqual((clean['tests_run'],clean['passed'],clean['failed'],clean['errors'],clean['skipped']),(1,1,0,0,0))
            fixture.write_text('import unittest\nclass Fixture(unittest.TestCase):\n def test_broken(self): self.fail("intentional")\n')
            failed = lane_ctl.preflight_suite(cfg)
            self.assertTrue(failed['ok'], failed)
            self.assertEqual((failed['tests_run'],failed['passed'],failed['failed'],failed['errors'],failed['skipped']),(1,0,1,0,0))
            self.assertEqual(failed['returncode'],1)
            self.assertEqual([x['test'] for x in failed['failures']],['test_fixture.Fixture.test_broken'])

    def test_production_runner_failure_and_skip_counts_exactly(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as td:
            tests = Path(td)/'source/conveyor/tests'; tests.mkdir(parents=True)
            (tests/'test_fixture.py').write_text(
                'import unittest\nclass Fixture(unittest.TestCase):\n'
                ' def test_pass(self): self.assertTrue(True)\n'
                ' def test_fail(self): self.fail("intentional")\n'
                ' @unittest.skip("intentional skip")\n'
                ' def test_skip(self): pass\n')
            result = lane_ctl.preflight_suite({'command':['python3','-m','unittest','discover','-s','tests'],
                'work_dir':td,'cwd':'source/conveyor','timeout_s':10,'gates':[]})
            self.assertTrue(result['ok'], result)
            self.assertEqual(tuple(result[k] for k in ('tests_run','passed','failed','errors','skipped')),
                             (3,1,1,0,1))
            self.assertEqual(result['returncode'], 1)

    def test_production_runner_ok_with_skip_counts_exactly(self):
        with tempfile.TemporaryDirectory(dir='/tmp') as td:
            tests = Path(td)/'source/conveyor/tests'; tests.mkdir(parents=True)
            (tests/'test_fixture.py').write_text(
                'import unittest\nclass Fixture(unittest.TestCase):\n'
                ' def test_pass(self): self.assertTrue(True)\n'
                ' @unittest.skip("intentional skip")\n'
                ' def test_skip(self): pass\n')
            result = lane_ctl.preflight_suite({'command':['python3','-m','unittest','discover','-s','tests'],
                'work_dir':td,'cwd':'source/conveyor','timeout_s':10,'gates':[]})
            self.assertTrue(result['ok'], result)
            self.assertEqual(tuple(result[k] for k in ('tests_run','passed','failed','errors','skipped')),
                             (2,1,0,0,1))
            self.assertEqual(result['returncode'], 0)

    def test_format_missing_malformed_and_no_claims_are_distinct(self):
        with self.assertRaisesRegex(brief_preflight.ClaimsError, 'prose baseline'):
            brief_preflight.parse_claims('## Baseline in prose')
        with self.assertRaisesRegex(brief_preflight.ClaimsError, 'invalid canonical JSON'):
            brief_preflight.parse_claims(brief_preflight.HEADING + '\n```json\n{bad}\n```')
        self.assertIsNone(brief_preflight.parse_claims('# ordinary brief'))

    def test_suite_comparison_all_dimensions_and_failure_details(self):
        claim = dict(tests_run=1, passed=0, failed=1, errors=0, skipped=0,
                     failures=[{'test': 'T.test_x', 'kind': 'failure', 'reason_contains': 'needle'}])
        actual = dict(claim, failures=[{'test': 'T.test_x', 'kind': 'failure', 'reason': 'needle here'}])
        self.assertEqual(brief_preflight.compare_suite(claim, actual), [])
        for field in ('tests_run', 'passed', 'failed', 'errors', 'skipped'):
            changed = dict(actual); changed[field] += 1
            self.assertTrue(brief_preflight.compare_suite(claim, changed), field)
        for failure in ([], [{'test': 'T.other', 'kind': 'failure', 'reason': 'x'}],
                        [{'test': 'T.test_x', 'kind': 'error', 'reason': 'needle'}],
                        [{'test': 'T.test_x', 'kind': 'failure', 'reason': 'wrong'}]):
            self.assertTrue(brief_preflight.compare_suite(claim, dict(actual, failures=failure)))

    def test_frozen_screen_both_ways(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); (root/'test_frozen.py').write_text('import target\ntarget.changed()\n')
            (root/'target.py').write_text('def changed(): pass\n')
            base = {'frozen_tests':['test_frozen.py'], 'behavior_changes':[{'id':'x','code_paths':['target.py'],
                'affected_tests':['test_frozen.py'],'reconciliations':{}}]}
            self.assertEqual(len(brief_preflight.screen_conflicts(base, root)), 2)
            fixed = json.loads(json.dumps(base)); fixed['behavior_changes'][0]['reconciliations']={'test_frozen.py':'explicit reconciliation'}
            self.assertEqual(brief_preflight.screen_conflicts(fixed, root), [])
            unrelated = {'frozen_tests':['test_frozen.py'], 'behavior_changes':[{'code_paths':['unrelated.py'],
                'affected_tests':[], 'reconciliations':{}}]}
            self.assertEqual(brief_preflight.screen_conflicts(unrelated, root), [])

    def test_gate_literal_component_and_unverifiable(self):
        with tempfile.TemporaryDirectory() as td:
            path = Path(td)/'g.py'
            path.write_text("VALUE = 4\ndef components():\n    return {'ok': 12, 'deployed': ['a', 'b', 'c']}\n")
            self.assertEqual(lane_ctl.gate_value(path, 'VALUE'), 4)
            self.assertEqual(lane_ctl.gate_value(path, 'components'), {'ok':12,'deployed':['a','b','c']})
            path.write_text('VALUE = read()\n')
            with self.assertRaises(ValueError): lane_ctl.gate_value(path, 'VALUE')
            with self.assertRaises(ValueError): lane_ctl.gate_value(path, 'missing')

    def test_command_allowlist_and_scratch_hash_immutability(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td); suite = root/'source/conveyor'; (suite/'tests').mkdir(parents=True)
            (suite/'tests/test_one.py').write_text('import unittest\nclass T(unittest.TestCase):\n def test_one(self): self.assertTrue(True)\n')
            before = lane_ctl.tree_hash(suite)
            denied = lane_ctl.preflight_suite({'command':['sh','-c','touch marker'],'work_dir':td,'cwd':'source/conveyor','timeout_s':3})
            self.assertEqual(denied['outcome'], 'unverifiable')
            run = lane_ctl.preflight_suite({'command':['python3','-m','unittest','discover','-s','tests'],
                'work_dir':td,'cwd':'source/conveyor','timeout_s':10,'gates':[]})
            self.assertTrue(run['ok'], run)
            self.assertEqual(run['tests_run'], 1)
            self.assertEqual(run['tree_sha256_before'], run['tree_sha256_after'])
            self.assertEqual(lane_ctl.tree_hash(suite), before)


class DriveFixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir='/tmp'); self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name); (self.root/'packages').mkdir()
        self.work = self.root/'work'; tree = self.work/'source/conveyor'; tree.mkdir(parents=True)
        (tree/'tests').mkdir()
        (tree/'tests/test_x.py').write_text('')
        self.brief = self.work/'brief.md'
        self.claim = {'suite':{'cwd':'source/conveyor','command':['python3','-m','unittest','discover','-s','tests'],
            'tests_run':1,'passed':1,'failed':0,'errors':0,'skipped':0,'failures':[]},'gates':[],
            'frozen_tests':[],'behavior_changes':[]}
        self.write_brief()
        self.record = {'package_id':'preflight','state':'queued','driver':'windmill','machine':'handheld',
            'sandbox':'workspace-write','model':'gpt-6.2-sol','effort':'medium','timeout_s':30,'grade_follows':False,
            'seat_pool':[1,2],'work_dir':str(self.work),'work_orders':{'build':{'brief_path':str(self.brief),
            'brief_sha256':hashlib.sha256(self.brief.read_bytes()).hexdigest(),'dependencies':[],'result_paths':['RESULTS.md']}}}
        self.rootctx = patch.object(conveyor,'ROOT',self.root); self.rootctx.start(); self.addCleanup(self.rootctx.stop)
        self.route = patch.dict(conveyor.ROUTE_ENABLED, {'handheld':True}); self.route.start(); self.addCleanup(self.route.stop)
        self.calls=[]
        def remote(cfg):
            self.calls.append(cfg)
            if cfg['op'] == 'preflight-brief':
                return getattr(self, 'acquire_brief', lane_ctl.main)(cfg)
            if cfg['op'] == 'preflight-baseline':
                return getattr(self, 'observe_baseline', lane_ctl.main)(self.lane_cfg(cfg))
            if cfg['op']=='preflight-suite':
                if getattr(self, 'use_real_preflight', False):
                    return lane_ctl.preflight_suite(self.lane_cfg(cfg))
                return self.actual
            if cfg['op']=='probe': return {'ok':True,'unit_state':'active','tmux_alive':True,
                'files':{'result.txt':{'exists':False},'status.txt':{'exists':False}},
                'stage_result':{'exists':False},'deliverables':{},'rollout':{}}
            return {'ok':True,'attempt_id':cfg.get('attempt_id'),'seat':cfg['seat'],'job_id':'j','lane_key':'k','launched_at':1,'checks':[]}
        self.actual={'ok':True,'outcome':'ran','tests_run':1,'passed':1,'failed':0,'errors':0,'skipped':0,
            'failures':[],'gates':[],'tree_sha256_before':lane_ctl.tree_hash(self.work/'source/conveyor'),
            'tree_sha256_after':lane_ctl.tree_hash(self.work/'source/conveyor')}
        self.net=patch.object(conveyor,'remote',side_effect=remote); self.net.start(); self.addCleanup(self.net.stop)

    def lane_cfg(self, cfg):
        return dict(cfg, work_dir=str(self.lane_work)) if hasattr(self, 'lane_work') else cfg

    def write_brief(self):
        self.brief.write_text(brief_preflight.HEADING+'\n```json\n'+json.dumps(self.claim)+'\n```\n')

    def run_drive(self):
        before=conveyor.work_order_pin(self.record)
        conveyor.drive(self.record,set())
        self.assertEqual(conveyor.work_order_pin(self.record),before)

    def _stage_capacity_suite(self, capacity):
        tree=self.work/'source/conveyor'
        (tree/'gates.py').write_text('CAPACITY = %d\n' % capacity)
        (tree/'tests/test_fixture.py').write_text('import unittest\nclass Fixture(unittest.TestCase):\n def test_clean(self): self.assertTrue(True)\n')
        self.claim['suite'].update(tests_run=1,passed=1,failed=0,errors=0,skipped=0,failures=[])
        self.claim['gates']=[{'name':'capacity','expected':1,'code_ref':{
            'path':'source/conveyor/gates.py','symbol':'CAPACITY'}}]
        self.write_brief()
        self.record['work_orders']['build']['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
        self.use_real_preflight=True

    def _unblock_and_reload(self):
        path = self.root/'packages/preflight.json'
        persisted = json.loads(path.read_text())
        self.assertEqual(persisted['state'], 'blocked')
        self.assertFalse(persisted['work_orders']['build'].get('preflight_complete'))
        before = conveyor.work_order_pin(persisted)
        ops.operate('unblock', 'preflight', 'retry preflight after park', self.root)
        self.record = json.loads(path.read_text())
        self.assertEqual(self.record['state'], 'queued')
        self.assertEqual(conveyor.work_order_pin(self.record), before)
        self.assertFalse(self.record['work_orders']['build'].get('preflight_complete'))
        self.calls.clear()

    def _assert_retry_parked(self, suite_calls):
        self.assertEqual(self.record['state'], 'blocked')
        self.assertTrue(self.record['needs_five'])
        self.assertFalse(self.record['work_orders']['build'].get('intent'))
        self.assertFalse(self.record['work_orders']['build'].get('attempts'))
        self.assertEqual(sum(c['op']=='preflight-suite' for c in self.calls), suite_calls)
        self.assertEqual(sum(c['op']=='launch' for c in self.calls), 0)

    def _assert_corrected_retry_launches(self):
        original_remote = conveyor.remote
        def checked_remote(cfg):
            if cfg['op'] == 'launch':
                self.assertEqual(self.record['work_orders']['build']['preflight']['outcome'], 'pass')
                self.assertGreater(sum(c['op']=='preflight-suite' for c in self.calls), 0)
            return original_remote(cfg)
        with patch.object(conveyor, 'remote', side_effect=checked_remote):
            self.run_drive()
        self.assertGreater(sum(c['op']=='preflight-suite' for c in self.calls), 0)
        self.assertEqual(sum(c['op']=='launch' for c in self.calls), 1)
        self.assertEqual(self.record['state'], 'building')
        self.assertEqual(self.record['work_orders']['build']['preflight']['outcome'], 'pass')

    def test_missing_brief_unblock_reload_retries_until_restored(self):
        self._stage_capacity_suite(1)
        brief_bytes = self.brief.read_bytes(); self.brief.unlink()
        self.run_drive(); self._assert_retry_parked(0)
        self._unblock_and_reload()
        self.run_drive(); self._assert_retry_parked(0)
        self._unblock_and_reload()
        self.brief.write_bytes(brief_bytes)
        self._assert_corrected_retry_launches()

    def test_gate_mismatch_unblock_reload_retries_until_corrected(self):
        self._stage_capacity_suite(2)
        self.run_drive(); self._assert_retry_parked(1)
        self.assertIn('gates.capacity', self.record['blocked_reason'])
        self._unblock_and_reload()
        self.run_drive(); self._assert_retry_parked(1)
        self._unblock_and_reload()
        (self.work/'source/conveyor/gates.py').write_text('CAPACITY = 1\n')
        self._assert_corrected_retry_launches()

    def test_runner_failure_unblock_reload_retries_until_recovered(self):
        self._stage_capacity_suite(1)
        with patch.object(lane_ctl.subprocess, 'run', side_effect=OSError('runner unavailable')):
            self.run_drive(); self._assert_retry_parked(1)
            self.assertIn('preflight-unavailable:', self.record['blocked_reason'])
            self._unblock_and_reload()
            self.run_drive(); self._assert_retry_parked(1)
        self._unblock_and_reload()
        self._assert_corrected_retry_launches()

    def test_matching_claim_launches_and_stores_evidence(self):
        self.run_drive(); w=self.record['work_orders']['build']
        self.assertTrue(any(c['op']=='launch' for c in self.calls))
        self.assertTrue(any(e['event']=='launch-intent' for e in self.record['events']))
        self.assertEqual(w['preflight']['outcome'],'pass')

    def test_each_count_and_failure_mismatch_parks_before_launch(self):
        cases=[]
        for key in ('tests_run','passed','failed','errors','skipped'):
            c=json.loads(json.dumps(self.claim)); c['suite'][key]+=1; cases.append((key,c))
        for name, failures, actual_failures in [
            ('missing-claimed',[{'test':'T.x','kind':'failure'}],[]),
            ('unclaimed',[],[{'test':'T.x','kind':'failure','reason':'bad'}]),
            ('wrong-kind',[{'test':'T.x','kind':'failure'}],[{'test':'T.x','kind':'error','reason':'bad'}]),
            ('wrong-reason',[{'test':'T.x','kind':'failure','reason_contains':'needle'}],[{'test':'T.x','kind':'failure','reason':'other'}])]:
            c=json.loads(json.dumps(self.claim)); c['suite']['failures']=failures; cases.append((name,c,actual_failures))
        for case in cases:
            name,claim,*actual=case
            with self.subTest(name=name):
                self.claim=claim; self.write_brief()
                self.record['work_orders']['build']['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
                if actual: self.actual['failures']=actual[0]
                self.run_drive(); w=self.record['work_orders']['build']
                self.assertEqual(self.record['state'],'blocked'); self.assertIn('brief-defective:',self.record['blocked_reason'])
                self.assertIn('expected=',self.record['blocked_reason']); self.assertFalse(any(c['op']=='launch' for c in self.calls))
                self.assertNotIn('intent',w); self.assertFalse(w.get('attempts'))

    def test_existing_job_or_intent_skips_preflight(self):
        w=self.record['work_orders']['build']; w['job']={'job_id':'existing','seat':1,'launched_at':1}
        with patch.object(conveyor, 'observe', return_value='running'):
            self.run_drive()
        self.assertFalse(any(c['op']=='preflight-suite' for c in self.calls))
        self.calls.clear(); w.pop('job'); w['intent']={'seat':1,'op':'launch'}
        self.run_drive()
        self.assertFalse(any(c['op']=='preflight-suite' for c in self.calls))

    def test_second_cycle_uses_cached_pass(self):
        self.run_drive()
        w = self.record['work_orders']['build']
        first_pass = w['preflight_cache']['evidence']
        self.assertEqual(first_pass['outcome'], 'pass')
        self.calls.clear()
        # Simulate a restart after completed launch state with the same work order.
        w.pop('job',None); w.pop('intent',None); w['attempts']=[]
        self.record['state']='queued'; self.run_drive()
        self.assertEqual([c['op'] for c in self.calls], ['preflight-brief', 'preflight-baseline', 'launch'])
        self.assertEqual(w['preflight'], first_pass)

    def test_symlink_added_to_suite_parks_before_cached_pass_reuse(self):
        self.run_drive()
        w = self.record['work_orders']['build']
        cache = w['preflight_cache']
        self.assertEqual(cache['outcome'], 'pass')
        w.pop('job')
        w.pop('intent', None)
        w['attempts'] = []
        self.record['state'] = 'queued'
        queued = json.dumps(self.record)
        suite = self.work / 'source/conveyor'
        link = suite / 'added-link'
        for target in ('tests/test_x.py', 'tests', 'missing'):
            with self.subTest(target=target):
                self.record = json.loads(queued)
                w = self.record['work_orders']['build']
                self.calls.clear()
                link.symlink_to(target)
                try:
                    self.assertEqual(lane_ctl.tree_hash(suite), cache['evidence']['tree_sha256'])
                    self.run_drive()
                    self._assert_retry_parked(0)
                    self.assertEqual(w['preflight'], {'outcome': 'unavailable',
                        'cause': 'scratch setup: unsupported entry in suite source'})
                    self.assertEqual(w['preflight_cache'], cache)
                finally:
                    link.unlink()

    def stage_lane_only_suite(self):
        self._stage_capacity_suite(1)
        self.record['machine'] = 'pc'
        w = self.record['work_orders']['build']
        w['work_dir'] = str(self.root / 'assigned-path')
        self.lane_work = self.root / 'lane-files'
        self.work.rename(self.lane_work)
        self.acquire_brief = lambda cfg: lane_ctl.main(dict(cfg, work_dir=str(self.lane_work),
                                                           brief_path=self.brief.name))
        return w, self.lane_work / 'source/conveyor'

    def test_lane_only_suite_records_lane_hash_and_checks_registered_pins(self):
        w, suite = self.stage_lane_only_suite()
        code = suite / 'gates.py'
        w['dependencies'] = [{'path': 'source/conveyor/gates.py',
                              'sha256': hashlib.sha256(code.read_bytes()).hexdigest()}]
        self.assertFalse(Path(w['work_dir']).exists())
        self.run_drive()
        ops_sent = [c['op'] for c in self.calls]
        self.assertEqual(ops_sent, ['preflight-brief', 'preflight-baseline', 'preflight-suite', 'launch'])
        for cfg in self.calls:
            self.assertEqual(cfg['machine'], 'pc')
        self.assertEqual(self.calls[1]['work_dir'], w['work_dir'])
        self.assertEqual(self.calls[1]['dependencies'], w['dependencies'])
        self.assertEqual(w['preflight']['outcome'], 'pass')
        self.assertEqual(w['preflight']['tree_sha256'], lane_ctl.tree_hash(suite))
        self.assertEqual(w['preflight_cache']['evidence'], w['preflight'])

    def test_matching_controller_pin_cannot_cover_lane_pin_mismatch(self):
        w, suite = self.stage_lane_only_suite()
        controller = Path(w['work_dir']) / 'source/conveyor'
        controller.mkdir(parents=True)
        code = controller / 'gates.py'
        code.write_text('CAPACITY = 2\n')
        w['dependencies'] = [{'path': 'source/conveyor/gates.py',
                              'sha256': hashlib.sha256(code.read_bytes()).hexdigest()}]
        self.assertNotEqual(code.read_bytes(), (suite / 'gates.py').read_bytes())
        self.run_drive()
        self._assert_retry_parked(0)
        self.assertIn('registered dependency 1 hash mismatch', w['preflight']['cause'])

    def test_missing_lane_suite_blocks_even_when_controller_has_suite(self):
        w, suite = self.stage_lane_only_suite()
        controller = Path(w['work_dir']) / 'source/conveyor'
        controller.parent.mkdir(parents=True)
        suite.rename(controller)
        self.run_drive()
        self._assert_retry_parked(0)
        self.assertIn('staged suite subtree unavailable', w['preflight']['cause'])

    def test_missing_frozen_test_parks_when_screen_needs_it(self):
        test = 'checks/test_policy.py'
        code = 'source/conveyor/policy.py'
        (self.work / code).write_text('CAPACITY = 1\n')
        self.claim['frozen_tests'] = [test]
        self.claim['behavior_changes'] = [{'id': 'change', 'code_paths': [code], 'affected_tests': []}]
        self.write_brief()
        w = self.record['work_orders']['build']
        w['brief_sha256'] = hashlib.sha256(self.brief.read_bytes()).hexdigest()
        w['dependencies'] = [{'path': code, 'sha256': hashlib.sha256((self.work / code).read_bytes()).hexdigest()}]
        digest = lane_ctl.tree_hash(self.work / self.claim['suite']['cwd'])
        self.actual.update(tree_sha256_before=digest, tree_sha256_after=digest)

        self.run_drive()

        self._assert_retry_parked(0)
        self.assertEqual(w['preflight'], {'outcome': 'unavailable',
            'cause': f'scratch setup: frozen test {test!r} unavailable: FileNotFoundError'})

    def test_lane_screen_uses_work_root_and_invalidates_completed_pass(self):
        w, suite = self.stage_lane_only_suite()
        test = 'checks/test_policy.py'
        code = 'source/conveyor/gates.py'
        self.claim['frozen_tests'] = [test]
        self.claim['behavior_changes'] = [{'id': 'change', 'code_paths': [code], 'affected_tests': []}]
        raw = brief_preflight.HEADING + '\n```json\n' + json.dumps(self.claim) + '\n```\n'
        (self.lane_work / self.brief.name).write_text(raw)
        w['brief_sha256'] = hashlib.sha256(raw.encode()).hexdigest()
        controller = Path(w['work_dir'])
        (controller / test).parent.mkdir(parents=True)
        (controller / test).write_text('# no references\n')
        (self.lane_work / test).parent.mkdir()
        (self.lane_work / test).write_text('# no references\n')
        self.run_drive()
        self.assertEqual(w['preflight']['outcome'], 'pass')
        tree_sha = w['preflight']['tree_sha256']

        w.pop('job')
        w['attempts'] = []
        self.record['state'] = 'queued'
        self.calls.clear()
        (self.lane_work / test).write_text('from gates import CAPACITY\n')
        self.run_drive()
        self._assert_retry_parked(1)
        self.assertFalse(w.get('preflight_complete'))
        self.assertEqual(w['preflight']['tree_sha256'], tree_sha)
        self.assertEqual(tree_sha, lane_ctl.tree_hash(suite))
        self.assertEqual(w['preflight']['screen_hits'][0]['test'], test)
        self.assertIn('frozen_tests', self.record['blocked_reason'])

    def test_completed_legacy_cache_is_remeasured(self):
        w = self.record['work_orders']['build']
        old_key_data = {'brief': w['brief_sha256'], 'dependencies': [],
                        'tree': self.actual['tree_sha256_before']}
        old_key = hashlib.sha256(json.dumps(old_key_data, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
        w['preflight'] = {'outcome': 'pass', 'tree_sha256': old_key_data['tree'], 'screen_hits': []}
        w['preflight_cache'] = {'cache_key': old_key, 'outcome': 'pass', 'evidence': w['preflight']}
        w['preflight_complete'] = True
        self.run_drive()
        self.assertIn('preflight-suite', [c['op'] for c in self.calls])
        self.assertNotEqual(w['preflight_cache']['cache_key'], old_key)

    def test_scratch_result_requires_both_lane_observation_hashes(self):
        w = self.record['work_orders']['build']
        for before, after in [('0' * 64, '0' * 64), (self.actual['tree_sha256_before'], '0' * 64),
                              (None, None)]:
            with self.subTest(before=before, after=after):
                self.record['state'] = 'queued'
                self.calls.clear()
                self.actual.update(tree_sha256_before=before, tree_sha256_after=after)
                self.run_drive()
                self._assert_retry_parked(1)
                self.assertIn('staged tree changed', w['preflight']['cause'])
                self.assertNotIn('preflight_cache', w)

    def test_invalid_lane_observation_and_transport_park(self):
        w = self.record['work_orders']['build']
        for reply, cause in [(None, 'invalid lane baseline response'),
                             ({'ok': True, 'tree_sha256': 'invalid'}, 'invalid lane baseline response'),
                             ({'ok': True, 'tree_sha256': '0' * 64, 'screen_hits': [],
                               'dependency_sha256': ['0' * 64]},
                              'lane dependency observations do not match registered pins'),
                             (OSError('transport detail'), 'runner transport or crash: OSError')]:
            with self.subTest(cause=cause):
                def observe(cfg):
                    if isinstance(reply, Exception):
                        raise reply
                    return reply

                self.record['state'] = 'queued'
                self.calls.clear()
                self.observe_baseline = observe
                self.run_drive()
                self._assert_retry_parked(0)
                self.assertEqual(w['preflight'], {'outcome': 'unavailable', 'cause': cause})

    def test_gate_mismatch_unverifiable_and_screen_hits_park(self):
        tree=self.work/'source/conveyor'; (tree/'policy.py').write_text('LIMIT = 4\n')
        frozen = 'source/conveyor/tests/test_frozen.py'
        (self.work / frozen).write_text('import policy\n')
        cases=[('gate mismatch', {'name':'limit','expected':5,'code_ref':{'path':'source/conveyor/policy.py','symbol':'LIMIT'}}, 4, []),
               ('gate match', {'name':'limit','expected':4,'code_ref':{'path':'source/conveyor/policy.py','symbol':'LIMIT'}}, 4, []),
               ('gate unverifiable', {'name':'missing','expected':4,'code_ref':{'path':'source/conveyor/policy.py','symbol':'NOPE'}}, {'unverifiable':'missing'}, []),
               ('screen', None, None, [{'change':'change-1','test':frozen,'reason':'frozen affected test lacks reconciliation'}])]
        for name, gate, value, hits in cases:
            with self.subTest(name=name):
                self.calls.clear(); self.record['state']='queued'; w=self.record['work_orders']['build']
                for key in ('preflight','preflight_cache','preflight_complete','intent','job','attempts'): w.pop(key,None)
                self.claim['gates']=[gate] if gate else []
                self.claim['frozen_tests']=[frozen] if hits else []
                self.claim['behavior_changes']=[{'id':'change-1','code_paths':['source/conveyor/policy.py'],
                    'affected_tests':[frozen],'reconciliations':{}}] if hits else []
                self.write_brief(); w['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
                self.actual['gates']=[{'name':gate['name'],'expected':gate['expected'],'actual':value}] if gate else []
                before=lane_ctl.tree_hash(tree); self.actual['tree_sha256_before']=before; self.actual['tree_sha256_after']=before
                self.run_drive()
                self.assertEqual(self.record['state'],'blocked' if (name!='gate match') else 'building')
                if name=='gate match': self.assertEqual(w['preflight']['outcome'],'pass')
                else: self.assertIn('brief-defective:',self.record['blocked_reason'])
                self.assertFalse(any(c['op']=='launch' for c in self.calls) if name!='gate match' else False)

    def test_no_claims_not_verified_and_malformed_claims_park(self):
        self.brief.write_text('# ordinary brief\n'); w=self.record['work_orders']['build']
        w['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
        self.run_drive(); self.assertEqual(w['preflight']['outcome'],'not-verified')
        self.assertTrue(any(c['op']=='launch' for c in self.calls))
        self.calls.clear(); self.record['state']='queued'; w.pop('job',None); w.pop('intent',None)
        for key in ('preflight','preflight_complete','preflight_cache'): w.pop(key,None)
        self.brief.write_text(brief_preflight.HEADING+'\n```json\n{broken}\n```\n'); w['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
        self.run_drive(); self.assertEqual(w['preflight']['category'],'baseline-claims-malformed')
        self.assertEqual(self.record['state'],'blocked')

    def test_lane_only_brief_reaches_original_preflight_result(self):
        w = self.record['work_orders']['build']
        brief_bytes = b'# ordinary lane brief\r\n'
        self.brief.unlink()
        self.assertFalse(self.brief.is_file())
        w['brief_path'] = self.brief.name
        w['work_dir'] = str(self.root / 'separate-order-work-dir')
        w['brief_sha256'] = hashlib.sha256(brief_bytes).hexdigest()

        def acquire(cfg):
            self.assertEqual(cfg, {
                'op': 'preflight-brief', 'machine': self.record['machine'],
                'work_dir': str(self.work), 'brief_path': self.brief.name,
            })
            return {'ok': True, 'brief_b64': base64.b64encode(brief_bytes).decode('ascii'),
                    'transport': {'route': 'fixture'}}

        self.acquire_brief = acquire
        self.run_drive()
        self.assertEqual(w['preflight'], {
            'outcome': 'not-verified', 'limit': 'brief has no baseline claims',
        })
        self.assertTrue(w['preflight_complete'])
        self.assertEqual(self.record['state'], 'building')
        self.assertEqual([c['op'] for c in self.calls[:2]], ['preflight-brief', 'launch'])
        self.assertFalse(self.brief.exists())

    def test_lane_missing_beats_a_readable_controller_copy(self):
        self.assertTrue(self.brief.is_file())
        self.acquire_brief = lambda cfg: {'ok': False, 'reason': 'lane brief missing or unreadable'}
        self.run_drive()
        self.assert_brief_acquisition_blocked('lane brief missing or unreadable')

    def assert_brief_acquisition_blocked(self, cause):
        w = self.record['work_orders']['build']
        self._assert_retry_parked(0)
        self.assertFalse(w.get('preflight_complete'))
        self.assertEqual([c['op'] for c in self.calls], ['preflight-brief'])
        self.assertEqual(w['preflight'], {'outcome': 'unavailable', 'cause': cause})
        self.assertEqual(self.record['blocked_reason'], 'preflight-unavailable: ' + cause)
        self.assertEqual(self.record['events'][-1]['evidence']['preflight'], w['preflight'])

    def test_brief_transport_exception_blocks_without_raw_exception_text(self):
        def acquire(cfg):
            raise OSError('synthetic transport detail')
        self.acquire_brief = acquire
        self.run_drive()
        self.assert_brief_acquisition_blocked('runner transport or crash: OSError')

    def test_brief_transport_malformed_reply_blocks(self):
        for reply in (None, {}, {'ok': True}, {'ok': True, 'brief_b64': '!'},
                      {'ok': 'true', 'brief_b64': 'YQ=='}, {'ok': False}):
            with self.subTest(reply=reply):
                self.record['state'] = 'queued'
                self.calls.clear()
                self.acquire_brief = lambda cfg: reply
                self.run_drive()
                cause = self.record['work_orders']['build']['preflight']['cause']
                self.assertTrue(cause.startswith('runner transport or crash: '), cause)
                self.assert_brief_acquisition_blocked(cause)

    def test_lane_bytes_hash_mismatch_preserves_original_evidence(self):
        w = self.record['work_orders']['build']
        raw = self.brief.read_bytes() + b'\r\n'
        self.acquire_brief = lambda cfg: {'ok': True, 'brief_b64': base64.b64encode(raw).decode('ascii')}
        expected = w['brief_sha256']
        actual = hashlib.sha256(raw).hexdigest()
        self.run_drive()
        self._assert_retry_parked(0)
        self.assertFalse(w.get('preflight_complete'))
        self.assertEqual([c['op'] for c in self.calls], ['preflight-brief'])
        evidence = {'expected': expected, 'actual': actual}
        self.assertEqual(w['preflight'], {
            'outcome': 'brief-defective', 'claims_hash': actual, 'mismatches': [evidence],
        })
        self.assertEqual(self.record['blocked_reason'],
                         f'brief-defective: brief.sha256 expected={expected} actual={actual}')
        self.assertEqual(self.record['events'][-1]['evidence']['preflight'], evidence)

    def test_lane_brief_op_resolves_paths_and_does_not_create_launch_state(self):
        raw = b'raw transport fixture\r\n\xff'
        self.brief.write_bytes(raw)
        controller_home = self.root / 'lane-home'
        controller_home.mkdir()
        original = sorted(self.root.rglob('*'))
        cfg = {'op': 'preflight-brief', 'machine': 'handheld', 'work_dir': str(self.work)}
        with patch.object(Path, 'home', return_value=controller_home):
            for path in (self.brief.name, str(self.brief)):
                with self.subTest(path=path):
                    reply = lane_ctl.main(dict(cfg, brief_path=path))
                    self.assertIs(reply['ok'], True)
                    self.assertEqual(base64.b64decode(reply['brief_b64'], validate=True), raw)
            for path in ('absent.md', '.'):
                with self.subTest(path=path):
                    self.assertEqual(lane_ctl.main(dict(cfg, brief_path=path)),
                                     {'ok': False, 'reason': 'lane brief missing or unreadable'})
        self.assertEqual(sorted(self.root.rglob('*')), original)
        self.assertEqual(self.brief.read_bytes(), raw)

    def test_missing_controller_brief_parks_without_intent_or_launch(self):
        w=self.record['work_orders']['build']; w['brief_path']=str(self.root/'absent-brief.md')
        self.run_drive()
        self.assertEqual(self.record['state'],'blocked')
        self.assertTrue(self.record['blocked_reason'].startswith('preflight-unavailable:'))
        self.assertEqual(w['preflight']['outcome'],'unavailable')
        self.assertFalse(w.get('intent')); self.assertFalse(w.get('attempts'))
        self.assertFalse(any(c['op']=='launch' for c in self.calls))

    def test_component_gate_shape_and_unallowlisted_command_both_ways(self):
        tree=self.work/'source/conveyor'; (tree/'components.py').write_text("def baseline():\n return {'ok': 12, 'deployed': ['a', 'b', 'c']}\n")
        gate={'name':'baseline','code_ref':{'path':'source/conveyor/components.py','symbol':'baseline'},
              'expected':{'ok':12,'deployed':['a','b','c']}}
        for name, expected, actual_value, should_pass in [
                ('components',gate['expected'],gate['expected'],True),
                ('combined',15,gate['expected'],False)]:
            with self.subTest(shape=name):
                self.calls.clear(); self.record['state']='queued'; w=self.record['work_orders']['build']
                for key in ('preflight','preflight_complete','preflight_cache','job','intent','attempts'): w.pop(key,None)
                self.claim['gates']=[dict(gate,expected=expected)]; self.write_brief()
                w['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
                self.actual['gates']=[{'name':'baseline','expected':expected,'actual':actual_value}]
                treehash=lane_ctl.tree_hash(tree); self.actual['tree_sha256_before']=treehash; self.actual['tree_sha256_after']=treehash
                self.run_drive()
                self.assertEqual(self.record['state']=='building',should_pass)
                self.assertFalse(any(c['op']=='launch' for c in self.calls) if not should_pass else False)
        self.calls.clear(); self.record['state']='queued'; w=self.record['work_orders']['build']
        for key in ('preflight','preflight_complete','preflight_cache','job','intent','attempts'): w.pop(key,None)
        self.claim['gates']=[]; self.claim['suite']['command']=['python3','-c','raise SystemExit(9)']; self.write_brief()
        w['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
        self.actual={'ok':False,'outcome':'unverifiable','cause':'unallowlisted command'}
        self.run_drive()
        self.assertIn('brief-defective:',self.record['blocked_reason'])
        self.assertFalse(any(c['op']=='launch' for c in self.calls))

    def test_runner_unavailable_parks_without_launch(self):
        for cause in ('suite timeout','runner crash: RuntimeError'):
            with self.subTest(cause=cause):
                self.calls.clear(); self.record['state']='queued'; w=self.record['work_orders']['build']
                for key in ('preflight','preflight_complete','preflight_cache','job','intent','attempts'): w.pop(key,None)
                self.actual={'ok':False,'outcome':'unavailable','cause':cause}
                self.run_drive()
                self.assertEqual(self.record['state'],'blocked')
                self.assertIn('preflight-unavailable:',self.record['blocked_reason'])
                self.assertFalse(any(c['op']=='launch' for c in self.calls))

    def test_runner_timeout_and_crash_are_unavailable(self):
        for side_effect in (subprocess.TimeoutExpired('python3', 1), OSError('crash')):
            with self.subTest(error=type(side_effect).__name__):
                with patch.object(lane_ctl.subprocess, 'run', side_effect=side_effect):
                    result=lane_ctl.preflight_suite({'command':['python3','-m','unittest','discover','-s','tests'],
                        'work_dir':str(self.work),'cwd':'source/conveyor','timeout_s':1,'gates':[]})
                self.assertFalse(result['ok']); self.assertEqual(result['outcome'],'unavailable')

    def test_canonical_code_ref_matching_parse_runner_and_drive_launch(self):
        self._stage_capacity_suite(1)
        self.assertEqual(brief_preflight.parse_claims(self.brief.read_text())['gates'][0], {
            'name':'capacity','expected':1,'code_ref':{'path':'source/conveyor/gates.py','symbol':'CAPACITY'}})
        direct=lane_ctl.preflight_suite({'command':['python3','-m','unittest','discover','-s','tests'],
            'work_dir':str(self.work),'cwd':'source/conveyor','timeout_s':10,'gates':self.claim['gates']})
        self.assertTrue(direct['ok'],direct)
        self.assertEqual((direct['tests_run'],direct['passed']),(1,1))
        self.assertEqual(direct['gates'],[{'name':'capacity','expected':1,'actual':1}])
        self.run_drive()
        w=self.record['work_orders']['build']
        self.assertEqual(w['preflight']['outcome'],'pass')
        self.assertTrue(any(c['op']=='launch' for c in self.calls))
        self.assertTrue(any(e['event']=='launch-intent' for e in self.record['events']))

    def test_canonical_code_ref_mismatches_both_directions_park_before_launch(self):
        cases=[('claim differs',1,2,1),('staged value differs',2,1,2)]
        for name,capacity,claim_expected,actual in cases:
            with self.subTest(name=name):
                self.calls.clear(); self.record['state']='queued'
                w=self.record['work_orders']['build']
                for key in ('preflight','preflight_cache','preflight_complete','intent','job','attempts'):
                    w.pop(key,None)
                self._stage_capacity_suite(capacity)
                self.claim['gates'][0]['expected']=claim_expected
                self.write_brief(); w['brief_sha256']=hashlib.sha256(self.brief.read_bytes()).hexdigest()
                direct=lane_ctl.preflight_suite({'command':['python3','-m','unittest','discover','-s','tests'],
                    'work_dir':str(self.work),'cwd':'source/conveyor','timeout_s':10,'gates':self.claim['gates']})
                self.assertTrue(direct['ok'],direct)
                self.assertEqual(direct['gates'][0]['actual'],actual)
                self.run_drive()
                self.assertEqual(self.record['state'],'blocked')
                self.assertIn('gates.capacity',self.record['blocked_reason'])
                self.assertIn('expected='+str(claim_expected),self.record['blocked_reason'])
                self.assertIn('actual='+str(actual),self.record['blocked_reason'])
                self.assertFalse(any(c['op']=='launch' for c in self.calls))
                self.assertNotIn('intent',w); self.assertFalse(w.get('attempts'))


if __name__ == '__main__': unittest.main()
