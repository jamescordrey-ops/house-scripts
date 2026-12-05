import json
from pathlib import Path
from types import SimpleNamespace
import subprocess
import tempfile
import unittest
from unittest.mock import Mock

import ack_reconcile
import fix_host
import fix_router
import grade_host
from grade_dispatcher import parse_spec
from lane_watcher import Watcher


class FixRouterExpansionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.packages = self.root / 'packages'
        self.packages.mkdir()
        self.grades = self.root / 'grades'
        self.grades.mkdir()
        self.jobs = self.root / 'codex-jobs-seat3'
        self.jobs.mkdir()
        self.package = 'parent'
        self.grade = self.grades / 'parent-grade'
        self.parent = dict(
            package=self.package, route='seat', builder_seat=2,
            grade_model='gpt-6.2-sol', grade_effort='medium',
            grade_staging_dir=str(self.grade), grade_brief_path=str(self.grade / 'grade-brief.md'),
            landing_instruction='Five lands.', auto_fix={'enabled': True},
        )

    def test_inventory_hold_leaves_lineage_free_but_parked_claim_consumes_it(self):
        parent_dir = self.packages / self.package
        parent_dir.mkdir()
        (parent_dir / 'follow-on.json').write_text(json.dumps(self.parent))
        self.grade.mkdir()
        (self.grade / 'GRADE-VERDICT.md').write_text(
            'NOT ACCEPT\n2 FAIL\nFINDING check=2 class=blocking\n'
        )
        job = self.jobs / '20261118-160000-1000'
        job.mkdir()
        stage = self.grade / ('.codex-rc-' + job.name)
        (job / 'stage-dir.txt').write_text(str(stage))
        source = {'host': 'pclinux-ts'}
        event = {'kind': 'grade-finish', 'source': 'pclinux-ts/seat3',
                 'path': str(job / 'status.txt')}
        config = {'fix_route': {'packages_root': str(self.packages)}}

        def local_transport(remote_source, program):
            self.assertEqual(source, remote_source)
            helper, _, response = program.rpartition('\nprint(')
            namespace = {'__name__': 'local_fix_host'}
            exec(helper, namespace)
            respond = namespace['respond_fix']

            def context_only(operation, args):
                self.assertEqual('fix_context', operation)
                return respond(operation, args)

            namespace['respond_fix'] = context_only
            return eval(response.strip()[:-1], namespace)

        remote = Mock(side_effect=local_transport)
        dispatcher = SimpleNamespace(
            config={'home': str(self.root), 'staging_root': str(self.grades)},
            helper=Path(grade_host.__file__).read_text(), remote=remote,
            rpc=Mock(side_effect=AssertionError('unexpected seat selection')),
        )
        state_dir = self.root / 'state'
        state_path = state_dir / 'state.json'
        clock = lambda: 1795014000
        watcher = Watcher(state_dir, config, clock=clock)
        router = fix_router.FixRouter(watcher, dispatcher)
        router.consider({'event': event}, None, source, conveyor=None)

        inventory_wake = dict(event, kind='fix-route-parked', package=self.package,
                              reason='conveyor-inventory-unavailable')
        before = json.loads(state_path.read_bytes())
        self.assertNotIn(self.package, before.get('fix_dispatch', {}))
        self.assertEqual([inventory_wake], list(before['pending'].values()))
        log = state_dir / 'events.jsonl'
        self.assertEqual(
            [dict(action='fix-route-parked', package=self.package,
                  reason='conveyor-inventory-unavailable', time=clock())],
            [json.loads(line) for line in log.read_text().splitlines()],
        )

        # Seed the durable state of a previously admitted attempt that parked.
        claim = dict(package=self.package, fix_package='parent-fix1', phase='parked',
                     seat=3, event=event, checks=[2], classes=['blocking'], opened_at=clock())
        watcher.state['fix_dispatch'] = {self.package: claim}
        watcher.save()
        watcher = Watcher(state_dir, config, clock=clock)
        router = fix_router.FixRouter(watcher, dispatcher)
        for _ in range(2):
            router.consider({'event': event}, None, source, conveyor=[])

        after = json.loads(state_path.read_bytes())
        self.assertEqual({self.package: claim}, after['fix_dispatch'])
        replay_wake = dict(inventory_wake, reason='already-consumed')
        self.assertCountEqual([inventory_wake, replay_wake], after['pending'].values())
        self.assertEqual(set(after['pending']), set(after['seen']))
        self.assertEqual(3, remote.call_count)
        dispatcher.rpc.assert_not_called()
        self.assertFalse((self.packages / 'parent-fix1').exists())
        self.assertFalse((self.grades / 'parent-fix1-grade').exists())

    def test_host_failed_submission_keeps_exclusive_attempt_receipt(self):
        fix = self.packages / 'parent-fix1'
        grade = self.grades / 'parent-fix1-grade'
        fix.mkdir()
        grade.mkdir()
        (fix / 'build-brief.md').write_text('# Fix build\n')
        (grade / 'grade-brief.md').write_text('# Fix grade\n')
        unit = 'lane-fix-' + 'a' * 32
        receipt = self.grades / '.fix-attempts' / (unit + '.json')
        claimed = {'status': 'claimed', 'seat': 3, 'fix_dir': str(fix)}

        def fail_submission(*argv):
            self.assertEqual('systemd-run', argv[0])
            self.assertIn('--unit=' + unit, argv)
            self.assertIn('--setenv=CODEX_JOBROOT=' + str(self.jobs), argv)
            self.assertEqual(claimed, json.loads(receipt.read_bytes()))
            return subprocess.CompletedProcess(argv, 1)

        command = Mock(side_effect=fail_submission)
        free_seat = Mock(return_value={'seat': 3})
        namespace = {'__name__': 'local_fix_host'}
        for module in (grade_host, fix_host):
            script = Path(module.__file__)
            exec(compile(script.read_text(), str(script), 'exec'), namespace)
        namespace.update(user_command=command, free_seat=free_seat)
        args = dict(home=str(self.root), packages_root=str(self.packages),
                    staging_root=str(self.grades), fix_package=fix.name, fix_dir=str(fix),
                    fix_grade_dir=str(grade), unit=unit, seat=3, model='gpt-6.2-sol',
                    effort='medium', timeout=30)

        with self.assertRaisesRegex(namespace['Hold'], '^fix-submission-unconfirmed$'):
            namespace['fix_launch'](args)
        before = receipt.read_bytes()
        self.assertEqual(claimed, json.loads(before))
        with self.assertRaisesRegex(namespace['Hold'], '^fix-attempt-exists$'):
            namespace['fix_launch'](args)
        self.assertEqual(before, receipt.read_bytes())
        command.assert_called_once()
        free_seat.assert_called_once()

    def test_generated_grade_inputs_refuse_missing_parent_evidence_without_publication(self):
        fix = self.packages / 'parent-fix1'
        grade = self.grades / 'parent-fix1-grade'
        grade.mkdir()
        brief = grade / 'grade-brief.md'
        brief_bytes = b'# Fix grade\n'
        brief.write_bytes(brief_bytes)
        follow_on = fix_router.generate_follow_on(self.parent, fix.name, grade, 3, {2, 3})
        raw = json.dumps(follow_on)
        spec = parse_spec(raw, 3, self.grades)
        missing = 'inputs/EVIDENCE-PARENT-GRADE-BRIEF.md'
        self.assertEqual(missing, spec['inputs'][missing])

        for name in ('baseline', 'candidate'):
            (fix / name).mkdir(parents=True)
            (fix / name / 'example.py').write_bytes(b'value = 1\n')
        for name in ('RESULTS.md', 'changes.patch', 'build-brief.md', *fix_host.FIX_EVIDENCE):
            if name != missing:
                path = fix / name
                path.parent.mkdir(exist_ok=True)
                path.write_text(f'Fixture for {name}\n')
        digest = grade_host.sha((fix / 'baseline/example.py').read_bytes())
        (fix / 'BASELINE.sha256').write_text(f'{digest}  baseline/example.py\n')
        (fix / 'follow-on.json').write_text(raw)

        with self.assertRaises(FileNotFoundError) as caught:
            grade_host.stage(dict(spec, stream=str(fix), staging_root=str(self.grades)))
        self.assertEqual(fix / missing, Path(caught.exception.filename))
        self.assertEqual([brief], list(grade.iterdir()))
        self.assertEqual(brief_bytes, brief.read_bytes())
        with self.assertRaisesRegex(grade_host.Hold, '^staging-hash-mismatch$'):
            grade_host.verify(grade)


class ReceiptReconciliationExpansionTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.log = self.root / 'hook.jsonl'

    def test_confirmation_ignores_malformed_and_non_wake_entries(self):
        self.log.write_bytes(
            b'\xff\n{broken json}\n[]\n'
            b'{"outcome":"wake","payload":[]}\n'
            b'{"outcome":"wake","payload":{"batch_ids":"wrong-type"}}\n'
            b'{"outcome":"error","payload":{"batch_ids":["failed"]}}\n'
            b'{"outcome":"wake","payload":{"batch_ids":["one",7,null,"one"]}}\n'
            b'{"outcome":"wake","payload":{"batch_ids":["two"]}}\n'
        )
        self.assertEqual({'one', 'two'}, ack_reconcile.confirmed_batches(self.log))

    def test_partial_then_complete_confirmation_preserves_receipt_bytes(self):
        burst = self.root / 'one.json'
        delivered = self.root / 'prior.json'
        malformed = self.root / 'broken.json'
        original = (b'{ "status" : "claimed", "batch_ids": ["one", "two"],\r\n'
                    b'  "meta": {"status": "claimed"}, "status" : "claimed",\r\n'
                    b'  "timestamp": 1795014000.123456789 }\r\n')
        updated = (b'{ "status" : "claimed", "batch_ids": ["one", "two"],\r\n'
                   b'  "meta": {"status": "claimed"}, "status" : "delivered",\r\n'
                   b'  "timestamp": 1795014000.123456789 }\r\n')
        prior_bytes = b'{"status":"delivered"}\n'
        malformed_bytes = b'{invalid}\n'
        paths = [burst, delivered, malformed]
        for path, payload in zip(paths, (original, prior_bytes, malformed_bytes)):
            path.write_bytes(payload)

        self.log.write_bytes(b'{"outcome":"wake","payload":{"batch_ids":["one"]}}\n')
        partial = ack_reconcile.confirmed_batches(self.log)
        self.assertEqual({'one'}, partial)
        self.assertEqual(
            dict(acked=[], left_claimed=['one'], already_delivered=1, skipped=['broken']),
            ack_reconcile.reconcile(paths, partial, dry_run=False),
        )
        self.assertEqual(original, burst.read_bytes())

        with self.log.open('ab') as log:
            log.write(b'{"outcome":"wake","payload":{"batch_ids":["two"]}}\n')
        complete = ack_reconcile.confirmed_batches(self.log)
        self.assertEqual({'one', 'two'}, complete)
        report = dict(acked=['one'], left_claimed=[], already_delivered=1, skipped=['broken'])
        self.assertEqual(report, ack_reconcile.reconcile(paths, complete, dry_run=True))
        self.assertEqual([original, prior_bytes, malformed_bytes],
                         [path.read_bytes() for path in paths])
        self.assertEqual(report, ack_reconcile.reconcile(paths, complete, dry_run=False))
        self.assertEqual([updated, prior_bytes, malformed_bytes],
                         [path.read_bytes() for path in paths])
        self.assertEqual('delivered', json.loads(burst.read_bytes())['status'])
