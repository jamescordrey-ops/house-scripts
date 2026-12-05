"""Exercise both observation routes through the shipped host program."""

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from textwrap import dedent
import time
import unittest
from unittest.mock import Mock, patch

import grade_dispatcher as dispatcher
import grade_host as host


FIXTURES = Path(__file__).resolve().parents[2]
BUILDER = 'handheld-ts'
GRADE_HOST = 'thinkcentre-ts'
RUN_ID = 'fixture-run'
RANDOM_BYTES = 71_000_000
LOCAL_PROBE_ARGV = ['--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
                    '--die-with-parent', '--unshare-net', 'true']


# This wrapper records checklist entry and checks the production command's argv.
# It delegates to native bwrap where available and runnable in this test seat.
BWRAP_WRAPPER = dedent("""    import fcntl
    import json
    import os
    from pathlib import Path
    import subprocess
    import sys

    argv = sys.argv[1:]
    if '--chdir' not in argv:
        assert argv in (['--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
                         '--die-with-parent', '--unshare-net', 'true'],
                        ['--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
                         '--die-with-parent', 'true']), argv
        if '--unshare-net' in argv and os.environ.get('FIXTURE_NETNS_UNAVAILABLE'):
            sys.exit(1)
        if os.environ.get('FIXTURE_NATIVE_BWRAP'):
            os.execv(os.environ['FIXTURE_NATIVE_BWRAP'], ['bwrap', *argv])
        sys.exit(0)

    chdir = argv.index('--chdir')
    view = Path(argv[chdir + 1])
    command = argv[chdir + 2:]
    prefix = ['--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc', '--die-with-parent']
    expected_net = [] if os.environ.get('FIXTURE_EXPECT_FALLBACK') else ['--unshare-net']
    prefix += expected_net
    bind = argv[len(prefix):chdir]
    tree = Path(os.environ['FIXTURE_STAGE']) if bind else view
    assert argv[:chdir] == prefix + (['--ro-bind', str(tree), str(view)] if bind else []), argv
    assert command[:2] == ['python3', '-B'], command
    assert command[3:] == [str(view), '--run-id', 'fixture-run'], command
    if os.environ.get('FIXTURE_SHIPPED_RUNNER_ONLY'):
        runner_base = Path(command[2]).parents[1]
        assert runner_base.parent == Path(os.environ['TMPDIR'])
        assert runner_base.name.startswith('grade-observer-')
    if str(tree) == os.environ['FIXTURE_STAGE']:
        lock = os.open(tree.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                pass
            else:
                raise AssertionError('in-place checklist did not hold the stage lock')
        finally:
            os.close(lock)
    with open(os.environ['FIXTURE_TRACE'], 'a') as trace:
        trace.write(json.dumps(['checklist', str(tree)]) + '\\n')

    native = os.environ.get('FIXTURE_NATIVE_BWRAP')
    if not native:
        command[3] = str(tree)
    invocation = [native, *argv] if native else command
    if os.environ.get('FIXTURE_MUTATE'):
        with subprocess.Popen(invocation, cwd=tree, stdin=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True) as process:
            assert process.stderr.readline().strip() == 'checklist ready'
            (tree / 'artifact.bin').write_bytes(b'y')
            process.stdin.write('continue\\n')
            process.stdin.flush()
            sys.exit(process.wait(timeout=10))
    os.execvp(invocation[0], invocation)
    """)

# Instrument the shipped program's call boundaries without replacing its verify
# implementation. On the in-place route, archive construction is a test failure.
HOST_TRACE = dedent("""    _fixture_verify = verify
    def verify(root, expected=None):
        with open(os.environ['FIXTURE_TRACE'], 'a') as trace:
            trace.write(json.dumps(['verify', str(root), expected]) + '\\n')
        return _fixture_verify(root, expected)

    def _fixture_forbid_archive(*args, **kwargs):
        raise AssertionError('unexpected archive construction')
    tarfile.open = _fixture_forbid_archive
    base64.b64encode = _fixture_forbid_archive

    _fixture_respond = respond
    def respond(operation, args):
        if os.environ.get('FIXTURE_SHIPPED_RUNNER_ONLY'):
            args['observer_base'] = os.environ['FIXTURE_SHIPPED_RUNNER_ONLY']
        return _fixture_respond(operation, args)
    """)


class InPlaceObservationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        native = shutil.which('bwrap')
        cls.native_bwrap = ''
        if native:
            try:
                result = subprocess.run([native, *LOCAL_PROBE_ARGV],
                                        capture_output=True, timeout=3)
            except (OSError, subprocess.SubprocessError):
                return
            if result.returncode == 0:
                cls.native_bwrap = native

    def setUp(self):
        scratch = tempfile.TemporaryDirectory(prefix='inplace-grade-fixture-')
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.stage = self.root / 'grades' / 'package'
        self.stage.mkdir(parents=True)
        self.artifact = self.stage / 'artifact.bin'
        self.artifact.write_bytes(b'x')
        self.trace = self.root / 'trace.jsonl'
        self.trace.touch()
        self.base = self.root / 'trusted'
        checklist = self.base / 'checklist'
        checklist.mkdir(parents=True)
        self.runner = checklist / 'observe.py'
        shutil.copyfile(FIXTURES / 'fixture-observe.py', self.runner)
        rules = checklist / 'rules.json'
        shutil.copyfile(FIXTURES / 'fixture-rules.json', rules)
        rules_pin = host.sha(rules.read_bytes())
        (self.base / 'MANIFEST.sha256').write_text(f'{rules_pin}  checklist/rules.json\n')
        self.pins = {'checklist/observe.py': host.sha(self.runner.read_bytes()),
                     'checklist/rules.json': rules_pin}

        bin_dir = self.root / 'bin'
        bin_dir.mkdir()
        no_bwrap = self.root / 'no-bwrap'
        no_bwrap.mkdir()
        self.no_bwrap = str(no_bwrap)
        bwrap = bin_dir / 'bwrap'
        bwrap.write_text(f'#!{sys.executable}\n{BWRAP_WRAPPER}')
        bwrap.chmod(0o700)
        self.environment = dict(
            PATH=str(bin_dir) + os.pathsep + os.environ.get('PATH', ''),
            FIXTURE_NATIVE_BWRAP=self.native_bwrap,
            FIXTURE_STAGE=str(self.stage),
            FIXTURE_TRACE=str(self.trace),
            PYTHONDONTWRITEBYTECODE='1',
            TMPDIR=str(self.root),
        )
        self.remote_environment = {}
        self.calls = []
        self.replies = []
        self.spec = {'package': 'package', 'run_id': RUN_ID, 'staging': str(self.stage)}
        self.row = {'identity': 'job', 'hash': 'spec', 'grade_host': GRADE_HOST,
                    'event': {'source': 'builder', 'path': str(self.root / 'build' / 'status.txt')}}

    def seal(self):
        (self.stage / host.PIN).write_bytes(host.manifest(self.stage))
        self.row['pin'] = host.verify(self.stage)

    def remote(self, source, program):
        helper, request = program.rsplit('\nprint(json.dumps(respond(', 1)
        operation = request.split(',', 1)[0].strip("'")
        self.calls.append((source['host'], operation))
        if operation == 'observe_in_place':
            helper += '\n' + HOST_TRACE
        result = subprocess.run([sys.executable, '-'],
                                input=helper + '\nprint(json.dumps(respond(' + request,
                                env=dict(os.environ, **self.remote_environment),
                                capture_output=True, check=True, text=True, timeout=45)
        data = json.loads(result.stdout)
        self.replies.append(data)
        return result.stdout

    def observe(self, name, *, hold=None, row=None, local_mode='unshared'):
        watcher = Mock()
        watcher.directory = self.root / name
        watcher.directory.mkdir()
        watcher.state = {}
        watcher.clock.return_value = 123
        watcher.config = {
            'sources': [
                {'id': 'builder', 'host': BUILDER, 'grade_builder_seat': 1},
                {'id': 'alternate', 'host': GRADE_HOST, 'grade_builder_seat': 2},
            ],
            'grade_dispatch': dict(home=str(self.root), staging_root=str(self.stage.parent),
                                   observer_base=str(self.base), observer_pins=self.pins),
        }
        row = dict(self.row if row is None else row)
        directory = watcher.directory / 'grade-observations'
        record = directory / 'job-spec.json'
        with patch.dict(os.environ, self.environment):
            grade = dispatcher.GradeDispatcher(
                watcher, remote=self.remote,
                capability_probe=lambda: {'mode': local_mode, 'bwrap': 'present', 'netns': 'ok'},
            )
            if hold is None:
                grade.observation(row, self.spec)
                self.assertEqual(str(record), row['observation'])
            else:
                with self.assertRaisesRegex(host.Hold, f'^{hold}$'):
                    grade.observation(row, self.spec)
                self.assertNotIn('observation', row)
        routes = [call.kwargs['route'] for call in watcher.log.call_args_list
                  if call.args == ('grade-observer-route',)]
        self.assertEqual(sorted([record, directory / 'PILOT-LOG.md']), sorted(directory.iterdir()))
        return record.read_bytes(), (directory / 'PILOT-LOG.md').read_bytes(), routes

    def events(self):
        return [json.loads(line) for line in self.trace.read_text().splitlines()]

    def test_headline_large_incompressible_tree(self):
        self.artifact.unlink()
        self.stage.rmdir()
        source = self.root / 'build-inputs'
        source.mkdir()
        (source / 'RESULTS.md').write_text('Fixture results\n')
        (source / 'grade-brief.md').write_text('# Fixture grade brief\n')
        with (source / 'artifact.bin').open('wb') as artifact:
            remaining = RANDOM_BYTES
            while remaining:
                length = min(remaining, 1024 * 1024)
                artifact.write(os.urandom(length))
                remaining -= length
        staged = host.stage(dict(staging=str(self.stage), staging_root=str(self.stage.parent),
                                 stream=str(source), brief='grade-brief.md',
                                 inputs={'artifact.bin': 'artifact.bin', 'RESULTS.md': 'RESULTS.md'}))
        self.row['pin'] = staged['pin']
        size = sum(path.stat().st_size for path in host.children(self.stage))
        self.assertGreater(size, 67_108_864)
        start = time.monotonic()
        with patch.object(dispatcher.tempfile, 'TemporaryDirectory',
                          side_effect=AssertionError('unexpected snapshot temp dir')):
            record, _, routes = self.observe('headline')
        elapsed = time.monotonic() - start
        self.assertEqual('complete', json.loads(record)['status'])
        self.assertEqual(['in-place'], routes)
        self.assertEqual([(GRADE_HOST, 'observe_in_place')], self.calls)
        self.assertEqual([{'report': json.loads(record)}], self.replies)
        verify_event = ['verify', str(self.stage), self.row['pin']]
        self.assertEqual([verify_event, ['checklist', str(self.stage)], verify_event], self.events())
        print(f'headline walk: {size:,} bytes, native bwrap: {bool(self.native_bwrap)}, '
              f'observation: {elapsed:.3f} s', flush=True)

    def test_no_pinned_host_selects_snapshot(self):
        self.seal()
        in_place, pilot, _ = self.observe('in-place')
        row = dict(self.row)
        del row['grade_host']
        snapshot, snapshot_pilot, _ = self.observe('no-pinned-host', row=row)
        self.assertEqual([(GRADE_HOST, 'observe_in_place'), (BUILDER, 'snapshot')], self.calls)
        self.assertEqual('complete', json.loads(snapshot)['status'])
        self.assertEqual((in_place, pilot), (snapshot, snapshot_pilot))
        print(f'clean receipt {hashlib.sha256(snapshot).hexdigest()}, '
              f'PILOT line {hashlib.sha256(pilot).hexdigest()}', flush=True)

    def test_absolute_staging_path_in_record_keeps_snapshot_receipts(self):
        if not self.native_bwrap:
            self.skipTest('native bwrap required for the read-only view')
        brief = self.stage / 'grade-brief.md'
        brief.write_text('# Fixture brief\n')
        (self.stage / 'package.json').write_text(json.dumps({
            'work_dir': '/build-work',
            'work_orders': {'grade': {'brief_path': str(brief),
                                      'brief_sha256': host.sha(brief.read_bytes())}},
        }))
        self.seal()
        in_place, pilot, _ = self.observe('absolute-in-place')
        row = dict(self.row)
        del row['grade_host']
        snapshot, snapshot_pilot, _ = self.observe('absolute-snapshot', row=row)
        self.assertEqual((in_place, pilot), (snapshot, snapshot_pilot))
        self.assertIn({'check': 'brief-identity', 'disposition': None,
                       'evidence': 'work_orders.grade.brief_path: staged brief is absent'},
                      json.loads(in_place)['flags'])
        print(f'absolute-path receipt {host.sha(snapshot)}, PILOT line {host.sha(pilot)}', flush=True)

    def test_remote_without_bwrap_selects_snapshot(self):
        self.seal()
        self.remote_environment['PATH'] = self.no_bwrap
        record, _, routes = self.observe('remote-no-bwrap')
        self.assertEqual([(GRADE_HOST, 'observe_in_place'), (GRADE_HOST, 'snapshot')], self.calls)
        self.assertEqual({'unavailable': True}, self.replies[0])
        self.assertEqual(['in-place', 'snapshot'], routes)
        self.assertEqual('complete', json.loads(record)['status'])
        self.assertTrue(any('snapshot-' in event[1] for event in self.events()))

    def test_remote_net_mismatch_selects_snapshot(self):
        self.seal()
        self.remote_environment['FIXTURE_NETNS_UNAVAILABLE'] = '1'
        record, _, routes = self.observe('net-mismatch')
        self.assertEqual([(GRADE_HOST, 'observe_in_place'), (GRADE_HOST, 'snapshot')], self.calls)
        self.assertEqual(['in-place', 'snapshot'], routes)
        self.assertEqual('complete', json.loads(record)['status'])
        self.assertNotIn('net_isolation', json.loads(record))

    def test_empty_snapshot_directory_selects_snapshot(self):
        (self.stage / 'baseline').mkdir()
        self.seal()
        record, _, routes = self.observe('empty-baseline')
        self.assertEqual([(GRADE_HOST, 'observe_in_place'), (GRADE_HOST, 'snapshot')], self.calls)
        self.assertEqual(['in-place', 'snapshot'], routes)
        self.assertEqual('complete', json.loads(record)['status'])
        self.assertNotIn('snapshot-clean', json.loads(record)['checks_armed'])

    def test_hardlinked_inputs_preserve_snapshot_hold(self):
        os.link(self.artifact, self.stage / 'hardlink.bin')
        self.seal()
        record, _, routes = self.observe('hardlink', hold='observer-unavailable')
        self.assertEqual([(GRADE_HOST, 'observe_in_place'), (GRADE_HOST, 'snapshot')], self.calls)
        self.assertEqual(['in-place', 'snapshot'], routes)
        self.assertEqual({'status': 'unavailable', 'run_id': RUN_ID, 'issue': 'unsafe-observer-snapshot'},
                         json.loads(record))

    def test_watcher_only_trusted_runner_observes_in_place(self):
        self.seal()
        self.remote_environment['FIXTURE_SHIPPED_RUNNER_ONLY'] = str(self.root / 'absent')
        record, _, routes = self.observe('watcher-only-runner')
        self.assertEqual('complete', json.loads(record)['status'])
        self.assertEqual([(GRADE_HOST, 'observe_in_place')], self.calls)
        self.assertEqual(['in-place'], routes)
        self.assertEqual([], list(self.root.glob('grade-observer-*')))

    def test_remote_network_capability_governs_in_place_report(self):
        self.seal()
        self.remote_environment.update(FIXTURE_NETNS_UNAVAILABLE='1', FIXTURE_EXPECT_FALLBACK='1')
        record, pilot, routes = self.observe('remote-fallback', local_mode='unavailable')
        self.assertEqual([(GRADE_HOST, 'observe_in_place')], self.calls)
        self.assertEqual(['in-place'], routes)
        self.assertEqual('unavailable-fallback', json.loads(record)['net_isolation'])
        self.remote_environment['PATH'] = self.no_bwrap
        self.environment['FIXTURE_EXPECT_FALLBACK'] = '1'
        snapshot, snapshot_pilot, snapshot_routes = self.observe('local-fallback', local_mode='fallback')
        self.assertEqual(['in-place', 'snapshot'], snapshot_routes)
        self.assertEqual((record, pilot), (snapshot, snapshot_pilot))
        print(f'network fallback receipt {hashlib.sha256(record).hexdigest()}, '
              f'PILOT line {hashlib.sha256(pilot).hexdigest()}', flush=True)

    def assert_failed_verification(self, issue, *, checklist_ran=False):
        record, _, routes = self.observe('unavailable', hold='observer-unavailable')
        self.assertEqual({'status': 'unavailable', 'run_id': RUN_ID, 'issue': issue},
                         json.loads(record))
        self.assertEqual([(GRADE_HOST, 'observe_in_place')], self.calls)
        self.assertEqual(['in-place'], routes)
        self.assertEqual(checklist_ran, any(event[0] == 'checklist' for event in self.events()))

    def test_unreadable_folder_holds(self):
        self.seal()
        self.stage.chmod(0)
        self.addCleanup(self.stage.chmod, 0o700)
        self.assert_failed_verification('staging-hash-mismatch')

    def test_pinned_file_byte_changed_holds(self):
        self.seal()
        self.artifact.write_bytes(b'y')
        self.assert_failed_verification('staging-hash-mismatch')

    def test_extra_file_holds(self):
        self.seal()
        (self.stage / 'extra').touch()
        self.assert_failed_verification('staging-hash-mismatch')

    def test_removed_file_holds(self):
        self.seal()
        self.artifact.unlink()
        self.assert_failed_verification('staging-hash-mismatch')

    def test_missing_pin_holds(self):
        self.seal()
        (self.stage / host.PIN).unlink()
        self.assert_failed_verification('staging-hash-mismatch')

    def test_wrong_pin_digest_holds(self):
        self.seal()
        self.row['pin'] = '0' * 64
        self.assert_failed_verification('staging-hash-mismatch')

    def test_symlinked_staging_holds(self):
        self.seal()
        alias = self.stage.with_name('alias')
        alias.symlink_to(self.stage, target_is_directory=True)
        self.spec['staging'] = str(alias)
        self.assert_failed_verification('grade-staging-outside-root')

    def test_out_of_root_staging_holds(self):
        self.seal()
        outside = self.root / 'outside'
        self.stage.rename(outside)
        self.spec['staging'] = str(outside)
        self.assert_failed_verification('grade-staging-outside-root')

    def test_change_during_checklist_holds(self):
        self.seal()
        self.runner.write_text(dedent("""\
            import json
            import sys

            print('checklist ready', file=sys.stderr, flush=True)
            assert sys.stdin.readline().strip() == 'continue'
            print(json.dumps({'status': 'complete', 'run_id': sys.argv[-1]}))
            """))
        self.pins['checklist/observe.py'] = host.sha(self.runner.read_bytes())
        self.remote_environment['FIXTURE_MUTATE'] = '1'
        self.assert_failed_verification('staging-hash-mismatch', checklist_ran=True)
        self.assertEqual(b'y', self.artifact.read_bytes())
        verify_event = ['verify', str(self.stage), self.row['pin']]
        self.assertEqual([verify_event, ['checklist', str(self.stage)], verify_event], self.events())

    def assert_hold_parity(self, hold, check, status, *, mode='unshared'):
        self.seal()
        place, pilot, routes = self.observe('in-place', hold=hold, local_mode=mode)
        self.remote_environment['PATH'] = self.no_bwrap
        snapshot, snapshot_pilot, snapshot_routes = self.observe('snapshot', hold=hold, local_mode=mode)
        self.assertEqual(['in-place'], routes)
        self.assertEqual(['in-place', 'snapshot'], snapshot_routes)
        self.assertEqual((place, pilot), (snapshot, snapshot_pilot))
        report = json.loads(place)
        self.assertEqual(status, report['status'])
        field = 'flags' if status == 'complete' else 'issues'
        self.assertEqual({check}, {entry['check'] for entry in report[field]})
        print(f'{check} {status} receipt {hashlib.sha256(place).hexdigest()}, '
              f'PILOT line {hashlib.sha256(pilot).hexdigest()}', flush=True)

    def test_snapshot_clean_flag_holds_identically(self):
        baseline = self.stage / 'baseline'
        baseline.mkdir()
        (baseline / 'grade-brief.md').write_text('# Fixture grade brief\n')
        self.assert_hold_parity('observer-snapshot-clean', 'snapshot-clean', 'complete')

    def test_template_flow_flag_holds_identically(self):
        (self.stage / 'package-template.json').write_text('{"sandbox": "invalid"}')
        self.assert_hold_parity('observer-template-flow', 'template-flow', 'complete')

    def test_template_flow_incomplete_holds_identically(self):
        (self.stage / 'package-template.json').write_text('invalid JSON')
        self.assert_hold_parity('observer-enforcing-check-incomplete', 'template-flow', 'incomplete')

    def test_snapshot_clean_incomplete_holds_identically(self):
        # A valid sealed file tree does not naturally make snapshot_clean
        # raise. Feed its incomplete receipt through both transport paths.
        self.runner.write_text(dedent("""\
            import json
            import sys

            print(json.dumps({'status': 'incomplete', 'run_id': sys.argv[-1],
                              'issues': [{'check': 'snapshot-clean', 'error': 'OSError'}]}))
            """))
        self.pins['checklist/observe.py'] = host.sha(self.runner.read_bytes())
        self.assert_hold_parity('observer-enforcing-check-incomplete', 'snapshot-clean', 'incomplete')


if __name__ == '__main__':
    unittest.main()
