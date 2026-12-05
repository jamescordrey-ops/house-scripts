"""Regression checks for the one-round fix router and its grade snapshot."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import ack_reconcile
import fix_router
import grade_dispatcher
import grade_host
import test_fix_router


VERDICT = 'NOT ACCEPT\n1 PASS\n2 FAIL\nFINDING check=2 class=blocking\n'


class FixRouterRemainderTests(unittest.TestCase):
    # Reuse the existing transport and driver fixtures without inheriting tests.
    def setUp(self):
        self.fixture = fixture = test_fix_router.RouterTests()
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()

    def pin_parent_grade(self, name='parent', brief='grade-brief.md', extra=None):
        f = self.fixture
        parent = f.packages / name
        root = f.grades / f'{name}-grade'
        follow_path = parent / 'follow-on.json'
        follow = json.loads(follow_path.read_text())
        follow['grade_brief_path'] = str(root / brief)
        follow['grade_inputs'] = {
            'candidate/file.txt': 'candidate/file.txt',
            'candidate/test/module.py': 'candidate/test/module.py',
            'RESULTS.md': 'RESULTS.md',
            **(extra or {}),
        }
        for source in (extra or {}).values():
            (parent / source).write_text('Parent evidence\n')
        (parent / 'RESULTS.md').write_text('Parent landing packet\n')
        (parent / brief).parent.mkdir(parents=True, exist_ok=True)
        (parent / brief).write_text('# Configured parent grade\n')
        if brief != 'grade-brief.md':
            (root / 'grade-brief.md').unlink()
            (root / brief).parent.mkdir(parents=True, exist_ok=True)
            (root / brief).write_bytes((parent / brief).read_bytes())
        follow['grade_brief_source'] = brief
        follow_path.write_text(json.dumps(follow))
        spec = grade_dispatcher.parse_spec(follow_path.read_text(), 2, f.grades)
        grade_host.stage(dict(spec, staging_root=str(f.grades), stream=str(parent)))
        return root

    def test_markers_must_identify_failed_checks(self):
        parent = json.loads((self.fixture.parent / 'follow-on.json').read_text())
        self.assertEqual('open', fix_router.decide(VERDICT, parent, {})['action'])
        self.assertEqual('no-qualifying-finding',
                         fix_router.decide(VERDICT.split('FINDING')[0], parent, {})['reason'])
        decisions = [fix_router.decide(VERDICT.replace('check=2', f'check={check}'), parent, {})
                     for check in (1, 3)]
        self.assertEqual([('park', 'invalid-verdict')] * 2,
                         [(decision['action'], decision['reason']) for decision in decisions])

    def test_fix_baseline_uses_the_pinned_graded_candidate(self):
        f = self.fixture
        grade = self.pin_parent_grade()
        (f.parent / 'candidate/file.txt').write_text('Edited after staging\n')
        f.finish(verdict=VERDICT)
        fix = f.packages / 'parent-fix1'
        lines = (fix / 'BASELINE.sha256').read_text().splitlines()
        self.assertEqual(
            [line.replace('  ./candidate/', '  baseline/') for line in
             (grade / grade_host.PIN).read_text().splitlines() if '  ./candidate/' in line],
            [line for line in lines if '  baseline/' in line],
        )
        self.assertEqual((grade / 'candidate/file.txt').read_bytes(),
                         (fix / 'baseline/file.txt').read_bytes())
        f.prepare_parent('tampered')
        tampered = self.pin_parent_grade('tampered')
        (tampered / 'candidate/file.txt').write_text('Edited after grading\n')
        f.finish('tampered', VERDICT)
        self.assertEqual('parked', f.watcher.state['fix_dispatch']['tampered']['phase'])
        self.assertEqual(['staging-hash-mismatch'],
                         [wake['reason'] for wake in f.wakes('fix-route-parked')])
        self.assertFalse((f.packages / 'tampered-fix1').exists())

    def test_custom_parent_brief_reaches_fix_evidence(self):
        f = self.fixture
        brief = 'review/custom.md'
        grade = self.pin_parent_grade(brief=brief)
        f.finish(verdict=VERDICT)
        fix = f.packages / 'parent-fix1'
        self.assertEqual('opened', f.watcher.state['fix_dispatch']['parent']['phase'])
        self.assertEqual((grade / brief).read_bytes(),
                         (fix / 'inputs/EVIDENCE-PARENT-GRADE-BRIEF.md').read_bytes())

    def test_fix_grade_stages_fresh_checklist_and_parent_evidence(self):
        f = self.fixture
        checklist = 'EVIDENCE-checklist.json'
        supporting = 'review/EVIDENCE-notes.md'
        self.pin_parent_grade(extra={supporting: 'EVIDENCE-notes.md', checklist: checklist})
        f.finish(verdict=VERDICT)
        fix = f.packages / 'parent-fix1'
        follow_path = fix / 'follow-on.json'
        self.assertNotIn(checklist, json.loads(follow_path.read_text())['grade_inputs'])
        receipt = b'{"documented_path": [{"status": "passed"}]}\n'
        (fix / checklist).write_bytes(receipt)
        (fix / 'candidate').mkdir()
        (fix / 'candidate/file.txt').write_text('Fixed\n')
        (fix / 'changes.patch').write_text('Patch\n')
        (fix / 'RESULTS.md').write_text('Landing packet\n')

        jobs = f.root / 'codex-jobs-seat3'
        job = jobs / '20261118-160001-998'
        job.mkdir(parents=True)
        (job / 'stage-dir.txt').write_text(str(fix / ('.codex-rc-' + job.name)))
        (job / 'tmux-session.txt').write_text('fixture\n')
        (job / 'status.txt').write_text('STATUS OK\n')
        dispatcher = f.watcher.grade_dispatch
        row = {'event': {'source': f.source['id']}}
        job_spec = {
            'fix': {'root': str(jobs), 'status': str(job / 'status.txt')},
        }
        pin = fix / 'BASELINE.sha256'
        initial_pin = pin.read_bytes()
        found = dispatcher.rpc(row, 'discover_many', jobs=job_spec)['jobs']['fix']
        spec = grade_dispatcher.parse_spec(found['raw'], 3, f.grades)
        self.assertEqual(checklist, spec['inputs'].get(checklist))
        self.assertEqual(supporting, spec['inputs'].get(supporting))
        self.assertEqual(found['raw'], follow_path.read_text())
        # Recreate the on-disk state after interruption between the two writes.
        pin.write_bytes(initial_pin)
        retried = dispatcher.rpc(row, 'discover_many', jobs=job_spec)['jobs']['fix']
        self.assertEqual(found, retried)
        self.assertIn(grade_host.sha(follow_path.read_bytes()) + '  follow-on.json',
                      pin.read_text().splitlines())
        staged = grade_host.stage(dict(spec, staging_root=str(f.grades), stream=str(fix)))
        grade = Path(spec['staging'])
        self.assertEqual(staged['pin'], grade_host.verify(grade))
        self.assertEqual(receipt, (grade / checklist).read_bytes())
        self.assertEqual('Parent evidence\n', (grade / supporting).read_text())
        parent = json.loads((f.parent / 'follow-on.json').read_text())
        generated = fix_router.generate_follow_on(parent, fix.name, grade, 3, {2, 3, 7}, fix)
        self.assertEqual(spec['inputs'], generated['grade_inputs'])

    def matching_job(self):
        f = self.fixture
        jobs = f.root / 'codex-jobs-seat3'
        job = jobs / '20261118-160001-999'
        job.mkdir(parents=True)
        (job / 'stage-dir.txt').write_text(str(f.packages / 'parent-fix1' /
                                               ('.codex-rc-' + job.name)))
        return job

    def test_uncertain_submission_is_recovered_without_another_launch(self):
        f = self.fixture
        self.pin_parent_grade()
        f.command_status = 1
        f.finish(verdict=VERDICT)
        claim = f.watcher.state['fix_dispatch']['parent']
        self.assertEqual('uncertain', claim['phase'])
        f.time += 301
        f.watcher.poll()
        self.assertEqual('uncertain', claim['phase'])
        job = self.matching_job()
        f.unit_state = 'active'
        f.watcher.poll()
        self.assertEqual(('building', job.name), (claim['phase'], claim.get('job')))
        self.assertEqual(1, len(f.launch_commands()))
        self.assertEqual(2, sum(name == 'fix_probe' for name, _ in f.calls))

    def test_stopped_build_moves_from_building_to_terminal_hold(self):
        f = self.fixture
        self.pin_parent_grade()
        f.finish(verdict=VERDICT)
        job = self.matching_job()
        f.unit_state = 'failed'
        f.time += 120
        f.watcher.poll()
        claim = f.watcher.state['fix_dispatch']['parent']
        self.assertEqual(('building', job.name), (claim['phase'], claim['job']))
        f.time += 181
        f.unit_state = 'active'
        f.watcher.poll()
        self.assertEqual('building', claim['phase'])
        f.unit_state = 'failed'
        f.watcher.poll()
        self.assertEqual('parked', claim['phase'])
        wake, = f.wakes('fix-build-stopped')
        self.assertEqual(('parent', 'parent-fix1', claim['unit']),
                         (wake['package'], wake['fix_package'], wake['unit']))
        probes = sum(name == 'fix_probe' for name, _ in f.calls)
        f.watcher.poll()
        self.assertEqual(probes, sum(name == 'fix_probe' for name, _ in f.calls))

    def test_grade_retry_keeps_independent_alternate_seats(self):
        f = self.fixture
        parent = json.loads((f.parent / 'follow-on.json').read_text())
        seats = {1, 2, 3, 4, 7}
        generated = fix_router.generate_follow_on(
            parent, 'parent-fix1', f.grades / 'parent-fix1-grade', 3, seats)
        spec = grade_dispatcher.parse_spec(json.dumps(generated), 3, f.grades)
        self.assertEqual(1, generated['grade_seat'])
        self.assertEqual([2, 3], spec['excluded'])
        self.assertEqual({4, 7}, seats - set(spec['excluded']) - {generated['grade_seat']})

    def test_overlong_grade_name_parks_before_claim_stage_or_launch(self):
        f = self.fixture
        package = 'p' * 118
        f.prepare_parent(package)
        self.pin_parent_grade(package)
        f.finish(package, VERDICT)
        f.assert_parked('fix-grade-name-too-long')
        self.assertNotIn(package, f.watcher.state.get('fix_dispatch', {}))
        self.assertFalse((f.packages / (package + '-fix1')).exists())
        self.assertFalse((f.grades / (package + '-fix1-grade')).exists())
        self.assertEqual(['fix_context'], [name for name, _ in f.calls if name.startswith('fix_')])
        self.assertFalse(f.launch_commands())


class AcknowledgementRemainderTests(unittest.TestCase):
    def test_confirmed_receipt_write_failure_is_reported_and_exits_nonzero(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            receipts = root / 'receipts'
            receipts.mkdir()
            path = receipts / 'one.json'
            original = b'{"status": "claimed", "batch_ids": ["one"]}\n'
            path.write_bytes(original)
            hook = root / 'hook.jsonl'
            hook.write_text('{"outcome":"wake","payload":{"batch_ids":["one"]}}\n')
            argv = ['ack_reconcile.py', '--state-dir', str(root), '--hook-log', str(hook)]
            with (patch.object(ack_reconcile, 'write_receipt', side_effect=PermissionError),
                  patch.object(ack_reconcile.sys, 'argv', argv),
                  redirect_stdout(io.StringIO()) as output):
                status = ack_reconcile.main()
            report = json.loads(output.getvalue())
            self.assertEqual((1, ['one'], [], []),
                             (status, report.get('write_failed'), report['skipped'], report['acked']))
            self.assertEqual(original, path.read_bytes())
            with (patch.object(ack_reconcile, 'write_receipt') as write,
                  patch.object(ack_reconcile.sys, 'argv', [*argv, '--dry-run']),
                  redirect_stdout(io.StringIO()) as output):
                self.assertEqual(0, ack_reconcile.main())
            write.assert_not_called()
            self.assertEqual(['one'], json.loads(output.getvalue())['acked'])
