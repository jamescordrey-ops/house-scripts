import datetime as dt
import json
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zoneinfo import ZoneInfo

import grade_dispatcher as gd
import grade_host as host
import lane_watcher as lw

try:
    from fix_router import QUALIFYING, decide
except ModuleNotFoundError as error:
    if error.name != 'fix_router':
        raise
    # The unchanged watcher has no routing decision. Exercise that baseline
    # outcome when this file is copied in for the decision regression check.
    def decide(verdict, follow_on, consumed):
        return {'action': 'none', 'reason': 'baseline'}

    QUALIFYING = {'blocking', 'money', 'secrets', 'wrong-account', 'data-loss',
                  'unapproved-commits', 'blocks-next-step'}


PROOF = """NOT ACCEPT
2 FAIL — The pinned cross-machine test passed on candidate and held with grade-brief-missing on baseline. Candidate staged, verified, took its snapshot, selected a seat, launched and probed on pclinux-ts, and recorded PC seat 4. Build brief §2.1 also covers a staging folder with a nonempty brief and specifies a pin only for the load-test example. I reran the candidate fixture with the complete grading folder and omitted only the pin. Both hosts were probed and stage targeted pclinux-ts, where grade_host.py line 197 tried to open the absent builder stream. The row held with stage-FileNotFoundError and recorded zero attempts. Fix now before landing. Verify that the unpinned complete folder dispatches with the stream available only on the builder, then rerun the pinned and absent-staging checks.
"""
MARK = 'FINDING check=2 class=blocking\n'


class DecisionTests(unittest.TestCase):
    parent = {'package': 'parent', 'route': 'seat', 'auto_fix': {'enabled': True}}

    def test_accept_has_no_action(self):
        self.assertEqual('none', decide('ACCEPT\n0 PASS\n', self.parent, {})['action'])

    def test_proof_case_needs_the_grader_mark(self):
        decision = decide(PROOF + MARK, self.parent, {})
        self.assertEqual('open', decision['action'])
        self.assertEqual(([2], ['blocking']), (decision['checks'], decision['classes']))
        self.assertEqual('park', decide(PROOF, self.parent, {})['action'])

    def test_each_qualifying_class(self):
        for kind in sorted(QUALIFYING):
            with self.subTest(kind=kind):
                self.assertEqual('open', decide(PROOF + f'FINDING check=2 class={kind}\n',
                                                self.parent, {})['action'])

    def test_invalid_and_ordinary_findings_park(self):
        for verdict in (None, '', ' NOT ACCEPT\n' + MARK, 'NOT ACCEPT \n' + MARK,
                        'NOT ACCEPT\v' + MARK, PROOF + 'FINDING check=2 class=ordinary\n',
                        PROOF + MARK + 'FINDING check=02 class=ordinary\n',
                        PROOF + MARK + 'FINDING check=3 class=unknown\n',
                        PROOF + MARK + 'FINDING check=3 class=Money\n'):
            with self.subTest(verdict=verdict):
                self.assertEqual('park', decide(verdict, self.parent, {})['action'])

    def test_route_opt_in_and_lineage_guards(self):
        for parent in ({}, {'route': 'seat'}, dict(self.parent, auto_fix={'enabled': False}),
                       dict(self.parent, auto_fix={'enabled': 1}),
                       dict(self.parent, auto_fix={'enabled': True, 'round': 1}),
                       dict(self.parent, route='conveyor'), dict(self.parent, route='six'),
                       dict(self.parent, route='seven')):
            with self.subTest(parent=parent):
                self.assertEqual('park', decide(PROOF + MARK, parent, {})['action'])
        self.assertEqual('already-consumed',
                         decide(PROOF + MARK, self.parent, {'parent': {}})['reason'])


