import copy
import json
from pathlib import Path
import re
import tempfile
import unittest
from unittest.mock import patch

from conveyor import chief_ingest as ci
import conveyor


class ChiefIngest(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        (self.root/'packages').mkdir()
        mocked = patch.object(conveyor,'ROOT',self.root)
        mocked.start()
        self.addCleanup(mocked.stop)
        self.rings, self.packages, self.errors = [], [], {}
        self.response = {}
        self.fail_once = False
        self.home, self.key = ci.HOMES['pc','seven']
        self.dir = f'{self.home}/demo'
        self.path = self.dir+'/CHIEF-REPORT.md'
        self.unit = 'chief-pc-s2-20261116-001253'
        self.snapshot = {'state':{'last_reading':42.0,'attributed':2.0,'running':[]},
                         'state_mark':[1,100,'a'*64], 'launches_mark':[2,100,'b'*64],
                         'launches':[], 'reports':[]}
        self.response['pc','seven'] = self.snapshot

    def remote(self, request):
        if request['op'] == 'chief-stream-read':
            return {'snapshot':copy.deepcopy(self.response[request['machine'],request['chief']])}
        self.rings.append(copy.deepcopy(request))
        if self.fail_once:
            self.fail_once = False
            raise OSError('lost confirmation')
        return {'appended':True}

    def refresh(self):
        self.packages = [json.loads(p.read_text()) for p in (self.root/'packages').glob('*.json')]
        self.errors.clear()
        ci.ingest(self.root,self.packages,self.errors,conveyor.event,self.remote,conveyor.atomic,
                  now=lambda:100)

    def add_launch(self):
        self.snapshot['launches'] = [dict(chief=self.key,unit=self.unit,seat=2,ts=123.0,
            model='gpt-6.2-sol',pool_at_launch=42.0,dir=self.dir,sandbox='danger-full-access')]
        self.snapshot['state']['running'] = [dict(unit=self.unit,seat=2,dir=self.dir,reading_at_launch=42.0)]

    def report(self, status, mtime):
        self.snapshot['reports'] = [dict(path=self.path,status=status,mark=[mtime,10,'c'*64])]

    def test_watermark_tracks_lifecycle_and_never_reopens_settlement(self):
        self.add_launch()
        self.refresh()
        p, = self.packages
        ci.validate_record(p)
        self.assertEqual((p['package_id'],p['state'],p['work_dir']),('chief-stream-seven-demo','building',self.dir))
        self.assertNotIn(p['driver'], conveyor.DRIVEN)
        self.assertEqual(p['events'][0]['evidence']['launches'][0]['sandbox'],'danger-full-access')
        self.snapshot['state']['running'] = []
        self.refresh()
        self.assertEqual(self.packages[0]['state'],'building')  # job end isn't stream finish
        self.assertEqual(self.packages[0]['events'][-1]['event'],'chief-stream-running-ended')
        self.report('BLOCKED',30)
        self.refresh()
        self.assertEqual((self.packages[0]['state'],len(self.rings)),('blocked',1))
        self.report('PARTIAL',31)
        self.refresh()
        self.assertEqual((self.packages[0]['state'],len(self.rings)),('built',2))
        self.assertEqual(self.packages[0]['events'][-1]['evidence']['report_status'],'PARTIAL')
        p = self.packages[0]
        self.assertTrue(p['awaiting_five'])
        del p['awaiting_five']
        with patch.object(ci.time,'time',return_value=100):
            ci.close_event(p,conveyor.event,self.remote,'accepted','operator-accept',actor='five')
        self.assertEqual(len(self.rings),3)
        self.report('COMPLETE',32)
        self.refresh()
        self.assertEqual(self.packages[0]['state'],'accepted')
        self.assertEqual(self.rings[2],self.rings[3])  # stable id after no local close ack
        self.refresh()
        self.assertEqual(len(self.rings),4)
        events = [json.loads(line) for line in (self.root/'events.jsonl').read_text().splitlines()]
        for name in ('chief-stream-blocked','chief-stream-finished','operator-accept'):
            self.assertEqual(sum(e['event']==name for e in events),1)

    def test_seed_no_backlog_ring_and_failed_snapshot_no_watermark_advance(self):
        self.report('COMPLETE',10)
        self.refresh()
        self.assertEqual(self.packages[0]['state'],'built')
        self.assertFalse(self.rings)
        prior = (self.root/'chief-ingest.json').read_bytes()
        self.snapshot['state']['running'] = None
        self.refresh()
        self.assertIn('chief-pc/seven',self.errors)
        self.assertEqual((self.root/'chief-ingest.json').read_bytes(),prior)

    def test_ring_retry_after_lost_ack_uses_same_epoch_and_never_duplicates_record_event(self):
        self.refresh()
        self.report('COMPLETE',30)
        self.fail_once = True
        self.refresh()
        self.refresh()
        self.assertEqual(len(self.rings),2)
        self.assertEqual(*self.rings)
        self.assertEqual(sum(e['event']=='chief-stream-finished' for e in self.packages[0]['events']),1)

    def test_pinned_log_serializer_and_idempotent_single_append(self):
        path = self.root/'ring.log'
        path.write_text('nonring\n')
        line = ci._line('pc',self.path,1794888659384)
        self.assertRegex(line.rstrip('\n'),re.compile(r'^([0-9]+)\.([0-9]{3}) [0-9]{2}:[0-9]{2}:[0-9]{2} RING (\S+) file (.+)$'))
        ci._append_once(str(path),line)
        ci._append_once(str(path),line)
        self.assertEqual(path.read_text(),'nonring\n'+line)
        self.assertEqual(len(set(ci.HOMES) - {ci.AGY_HOME}), 8)

    def test_cycle_board_and_operator_settle_use_the_same_record(self):
        import ops
        from tests.test_chief_ingest_enablement import EMPTY_LOG, NOW, provision, receipt

        shadow = Path('/shadow/conveyor-latest.json')
        actual_atomic = conveyor.atomic

        def atomic(path, value):
            return actual_atomic(self.root / 'shadow.json' if path == shadow else path, value)

        def bounded_transport(request):
            if request.get('phase') == 'identify':
                return {'identity': [1, 1, 0, EMPTY_LOG]}
            return self.remote(request)

        operator = tempfile.TemporaryDirectory()
        self.addCleanup(operator.cleanup)
        protected_root = Path(operator.name)
        self.report('COMPLETE', 10)
        unapproved = provision(protected_root, [])
        with patch.object(conveyor, 'CHIEF_STREAM_INGEST_ENABLED', True), \
                patch.object(conveyor, 'CHIEF_OPERATOR_ROOT', protected_root), \
                patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', None), \
                patch.object(conveyor, 'remote', side_effect=bounded_transport) as wire, \
                patch.object(conveyor, 'atomic', side_effect=atomic), \
                patch.object(conveyor.time, 'time', return_value=NOW):
            self.assertNotIn('chief-stream-seven-demo', conveyor.cycle()['packages'])
            self.assertFalse(any(call.args[0]['op'].startswith('chief-stream-')
                                 for call in wire.call_args_list))
            with patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', unapproved):
                self.assertNotIn('chief-stream-seven-demo', conveyor.cycle()['packages'])
                self.assertEqual(self.rings, [])
            approved = provision(protected_root, [receipt(self.snapshot)])
            with patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', approved):
                doc = conveyor.cycle()
            self.assertEqual(doc['packages']['chief-stream-seven-demo'], 'built')
            self.assertFalse(self.rings)
            ops.operate('accept', 'chief-stream-seven-demo', 'verified fixture', self.root,
                        operator_review_no_manifest=True)
            self.assertEqual(len(self.rings), 1)
            saved = json.loads((self.root / 'packages/chief-stream-seven-demo.json').read_text())
            self.assertEqual(saved['state'], 'accepted')
            self.assertEqual(saved['events'][-1]['event'], 'operator-accept')
            self.assertEqual(saved['events'][-1]['evidence']['chief_report'], self.path)
            self.assertNotIn('work_orders', saved)
            with patch.object(conveyor, 'CHIEF_ROLLOUT_PROFILE', approved):
                self.assertEqual(conveyor.cycle()['packages']['chief-stream-seven-demo'], 'accepted')
            self.assertEqual(self.rings[0], self.rings[1])  # same id on durable outbox retry
