import builtins
import json
import os
from pathlib import Path
import stat
from unittest.mock import patch

import conveyor
from tests.test_conveyor import Scratch


class HistoryTests(Scratch):
    def setUp(self):
        super().setUp()
        self.history = self.root / 'history.jsonl'
        self.shadow = self.root / 'shadow'
        self.shadow.mkdir()
        (self.shadow / 'history.jsonl').write_bytes(b'shadow sentinel\n')
        (self.root / 'events.jsonl').write_bytes(b'event sentinel\n')
        self.record(state='accepted', machine='handheld', work_orders={
            'build': {'job': {'seat': 2, 'job_id': 'audit-job', 'launched_at': 1},
                      'state': 'finished-unverified'}})
        self.package_before = json.loads(self.path.read_bytes())
        real_atomic = conveyor.atomic

        def scratch_atomic(path, value):
            if path == Path('/shadow/conveyor-latest.json'):
                path = self.shadow / 'conveyor-latest.json'
            self.assertTrue(path.is_relative_to(self.root), path)
            real_atomic(path, value)

        for name, replacement in [('atomic', scratch_atomic),
                                  ('run_program', lambda *a, **kw: self.fail('network forbidden'))]:
            mocked = patch.object(conveyor, name, side_effect=replacement)
            mocked.start()
            self.addCleanup(mocked.stop)
        previous_umask = os.umask(0)
        self.addCleanup(os.umask, previous_umask)

    def line(self, marker):
        return (json.dumps({'ts': marker, 'lanes': {
            'handheld/codex/seat2': {'job': 'audit-job', 'state': 'finished-unverified'}}}) + '\n').encode()

    def cycle(self, marker):
        with (patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', None),
              patch.object(conveyor.time, 'time', return_value=marker)):
            result = conveyor.cycle()
        self.assertEqual(result, {'packages': {'pkg': 'accepted'}, 'probed_at': marker})
        for path in (self.root / 'state-latest.json', self.shadow / 'conveyor-latest.json'):
            self.assertEqual(json.loads(path.read_bytes())['probed_at'], marker)
        self.assertEqual(json.loads(self.path.read_bytes()), self.package_before)
        self.assertEqual((self.root / 'events.jsonl').read_bytes(), b'event sentinel\n')
        self.assertEqual((self.shadow / 'history.jsonl').read_bytes(), b'shadow sentinel\n')

    def test_under_cap_accumulates_verbatim_without_rewrite(self):
        with patch.object(conveyor, 'HISTORY_MAX_BYTES', 10000), \
                patch.object(conveyor, 'open', wraps=builtins.open, create=True) as opened:
            for marker in range(100000, 100004):
                self.cycle(marker)
        self.assertEqual(self.history.read_bytes(), b''.join(self.line(m) for m in range(100000, 100004)))
        self.assertEqual([c.args[1] for c in opened.call_args_list if c.args[0] == self.history], ['a'] * 4)

    def test_exact_cap_waits_then_exceeding_keeps_newest_half(self):
        cap = len(self.line(100000)) * 4
        with patch.object(conveyor, 'HISTORY_MAX_BYTES', cap):
            for marker in range(100000, 100004):
                self.cycle(marker)
            self.assertEqual(self.history.stat().st_size, cap)
            self.assertEqual(self.history.read_bytes(), b''.join(self.line(m) for m in range(100000, 100004)))
            self.cycle(100004)
        self.assertEqual(self.history.read_bytes(), b''.join(self.line(m) for m in range(100002, 100005)))
        self.assertLessEqual(self.history.stat().st_size, cap)

    def test_repeated_trims_keep_exact_contiguous_suffix_and_format(self):
        expected, written, trims = [], [], 0
        cap = len(self.line(100000)) * 6
        with patch.object(conveyor, 'HISTORY_MAX_BYTES', cap):
            for marker in range(100000, 100040):
                written.append(self.line(marker))
                expected.append(self.line(marker))
                if sum(map(len, expected)) > cap:
                    expected = expected[len(expected) // 2:]
                    trims += 1
                self.cycle(marker)
                actual = self.history.read_bytes().splitlines(keepends=True)
                self.assertEqual(actual, expected)
                self.assertEqual(actual, written[-len(actual):])
                self.assertEqual(len(actual), len(set(actual)))
                self.assertLessEqual(self.history.stat().st_size, cap)
                for line in actual:
                    value = json.loads(line)
                    self.assertEqual(set(value), {'ts', 'lanes'})
                    self.assertEqual(value['lanes'], {'handheld/codex/seat2': {
                        'job': 'audit-job', 'state': 'finished-unverified'}})
        self.assertGreaterEqual(trims, 5)

    def test_trim_preserves_inode_mode_and_raw_retained_bytes(self):
        lines = [b'{"ts":1,"lanes":{}}\r\n', b'{ "ts":2, "lanes":{} }\r\n',
                 b'{"ts":3,"lanes":{}}\n', b'{ "ts":4,"lanes":{} }\r\n']
        self.history.write_bytes(b''.join(lines))
        self.history.chmod(0o666)
        before = self.history.stat()
        with patch.object(conveyor, 'HISTORY_MAX_BYTES', 1):
            self.cycle(100000)
        after = self.history.stat()
        self.assertEqual(stat.S_IMODE(after.st_mode), stat.S_IMODE(before.st_mode))
        self.assertEqual(self.history.read_bytes(), b''.join(lines[2:]) + self.line(100000))
        self.assertEqual(set(p.name for p in self.root.iterdir()),
                         {'packages', 'shadow', 'events.jsonl', 'history.jsonl', 'drive.lock', 'state-latest.json'})

    def test_read_and_rewrite_open_failures_survive_and_retry(self):
        for failed_mode in ('rb', 'replace'):
            with self.subTest(failed_mode=failed_mode):
                self.history.write_bytes(self.line(100000) + self.line(100001))

                def failing_open(path, mode='r', *args, **kwargs):
                    if path == self.history and mode == failed_mode:
                        raise OSError('injected trim failure')
                    return builtins.open(path, mode, *args, **kwargs)

                real_replace = os.replace

                def failing_replace(source, destination):
                    if destination == self.history and failed_mode == 'replace':
                        raise OSError('injected trim failure')
                    return real_replace(source, destination)

                with patch.object(conveyor, 'HISTORY_MAX_BYTES', len(self.line(100000)) * 2):
                    with patch.object(conveyor, 'open', side_effect=failing_open, create=True), \
                            patch.object(conveyor.os, 'replace', side_effect=failing_replace):
                        self.cycle(100002)
                    self.assertEqual(self.history.read_bytes(), b''.join(self.line(m) for m in range(100000, 100003)))
                    self.cycle(100003)
                self.assertEqual(self.history.read_bytes(), self.line(100002) + self.line(100003))

    def test_size_check_failure_survives_and_retries(self):
        self.history.write_bytes(self.line(100000) + self.line(100001))
        real_stat = Path.stat

        def failing_stat(path, *args, **kwargs):
            if path == self.history:
                raise OSError('injected stat failure')
            return real_stat(path, *args, **kwargs)

        with patch.object(conveyor, 'HISTORY_MAX_BYTES', len(self.line(100000)) * 2):
            with patch.object(Path, 'stat', failing_stat):
                self.cycle(100002)
            self.assertEqual(self.history.read_bytes(), b''.join(self.line(m) for m in range(100000, 100003)))
            self.cycle(100003)
        self.assertEqual(self.history.read_bytes(), self.line(100002) + self.line(100003))

    def test_append_failure_still_propagates(self):
        def failing_open(path, mode='r', *args, **kwargs):
            if path == self.history and mode == 'a':
                raise OSError('injected append failure')
            return builtins.open(path, mode, *args, **kwargs)

        with patch.object(conveyor, 'open', side_effect=failing_open, create=True):
            with self.assertRaisesRegex(OSError, 'append failure'):
                conveyor.cycle()
        self.assertFalse(self.history.exists())
