"""BF-4 scratch-only acceptance controls; no live route, agent, or credentials."""

from copy import deepcopy
from dataclasses import replace
import shutil
import unittest
from unittest.mock import patch

import brief_feed as feed
import brief_feed_register as bf3
import conveyor
from brief_feed_repair import RepairQueue


KEY = b'bf4 fixture key only; not a credential'
POLICY = 'a' * 64
BASE = 'b' * 40
CANDIDATE = 'c' * 40
RUBRIC = 'd' * 64
BRIEF = 'e' * 64
MANIFEST = 'f' * 64


def signed(kind, payload):
    return {'payload': payload, 'seal': bf3.seal(KEY, 'bf4-' + kind, payload)}


def finding(**changes):
    row = dict(id='f1', path='src/worker.py', line=12, evidence='1' * 64,
               sequence=['reader-started', 'brief-loaded', 'reader-blocked'],
               reach='real', exception=None, scope=['ordinary'])
    row.update(changes)
    return row


def event(lineage='demo', **changes):
    row = dict(generation=1, policy=POLICY, repo='owner/repo', base=BASE,
               candidate=CANDIDATE, rubric=RUBRIC, lineage=lineage, revision=1,
               attempt='first', package='parent-' + lineage, pin=None,
               brief=BRIEF, manifest=MANIFEST, producer='controller',
               event='blocked-' + lineage, kind='blocked', status='BLOCKED',
               final=True, independent=True, builders=['original-builder'],
               grader=None, findings=[finding()], declared=['ordinary'],
               capabilities=['ordinary'], paths=['src/worker.py'],
               path_classes={'src': ['ordinary']}, chief=False, settled=True,
               prior_grades=0, previous_attempt_failed=False,
               seats_busy=False, design=False, needs_pc=False,
               reason='brief-defect')
    row.update(changes)
    return row


def review(profile):
    return feed.OperatorReview(profile.generation, feed.profile_digest(profile))


class RepairControls(unittest.TestCase):
    def setUp(self):
        self.native = bf3.ScratchQueue.create(KEY)
        self.addCleanup(shutil.rmtree, self.native.root)
        self.profile = feed.Profile(1, 'shadow', POLICY, ('owner/repo',),
                                    ('controller',), '2' * 64)
        self.operator = review(self.profile)
        self.queue = RepairQueue.create(self.native, self.profile, self.operator)
        remote = patch.object(conveyor, 'remote', side_effect=AssertionError('BF-4 must stay offline'))
        remote.start()
        self.addCleanup(remote.stop)

    def invoke(self, method, record):
        answer = getattr(self.queue, method)(signed('event', record))
        self.assertNoLive(answer)
        return answer

    def assertNoLive(self, answer):
        self.assertIs(type(answer['effects']), dict, answer)
        self.assertTrue(answer['effects'], answer)

        def zero(value):
            if type(value) is dict:
                return all(zero(item) for item in value.values())
            return type(value) is int and value == 0

        self.assertTrue(zero(answer['effects']), answer)

    def assertNotEligible(self, answer):
        self.assertNotEqual(answer['state'], 'repair-draft', answer)
        self.assertNoLive(answer)

    def test_preview_no_writes_and_off_ignores_untrusted_input(self):
        before = self.queue.anchor()
        self.assertEqual(self.invoke('preview', event())['state'], 'repair-draft')
        self.assertEqual(self.queue.anchor(), before)
        self.assertIsNone(self.queue.view('demo'))
        self.assertEqual(list((self.native.root / 'packages').iterdir()), [])
        off_profile = replace(self.profile, mode='off')
        off = RepairQueue(self.native, off_profile, review(off_profile))
        answers = [off.preview(object()), off.submit(object())]
        for answer in answers:
            self.assertEqual(answer['state'], 'OFF')
            self.assertNoLive(answer)
        self.assertEqual(self.queue.anchor(), before)

    def test_grade_requires_independent_terminal_evidence_and_real_exception(self):
        common = dict(kind='grade', status='NOT ACCEPT', reason='grade-rejected',
                      grader='independent-grader', prior_grades=1,
                      findings=[finding(exception='next-step')])
        genuine = event(**common)
        self.assertEqual(self.invoke('preview', genuine)['state'], 'repair-draft')
        invalid = (
            {'status': 'RUNNING'}, {'final': False}, {'generation': 2},
            {'independent': False}, {'grader': 'original-builder'}, {'grader': None},
            {'findings': []}, {'findings': [finding()]},
        )
        anchor = self.queue.anchor()
        for edits in invalid:
            with self.subTest(edits=edits):
                self.assertNotEligible(self.invoke('preview', dict(genuine, **edits)))
        forged = signed('event', genuine)
        forged['seal'] = '0' * 64
        self.assertNotEligible(self.queue.submit(forged))
        self.assertNotEligible(self.queue.submit(signed('other', genuine)))
        self.assertNotEligible(self.queue.submit(None))
        self.assertEqual(self.queue.anchor(), anchor)
        self.assertIsNone(self.queue.view('demo'))

    def test_block_and_defective_sources_do_not_admit_infrastructure_failures(self):
        for kind, status, reason in (
            ('blocked', 'BLOCKED', 'staging-defect'),
            ('preflight', 'DEFECTIVE', 'claims-schema'),
        ):
            with self.subTest(kind=kind):
                source = event(kind=kind, status=status, reason=reason,
                               **({'attribution':'brief-defect'} if kind=='preflight' else {}))
                self.assertEqual(self.invoke('preview', source)['state'], 'repair-draft')
        disallowed = (
            ('preflight', 'UNAVAILABLE', 'scratch-unavailable'),
            ('preflight', 'FLAG', 'audit-required'),
            ('blocked', 'BLOCKED', 'code-failure'),
            ('blocked', 'BLOCKED', 'dead-launch'),
            ('blocked', 'BLOCKED', 'failed-transport'),
            ('blocked', 'BLOCKED', 'telemetry-unavailable'),
            ('blocked', 'BLOCKED', 'operator-stop'),
        )
        for kind, status, reason in disallowed:
            with self.subTest(kind=kind, status=status, reason=reason):
                self.assertNotEligible(self.invoke('preview', event(kind=kind, status=status, reason=reason)))
        self.assertIsNone(self.queue.view('demo'))

    def test_injection_only_is_a_named_limit_not_a_followup(self):
        fixture = event(findings=[finding(reach='injection', exception='next-step')])
        answer = self.invoke('preview', fixture)
        self.assertIn(answer['state'], ('no-repair', 'named-limit'), answer)
        self.assertIsNone(self.queue.view('demo'))
        self.assertNotEligible(self.invoke('preview', event(findings=[finding(reach='unverified')])))

    def test_all_five_protected_classes_and_mixed_unknown_scope_hold(self):
        protected = ('sign-in-submit', 'credentials', 'gate-tickets', 'money-movement',
                     'live-config-pins')
        for cls in protected:
            for field in ('declared', 'capabilities', 'path_classes'):
                with self.subTest(cls=cls, field=field):
                    data = [cls] if field != 'path_classes' else {'src': [cls]}
                    result = self.invoke('preview', event(**{field: data}))
                    self.assertEqual(result['state'], 'manual-audit', result)
        for edits in ({'declared': ['ordinary', 'credentials']},
                      {'capabilities': ['unknown-impact']},
                      {'paths': ['unclassified/worker.py'],
                       'findings': [finding(path='unclassified/worker.py')]}):
            with self.subTest(edits=edits):
                result = self.invoke('preview', event(**edits))
                self.assertEqual(result['state'], 'manual-audit', result)
        self.assertIsNone(self.queue.view('demo'))

    def test_replay_is_idempotent_and_modified_same_event_cannot_replace_seed(self):
        source = event()
        self.assertEqual(self.invoke('submit', source)['state'], 'repair-draft')
        row = self.queue.view('demo')
        before = self.queue.anchor()
        row['route'] = 'astra'  # Returned view is a copy, not mutable protected state.
        self.queue = RepairQueue(self.native, self.profile, self.operator)
        self.assertEqual(self.queue.view('demo')['route'], 'sol')
        self.invoke('submit', source)
        self.assertEqual(self.queue.anchor(), before)
        conflicting = dict(source, findings=[finding(line=13)])
        answer = self.invoke('submit', conflicting)
        self.assertEqual(answer['state'], 'held-evidence', answer)
        self.assertEqual(self.queue.view('demo')['seed'], row['seed'])
        self.assertEqual(list((self.native.root / 'packages').iterdir()), [])

    def test_route_selection_and_pc_wait_are_stream_local(self):
        waits = self.invoke('submit', event('parked', needs_pc=True))
        self.assertEqual(waits['state'], 'wait-pc', waits)
        for lineage, changes, route in (('normal', {}, 'sol'),
                                       ('seats', {'seats_busy': True}, 'six'),
                                       ('design', {'design': True}, 'six')):
            with self.subTest(lineage=lineage):
                self.assertEqual(self.invoke('submit', event(lineage, **changes))['state'],
                                 'repair-draft')
                self.assertEqual(self.queue.view(lineage)['route'], route)
        self.assertEqual(self.queue.view('parked')['state'], 'wait-pc')
        self.assertEqual(list((self.native.root / 'packages').iterdir()), [])


