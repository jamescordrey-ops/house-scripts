"""Exercise the lane offer RPCs with the Bazzite home alias in a fixture."""
import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import lane_ctl as lane


class ChiefOfferAliasTests(unittest.TestCase):
    def setUp(self):
        base = Path(self.enterContext(TemporaryDirectory())).resolve()
        canonical = base / 'var' / 'home' / 'bazzite'
        canonical.mkdir(parents=True)
        (base / 'home').symlink_to('var/home', target_is_directory=True)
        alias = base / 'home' / 'bazzite'
        self.home = canonical / 'chief-seven'
        self.home.mkdir()
        self.stream = self.home / 'conveyor-offer-x'
        self.work = canonical / 'work'
        self.work.mkdir()
        self.brief = self.work / 'build.md'
        self.raw = b'# fixture build brief\n'
        self.brief.write_bytes(self.raw)
        self.day = time.strftime('%Y-%m-%d')
        (self.home / 'allowance-seven.json').write_text(json.dumps(dict(
            date=self.day, max_concurrent=2, seats=[1, 4], points_sub_budget=12)))
        self.write_state([])
        self.log = self.home / 'launches.jsonl'
        self.log.touch()

        alias_home = alias / self.home.name
        self.alias_home = alias_home
        self.alias_stream = alias_home / self.stream.name
        homes = {('handheld', 'seven'): (str(alias_home), 'seven')}
        self.enterContext(patch.object(lane, 'chief_ingest', SimpleNamespace(HOMES=homes), create=True))
        self.request = dict(machine='handheld', chief='seven', package_id='x',
                            work_dir=str(alias / self.work.name), brief_path=str(alias / self.work.name / self.brief.name),
                            brief_sha256=hashlib.sha256(self.raw).hexdigest(), work_order_pin='a' * 64,
                            sandbox='workspace-write', orders={'build': {'sandbox': 'workspace-write'}},
                            result_paths=['RESULT.md'], dependencies=[], pool=49)
        self.unavailable = {'ok': False, 'reason': 'chief-evidence-unavailable'}

    def observe_launch(self, home, directory=None):
        log = '' if directory is None else json.dumps({'dir': str(directory)}) + '\n'
        self.log.write_text(log)
        homes = {('handheld', 'seven'): (str(home), 'seven')}
        idle = [SimpleNamespace(returncode=0, stdout='', stderr=''),
                SimpleNamespace(returncode=1, stdout='', stderr='no server running on fixture')]
        with patch.object(lane.subprocess, 'run', side_effect=idle) as probe:
            observed = lane.chief_offer_action({**self.request, 'op': 'chief-offer-observe'}, homes)
        return observed, [call.args[0][0] for call in probe.call_args_list]

    def assert_idle_launch_observation(self, home, directory):
        idle, probes = self.observe_launch(home)
        self.assertEqual((idle['ok'], idle['accepted'], idle['liveness']), (True, False, 'none'))
        self.assertEqual(probes, ['systemctl', 'tmux'])
        self.assertEqual(self.observe_launch(home, directory), (idle, probes))

    def write_state(self, running):
        (self.home / 'state-seven.json').write_text(json.dumps(dict(
            day=self.day, running=running, attributed=0, last_reading=49)))

    def offer(self, op, **fields):
        return lane.main({**self.request, **fields, 'op': 'chief-offer-' + op})

    def test_status_reads_aliased_home(self):
        self.assertEqual(self.offer('status'), {'ok': True, 'loaded': False})

    def test_stage_reads_aliased_brief_and_replays_with_canonical_paths(self):
        self.assertEqual(self.offer('stage'), {'ok': True})
        target = self.stream / 'chief-brief.md'
        content = target.read_bytes()
        self.assertTrue(content.endswith(self.raw))
        contract = json.loads(content.split(b'\n\n')[-2])
        self.assertEqual(contract['work_dir'], str(self.work))
        self.assertEqual(contract['brief_path'], str(self.brief))
        self.assertEqual(self.offer('stage', work_dir=str(self.work), brief_path=str(self.brief)), {'ok': True})
        self.assertEqual(target.read_bytes(), content)
        self.assertEqual(self.offer('stage', brief_sha256='b' * 64), {'ok': False, 'reason': 'brief-hash-mismatch'})

    def test_observe_matches_aliased_launch_beneath_canonical_stream(self):
        (self.stream / 'launch').mkdir(parents=True)
        self.log.write_text(json.dumps({'dir': str(self.alias_stream / 'launch')}) + '\n')
        with patch.object(lane.subprocess, 'run') as probe:
            observed = self.offer('observe')
            probe.assert_not_called()
        self.assertTrue(observed['ok'])
        self.assertTrue(observed['accepted'])
        self.assertEqual(observed['liveness'], 'unknown')
        self.assertIsNone(observed['report'])

    def test_observe_matches_canonical_running_dir_and_returns_canonical_report(self):
        self.stream.mkdir()
        report = self.stream / 'CHIEF-REPORT.md'
        report.write_text('STREAM conveyor-offer-x: COMPLETE\n')
        self.write_state([{'seat': 1, 'unit': 'fixture', 'dir': str(self.work)}])
        with patch.object(lane.subprocess, 'run') as probe:
            observed = self.offer('observe')
            probe.assert_not_called()
        self.assertTrue(observed['ok'])
        self.assertTrue(observed['accepted'])
        self.assertEqual(observed['liveness'], 'unknown')
        self.assertEqual(observed['status'], 'COMPLETE')
        self.assertEqual(observed['report'], str(report))

    def test_observe_ignores_removed_unrelated_launch_directory(self):
        self.stream.mkdir()
        old = self.home / 'retired-stream'
        old.mkdir()
        old.rmdir()
        for home in (self.home, self.alias_home):
            with self.subTest(home=home):
                self.assert_idle_launch_observation(home, home / old.name)

    def test_observe_fails_closed_for_missing_relevant_launch_directory(self):
        self.stream.mkdir()
        for home in (self.home, self.alias_home):
            with self.subTest(home=home):
                self.assertEqual(self.observe_launch(home, home / self.stream.name / 'missing'),
                                 (self.unavailable, []))

    def test_observe_ignores_outside_launch_redirected_into_stream(self):
        self.stream.mkdir()
        old = self.home / 'retired-stream'
        old.symlink_to(self.stream, target_is_directory=True)
        for home in (self.home, self.alias_home):
            with self.subTest(home=home):
                self.assert_idle_launch_observation(home, home / old.name)

    def test_observe_ignores_regular_file_launch_row_under_stream(self):
        self.stream.mkdir()
        (self.stream / 'artifact').touch()
        for home in (self.home, self.alias_home):
            with self.subTest(home=home):
                self.assert_idle_launch_observation(home, home / self.stream.name / 'artifact')

    def test_observe_binds_genuine_launch_directory_under_both_spellings(self):
        (self.stream / 'launch').mkdir(parents=True)
        for home in (self.home, self.alias_home):
            for stream in (self.stream, self.alias_stream):
                with self.subTest(home=home, stream=stream):
                    observed, probes = self.observe_launch(home, stream / 'launch')
                    self.assertEqual((observed['ok'], observed['accepted'], observed['liveness']),
                                     (True, True, 'unknown'))
                    self.assertEqual(probes, [])

    def test_observe_skips_in_stream_redirect_as_evidence_before_activity_scan(self):
        (self.stream / 'launch').mkdir(parents=True)
        (self.stream / 'redirect').symlink_to('launch', target_is_directory=True)
        for home in (self.home, self.alias_home):
            with self.subTest(home=home):
                observed, probes = self.observe_launch(home, home / self.stream.name / 'redirect')
                self.assertEqual(probes, ['systemctl', 'tmux'])
                self.assertEqual(observed, self.unavailable)

    def test_stage_refuses_missing_work_dir(self):
        self.assertEqual(self.offer('stage', work_dir=self.request['work_dir'] + '/missing'), self.unavailable)
        self.assertFalse(self.stream.exists())

    def test_stage_refuses_regular_file_as_work_dir(self):
        self.assertEqual(self.offer('stage', work_dir=self.request['brief_path']), self.unavailable)
        self.assertFalse(self.stream.exists())

    def test_stage_refuses_overlapping_work_and_stream_with_mixed_spellings(self):
        self.assertEqual(self.offer('stage', work_dir=str(self.alias_stream.parent)), self.unavailable)
        self.assertFalse(self.stream.exists())
        (self.stream / 'child').mkdir(parents=True)
        for path in (self.stream, self.alias_stream / 'child'):
            with self.subTest(path=path):
                self.assertEqual(self.offer('stage', work_dir=str(path)), self.unavailable)
                self.assertFalse((self.stream / 'chief-brief.md').exists())

    def test_stage_refuses_redirected_stream_and_brief(self):
        self.stream.symlink_to(self.work, target_is_directory=True)
        self.assertEqual(self.offer('stage'), self.unavailable)
        self.assertFalse((self.work / 'chief-brief.md').exists())
        self.stream.unlink()
        self.brief.rename(self.work / 'other.md')
        self.brief.symlink_to('other.md')
        self.assertEqual(self.offer('stage'), self.unavailable)
        self.assertFalse(self.stream.exists())
