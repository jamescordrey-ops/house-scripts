"""Offline coverage for grade dispatch and staging refusal paths."""

import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, call

import grade_dispatcher as dispatcher
import grade_host as host


class FollowOnFixture(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name).resolve()
        self.staging_root = self.root / 'grades'
        self.stage = self.staging_root / 'package'
        self.follow_on = {
            'package': 'package',
            'route': 'seat',
            'builder_seat': 2,
            'grade_model': 'gpt-6.2-sol',
            'grade_effort': 'medium',
            'grade_staging_dir': str(self.stage),
            'grade_brief_path': str(self.stage / 'grade-brief.md'),
            'grade_excluded_seats': [5, 3, 5],
            'landing_instruction': 'Five lands after ACCEPT.',
        }


class ParseSpecTests(FollowOnFixture):
    def parse(self, raw):
        return dispatcher.parse_spec(raw, 2, str(self.staging_root))

    def assert_malformed(self, raw):
        with self.assertRaisesRegex(host.Hold, '^malformed-follow-on$'):
            self.parse(raw)

    def test_exclusions_include_builder_and_are_sorted_and_deduplicated(self):
        self.assertEqual([2, 3, 5], self.parse(json.dumps(self.follow_on))['excluded'])

    def test_duplicate_json_key_is_refused_even_when_values_match(self):
        raw = json.dumps(self.follow_on)
        self.assert_malformed('{"builder_seat": 2, ' + raw[1:])

    def test_wrong_builder_seat_is_refused(self):
        self.assert_malformed(json.dumps(dict(self.follow_on, builder_seat=4)))

    def test_boolean_excluded_seat_is_refused(self):
        self.assert_malformed(json.dumps(dict(self.follow_on, grade_excluded_seats=[3, True])))

    def test_staging_directory_outside_configured_root_is_refused(self):
        outside = self.root / 'other-grades' / 'package'
        self.assert_malformed(json.dumps(dict(
            self.follow_on, grade_staging_dir=str(outside),
            grade_brief_path=str(outside / 'grade-brief.md'),
        )))

    def test_brief_outside_named_staging_directory_is_refused(self):
        sibling_brief = self.staging_root / 'another-package' / 'grade-brief.md'
        self.assert_malformed(json.dumps(dict(self.follow_on, grade_brief_path=str(sibling_brief))))

    def test_unsupported_route_is_refused(self):
        self.assert_malformed(json.dumps(dict(self.follow_on, route='unknown')))


class GradeHostStageTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        root = Path(folder.name).resolve()
        self.stream = root / 'stream'
        self.stream.mkdir()
        self.stage = root / 'grades' / 'package'
        self.stage.mkdir(parents=True)
        self.brief = b'Preplaced independent brief\n'
        (self.stage / 'grade-brief.md').write_bytes(self.brief)
        (self.stream / 'draft.md').write_bytes(b'Stream draft brief\n')
        self.inputs = {
            'candidate/code.py': ('code.py', b'# Candidate\n'),
            'RESULTS.md': ('build-results.md', b'Build results\n'),
        }
        for source, content in self.inputs.values():
            (self.stream / source).write_bytes(content)
        (self.stream / 'unmapped.txt').write_bytes(b'Leave in stream\n')
        self.args = {
            'staging_root': str(self.stage.parent),
            'staging': str(self.stage),
            'stream': str(self.stream),
            'brief': 'grade-brief.md',
            'inputs': {'grade-brief.md': 'draft.md', **{
                target: source for target, (source, _) in self.inputs.items()
            }},
        }

    def staged_files(self):
        return {path.relative_to(self.stage).as_posix(): path.read_bytes()
                for path in self.stage.rglob('*') if path.is_file()}

    def test_brief_only_stage_keeps_brief_and_pins_explicit_inputs(self):
        result = host.stage(self.args)

        self.assertEqual(host.verify(self.stage, result['pin']), result['pin'])
        files = self.staged_files()
        self.assertIn(host.PIN, files)
        files.pop(host.PIN)
        self.assertEqual({'grade-brief.md': self.brief, **{
            target: content for target, (_, content) in self.inputs.items()
        }}, files)

    def test_partial_stage_is_refused_without_changing_existing_bytes(self):
        extra = b'Existing partial input\n'
        (self.stage / 'extra.txt').write_bytes(extra)

        with self.assertRaisesRegex(host.Hold, '^grade-staging-already-populated$'):
            host.stage(self.args)

        self.assertEqual({'grade-brief.md': self.brief, 'extra.txt': extra}, self.staged_files())
        self.assertFalse((self.stage / host.PIN).exists())