from pathlib import Path
from types import SimpleNamespace
import brief_feed_preflight as bf2
import ops
from brief_feed_repair import outcome
from tests import test_brief_feed_bf3 as fixture3


class Rehearsal(unittest.TestCase):
    def setUp(self):
        self.native = bf3.ScratchQueue.create(KEY)
        self.addCleanup(shutil.rmtree, self.native.root)
        self.profile = feed.Profile(1,'shadow',POLICY,('owner/repo',),('controller',),'2'*64)
        self.operator = review(self.profile)
        self.queue = RepairQueue.create(self.native,self.profile,self.operator)
        self.q = self.native  # the landed fixture mount helper uses q
        remote=patch.object(conveyor,'remote',side_effect=AssertionError('no remote transport'))
        remote.start()
        self.addCleanup(remote.stop)

    def native_signed(self,kind,payload):
        return dict(payload=payload,seal=bf3.seal(KEY,kind,payload))

    def row(self,lineage='demo'):
        return self.queue.view(lineage)

    def op(self,kind,fields=None,lineage='demo',**data):
        row=self.row(lineage)
        p=dict(generation=1,policy=POLICY,lineage=lineage,revision=row['revision'],seed=row['seed'])
        p.update(fields or {})
        r=self.queue.apply(kind,signed(kind,p),**data)
        self.assertTrue(all(x==0 for x in r['effects'].values()),r)
        return r

    def assertState(self,r,state):
        self.assertEqual(r['state'],state,r)
        return r

    def reopen(self):
        self.native=bf3.ScratchQueue(self.native.root,KEY)
        self.q=self.native
        self.queue=RepairQueue(self.native,self.profile,self.operator)

    def start(self,lineage='demo',**kw):
        kw.setdefault('base',fixture3.BASE)
        kw.setdefault('paths',['src/settings.py'])
        kw.setdefault('findings',[finding(path='src/settings.py')])
        spec=event(lineage,**kw)
        self.assertState(self.queue.submit(signed('event',spec)),'repair-draft')
        return spec

    def admit(self,lineage='demo',route=None):
        route=route or self.row(lineage)['route']
        q=self.assertState(self.op('reserve',dict(route=route),lineage),'held-effect')
        fields=dict(reservation=q['reservation'],decision='admitted',evidence='9'*64)
        self.assertState(self.op('resolve',fields,lineage),'repair-draft')
        return fields

    def mount(self,name,files):
        return fixture3.RegistrarTests.mount(self,name,files)

    def native_fixture(self,name):
        fixture=SimpleNamespace(profile=self.profile,op=self.operator,
                                mount=self.mount,assertEqual=self.assertEqual)
        return fixture3.RegistrarTests.release(fixture,name)

    def stage(self,name='new-child'):
        # Reuse the landed BF3 artifact fixture, not its test class or its authority.
        prepared,_=self.native_fixture(name)
        args={k:prepared[k] for k in ('policy','stage','brief','citations','inventory','fixture_search','raw')}
        args['policy']=replace(args['policy'], generation=1,policy=POLICY,base=fixture3.BASE)
        b=args['brief']
        code=next(x for x in (args['stage']/'src').glob('settings.py'))
        citations=bf2.parse_json(args['citations'])
        self.assertEqual(citations[0]['blob'],bf2.blob(code.read_bytes()))
        d=bf2.binding(args['policy'],b,args['citations'],args['inventory'],args['fixture_search'])
        rev=bf2.Review('reviewer',d,((1,'gate-line','gate',bf2.sha(b.splitlines()[0]),'supported',
                 'Literal Boolean comparison',(('src/settings.py',1,1),),POLICY),),
                 bf2.sha(args['fixture_search']))
        return args,rev

    def runner(self,c):
        # This is the cloud-only sandbox process result seam. BF2 still
        # projects/validates bytes and BF3 runs the real native registrar.
        tree=Path(c['work_dir'])/c['cwd']
        files={str(p.relative_to(tree)):p.read_bytes() for p in tree.rglob('*') if p.is_file()}
        gates=bf2.lane_ctl._preflight_gates(c,tree,files)
        digest=bf2.lane_ctl.tree_hash(tree,strict=True)
        return dict(tests_run=1,passed=1,failed=0,errors=0,skipped=0,failures=[],ok=True,
                    sandbox='workspace-write',gates=gates,tree_sha256_before=digest,tree_sha256_after=digest)

    def draft(self,args,rev,**overrides):
        p=args['policy']
        mf,snap=bf3.snapshot(args['stage'])
        i=dict(native_id=args['raw']['package_id'],attempt=p.attempt,stream=p.finding,
               input=rev.binding,snapshot=snap,manifest=bf2.digest(mf),order=p.order,brief=bf2.sha(args['brief']))
        d=dict(base=self.row()['base'],candidate=self.row()['candidate'],rubric=self.row()['rubric'],
               writer='writer',reviewer='reviewer',identity=i,declared=['ordinary'],capabilities=['ordinary'],
               paths=['src/settings.py'],path_classes={'src':['ordinary']})
        d.update(overrides)
        return self.op('draft',d,**args)

    def preflight(self,args,rev,seq,audit=None):
        payload=dict(input=rev.binding,sequence=seq,
                     review=bf2.digest([rev.principal,rev.binding,rev.rows,rev.scan]),
                     audit=None if audit is None else bf2.digest(
                         [audit.principal,audit.tuple_digest,audit.decision,audit.flag_receipt]))
        with patch.object(bf2.lane_ctl,'preflight_suite',side_effect=self.runner):
            return self.op('preflight',payload,**args,review=rev,audit=audit)

    def audit(self,decision='approved'):
        f=self.row()['flag']
        return bf2.Audit('five',f['tuple_digest'],decision,f['flag_receipt'])

    def closure(self,rec=None):
        return self.op('closure',dict(operator='five',package=self.row()['package'],pin=self.row()['pin'],
                       record=None if rec is None else bf2.digest(rec), effects_clear=True,readers_fenced=True))

    def prepare(self,args,**overrides):
        row=self.row()
        v=row.get('pass') or dict(tuple_digest='3'*64,audit_sha256='5'*64)
        d=dict(operator='five',tuple=v['tuple_digest'],audit=v['audit_sha256'],
               input=row['draft']['input'],reviewed_manifest=row['draft']['manifest'],
               child=row['draft']['native_id'],event=1)
        d.update(overrides)
        return self.op('prepare',d,**args)

    def registration_args(self,args,*,needs_pc=False):
        row=self.row()
        ch=row['child']
        payload={k:ch[k] for k in ('event','generation','tuple','manifest','snapshot','order')}
        return self.native_signed('release',dict(payload,stream=args['policy'].finding,policy=POLICY,
                                   receipt=bf2.digest(row['pass']),needs_pc=needs_pc))

    def register(self,args,audit,approval=None):
        approval=approval or self.registration_args(args)
        return self.op('register',dict(child=self.row()['child']['id'],tuple=self.row()['child']['tuple'],
                        approval=bf2.digest(approval)),**args,audit=audit,approval=approval)

    def activate(self,**overrides):
        row=self.row()
        p=dict(parent=row['package'],child=row['child']['id'],
               receipt=bf2.digest(row.get('child_receipt')),closure=bf2.digest(row['closure']))
        p.update(overrides)
        return self.op('activate',p)

    def open_draft(self):
        self.start()
        self.admit()
        args,rev=self.stage()
        self.assertState(self.draft(args,rev),'revalidate')
        return args,rev

    def ready_child(self):
        args,rev=self.open_draft()
        self.assertState(self.preflight(args,rev,1),'manual-audit')
        au=self.audit()
        self.assertState(self.preflight(args,rev,2,au),'revalidate')
        self.assertState(self.closure(),'revalidate')
        self.assertState(self.prepare(args),'child-prepared')
        return args,au

    def grade_output(self,*,chief=False):
        art=b'fixture candidate bytes'
        patch_bytes=b'fixture patch evidence'
        test=b'fixture test evidence'
        candidate='e'*40
        packet=bf3.json_bytes(dict(candidate=candidate,test_sha=bf2.sha(test),
            changed_files=[['artifact.py',bf2.sha(art)]],patch_sha=bf2.sha(patch_bytes),focused=1,full=1,repin='none'))
        out=self.mount('output-grade',{'artifact.py':art,'test.json':test,'changes.patch':patch_bytes,'packet.json':packet})
        mf,identity=bf3.snapshot(out)
        row=self.row()
        p=dict(record_id=row['active'],pin=row['current_pin'],tuple=row['child']['tuple'],
               generation=1,issued=100,expires=200,builders=['builder'],repairers=['writer','cowriter'],
               grader='independent',seat=3,needs_pc=False,chief_affected=False,output_manifest=bf2.digest(mf),
               output_snapshot=identity,candidate=candidate,test_path='test.json',test_sha=bf2.sha(test),
               patch_path='changes.patch',packet_path='packet.json',packet_sha=bf2.sha(packet))
        self.assertState(self.op('built',dict(child=p['record_id'],pin=p['pin'],candidate=candidate,
                         packet=p['packet_sha'],test=p['test_sha'],builders=p['builders'],chief=chief)),
                         'held-chief-grade' if chief else 'awaiting-grade')
        return out,p

    def grade(self,out,g,*,saved=False,now=120):
        proof=self.native_signed('grade',g)
        return self.op('grade',dict(grade=bf2.digest(proof),output=g['output_snapshot'],saved=saved),
                       output=out,proof=proof,now=now,saved_intent=saved)

    def settle(self,out,p,intent,result='ACCEPT'):
        proof=self.native_signed('grade',p)
        v=self.native_signed('grade-result',dict(outcome=result,intent=intent,candidate=p['candidate'],
                  grader=p['grader'],record_id=p['record_id'],packet_sha=p['packet_sha']))
        return self.op('settle-grade',dict(grade=bf2.digest(proof),verdict=bf2.digest(v),intent=intent),
                       output=out,proof=proof,verdict=v,now=120)

    def pack(self):
        return sorted(x.name for x in (self.native.root/'packages').glob('*.json'))

    def test_exact_outcome_map(self):
        for payload,want in [
            (dict(outcome='OFF'),'off'),
            (dict(outcome='PASS',reason='strict-pass',route='shadow-receipt'),'revalidate'),
            (dict(outcome='FLAG',reason='citation-unproved',route='audit-required'),'manual-audit'),
            (dict(outcome='FLAG',reason='audit-rejected',route='stop'),'stopped-audit-rejected'),
            (dict(outcome='DEFECTIVE',reason='forbidden-frozen-reconciliation'),'held-policy'),
            (dict(outcome='UNAVAILABLE',reason='stale-audit'),'held-evidence'),
            (dict(outcome='REFUSAL',reason='forbidden-frozen-reconciliation'),'held-evidence'),
            (dict(outcome='FLAG',reason='audit-rejected',route='audit-required'),'held-evidence'),
        ]:
            with self.subTest(payload=payload):
                self.assertEqual(outcome(payload),want)

    def evaluate_bf2(self,args,rev,sequence,prior=None,audit=None):
        # Same captured bytes and sandbox-result seam as the controller path.
        params={k:args[k] for k in ('policy','brief','citations','inventory','fixture_search')}
        with patch.object(bf2.lane_ctl,'preflight_suite',side_effect=self.runner):
            return bf2.evaluate(self.profile,operator=self.operator,snapshot=args['stage'],
                review=rev,run_seq=sequence,prior=prior,audit=audit,**params)

    def test_real_bf2_rejection_is_terminal_across_restart_and_late_pass(self):
        args,rev=self.open_draft()
        missing=replace(rev,rows=(rev.rows[0][:4]+('unproved',)+rev.rows[0][5:],))
        f=self.assertState(self.preflight(args,missing,1),'manual-audit')
        self.assertEqual((f['outcome'],f['outcome_reason']),('FLAG','citation-unproved'))
        first=self.row()['flag']
        f=self.assertState(self.preflight(args,rev,2,self.audit('resolved')),'manual-audit')
        self.assertEqual((f['outcome'],f['outcome_reason']),('FLAG','audit-required'))
        exact_flag=self.row()['flag']
        self.assertNotEqual(exact_flag['tuple_digest'],first['tuple_digest'])
        self.assertEqual(exact_flag['input_digest'],first['input_digest'])
        prior=bf2.PriorFlag(**exact_flag)
        reject=self.audit('rejected')
        approved=replace(reject,decision='approved')
        proof=self.evaluate_bf2(args,rev,3,prior,reject)
        self.assertEqual((proof['outcome'],proof['reason'],proof['route']),
                         ('FLAG','audit-rejected','stop'))
        self.assertEqual(proof['input_digest'],prior.input_digest)
        stale=replace(reject,flag_receipt='0'*64)
        self.assertEqual(self.preflight(args,rev,3,stale)['outcome'],'UNAVAILABLE')
        self.assertEqual(self.row()['flag'],exact_flag)
        spent=self.row()['spent']
        r=self.assertState(self.preflight(args,rev,3,reject),'stopped-audit-rejected')
        self.assertEqual((r['outcome'],r['outcome_reason']),('FLAG','audit-rejected'))
        row=self.row()
        reject_hash=bf2.digest([reject.principal,reject.tuple_digest,reject.decision,reject.flag_receipt])
        self.assertEqual(row['terminal_receipt'],bf2.digest([row['history'][-1]['evidence'],proof,reject_hash]))
        terminal=row['terminal_receipt']
        anchor=self.queue.anchor()
        self.reopen()
        self.assertEqual(self.row()['terminal_receipt'],terminal)
        self.assertState(self.preflight(args,rev,3,reject),'stopped-audit-rejected')
        # Show that the exact late input really can yield strict PASS for
        # the rejected release tuple, not merely the original citation FLAG.
        late=self.evaluate_bf2(args,rev,4,prior,approved)
        self.assertEqual((late['outcome'],late['route']),('PASS','shadow-receipt'))
        self.assertIs(late['audit_satisfied'],True)
        self.assertEqual(late['tuple_digest'],reject.tuple_digest)
        self.assertEqual(late['input_digest'],proof['input_digest'])
        with patch.object(bf2,'evaluate',side_effect=AssertionError('terminal fence runs first')):
            self.assertState(self.preflight(args,rev,4,approved),'stopped-audit-rejected')
        self.assertEqual(self.queue.anchor(),anchor)
        self.assertEqual(self.row()['terminal_receipt'],terminal)
        self.assertIsNone(self.row()['flag'])
        self.assertIsNone(self.row()['active'])
        self.assertEqual(self.row()['spent'],spent)
        self.assertEqual(sum(x['state']=='stopped-audit-rejected' for x in self.row()['history']),1)
        self.assertEqual(self.pack(),[])

    def test_real_bf2_typed_claims_defect_retains_separate_attribution(self):
        args,rev=self.stage()
        brief=args['brief']
        parts=brief.split(b'\x60\x60\x60json\n')
        self.assertEqual(len(parts),2)
        malformed=parts[0]+b'\x60\x60\x60json\n{}\n\x60\x60\x60\n'
        (args['stage']/'BUILD-BRIEF.md').write_bytes(malformed)
        manifest,_=bf3.snapshot(args['stage'])
        args=dict(args,brief=malformed,inventory=bf3.json_bytes(manifest),
                  policy=replace(args['policy'],manifest=tuple(manifest)))
        v=self.evaluate_bf2(args,rev,1)
        self.assertEqual((v['outcome'],v['reason']),('DEFECTIVE','claims-schema'))
        source=event(kind='preflight',status=v['outcome'],reason=v['reason'],
                     attribution='brief-defect',brief=bf2.sha(malformed),
                     manifest=bf2.digest(manifest),paths=['BUILD-BRIEF.md'],
                     path_classes={'BUILD-BRIEF.md':['ordinary']},
                     findings=[finding(path='BUILD-BRIEF.md',line=5,evidence=bf2.digest(v),
                                       sequence=['writer-stage','parse-claims','preflight-defective'])])
        no_attribution=dict(source)
        no_attribution.pop('attribution')
        self.assertState(self.queue.submit(signed('event',dict(no_attribution,event='unattributed'))),'no-repair')
        refusal=dict(source,event='refused',reason='forbidden-frozen-reconciliation')
        self.assertState(self.queue.submit(signed('event',refusal)),'no-repair')
        self.assertIsNone(self.row())
        self.assertState(self.queue.submit(signed('event',source)),'repair-draft')
        self.reopen()
        joined=self.row()['trigger']
        self.assertEqual((joined['status'],joined['reason'],joined['attribution']),
                         ('DEFECTIVE','claims-schema','brief-defect'))
        self.assertEqual(joined['findings'][0]['evidence'],bf2.digest(v))

    def test_running_grade_never_claims_terminal_revision_slot(self):
        running=event(event='grade-running',kind='grade',status='RUNNING',reason='grade-running',
                      final=False,settled=False,findings=[],grader=None)
        self.assertState(self.queue.submit(signed('event',running)),'held-evidence')
        self.assertIsNone(self.row())
        a=self.queue.anchor()
        self.reopen()
        self.assertEqual(self.queue.submit(signed('event',running))['reason'],'duplicate-event')
        self.assertEqual(self.queue.anchor(),a)
        final=event(event='grade-settled',kind='grade',status='NOT ACCEPT',reason='grade-rejected',
                    prior_grades=1,grader='independent',findings=[finding(exception='next-step')])
        self.assertEqual(self.queue.submit(signed('event',dict(final,event='grade-running')))['reason'],
                         'conflicting-event')
        self.assertIsNone(self.row())
        self.assertState(self.queue.submit(signed('event',final)),'repair-draft')
        a=self.queue.anchor()
        seed=self.row()['seed']
        self.assertEqual(self.queue.submit(signed('event',final))['reason'],'duplicate-event')
        self.assertEqual(self.queue.anchor(),a)
        newer=dict(final,event='again')
        self.assertEqual(self.queue.submit(signed('event',newer))['reason'],'stale-or-closed-revision')
        self.assertEqual(self.row()['seed'],seed)
        self.assertEqual(self.row()['trigger'],final)

    def test_initial_actual_bf2_rubric_must_match_controller_rubric(self):
        self.start()
        self.admit()
        args,rev=self.stage()
        changed=replace(args['policy'],rubric='0'*64)
        actual=dict(args,policy=changed)
        new_binding=bf2.binding(changed,actual['brief'],actual['citations'],
                                actual['inventory'],actual['fixture_search'])
        forged_draft_review=replace(rev,binding=new_binding)
        self.assertNotEqual(forged_draft_review.binding,rev.binding)
        self.assertEqual(self.row()['rubric'],args['policy'].rubric)
        with patch.object(bf2,'evaluate',side_effect=AssertionError('must refuse before BF2')):
            check=self.draft(actual,forged_draft_review)
        self.assertEqual((check['state'],check['reason']),('held-evidence','draft-rubric-mismatch'))
        self.assertIsNone(self.row().get('draft'))
        self.assertEqual(self.pack(),[])
        self.assertState(self.draft(args,rev),'revalidate')
        self.assertState(self.preflight(actual,forged_draft_review,1),'held-evidence')
        self.assertState(self.preflight(args,rev,1),'manual-audit')
        self.assertState(self.preflight(args,rev,2,self.audit()),'revalidate')
        self.assertState(self.closure(),'revalidate')
        self.assertEqual(self.prepare(actual)['reason'],'draft-rubric-mismatch')
        self.assertState(self.prepare(args),'child-prepared')

    def test_real_bf2_audit_and_bf3_lost_ack_activate_grade_and_outbox(self):
        args,au=self.ready_child()
        self.assertState(self.activate(),'held-evidence')
        with patch.object(self.native,'_post_record',side_effect=RuntimeError('fixture crash after record')):
            self.assertState(self.register(args,au),'held-evidence')
        self.assertEqual(self.pack(),['new-child.json'])
        self.assertEqual(self.row()['state'],'child-prepared')
        self.reopen()
        with patch.object(self.queue,'_after_native_create',side_effect=RuntimeError('fixture crash after native receipt')):
            self.assertState(self.register(args,au),'held-evidence')
        self.reopen()
        receipt=self.assertState(self.register(args,au),'child-registered-held')['receipt']
        self.assertEqual(self.register(args,au)['receipt'],receipt)
        self.assertIsNone(self.row()['active'])
        self.assertState(self.activate(receipt='0'*64),'held-evidence')
        fields=dict(parent=self.row()['package'],child=receipt['record_id'],receipt=bf2.digest(receipt),
                    closure=bf2.digest(self.row()['closure']))
        self.assertState(self.op('activate',fields),'awaiting-rebuild')
        activation=self.queue.anchor()
        self.reopen()
        self.assertEqual(self.op('activate',fields)['reason'],'duplicate-activation')
        self.assertEqual(self.queue.anchor(),activation)
        self.assertEqual(self.row()['active'],'new-child')
        self.assertEqual(self.row()['superseded'],'parent-demo')
        out,p=self.grade_output()
        self.assertState(self.grade(out,dict(p,grader='writer',seat=2)),'held-evidence')
        self.assertState(self.grade(out,dict(p,grader='builder',seat=2)),'held-evidence')
        intent=self.assertState(self.grade(out,p),'awaiting-grade')['intent']
        self.assertEqual(self.grade(out,p,saved=True)['intent'],intent)
        self.assertState(self.grade(out,dict(p,grader='different')),'held-evidence')
        self.assertState(self.grade(out,p,now=220),'held-evidence')
        old=(out/'artifact.py').read_bytes()
        (out/'artifact.py').write_bytes(b'mutated')
        self.assertState(self.settle(out,p,intent),'held-evidence')
        (out/'artifact.py').write_bytes(old)
        # BF3 binds identity (including mtime/inode); use the original content and identity in a separate trace.
        self.assertNotEqual(bf3.snapshot(out)[1],p['output_snapshot'])

    def test_verified_landing_is_one_inert_instruction(self):
        args,au=self.ready_child()
        self.assertState(self.register(args,au),'child-registered-held')
        self.assertState(self.activate(),'awaiting-rebuild')
        out,p=self.grade_output()
        intent=self.grade(out,p)['intent']
        result=self.assertState(self.settle(out,p,intent),'landing-ready')
        self.assertEqual(result['instruction']['record_id'],'new-child')
        self.reopen()
        self.assertState(self.settle(out,p,intent),'landing-ready')
        with self.native._locked() as ledger:
            self.assertEqual(len(ledger['outbox']),1)
        self.assertEqual(self.pack(),['new-child.json'])

    def test_drift_full_manifest_identity_and_stale_approval(self):
        args,rev=self.open_draft()
        self.assertState(self.closure(),'revalidate')
        self.assertState(self.prepare(args),'held-evidence')
        self.assertState(self.preflight(args,rev,1),'manual-audit')
        self.assertState(self.prepare(args,operator='worker'),'held-evidence')
        wrong=replace(self.audit(),tuple_digest='0'*64)
        self.assertState(self.preflight(args,rev,2,wrong),'held-evidence')
        self.assertState(self.preflight(args,rev,2,self.audit()),'revalidate')
        self.assertState(self.prepare(args,input='0'*64),'held-evidence')
        for field,val in (('base','0'*40),('rubric','0'*64)):
            drift=dict(args,policy=replace(args['policy'],**{field:val}))
            self.assertState(self.prepare(drift),'held-evidence')
        (args['stage']/'extra.md').write_text('unexpected')
        self.assertState(self.prepare(args),'held-evidence')
        (args['stage']/'extra.md').unlink()
        code=args['stage']/'src/settings.py'
        data=code.read_bytes()
        code.write_bytes(b'LIMIT=False\n')
        self.assertState(self.prepare(args),'held-evidence')
        new=code.with_name('replacement')
        new.write_bytes(data)
        new.replace(code)
        self.assertState(self.prepare(args),'held-evidence')
        self.assertEqual(self.pack(),[])

    def test_parent_cancellation_requires_actual_exact_native_record(self):
        old,_=self.native_fixture('registered-parent')
        payload=old['approval']['payload']
        old['approval']=self.native_signed('release',payload)
        r=self.native.register(self.profile,**old)
        self.assertEqual(r['state'],'REGISTERED',r)
        pin=r['receipt']['work_order_pin']
        self.start(package='registered-parent',pin=pin)
        _,rec=self.native._record('registered-parent')
        self.assertState(self.closure(rec),'held-evidence')
        ops.operate('cancel','registered-parent','fixture decision',self.native.root)
        _,settled=self.native._record('registered-parent')
        self.assertEqual(settled['state'],'cancelled')
        self.assertState(self.closure(rec),'held-evidence')
        anchor=self.queue.anchor()
        self.assertState(self.closure(settled),'repair-draft')
        self.assertNotEqual(self.queue.anchor(),anchor)
        _,after=self.native._record('registered-parent')
        self.assertEqual(after,settled)

    def test_f1_hold_before_first_and_creating_replay(self):
        args,au=self.ready_child()
        self.register(args,au)
        self.activate()
        out,g=self.grade_output(chief=True)
        for saved in (False,True):
            with patch.object(self.native,'grade',side_effect=AssertionError('F1 must hold before BF3')):
                self.assertEqual(self.grade(out,g,saved=saved)['reason'],'chief-staffing-unavailable')

    def test_cross_route_hard_cap_survives_restart_duplicate_and_renamed_attempt(self):
        first=self.start(seats_busy=True)
        reserved=self.assertState(self.op('reserve',dict(route='six')),'held-effect')['reservation']
        self.assertState(self.op('resolve',dict(reservation=reserved,decision='unknown',
                                              evidence='9'*64)),'held-effect')
        self.assertState(self.op('reserve',dict(route='astra')),'held-evidence')
        self.assertEqual(self.row()['spent'],0)
        self.reopen()
        self.assertEqual(self.op('reserve',dict(route='six'))['reservation'],reserved)
        admitted=dict(reservation=reserved,decision='admitted',evidence='9'*64)
        self.assertState(self.op('resolve',admitted),'repair-draft')
        self.assertState(self.op('resolve',admitted),'repair-draft')
        order=self.queue.writer_order('demo')
        self.assertEqual((order['ordinal'],order['route']),(1,'six'))
        self.assertEqual(self.row()['spent'],1)
        self.assertState(self.op('fail-attempt',dict(decision='staging-defect',evidence='6'*64,
                    admission=reserved,effects_clear=True)),'awaiting-trigger')
        second=dict(first,revision=2,event='next-event',attempt='second',previous_attempt_failed=True)
        self.assertState(self.queue.preview(signed('event',second)),'held-policy')
        second['findings']=[finding(path='src/settings.py',exception='next-step')]
        self.assertState(self.queue.submit(signed('event',second)),'repair-draft')
        self.assertEqual(self.row()['route'],'astra')
        self.assertState(self.op('reserve',dict(route='sol')),'held-evidence')
        d=self.admit()
        self.assertEqual(self.queue.writer_order('demo')['ordinal'],2)
        self.assertState(self.op('fail-attempt',dict(decision='brief-defect',evidence='6'*64,
                   admission=d['reservation'],effects_clear=True)),'awaiting-trigger')
        self.reopen()
        third=dict(second,revision=3,event='third-event',attempt='relabelled-third')
        self.assertState(self.queue.submit(signed('event',third)),'exhausted')
        self.assertState(self.queue.submit(signed('event',third)),'exhausted')
        self.assertState(self.op('reserve',dict(route='astra')),'held-evidence')
        self.assertEqual(self.row()['spent'],2)
        self.assertEqual(len(self.row()['ancestors']),2)
        self.assertEqual(self.pack(),[])

    def test_only_independently_proved_no_effect_removes_reservation(self):
        self.start()
        first=self.op('reserve',dict(route='sol'))['reservation']
        wrong=dict(reservation='0'*64,decision='no-effect',evidence='9'*64)
        self.assertState(self.op('resolve',wrong),'held-evidence')
        self.assertEqual(self.row()['reservation']['id'],first)
        proper=dict(wrong,reservation=first)
        self.assertState(self.op('resolve',proper),'repair-draft')
        self.assertIsNone(self.row()['reservation'])
        self.assertIsNone(self.queue.writer_order('demo'))
        self.assertEqual(self.row()['spent'],0)
        second=self.op('reserve',dict(route='sol'))['reservation']
        self.assertNotEqual(first,second)
        self.assertState(self.op('resolve',proper),'held-effect')
        self.assertEqual(self.row()['reservation']['id'],second)

    def test_pc_park_can_resume_only_named_stream(self):
        p=event('paused',needs_pc=True)
        self.assertState(self.queue.submit(signed('event',p)),'wait-pc')
        self.start()
        self.admit()
        self.assertEqual(self.row('paused')['spent'],0)
        self.assertState(self.op('pc',dict(receipt='not-proof'),lineage='paused'),'held-evidence')
        self.assertState(self.op('pc',dict(receipt='1'*64),lineage='paused'),'repair-draft')
        self.assertEqual(self.row()['spent'],1)
        self.assertEqual(self.row('paused')['spent'],0)
        self.assertEqual(self.pack(),[])

    def test_five_pause_stop_and_late_result_never_reopens(self):
        p=self.start()
        self.admit()
        command=dict(generation=1,policy=POLICY,operator='five',anchor=self.queue.anchor())
        self.assertState(self.queue.apply('pause',signed('pause',command)),'paused')
        self.assertIsNone(self.queue.writer_order('demo'))
        waiting=event('another')
        self.assertState(self.queue.submit(signed('event',waiting)),'held-policy')
        self.assertIsNone(self.row('another'))
        self.assertState(self.queue.apply('resume',signed('resume',command)),'held-evidence')
        command['anchor']=self.queue.anchor()
        self.assertState(self.queue.apply('resume',signed('resume',command)),'resumed')
        self.assertState(self.queue.submit(signed('event',waiting)),'repair-draft')
        self.assertState(self.op('stop',dict(operator='five',reason='stop-requested')),'stopped-by-five')
        a=self.queue.anchor()
        self.reopen()
        self.assertState(self.op('built',{}),'stopped-by-five')
        self.assertEqual(self.queue.anchor(),a)
        follow=dict(p,revision=2,event='late',previous_attempt_failed=True)
        self.assertState(self.queue.submit(signed('event',follow)),'held-evidence')
        self.assertEqual(self.row()['state'],'stopped-by-five')

    def test_old_generation_and_restored_checkpoint_cannot_authorize_resume(self):
        start=self.queue.anchor()
        spec=self.start()
        current=self.queue.anchor()
        self.reopen()
        self.assertState(self.queue.submit(signed('event',event('late')),anchor=start),'held-evidence')
        self.assertState(self.queue.submit(signed('event',dict(spec,generation=2))),'held-evidence')
        stale=deepcopy(current)
        stale['sequence']=True
        self.assertState(self.queue.submit(signed('event',event('late')),anchor=stale),'held-evidence')
        # A throwaway scratch restore of an old valid signed slot is detected
        # against the independently held current anchor, not its own bytes.
        for path in self.queue.root.glob('s-*.json'):
            if path.name!='s-00000000.json':
                path.unlink()
        self.reopen()
        self.assertEqual(self.queue.anchor(),start)
        self.assertState(self.queue.submit(signed('event',event('late')),anchor=current),'held-evidence')
        self.assertIsNone(self.row('late'))

    def test_writer_cannot_widen_or_change_governing_tuple(self):
        self.start()
        self.admit()
        args,v=self.stage()
        for field,digest in (('base','0'*40),('candidate','0'*40),('rubric','0'*64)):
            self.assertState(self.draft(args,v,**{field:digest}),'held-evidence')
        self.assertState(self.draft(args,v,writer='outside'),'held-evidence')
        self.assertState(self.draft(args,v,capabilities=['live-config-pins']),'manual-audit')
        self.assertIsNone(self.row().get('draft'))
        self.assertEqual(self.pack(),[])

    def test_repin_check_at_release_rejects_protected_policy(self):
        args,au=self.ready_child()
        broadened=dict(args,policy=replace(args['policy'],capabilities=('live-config-pins',)))
        self.assertState(self.register(broadened,au),'held-evidence')
        self.assertEqual(self.pack(),[])

    def test_foreign_record_blocks_and_never_replaced(self):
        args,au=self.ready_child()
        p=self.native.root/'packages/new-child.json'
        p.write_text('{"package_id":"new-child"}')
        before=p.read_bytes()
        self.assertState(self.register(args,au),'held-evidence')
        self.assertEqual(p.read_bytes(),before)
        self.assertEqual(self.row()['state'],'child-prepared')
        self.assertIsNone(self.row()['active'])

    def test_clone_of_same_parent_cannot_mint_fresh_lineage(self):
        first=self.start()
        self.admit()
        clone=dict(first,lineage='new-label',event='clone',attempt='different-seat')
        self.assertEqual(self.queue.submit(signed('event',clone))['reason'],'foreign-parent')
        self.assertIsNone(self.row('new-label'))
        self.assertEqual(self.row()['spent'],1)

    def test_review_deadline_parks_until_exact_five_renewal(self):
        self.start()
        row=self.row()
        clock='brief_feed_repair.time.time'
        with patch(clock,return_value=row['review_by']+1):
            self.assertEqual(self.op('reserve',dict(route='sol'))['reason'],'review-window-expired')
            r=dict(operator='five',evidence=row['history'][-1]['evidence'],state=row['state'])
            self.assertState(self.op('renew',dict(r,evidence='0'*64)),'held-evidence')
            self.assertState(self.op('renew',r),'repair-draft')
            self.assertState(self.op('reserve',dict(route='sol')),'held-effect')

    def test_real_native_rejection_rehashes_and_unblock_does_not_close(self):
        old,_=self.native_fixture('registered-parent')
        old['approval']=self.native_signed('release',old['approval']['payload'])
        r=self.native.register(self.profile,**old)
        pin=r['receipt']['work_order_pin']
        self.start(package='registered-parent',pin=pin)
        path,rec=self.native._record('registered-parent')
        rec['state']='blocked'
        rec['events']=[dict(event='needs-Five',state='blocked',previous_state='briefed')]
        rec['work_orders']['build']['intent']={'fixture':True}
        conveyor.atomic(path,rec)
        with self.assertRaisesRegex(ValueError,'unresolved launch intent'):
            ops.operate('cancel','registered-parent','fixture decision',self.native.root)
        self.assertState(self.closure(rec),'held-evidence')
        del rec['work_orders']['build']['intent']
        rec['work_orders']['build']['state']='running'
        conveyor.atomic(path,rec)
        with self.assertRaisesRegex(ValueError,'work order in flight'):
            ops.operate('cancel','registered-parent','fixture decision',self.native.root)
        del rec['work_orders']['build']['state']
        conveyor.atomic(path,rec)
        ops.operate('unblock','registered-parent','fixture decision',self.native.root)
        _,open_rec=self.native._record('registered-parent')
        self.assertEqual(open_rec['state'],'briefed')
        self.assertState(self.closure(open_rec),'held-evidence')
        with self.assertRaisesRegex(ValueError,'built or grading'):
            ops.operate('reject','registered-parent','fixture decision',self.native.root)
        open_rec['state']='built'
        open_rec['awaiting_five']=True
        conveyor.atomic(path,open_rec)
        with self.assertRaisesRegex(ValueError,'manifest or artifact directory missing'):
            ops.operate('reject','registered-parent','fixture decision',self.native.root)
        with self.native._locked():
            conveyor.store_deliverable_manifest(open_rec,str(old['stage']),{'BUILD-BRIEF.md':bf2.sha(old['brief'])})
            conveyor.atomic(path,open_rec)
        with patch.object(conveyor,'remote',return_value={'ok':False,'reason':'fixture drift'}) as bad:
            with self.assertRaisesRegex(ValueError,'fixture drift'):
                ops.operate('reject','registered-parent','fixture decision',self.native.root)
            bad.assert_called_once()
        self.assertState(self.closure(self.native._record('registered-parent')[1]),'held-evidence')
        with patch.object(conveyor,'remote',return_value={'ok':True}) as good:
            ops.operate('reject','registered-parent','fixture decision',self.native.root)
            self.assertEqual(good.call_args.args[0]['op'],'rehash-deliverables')
        _,settled=self.native._record('registered-parent')
        self.assertState(self.closure(settled),'repair-draft')
        self.assertEqual(self.native._record('registered-parent')[1],settled)

    def test_real_not_accept_settlement_releases_only_a_fresh_exception(self):
        args,au=self.ready_child()
        self.register(args,au)
        self.activate()
        out,p=self.grade_output()
        intent=self.grade(out,p)['intent']
        self.assertState(self.settle(out,p,intent,'NOT ACCEPT'),'awaiting-trigger')
        self.assertState(self.settle(out,p,intent),'held-evidence')
        row=self.row()
        e=event(base=fixture3.BASE,revision=2,attempt='second',package=row['current_package'],
                pin=row['current_pin'],event='verified-second',candidate=p['candidate'],
                kind='grade',status='NOT ACCEPT',reason='grade-rejected',builders=p['builders'],
                grader=p['grader'],prior_grades=1,previous_attempt_failed=True,
                paths=['src/settings.py'],findings=[finding(path='src/settings.py')])
        self.assertState(self.queue.preview(signed('event',e)),'held-policy')
        e['findings']=[finding(path='src/settings.py',exception='next-step')]
        self.assertState(self.queue.preview(signed('event',dict(e,grader='not-the-grader'))),'held-evidence')
        self.assertEqual(self.queue.submit(signed('event',e))['route'],'astra')
        self.assertEqual(self.row()['spent'],1)

    def test_registrar_pc_wait_and_same_approval_replay(self):
        args,au=self.ready_child()
        approval=self.registration_args(args,needs_pc=True)
        self.assertState(self.register(args,au,approval),'wait-pc')
        self.assertEqual(self.pack(),[])
        self.start('other')
        self.assertEqual(self.row('other')['route'],'sol')
        self.assertState(self.op('pc',dict(receipt='1'*64)),'child-prepared')
        self.assertState(self.register(args,au),'child-registered-held')
        self.assertState(self.register(args,au,approval),'held-evidence')
        self.assertEqual(self.pack(),['new-child.json'])
