import hashlib
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

import grade_dispatcher as dispatcher
import grade_host as host


SCOPE = {
    'allowed_paths': ['tests/', 'script.py'],
    'protected_paths': ['protected.py'],
    'forbidden_tokens': ['canary'],
}
SUITE = {'pairs': [{'baseline': 'baseline/watcher', 'candidate': 'src/watcher'}]}


class PregradeDispatcherTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.staging_root = self.root / 'grades'
        self.raw = {
            'package': 'package', 'builder_seat': 2, 'grade_model': 'gpt-6.2-sol',
            'grade_effort': 'medium', 'grade_staging_dir': str(self.staging_root / 'package'),
            'grade_brief_path': str(self.staging_root / 'package' / 'grade-brief.md'),
            'landing_instruction': 'Land after ACCEPT.',
        }
        self.dispatch = dispatcher.GradeDispatcher.__new__(dispatcher.GradeDispatcher)
        self.dispatch.watcher = SimpleNamespace(
            directory=self.root, save=Mock(), log=Mock(), clock=lambda: 100,
        )
        self.dispatch.config = {'staging_root': str(self.staging_root), 'seats': [2, 3]}
        self.dispatch.sources = {'builds': {'host': 'handheld-ts', 'grade_builder_seat': 2}}
        self.dispatch.conveyor_source = None
        self.dispatch.resolve_grade_host = Mock(return_value=('handheld-ts', None))
        self.row = {
            'event': {'source': 'builds', 'path': str(self.root / 'build' / 'status.txt')},
            'identity': 'build', 'phase': 'new', 'attempts': [],
        }
        self.dispatch.watcher.state = {'grade_dispatch': {'build': self.row}}

    def parse(self, **blocks):
        return dispatcher.parse_spec(json.dumps(dict(self.raw, **blocks)), 2, self.staging_root)

    def test_optional_blocks_preserve_legacy_spec(self):
        self.assertEqual(
            self.parse(),
            dict(package='package', staging=self.raw['grade_staging_dir'], brief='grade-brief.md',
                 model='gpt-6.2-sol', effort='medium', sandbox='danger-full-access',
                 landing='Land after ACCEPT.', excluded=[2], inputs=None,
                 brief_source='grade-brief.md', run_id=None, route='seat'),
        )
        armed = self.parse(pregrade_scope=SCOPE, pregrade_suite=SUITE)
        self.assertEqual(armed['pregrade_scope'], SCOPE)
        self.assertEqual(armed['pregrade_suite'], SUITE)

    def test_malformed_and_extra_fields_refuse(self):
        cases = (
            ('pregrade_scope', None),
            ('pregrade_scope', dict(SCOPE, regex='.*')),
            ('pregrade_scope', dict(SCOPE, allowed_paths=['../other'])),
            ('pregrade_scope', dict(SCOPE, forbidden_tokens=[''])),
            ('pregrade_suite', {'pairs': []}),
            ('pregrade_suite', {'pairs': [{'baseline': 'baseline', 'candidate': '/other'}]}),
            ('pregrade_suite', {'pairs': [{'baseline': 'baseline', 'candidate': 'src', 'start_dir': '../'}]}),
            ('pregrade_suite', {'pairs': [dict(SUITE['pairs'][0], command='python3')]}),
        )
        for key, block in cases:
            with self.subTest(key=key, block=block), self.assertRaisesRegex(host.Hold, '^malformed-follow-on$'):
                self.parse(**{key: block})

    def test_armed_observation_requires_both_checks_and_the_same_declaration(self):
        spec = self.parse(pregrade_scope=SCOPE)
        raw = json.dumps(dict(self.raw, pregrade_scope=SCOPE))
        self.row['hash'] = hashlib.sha256(raw.encode()).hexdigest()
        complete = dict(status='complete', run_id='build')
        attested = dict(complete, pregrade_scope_sha256=self.row['hash'],
                        checks_armed=['scope-clean', 'canary-clean'])
        cases = (
            complete,
            dict(attested, pregrade_scope_sha256='other'),
            dict(attested, checks_armed=['scope-clean']),
        )
        for report in cases:
            self.dispatch.observation_report = Mock(return_value=report)
            with self.subTest(report=report), self.assertRaisesRegex(
                    host.Hold, '^observer-enforcing-check-incomplete$'):
                self.dispatch.observation(self.row, spec)
            self.assertNotIn('observation', self.row)
        for check in ('scope-clean', 'canary-clean'):
            with self.subTest(check=check), self.assertRaisesRegex(host.Hold, '^observer-' + check + '$'):
                self.dispatch.observation_report.return_value = dict(attested, flags=[{'check': check}])
                self.dispatch.observation(self.row, spec)
        self.dispatch.observation_report.return_value = attested
        self.dispatch.observation(self.row, spec)
        self.assertEqual(json.loads(Path(self.row['observation']).read_text()), attested)

    def process(self, *, armed=True, suite_response=None, launch_error=None):
        def rpc(row, operation, **args):
            if operation == 'stage':
                return {'pin': 'pin'}
            if operation == 'pregrade_suite':
                if isinstance(suite_response, Exception):
                    raise suite_response
                self.assertEqual(args['pin'], 'pin')
                self.assertEqual(args['pregrade_suite'], SUITE)
                return suite_response
            if operation == 'free_seat':
                return {'seat': 3}
            self.assertEqual(operation, 'launch')
            self.assertEqual(args['seat'], 3)
            if launch_error:
                raise launch_error
            return {'status': 'submitted'}

        self.dispatch.rpc = Mock(side_effect=rpc)
        self.dispatch.observation = Mock(side_effect=lambda row, spec: row.update(observation='report'))
        raw = dict(self.raw, pregrade_suite=SUITE) if armed else self.raw
        self.dispatch.process(self.row, dict(raw=json.dumps(raw), successful=True, stream='work'), [])
        return [call.args[1] for call in self.dispatch.rpc.call_args_list]

    def test_pending_waits_then_pass_claims_a_seat(self):
        self.assertEqual(self.process(suite_response={'state': 'pending'}), ['stage', 'pregrade_suite'])
        self.assertEqual(self.row['phase'], 'waiting')
        self.assertEqual(self.row['attempts'], [])
        self.assertNotIn('attempted_hashes', self.row)
        self.assertEqual(self.process(suite_response={'state': 'pass'}),
                         ['pregrade_suite', 'free_seat', 'stage', 'launch'])
        self.assertEqual(self.row['phase'], 'submitted')

    def test_unarmed_process_skips_suite_rpc(self):
        self.assertEqual(self.process(armed=False), ['stage', 'free_seat', 'stage', 'launch'])

    def test_suite_refusals_propagate_before_seat_selection(self):
        for reason in ('suite-new-failure: test_x', 'suite-new-error: test_x',
                       'suite-new-skip: test_x', 'suite-test-missing: test_x',
                       'suite-count-mismatch', 'results-suite-count-discrepancy', 'suite-unavailable'):
            with self.subTest(reason=reason), self.assertRaisesRegex(host.Hold, '^' + reason + '$'):
                self.process(suite_response=host.Hold(reason))
            self.assertEqual(self.dispatch.rpc.call_args.args[1], 'pregrade_suite')
            self.assertEqual(self.row['attempts'], [])

    def test_bad_suite_rpc_response_is_unavailable(self):
        for response in ({'state': 'unknown'}, {'state': 'pending', 'extra': True}, OSError()):
            with self.subTest(response=response), self.assertRaisesRegex(host.Hold, '^suite-unavailable$'):
                self.process(suite_response=response)
            self.assertEqual(self.row['attempts'], [])

    def test_launch_guard_refusal_retains_the_suite_reason(self):
        self.dispatch.hold = Mock()
        self.process(suite_response={'state': 'pass'}, launch_error=host.Hold('suite-unavailable'))
        self.dispatch.hold.assert_called_once_with(self.row, 'suite-unavailable')
        self.assertEqual(self.row['attempts'][0]['status'], 'suite-refused')
