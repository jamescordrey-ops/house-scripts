import json
from pathlib import Path
import tempfile
import unittest

from lane_watcher import Watcher, read_local


class ConveyorHandoffWakeTests(unittest.TestCase):
    def setUp(self):
        fixture = tempfile.TemporaryDirectory()
        self.addCleanup(fixture.cleanup)
        self.root = Path(fixture.name)
        self.records = self.root / 'records'
        self.records.mkdir()
        self.state = self.root / 'state'
        self.now = 2000
        self.quiet = 1000
        self.quiet_paths = []
        self.sources = [{'id': 'conveyor', 'kind': 'conveyor', 'path': str(self.records)}]

    def reader(self, spec):
        if spec['kind'] == 'quiet':
            self.quiet_paths.append(spec['path'])
            return self.quiet
        return read_local(spec)

    def watcher(self):
        return Watcher(self.state, {'sources': self.sources, 'shadow': False,
                                    'hooks_transferred': True},
                       reader=self.reader, clock=lambda: self.now)

    def record(self, package, **fields):
        record = dict(package_id=package, state='built', machine='handheld',
                      work_dir=f'/fixture/{package}', updated_at=1000)
        record.update(fields)
        (self.records / f'{package}.json').write_text(json.dumps(record))

    def wakes(self):
        return [event for path in (self.state / 'outbox').glob('*.json')
                for event in json.loads(path.read_text())['events'].values()]

    def test_block_reasons_reach_outbox_once_even_on_first_poll_and_restart(self):
        reasons = ('ASSEMBLY_REFUSED: fixture refused',
                   'grade folder preparation failed: destination-differs')
        self.record('assembly', state='blocked', needs_five=True, grade_handoff=True,
                    blocked_reason=reasons[0], last_event_id='event-a')
        self.record('prepare', state='blocked', needs_five=True,
                    blocked_reason=reasons[1], last_event_id='event-b')
        self.record('informational', state='blocked', blocked_reason='no wake',
                    last_event_id='event-c')
        self.watcher().poll()
        self.watcher().poll()
        self.assertCountEqual(
            [dict(kind='conveyor-needs-five', path='assembly', reason=reasons[0],
                  version='event-a', source='conveyor'),
             dict(kind='conveyor-needs-five', path='prepare', reason=reasons[1],
                  version='event-b', source='conveyor')],
            self.wakes())

    def test_needs_five_identity_uses_package_reason_and_event_across_sources(self):
        self.sources += [dict(self.sources[0], id='other-conveyor-read')]
        self.record('first', state='blocked', needs_five=True,
                    blocked_reason='one', last_event_id='old')
        self.watcher().poll()
        self.record('first', state='blocked', needs_five=True,
                    blocked_reason='one', last_event_id='old', updated_at=2000)
        self.record('second', state='blocked', needs_five=True,
                    blocked_reason='one', last_event_id='old')
        self.watcher().poll()
        self.record('first', state='blocked', needs_five=True,
                    blocked_reason='two', last_event_id='old')
        self.watcher().poll()
        self.record('first', state='blocked', needs_five=True,
                    blocked_reason='two', last_event_id='new')
        self.watcher().poll()
        self.assertCountEqual([('first', 'one', 'old'), ('second', 'one', 'old'),
                               ('first', 'two', 'old'), ('first', 'two', 'new')],
                              [(e['path'], e['reason'], e['version']) for e in self.wakes()])

    def test_built_stall_wakes_only_for_enrolled_record(self):
        self.record('enrolled', grade_handoff=True)
        self.record('not-enrolled')
        self.record('fresh', grade_handoff=True, updated_at=self.now - 900)
        watcher = self.watcher()
        watcher.poll()
        watcher.poll()
        self.assertEqual(['/fixture/enrolled'] * 2, self.quiet_paths)
        self.assertEqual([dict(kind='conveyor-stall', path='enrolled', state='built',
                               version=1000, source='conveyor')], self.wakes())

    def test_built_with_recent_work_activity_does_not_stall(self):
        self.record('enrolled', grade_handoff=True)
        self.quiet = self.now - 900
        self.watcher().poll()
        self.assertEqual(['/fixture/enrolled'], self.quiet_paths)
        self.assertEqual([], self.wakes())
