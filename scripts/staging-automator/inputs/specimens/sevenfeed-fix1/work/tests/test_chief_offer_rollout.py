"""Offline offer-gate rollout. No production transport or state."""
from copy import deepcopy
import unittest
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests.test_core_hardening import record


class ChiefOfferRollout(unittest.TestCase):
    def setUp(self):
        self.pkg = record(grade=True)
        self.pkg['chief_eligible'] = True
        for order in self.pkg['work_orders'].values():
            order['sandbox'] = 'workspace-write'
        self.pkg['work_order_pin'] = c.work_order_pin(self.pkg)
        self.calls, self.events, self.admissions, self.preview = [], [], [], []
        self.rooms = {'seven':False, 'eight':False}
        self.approved = (('handheld','seven'),)
        self.admit = (None, {'used_percent':52})
        self.observed = {'ok':True, 'status':None, 'accepted':False,
                         'liveness':'none', 'activity':'a' * 64}

    def run_step(self, mode='enabled', allowed=None):
        def transport(cfg):
            name = cfg['op']
            self.calls.append((name, cfg['machine'], cfg['chief']))
            if name == 'chief-offer-stage':
                return {'ok':True}
            if name == 'chief-offer-observe':
                return self.observed
            status = self.rooms[cfg['chief']]
            if isinstance(status, Exception):
                raise status
            return {'ok':True,'loaded':status}

        def admission(stage):
            self.admissions.append(stage)
            return self.admit

        def event(p, state, name, **detail):
            self.events.append((name, detail))
            p['state'] = state

        return c.chief_pre_drive(
            self.pkg, mode=mode, allowed_homes=self.approved if allowed is None else allowed,
            diagnostics=self.preview, admission=admission, transport=transport,
            emit=event, park=lambda p, why, **kw: event(p,'blocked','needs-Five',reason=why,**kw),
            now=100)

    def test_disabled_and_invalid_keep_legacy_without_touching_fresh_work(self):
        before = deepcopy(self.pkg)
        for mode in ('disabled', 'unknown'):
            self.assertFalse(self.run_step(mode))
            self.assertEqual(self.pkg,before)
            self.assertFalse(self.calls)
            self.assertFalse(self.events)
        self.assertTrue(self.run_step())
        self.calls.clear()
        self.assertTrue(self.run_step('disabled', allowed=()))
        self.assertEqual(self.calls,[('chief-offer-observe','handheld','seven')])

    def test_shadow_free_room_then_enabled_can_still_stage(self):
        before = deepcopy(self.pkg)
        self.assertFalse(self.run_step('shadow'))
        self.assertEqual(self.pkg,before)
        self.assertFalse(self.events)
        self.assertFalse(self.admissions)
        self.assertEqual(self.calls,[('chief-offer-status','handheld','seven')])
        self.assertEqual(self.preview[-1]['decision'],'would-offer')
        self.assertTrue(self.run_step())
        self.assertEqual(self.pkg['chief_assignment']['chief'],'seven')
        self.assertIn(('chief-offer-stage','handheld','seven'),self.calls)

    def test_shadow_all_early_fallback_paths_are_read_only(self):
        for setup, decision in (
            (lambda: self.pkg.update(chief_eligible=False), 'single-small-package'),
            (lambda: self.pkg.update(work_order_pin='x'), 'invalid-configuration'),
            (lambda: self.pkg.update(work_orders={}), 'invalid-configuration'),
            (lambda: self.rooms.update(seven=True), 'all-chiefs-loaded'),
            (lambda: self.rooms.update(seven=OSError()), 'all-chiefs-loaded'),
            (lambda: self.pkg.update(chief_offer_history=['seven']), 'replacement-chief-loaded'),
        ):
            with self.subTest(decision=decision):
                self.setUp()
                setup()
                before = deepcopy(self.pkg)
                self.assertFalse(self.run_step('shadow'))
                self.assertEqual(self.pkg,before)
                self.assertEqual(self.preview[-1]['decision'],decision)
                self.assertFalse(self.events)
                self.assertFalse(self.admissions)
                self.assertTrue(all(name=='chief-offer-status' for name,*_ in self.calls))

    def test_shadow_existing_assignment_never_replays_or_reclaims(self):
        self.assertTrue(self.run_step())
        for materialized in (False, True):
            with self.subTest(materialized=materialized):
                self.pkg['chief_assignment']['materialized'] = materialized
                prior = deepcopy(self.pkg)
                self.calls.clear()
                self.events.clear()
                self.admissions.clear()
                self.observed['status'] = 'BLOCKED'
                self.assertFalse(self.run_step('shadow'))
                self.assertEqual(self.pkg,prior)
                self.assertFalse(self.calls)
                self.assertFalse(self.events)
                self.assertFalse(self.admissions)

    def test_enabled_never_reads_or_stages_unapproved_home(self):
        self.rooms['seven'] = True
        self.assertFalse(self.run_step())
        self.assertEqual(self.calls,[('chief-offer-status','handheld','seven')])
        self.assertNotIn('chief_assignment',self.pkg)
        self.assertFalse(self.admissions)
        for invalid in ((), (('pc','seven'),), (('handheld','seven'), ('bogus','eight')),
                        'handheld/seven', (('handheld','nine'), ('handheld','ten'))):
            with self.subTest(scope=invalid):
                self.setUp()
                prior = deepcopy(self.pkg)
                self.assertFalse(self.run_step(allowed=invalid))
                self.assertEqual(self.pkg,prior)
                self.assertFalse(self.calls)

    def test_enabled_keeps_out_of_scope_assignment_and_replay_rechecks_admission(self):
        self.assertTrue(self.run_step())
        self.pkg['chief_assignment']['materialized'] = False
        before = deepcopy(self.pkg)
        self.calls.clear()
        self.assertTrue(self.run_step(allowed=(('handheld','eight'),)))
        self.assertEqual(self.pkg,before)
        self.assertFalse(self.calls)
        self.admit = ('pool-cap', {'used_percent':61})
        self.assertTrue(self.run_step())
        self.assertFalse(self.calls)
        self.assertEqual(self.admissions,['build','build'])
        self.assertEqual(self.events[-1][0],'admission-held')
        self.assertFalse(self.pkg['chief_assignment']['materialized'])

    def test_full_home_roster_does_not_expand_offer_roles_even_if_order_changes(self):
        self.rooms['seven'] = True
        with patch.object(c, 'CHIEF_OFFER_ORDER', ('nine','ten','seven','eight')):
            self.assertTrue(self.run_step(allowed=tuple(c.chief_ingest.HOMES)))
        self.assertEqual(self.calls,[('chief-offer-status','handheld','seven'),
                                     ('chief-offer-status','handheld','eight'),
                                     ('chief-offer-stage','handheld','eight')])
        for chief in ('nine','ten'):
            result = lane.chief_offer_action(
                {'op':'chief-offer-status','machine':'handheld','chief':chief}, c.chief_ingest.HOMES)
            self.assertIs(result.get('ok'),False)

    def test_actual_cycle_holds_new_dispatch_in_each_ingest_mode(self):
        from pathlib import Path
        import tempfile
        from tests.test_chief_ingest_enablement import provision, sample

        for mode in ('disabled', 'shadow', 'enabled'):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as scratch:
                root = Path(scratch) / 'queue'
                root.mkdir()
                (root / 'packages').mkdir()
                protected = Path(scratch) / 'operator'
                protected.mkdir(mode=0o700)
                profile = provision(protected, [], mode=mode, homes=self.approved)
                profile['offer'] = 'enabled'
                target = root / 'packages' / 'pkg.json'
                c.atomic(target, deepcopy(self.pkg))
                original = c.atomic
                calls = []

                def emit(path, value):
                    return original(root / 'shadow.json' if path == Path('/shadow/conveyor-latest.json') else path, value)

                def transport(request):
                    op = request['op']
                    calls.append(op)
                    if op == 'chief-offer-status':
                        return {'ok': True, 'loaded': False}
                    if op == 'chief-stream-read':
                        return {'snapshot': sample('handheld', 'seven')}
                    self.fail('unapproved side effect: ' + op)

                with patch.multiple(c, ROOT=root, CHIEF_OPERATOR_ROOT=protected,
                                    CHIEF_ROLLOUT_PROFILE=profile, CHIEF_OFFER_MODE='enabled',
                                    CHIEF_STREAM_INGEST_ENABLED=(mode == 'enabled'),
                                    remote=transport, atomic=emit), \
                     patch.object(c, 'admission_decision', return_value=('pool-cap', {})) as a4:
                    result = c.cycle()
                a4.assert_called_once_with('build')
                self.assertEqual(result['packages'], {'pkg': 'queued'})
                self.assertNotIn('chief-offer-stage', calls)
                self.assertEqual(calls[0], 'chief-offer-status')
                saved = __import__('json').loads(target.read_text())
                self.assertNotIn('chief_assignment', saved)
                build = saved['work_orders']['build']
                self.assertFalse(build.get('intent'))
                self.assertFalse(build.get('attempts'))
                self.assertEqual(build['waiting_reason'], 'pool-cap')
                self.assertEqual([e['event'] for e in saved['events']], ['admission-held'])