AUTOMATOR = '''
import hashlib
import json
from pathlib import Path
import sys

spec = json.loads(Path(sys.argv[1]).read_text())
scratch = Path(sys.argv[1]).parent
target = Path(sys.argv[3])
assert sys.argv[2] == '--output'
assert not target.exists()
target.mkdir()
def copy(source, dest):
    payload = source.read_bytes()
    assert hashlib.sha256(payload).hexdigest() == spec['inventory'][dest]
    output = target / dest
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(payload)

for entry in spec['inputs']:
    source = scratch / entry['path']
    dest = entry['dest']
    if entry['kind'] == 'tree':
        for name in spec['inventory']:
            if name.startswith(dest + '/'):
                copy(source / name.removeprefix(dest + '/'), name)
    else:
        copy(source, dest)
for entry, dest in ((spec['brief'], 'build-brief.md'), (spec['follow_on'], 'follow-on.json')):
    payload = (scratch / entry['path']).read_bytes()
    assert hashlib.sha256(payload).hexdigest() == entry['sha256']
    (target / dest).write_bytes(payload)
(target / 'status.txt').write_text('RUNNING\\n')
(target / 'BASELINE.sha256').write_text(''.join(
    f"{hashlib.sha256((target / name).read_bytes()).hexdigest()}  {name}\\n"
    for name in spec['manifest_order']))
(target.parent / 'spec-capture.json').write_text(json.dumps(spec))
print(f"Verified {len(spec['inventory']) + 4} files at {target}")
'''


class RouterTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.packages = self.root / 'packages'
        self.packages.mkdir()
        self.grades = self.root / 'grades'
        self.grades.mkdir()
        self.board = self.root / 'NOW.md'
        self.board.write_text('# Now\n')
        self.automator = self.root / 'automator.py'
        self.automator.write_text(AUTOMATOR)
        self.jobs = self.root / 'codex-jobs-seat7'
        self.jobs.mkdir()
        self.source = dict(id='pclinux-ts/seat7', path=str(self.jobs), host='pclinux-ts',
                           kind='jobs', grade_builder_seat=7)
        self.conveyor = []
        self.pool = 62
        self.time = dt.datetime(2026, 11, 18, 16, tzinfo=ZoneInfo('America/New_York')).timestamp()
        self.allowance = dict(date='2026-11-18', day_start_used=60, global_daily_cap=30,
                              points_sub_budget=30)
        self.config = dict(shadow=False, cutover=True, hooks_transferred=True,
                           sources=[self.source, {'id': 'conveyor', 'kind': 'conveyor'}],
                           pools=[{'kind': 'pool', 'host': 'pclinux-ts', 'mtime': 2},
                                  {'kind': 'pool', 'host': 'handheld-ts', 'mtime': 1}],
                           allowance={'kind': 'allowance'},
                           grade_dispatch=dict(enabled=True, home=str(self.root), seats=[2, 3, 7],
                                               staging_root=str(self.grades), now_path=str(self.board)),
                           fix_route=dict(enabled=True, packages_root=str(self.packages),
                                          automator=str(self.automator), builder_model='gpt-6.2-sol',
                                          builder_effort='medium', build_timeout=3600))
        self.calls = []
        self.commands = []
        self.free = True
        self.command_status = 0
        self.unit_state = 'inactive'
        self.before_stage = None
        self.state_dir = self.root / 'state'
        production = patch.object(lw, 'production_action')
        production.start()
        self.addCleanup(production.stop)
        self.watcher = self.start_watcher()
        self.parent = self.prepare_parent('parent')

    def reader(self, source):
        kind = source['kind']
        if kind == 'jobs':
            return lw.read_local(source)
        if kind == 'conveyor':
            return self.conveyor
        if kind == 'pool':
            return {'used_percent': self.pool, 'mtime': source['mtime']}
        if kind == 'allowance':
            return self.allowance
        raise AssertionError(source)

    def start_watcher(self):
        with (patch.object(gd.shutil, 'which', return_value='/bin/bwrap'),
              patch.object(gd.subprocess, 'run', return_value=subprocess.CompletedProcess([], 0))):
            watcher = lw.Watcher(self.state_dir, self.config, reader=self.reader, clock=lambda: self.time)
        watcher.grade_dispatch.remote = self.remote
        return watcher

    def remote(self, source, program):
        self.assertEqual(self.source, source)
        helper, _, response = program.rpartition('\nprint(')
        namespace = {'__name__': 'stub_host'}
        exec(helper, namespace)
        namespace.update(free_seat=lambda value: {'seat': next(iter(value['seats']), None)
                                                  if self.free else None},
                         user_command=self.user_command)

        def dispatch(name, args):
            self.calls.append((name, args))
            if name == 'fix_stage' and self.before_stage:
                self.before_stage(args)
            return namespace['respond_fix' if name.startswith('fix_') else 'respond'](name, args)

        return eval(response.strip()[:-1], namespace, {'respond': dispatch, 'respond_fix': dispatch})

    def user_command(self, *argv):
        self.commands.append(argv)
        return subprocess.CompletedProcess(argv, self.command_status, stdout=self.unit_state + '\n')

    def prepare_parent(self, name):
        package = self.packages / name
        (package / 'candidate' / 'test').mkdir(parents=True)
        (package / 'candidate' / 'test' / 'module.py').write_text('test = 1\n')
        (package / 'candidate' / 'file.txt').write_bytes(b'raw\x00bytes')
        (package / 'candidate' / '__pycache__').mkdir()
        (package / 'candidate' / '__pycache__' / 'module.pyc').write_bytes(b'ignore')
        (package / 'candidate' / 'loose.pyc').write_bytes(b'ignore')
        (package / 'build-brief.md').write_text('# Parent build\n')
        grade = self.grades / (name + '-grade')
        grade.mkdir()
        (grade / 'grade-brief.md').write_text('# Parent grade\n')
        follow = dict(package=name, route='seat', builder_seat=2, grade_model='gpt-6.2-astra',
                      grade_effort='medium', grade_staging_dir=str(grade),
                      grade_brief_path=str(grade / 'grade-brief.md'), landing_instruction='Five lands.',
                      auto_fix={'enabled': True})
        (package / 'follow-on.json').write_text(json.dumps(follow))
        return package

    def finish(self, package='parent', verdict=PROOF + MARK):
        self.watcher.poll()
        job = self.jobs / ('20261118-160000-' + str(1000 + len(list(self.jobs.iterdir()))))
        job.mkdir()
        grade = self.grades / (package + '-grade')
        (job / 'stage-dir.txt').write_text(str(grade / ('.codex-rc-' + job.name)))
        (job / 'tmux-session.txt').write_text('codex-rc-' + job.name)
        if verdict is not None:
            candidate = self.packages / package / 'candidate'
            if candidate.is_dir() and not (grade / host.PIN).exists():
                def ignore(directory, names):
                    return [name for name in names if name == '__pycache__' or '.bak' in name
                            or name.startswith('.codex-rc-') or name.endswith('.pyc')
                            or (name in {'build-brief.md', 'grade-brief.md', 'package.json'}
                                and (Path(directory) / name).is_file())]

                shutil.copytree(candidate, grade / 'candidate', ignore=ignore)
                (grade / host.PIN).write_bytes(host.manifest(grade))
            (grade / 'GRADE-VERDICT.md').write_text(verdict)
        (job / 'status.txt').write_text('STATUS OK job=test\n')
        self.watcher.poll()

    def wakes(self, kind):
        return [event for file in self.watcher.directory.glob('outbox/*.json')
                for event in json.loads(file.read_text())['events'].values() if event['kind'] == kind]

    def assert_parked(self, reason):
        self.assertEqual([reason], [event['reason'] for event in self.wakes('fix-route-parked')])
        self.assertEqual(1, len(self.wakes('grade-finish')))
        self.assertFalse(self.wakes('fix-round-opened'))

    def launch_commands(self):
        return [command for command in self.commands if command[0] == 'systemd-run']

    def prepare_route_less_proof(self):
        package = 'grade-dispatch-cross-machine-1'
        path = self.prepare_parent(package) / 'follow-on.json'
        follow_on = json.loads(path.read_text())
        del follow_on['route']
        path.write_text(json.dumps(follow_on))
        return package

    def test_route_less_marked_proof_opens_once(self):
        package = self.prepare_route_less_proof()
        self.finish(package, PROOF + MARK)
        self.watcher = self.start_watcher()
        self.watcher.poll()
        self.assertEqual(['fix_context', 'fix_stage', 'fix_launch'],
                         [name for name, _ in self.calls if name.startswith('fix_')])
        self.assertEqual(1, len(self.launch_commands()))
        self.assertEqual([package], [event['package'] for event in self.wakes('fix-round-opened')])
        self.assertEqual(1, len(self.wakes('grade-finish')))

    def test_route_less_unmarked_proof_parks(self):
        package = self.prepare_route_less_proof()
        self.finish(package, PROOF)
        self.assertEqual(['fix_context'], [name for name, _ in self.calls if name.startswith('fix_')])
        self.assertFalse(self.launch_commands())
        self.assertFalse(self.wakes('fix-round-opened'))
        self.assertEqual(1, len(self.wakes('grade-finish')))

    def test_explicit_non_seat_routes_park_marked_proof(self):
        path = self.parent / 'follow-on.json'
        follow_on = json.loads(path.read_text())
        for route in ('conveyor', 'six', 'seven', None):
            with self.subTest(route=route):
                follow_on['route'] = route
                path.write_text(json.dumps(follow_on))
                self.finish(verdict=PROOF + MARK)
                self.assertEqual('not-seat-route', decide(PROOF + MARK, follow_on, {})['reason'])
                self.assertFalse(self.launch_commands())
                self.assertFalse(self.wakes('fix-round-opened'))
        self.assertEqual(['fix_context'] * 4, [name for name, _ in self.calls if name.startswith('fix_')])
        self.assertEqual(4, len(self.wakes('grade-finish')))

    def test_open_inventory_claim_launch_and_repoll(self):
        def check_claim(args):
            row = json.loads((self.state_dir / 'state.json').read_text())['fix_dispatch']['parent']
            self.assertEqual(('staging', 3), (row['phase'], row['seat']))
            self.assertFalse(Path(args['fix_dir']).exists())

        self.before_stage = check_claim
        self.finish()
        self.watcher = self.start_watcher()
        self.watcher.poll()
        self.assertEqual(['fix_context', 'fix_stage', 'fix_launch'],
                         [name for name, _ in self.calls if name.startswith('fix_')])
        spec = json.loads((self.packages / 'spec-capture.json').read_text())
        fix = self.packages / 'parent-fix1'
        grade = self.grades / 'parent-fix1-grade'
        evidence = {
            'inputs/EVIDENCE-AUTO-FIX-GRADE-VERDICT.md': (self.grades / 'parent-grade' / 'GRADE-VERDICT.md'),
            'inputs/EVIDENCE-PARENT-BUILD-BRIEF.md': self.parent / 'build-brief.md',
            'inputs/EVIDENCE-PARENT-GRADE-BRIEF.md': self.grades / 'parent-grade' / 'grade-brief.md',
            'inputs/EVIDENCE-PARENT-FOLLOW-ON.json': self.parent / 'follow-on.json',
        }
        expected = dict(evidence, **{'baseline/file.txt': self.parent / 'candidate' / 'file.txt',
                                     'baseline/test/module.py': self.parent / 'candidate/test/module.py'})
        self.assertEqual({name: host.sha(file.read_bytes()) for name, file in expected.items()},
                         spec['inventory'])
        graded = self.grades / 'parent-grade' / 'candidate'
        self.assertEqual([{'kind': 'tree', 'path': str(graded), 'dest': 'baseline'},
                          *({'kind': 'evidence', 'path': Path(name).name, 'dest': name} for name in evidence)],
                         spec['inputs'])
        self.assertEqual(sorted(expected) + ['follow-on.json', 'status.txt'], spec['manifest_order'])
        self.assertEqual(str(fix / 'build-brief.md'), spec['brief_path'])
        for name, file in expected.items():
            self.assertEqual(file.read_bytes(), (fix / name).read_bytes())
        follow = json.loads((fix / 'follow-on.json').read_text())
        self.assertEqual({'lineage': 'parent', 'round': 1}, follow['auto_fix'])
        self.assertEqual((3, 7, [2, 3]), (follow['builder_seat'], follow['grade_seat'],
                                          follow['grade_excluded_seats']))
        self.assertEqual(('gpt-6.2-astra', 'medium'), (follow['grade_model'], follow['grade_effort']))
        self.assertIn('Five verifies', follow['landing_instruction'])
        self.assertEqual(str(grade / 'grade-brief.md'), follow['grade_brief_path'])
        self.assertIn('FINDING check=<n> class=<class>', (grade / 'grade-brief.md').read_text())
        grade_inputs = set(evidence) | {'baseline', 'candidate', 'build-brief.md',
                                       'changes.patch', 'RESULTS.md', 'BASELINE.sha256',
                                       'follow-on.json'}
        self.assertEqual({name: name for name in grade_inputs}, follow['grade_inputs'])
        command, = self.launch_commands()
        claim = self.watcher.state['fix_dispatch']['parent']
        self.assertRegex(claim['unit'], r'^lane-fix-[a-f0-9]{32}$')
        self.assertIn('--unit=' + claim['unit'], command)
        self.assertIn('--setenv=CODEX_JOBROOT=' + str(self.root / 'codex-jobs-seat3'), command)
        self.assertEqual(('--brief', str(fix / 'build-brief.md'), '--dir', str(fix),
                          '--model', 'gpt-6.2-sol', '--effort', 'medium', '--timeout', '3600'),
                         command[-10:])
        receipt = self.grades / '.fix-attempts' / (claim['unit'] + '.json')
        self.assertEqual('submitted', json.loads(receipt.read_text())['status'])
        self.assertEqual(1, len(self.wakes('fix-round-opened')))
        self.assertEqual(1, len(self.wakes('grade-finish')))

    def test_generated_grade_inputs_include_baseline_pin(self):
        self.finish()
        raw = (self.packages / 'parent-fix1' / 'follow-on.json').read_text()
        inputs = gd.parse_spec(raw, 3, self.grades)['inputs']
        self.assertEqual('BASELINE.sha256', inputs.get('BASELINE.sha256'))

    def test_generated_grade_inputs_include_both_follow_ons(self):
        self.finish()
        fix = self.packages / 'parent-fix1'
        parent_evidence = 'inputs/EVIDENCE-PARENT-FOLLOW-ON.json'
        follow = json.loads((fix / 'follow-on.json').read_text())
        names = ('follow-on.json', parent_evidence)
        self.assertEqual({name: name for name in names},
                         {name: follow['grade_inputs'].get(name) for name in names})
        self.assertEqual((self.parent / 'follow-on.json').read_bytes(),
                         (fix / parent_evidence).read_bytes())

    def test_generated_fix_grade_stages_pinned_baseline(self):
        self.finish()
        fix = self.packages / 'parent-fix1'
        (fix / 'candidate').mkdir()
        (fix / 'candidate' / 'file.txt').write_text('fixed\n')
        (fix / 'changes.patch').write_text('fixture patch\n')
        (fix / 'RESULTS.md').write_text('fixture result\n')
        spec = gd.parse_spec((fix / 'follow-on.json').read_text(), 3, self.grades)
        staged = host.stage(dict(spec, stream=str(fix), staging_root=str(self.grades)))
        grade = Path(spec['staging'])
        self.assertEqual(staged['pin'], host.verify(grade, staged['pin']))
        pin = grade / 'BASELINE.sha256'
        self.assertTrue(pin.is_file(), 'the fix grade is missing BASELINE.sha256')
        self.assertEqual((fix / pin.name).read_bytes(), pin.read_bytes())
        baseline_rows = {}
        for row in pin.read_text().splitlines():
            digest, name = row.split('  ', 1)
            if name.startswith('baseline/'):
                baseline_rows[name] = digest
        self.assertEqual({'baseline/file.txt', 'baseline/test/module.py'}, set(baseline_rows))
        self.assertEqual({path.relative_to(grade).as_posix(): host.sha(path.read_bytes())
                          for path in host.children(grade / 'baseline')}, baseline_rows)

    def test_generated_fix_grade_stages_both_landing_instructions(self):
        self.finish()
        fix = self.packages / 'parent-fix1'
        (fix / 'candidate').mkdir()
        (fix / 'candidate' / 'file.txt').write_text('fixed\n')
        (fix / 'changes.patch').write_text('fixture patch\n')
        raw = (fix / 'follow-on.json').read_text()
        parent_landing = json.loads((self.parent / 'follow-on.json').read_text())['landing_instruction']
        fix_landing = json.loads(raw)['landing_instruction']
        self.assertNotEqual(parent_landing, fix_landing)
        parent_heading = '## Landing instructions for Five\n\n'
        routing_heading = '## Fix round routing instruction\n\n'
        (fix / 'RESULTS.md').write_bytes((
            f'# Results\n\n{parent_heading}{parent_landing}\n\n{routing_heading}{fix_landing}\n'
        ).encode())

        spec = gd.parse_spec(raw, 3, self.grades)
        staged = host.stage(dict(spec, stream=str(fix), staging_root=str(self.grades)))
        grade = Path(spec['staging'])
        self.assertEqual(staged['pin'], host.verify(grade, staged['pin']))
        parent_pin = grade / 'inputs/EVIDENCE-PARENT-FOLLOW-ON.json'
        fix_pin = grade / 'follow-on.json'
        self.assertEqual([], [path.relative_to(grade).as_posix() for path in (parent_pin, fix_pin)
                              if not path.is_file()])
        packet = (grade / 'RESULTS.md').read_bytes().decode()
        parent_section, _, routing_section = packet.split(parent_heading, 1)[1].partition(
            '\n\n' + routing_heading)
        self.assertEqual(json.loads(parent_pin.read_bytes())['landing_instruction'], parent_section)
        self.assertEqual(json.loads(fix_pin.read_bytes())['landing_instruction'],
                         routing_section.removesuffix('\n'))

    def test_fix_stage_tree_inventory_matches_gate_walk(self):
        candidate = self.parent / 'candidate'
        for name in ('build-brief.md', 'test/grade-brief.md', 'test/package.json',
                     'test/file.bak.old', 'archive.bak/ignored.txt', '__pycache__/ignored.txt',
                     'test/.pyc', '.codex-rc-fixture/ignored.txt'):
            ignored = candidate / name
            ignored.parent.mkdir(parents=True, exist_ok=True)
            ignored.write_text('ignored\n')
        kept = candidate / 'package.json' / 'kept.txt'
        kept.parent.mkdir()
        kept.write_text('kept\n')
        self.finish()
        spec = json.loads((self.packages / 'spec-capture.json').read_text())
        baseline_inputs = [item for item in spec['inputs']
                           if item['dest'] == 'baseline' or item['dest'].startswith('baseline/')]
        expected = {f'baseline/{name}': host.sha((candidate / name).read_bytes())
                    for name in ('file.txt', 'test/module.py', 'package.json/kept.txt')}
        for item in spec['inputs']:
            if item['kind'] == 'evidence' and item['dest'].startswith('inputs/'):
                staged = self.packages / 'parent-fix1' / item['dest']
                expected[item['dest']] = host.sha(staged.read_bytes())
        with self.subTest('single tree input'):
            graded = self.grades / 'parent-grade' / 'candidate'
            self.assertEqual([{'kind': 'tree', 'path': str(graded), 'dest': 'baseline'}],
                             baseline_inputs)
        with self.subTest('gate walk inventory'):
            self.assertEqual(expected, spec['inventory'])

    def test_grades_only_latch_parks(self):
        self.pool = 80
        self.finish()
        self.assert_parked('grades-only')
        self.assertTrue(json.loads((self.state_dir / 'state.json').read_text())['grades_only'])
        self.assertFalse(self.launch_commands())

    def test_daily_cap_park(self):
        self.pool = 78
        self.allowance.update(global_daily_cap=18, points_sub_budget=18)
        self.finish()
        self.assert_parked('daily-cap')
        self.assertFalse(self.launch_commands())

    def test_no_free_seat(self):
        self.free = False
        self.finish()
        self.assert_parked('no-seat')
        self.assertEqual([[3, 7]], [args['seats'] for name, args in self.calls if name == 'free_seat'])
        self.assertFalse(self.launch_commands())

    def test_grade_seat_claim_has_priority(self):
        identity = 'existing'
        other = {'phase': 'submitted', 'attempts': [{'seat': 3, 'host': 'pclinux-ts'}]}
        self.watcher.grade_dispatch.jobs[identity] = other
        with patch.object(self.watcher.grade_dispatch, 'probe'):
            self.finish()
        self.assertEqual([[7]], [args['seats'] for name, args in self.calls if name == 'free_seat'])
        self.assertEqual(7, self.watcher.state['fix_dispatch']['parent']['seat'])

    def test_existing_destination_stops_before_automator(self):
        destination = self.packages / 'parent-fix1'
        destination.symlink_to(self.root / 'missing')
        self.finish()
        self.assert_parked('fix-destination-exists')
        self.assertTrue(destination.is_symlink())
        self.assertFalse(self.launch_commands())

    def test_automator_refusal_parks_the_consumed_lineage(self):
        self.automator.write_text('raise SystemExit(1)\n')
        self.finish()
        self.assert_parked('fix-automator-refused')
        self.assertFalse((self.packages / 'parent-fix1').exists())
        self.assertFalse(self.launch_commands())
        self.finish()
        self.assertCountEqual(['fix-automator-refused', 'already-consumed'],
                              [event['reason'] for event in self.wakes('fix-route-parked')])
        self.assertEqual(1, sum(name == 'fix_stage' for name, _ in self.calls))

    def test_launch_refusal_never_retries(self):
        self.command_status = 1
        self.finish()
        self.assert_parked('fix-submission-unconfirmed')
        self.watcher = self.start_watcher()
        self.watcher.poll()
        self.assertEqual(1, len(self.launch_commands()))
        self.assertEqual('uncertain', self.watcher.state['fix_dispatch']['parent']['phase'])

    def test_restart_mid_stage_wakes_and_does_not_replay(self):
        def interrupted(_):
            raise KeyboardInterrupt

        self.before_stage = interrupted
        with self.assertRaises(KeyboardInterrupt):
            self.finish()
        self.watcher = self.start_watcher()
        self.watcher.poll()
        self.assert_parked('fix-staging-unconfirmed')
        self.assertEqual('uncertain', self.watcher.state['fix_dispatch']['parent']['phase'])
        self.assertFalse(self.launch_commands())

    def test_opened_probe_reports_missing_job_once(self):
        self.finish()
        self.time += 301
        self.watcher = self.start_watcher()
        self.watcher.poll()
        self.watcher.poll()
        self.assertEqual(1, len(self.wakes('fix-launch-unconfirmed')))
        self.assertEqual('uncertain', self.watcher.state['fix_dispatch']['parent']['phase'])
        self.assertEqual(1, len(self.launch_commands()))

    def test_probe_tracks_the_associated_build_job(self):
        self.finish()
        jobs = self.root / 'codex-jobs-seat3'
        job = jobs / '20261118-160001-999'
        job.mkdir(parents=True)
        (job / 'stage-dir.txt').write_text(str(self.packages / 'parent-fix1' /
                                               ('.codex-rc-' + job.name)))
        self.time += 121
        self.watcher.poll()
        claim = self.watcher.state['fix_dispatch']['parent']
        self.assertEqual(('building', job.name), (claim['phase'], claim['job']))
        (job / 'result.txt').write_text('Build completed.\n')
        self.watcher.poll()
        self.assertEqual('built', claim['phase'])
        self.assertFalse(self.wakes('fix-launch-unconfirmed'))

    def test_non_pc_keeps_ordinary_grade_wake(self):
        self.source['host'] = 'handheld-ts'
        self.finish()
        self.assertEqual(1, len(self.wakes('grade-finish')))
        self.assertFalse(self.wakes('fix-round-opened'))
        self.assertFalse(any(name.startswith('fix_') for name, _ in self.calls))

    def test_conveyor_owned_package_keeps_ordinary_grade_wake(self):
        self.conveyor = [{'package_id': 'parent', 'machine': 'pc', 'work_dir': str(self.parent),
                          'route': 'seat', 'state': 'succeeded', 'updated_at': self.time}]
        self.finish()
        self.assertEqual(1, len(self.wakes('grade-finish')))
        self.assertEqual(['fix_context'], [name for name, _ in self.calls if name.startswith('fix_')])

    def test_missing_verdict_keeps_ordinary_grade_wake(self):
        self.finish(verdict=None)
        self.assertEqual(1, len(self.wakes('grade-finish')))
        self.assertFalse(self.wakes('fix-route-parked'))
        self.assertFalse(self.launch_commands())

    def test_router_exception_cannot_hold_grade_finish(self):
        router = self.watcher.grade_dispatch.fix_router
        with patch.object(router, 'consider', side_effect=RuntimeError):
            self.finish()
        self.assertEqual(1, len(self.wakes('grade-finish')))
        row, = self.watcher.grade_dispatch.jobs.values()
        self.assertEqual('skipped', row['phase'])
        self.assertIn('"action": "fix-route-failed"', (self.state_dir / 'events.jsonl').read_text())

    def test_disabled_and_absent_config_have_no_router(self):
        settings = self.config['fix_route']
        for config in ({}, {'fix_route': dict(settings, enabled=False)}):
            with self.subTest(config=config):
                self.config.pop('fix_route', None)
                self.config.update(config)
                self.watcher = self.start_watcher()
                self.assertIsNone(self.watcher.grade_dispatch.fix_router)
                self.finish()
        self.assertEqual(2, len(self.wakes('grade-finish')))
        self.assertFalse(any(name.startswith('fix_') for name, _ in self.calls))

    def check_fix_verdict(self, verdict, word, fail_count):
        self.finish()
        self.finish('parent-fix1', verdict)
        self.watcher = self.start_watcher()
        self.watcher.poll()
        claim = self.watcher.state['fix_dispatch']['parent']
        self.assertEqual(('verdict-seen', word, 1, fail_count),
                         (claim['phase'], claim['verdict'], claim['pass_count'], claim['fail_count']))
        note = self.board.read_text()
        self.assertEqual(1, note.count('## parent-fix1 — fix round verdict'))
        self.assertIn('Verdict ' + word + '.', note)
        wake, = self.wakes('fix-round-verdict')
        self.assertEqual((word, 1, fail_count), (wake['verdict'], wake['pass_count'], wake['fail_count']))
        self.assertEqual(2, len(self.wakes('grade-finish')))
        self.assertEqual(1, len(self.wakes('fix-round-opened')))
        self.assertEqual(1, len(self.launch_commands()))

    def test_fix_accept_records_and_wakes_once(self):
        self.check_fix_verdict('ACCEPT\n0 PASS\n', 'ACCEPT', 0)

    def test_fix_failure_records_and_wakes_without_another_round(self):
        self.check_fix_verdict(PROOF + '0 PASS\n' + MARK, 'NOT ACCEPT', 1)