class GradeDispatcherGuardTests(FollowOnFixture):
    def setUp(self):
        super().setUp()
        self.builder = 'builder-fixture'
        self.alternates = ['grader-a-fixture', 'grader-b-fixture']
        watcher = SimpleNamespace(
            config={
                'sources': [
                    {'id': name, 'host': name, 'grade_builder_seat': seat}
                    for name, seat in zip([self.builder, *self.alternates], (2, 3, 4))
                ],
                'grade_dispatch': {'staging_root': str(self.staging_root), 'seats': [7, 1, 6, 5, 4, 3, 2]},
            },
            directory=self.root,
            state={},
            clock=lambda: 123,
            save=Mock(),
            log=Mock(),
        )
        self.observer = Mock(return_value={'status': 'complete', 'run_id': 'fixture-run'})
        self.dispatcher = dispatcher.GradeDispatcher(
            watcher, remote=Mock(side_effect=AssertionError('offline fixture')), observer=self.observer,
            capability_probe=lambda: {'mode': 'unshared'},
        )
        self.row = {'event': {'source': self.builder, 'path': str(self.root / 'job' / 'status.txt')},
                    'phase': 'new', 'identity': 'current-job', 'attempts': []}
        self.dispatcher.jobs[self.row['identity']] = self.row
        self.spec = dispatcher.parse_spec(json.dumps(self.follow_on), 2, str(self.staging_root))

    def probe_call(self, target, verify_pin):
        return call(self.row, 'staging_probe', target_host=target, verify_pin=verify_pin,
                    staging=str(self.stage), brief='grade-brief.md')

    def test_builder_brief_wins_without_probing_alternates(self):
        self.dispatcher.rpc = Mock(return_value={'present': True})

        with self.assertRaisesRegex(host.Hold, '^grade-staging-already-populated$'):
            self.dispatcher.resolve_grade_host(self.row, self.spec, self.builder)

        self.assertEqual([self.probe_call(self.builder, False), self.probe_call(self.alternates[0], True)],
                         self.dispatcher.rpc.call_args_list)

    def test_multiple_alternate_briefs_are_refused_after_pin_probes(self):
        self.dispatcher.rpc = Mock(side_effect=[
            {'present': False},
            {'present': True, 'pin': 'a' * 64},
            {'present': True, 'pin': 'b' * 64},
        ])

        with self.assertRaisesRegex(host.Hold, '^grade-staging-already-populated$'):
            self.dispatcher.resolve_grade_host(self.row, self.spec, self.builder)

        self.assertEqual([self.probe_call(self.builder, False),
                          *[self.probe_call(target, True) for target in self.alternates]],
                         self.dispatcher.rpc.call_args_list)

    def add_claim(self, identity, machine, staging, seat, phase):
        self.dispatcher.jobs[identity] = {
            'identity': identity,
            'phase': phase,
            'spec': {'staging': str(staging)},
            'attempts': [{'host': machine, 'seat': seat, 'status': phase}],
        }

    def process(self, responses):
        self.dispatcher.rpc = Mock(side_effect=responses)
        found = {'raw': json.dumps(dict(self.follow_on, observation_run_id='fixture-run')),
                 'stream': str(self.root / 'stream'), 'successful': True}
        self.dispatcher.process(self.row, found, conveyor=[])

    def assert_observed_without_attempt(self, operations):
        self.assertEqual(operations, [entry.args[1] for entry in self.dispatcher.rpc.call_args_list])
        self.observer.assert_called_once()
        report = json.loads(Path(self.row['observation']).read_text())
        self.assertEqual({'status': 'complete', 'run_id': 'fixture-run'}, report)
        self.assertEqual(self.builder, self.row['grade_host'])
        self.assertEqual('c' * 64, self.row['pin'])
        self.assertEqual([], self.row['attempts'])
        self.assertNotIn('attempted_hashes', self.row)
        self.assertEqual('new', self.row['phase'])

    def test_existing_claim_on_same_host_and_path_stops_before_seat_selection(self):
        self.add_claim('prior-job', self.builder, self.stage, 4, 'claimed')

        with self.assertRaisesRegex(host.Hold, '^grade-staging-already-claimed$'):
            self.process([{'present': True}, {'present': False}, {'present': False},
                          {'pin': 'c' * 64}, {'archive': 'fixture'}])

        self.assert_observed_without_attempt(['staging_probe', 'staging_probe', 'staging_probe', 'stage', 'snapshot'])

    def test_outside_seat_is_refused_after_host_scoped_exclusions(self):
        self.add_claim('local-claim', self.builder, self.staging_root / 'one', 4, 'claimed')
        self.add_claim('local-submission', self.builder, self.staging_root / 'two', 6, 'submitted')
        self.add_claim('remote-claim', self.alternates[0], self.stage, 7, 'claimed')

        with self.assertRaisesRegex(host.Hold, '^grade-seat-outside-selection$'):
            self.process([{'present': True}, {'present': False}, {'present': False},
                          {'pin': 'c' * 64}, {'archive': 'fixture'}, {'seat': 4}])

        self.assert_observed_without_attempt(['staging_probe', 'staging_probe', 'staging_probe', 'stage', 'snapshot', 'free_seat'])
        self.dispatcher.rpc.assert_called_with(self.row, 'free_seat', seats=[1, 7])
