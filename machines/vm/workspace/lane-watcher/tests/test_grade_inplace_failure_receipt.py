"""Compare failure receipts from the two real observation paths."""

import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
from textwrap import dedent
import unittest
from unittest.mock import Mock, patch

import grade_dispatcher as dispatcher
import grade_host as host
from test_grade_inplace import FIXTURES, LOCAL_PROBE_ARGV, RUN_ID


BWRAP_WRAPPER = dedent("""\
    import json
    import os
    import subprocess
    import sys

    args = sys.argv[1:]
    native = os.environ['FIXTURE_NATIVE_BWRAP']
    if '--chdir' not in args:
        sys.exit(subprocess.call([native, *args]) if native else 0)

    chdir = args.index('--chdir')
    view = args[chdir + 1]
    tree = args[args.index('--ro-bind', 2) + 1] if args.count('--ro-bind') == 2 else view
    command = args[chdir + 2:]
    if native:
        command = [native, *args]
    else:
        command[3] = tree
    result = subprocess.run(command, cwd=tree, capture_output=True, text=True)
    with open(os.environ['FIXTURE_TRACE'], 'a') as trace:
        trace.write(json.dumps([tree, result.returncode, result.stderr]) + '\\n')
    sys.stdout.write(result.stdout)
    sys.stderr.write(result.stderr)
    sys.exit(result.returncode)
    """)


class InPlaceFailureReceiptTests(unittest.TestCase):
    def test_nonzero_checklist_exit_has_identical_receipts(self):
        with tempfile.TemporaryDirectory(prefix='inplace-grade-fixture-') as folder:
            root = Path(folder)
            staging = root / 'grades' / 'package'
            staging.mkdir(parents=True)
            (staging / 'artifact').write_text('sealed fixture\n')
            (staging / host.PIN).write_bytes(host.manifest(staging))
            pin = host.verify(staging)

            base = root / 'trusted'
            checklist = base / 'checklist'
            checklist.mkdir(parents=True)
            runner = checklist / 'observe.py'
            runner.write_text('import sys\nprint("fixture checklist", file=sys.stderr)\nraise SystemExit(2)\n')
            rules = checklist / 'rules.json'
            shutil.copyfile(FIXTURES / 'fixture-rules.json', rules)
            pins = {'checklist/observe.py': host.sha(runner.read_bytes()),
                    'checklist/rules.json': host.sha(rules.read_bytes())}
            (base / 'MANIFEST.sha256').write_text(
                f"{pins['checklist/rules.json']}  checklist/rules.json\n")

            native = shutil.which('bwrap')
            mode = host.probe_observer_capability(native)['mode']
            if mode == 'fallback':
                argv = [arg for arg in LOCAL_PROBE_ARGV if arg != '--unshare-net']
                try:
                    subprocess.run([native, *argv], capture_output=True, check=True, timeout=3)
                except (OSError, subprocess.SubprocessError):
                    native = None
            bin_dir = root / 'bin'
            bin_dir.mkdir()
            bwrap = bin_dir / 'bwrap'
            bwrap.write_text(f'#!{sys.executable}\n{BWRAP_WRAPPER}')
            bwrap.chmod(0o700)
            trace = root / 'trace'
            environment = dict(
                PATH=str(bin_dir) + os.pathsep + os.environ.get('PATH', ''),
                FIXTURE_NATIVE_BWRAP=native or '',
                FIXTURE_TRACE=str(trace),
                TMPDIR=str(root),
            )

            def remote(source, program):
                result = subprocess.run([sys.executable, '-'], input=program,
                                        capture_output=True, check=True, text=True, timeout=45)
                return result.stdout

            def observe(route):
                watcher = Mock()
                watcher.directory = root / route
                watcher.directory.mkdir()
                watcher.state = {}
                watcher.config = {
                    'sources': [{'id': 'builder', 'host': 'builder-ts', 'grade_builder_seat': 1}],
                    'grade_dispatch': dict(home=str(root), staging_root=str(staging.parent),
                                           observer_base=str(base), observer_pins=pins),
                }
                row = dict(identity='job', hash='spec', pin=pin, event={'source': 'builder'})
                if route == 'in-place':
                    row['grade_host'] = 'builder-ts'
                grade = dispatcher.GradeDispatcher(watcher, remote=remote)
                with self.assertRaises(host.Hold) as held:
                    grade.observation(row, dict(package='package', run_id=RUN_ID, staging=str(staging)))
                self.assertNotIn('observation', row)
                routes = [call.kwargs['route'] for call in watcher.log.call_args_list
                          if call.args == ('grade-observer-route',)]
                self.assertEqual([route], routes)
                directory = watcher.directory / 'grade-observations'
                return ((directory / 'job-spec.json').read_bytes(),
                        (directory / 'PILOT-LOG.md').read_bytes(), str(held.exception))

            with patch.dict(os.environ, environment):
                in_place = observe('in-place')
                snapshot = observe('snapshot')

            checklist_runs = [json.loads(line) for line in trace.read_text().splitlines()]
            self.assertEqual(2, len(checklist_runs))
            in_place_run, snapshot_run = checklist_runs
            self.assertEqual(str(staging), in_place_run[0])
            self.assertTrue(Path(snapshot_run[0]).name.startswith('snapshot-'))
            for _, code, stderr in checklist_runs:
                self.assertEqual(2, code)
                self.assertIn('fixture checklist\n', stderr)
            self.assertEqual(in_place, snapshot)
            for record, _, hold in (in_place, snapshot):
                self.assertEqual(dict(status='unavailable', run_id=RUN_ID, issue='CalledProcessError'),
                                 json.loads(record))
                self.assertEqual('observer-unavailable', hold)
            backend = f'native bwrap ({mode})' if native else 'wrapper'
            print(f'nonzero exit 2 via {backend}: in-place {host.sha(in_place[0])}, '
                  f'snapshot {host.sha(snapshot[0])}, PILOT {host.sha(in_place[1])}, '
                  f'hold {in_place[2]}', flush=True)
