"""Offline BF-3 receipts, native scratch registration, and zero-launch lifecycle."""
from copy import deepcopy
from dataclasses import replace
import json
from pathlib import Path
import shutil
import unittest
from unittest.mock import patch

import brief_feed as feed
import brief_feed_preflight as bf2
import brief_feed_register as bf3
import conveyor


KEY=b'x'*32  # synthetic, never usable in a live route
POL='a'*64
BASE='b'*40


def signed(kind,payload):
    return {'payload':payload,'seal':bf3.seal(KEY,kind,payload)}


class RegistrarTests(unittest.TestCase):
    def setUp(self):
        self.q=bf3.ScratchQueue.create(KEY)
        self.addCleanup(shutil.rmtree,self.q.root)
        self.profile=feed.Profile(1,'shadow',POL,('owner/repo',),('controller',),'c'*64)
        self.op=feed.OperatorReview(1,feed.profile_digest(self.profile))

    def mount(self,name,files):
        p=self.q.root/name
        p.mkdir(mode=0o700)
        for f,b in files.items():
            (p/f).parent.mkdir(parents=True,exist_ok=True)
            (p/f).write_bytes(b)
        return p

    def release(self,name='demo',stream=None,event=1,*,needs_pc=False,protected=False):
        stage_name='stage-'+name
        suite=dict(cwd='src',command=list(bf2.COMMAND),tests_run=1,passed=1,failed=0,
                   errors=0,skipped=0,failures=[])
        claims={'suite':suite,'frozen_tests':[],'behavior_changes':[],
                'gates':[dict(name='gate',code_ref={'path':'src/settings.py','symbol':'LIMIT'},
                              expected=True)]}
        line='# The approved gate value is true'
        doc=(line+'\n'+bf2.HEAD+'\n- gate-line\n'+bf2.native.HEADING+'\n```json\n'
             +bf3.json_bytes(claims).decode()+'\n```\n').encode()
        files={'BUILD-BRIEF.md':doc,'GRADE.md':b'# Fixture grade\n',
               'src/settings.py':b'LIMIT = True\n','src/tests/test_gate.py':b'# bf3_fixture_token\n',
               'approved-extra.txt':b'unchanged extra'}
        stage=self.mount(stage_name,files)
        orders={}
        for phase,label in [('build','BUILD-BRIEF.md'),('grade','GRADE.md')]:
            orders[phase]=dict(brief_path=str(stage/label),brief_sha256=bf2.sha(files[label]),
                               dependencies=[],result_paths=[phase+'-result.md'])
        raw=dict(package_id=name,driver='conveyor',family='codex',machine='pc',
                 sandbox='workspace-write',model=conveyor.FAMILY_MODELS['codex'][0],
                 effort='medium',timeout_s=60,grade_follows=True,seat_pool=[1,2,3],
                 work_dir=str(stage),work_orders=orders)
        if protected:
            raw['safety_path']=True
        mf,snap=bf3.snapshot(stage)
        policy=bf2.Policy(1,POL,'d'*64,'owner/repo',BASE,stream or name,'attempt',
                ('src/settings.py',),('writer','cowriter'),('reviewer',),'five',tuple(mf),
                (),('src/tests/test_gate.py',),('bf3_fixture_token',),(),(),
                (('gate','src/settings.py','LIMIT','true'),),
                'src','offline-unittest-v1',bf3.native_order_digest(raw),('ordinary',),
                (('src','ordinary'),),('credentials',) if protected else (),())
        cit=bf3.json_bytes([dict(id='gate-line',kind='gate',line=1,path='src/settings.py',
                      start=1,end=1,commit=BASE,blob=bf2.blob(files['src/settings.py']),
                      proves='Literal Boolean gate value')])
        inv=bf3.json_bytes(mf)
        scan=bf3.json_bytes(dict(count=len(mf),inventory=bf2.digest(mf),entries=list(policy.entries),
             queries=list(policy.queries),matches=[['src/tests/test_gate.py',1,'bf3_fixture_token','fixture']],
             limits='lexical-only; dynamic edges require independent review'))
        key=bf2.binding(policy,doc,cit,inv,scan)
        rv=bf2.Review('reviewer',key,((1,'gate-line','gate',bf2.sha(line.encode()),'supported',
                          'Literal Boolean comparison',(('src/settings.py',1,1),),POL),),bf2.sha(scan))
        def runner(c):
            tree=Path(c['work_dir'])/c['cwd']
            captured={str(f.relative_to(tree)):f.read_bytes() for f in tree.rglob('*') if f.is_file()}
            gates=bf2.lane_ctl._preflight_gates(c,tree,captured)
            sha=bf2.lane_ctl.tree_hash(tree,strict=True)
            return dict({k:suite[k] for k in (*bf2.COUNTS,'failures')},ok=True,
                        sandbox='workspace-write',gates=gates,tree_sha256_before=sha,tree_sha256_after=sha)
        args=dict(operator=self.op,policy=policy,brief=doc,citations=cit,inventory=inv,
                  fixture_search=scan,snapshot=stage,review=rv)
        audit=None
        with patch.object(bf2.lane_ctl,'preflight_suite',side_effect=runner):
            verdict=bf2.evaluate(self.profile,**args,run_seq=1)
            first=verdict
            if protected:
                self.assertEqual(verdict['outcome'],'FLAG',verdict)
                prior=bf2.PriorFlag(*(verdict[k] for k in
                    ('input_digest','tuple_digest','flag_receipt','sequence')))
                audit=bf2.Audit('five',prior.tuple_digest,'approved',prior.flag_receipt)
                verdict=bf2.evaluate(self.profile,**args,run_seq=2,prior=prior,audit=audit)
        self.assertEqual(verdict['outcome'],'PASS',verdict)
        p=dict(event=event,stream=policy.finding,generation=1,policy=POL,
               receipt=bf2.digest(verdict),tuple=verdict['tuple_digest'],
               manifest=bf2.digest(mf),snapshot=snap,order=policy.order,needs_pc=needs_pc)
        return dict(operator=self.op,policy=policy,stage=stage,brief=doc,citations=cit,
                    inventory=inv,fixture_search=scan,raw=raw,verdict=verdict,audit=audit,
                    approval=signed('release',p)),first

    def reg(self,kwargs):
        with patch.object(conveyor,'remote',side_effect=AssertionError('no remote')):
            return self.q.register(self.profile,**kwargs)

    def package_files(self):
        return sorted(x.name for x in (self.q.root/'packages').glob('*.json'))

    def grade_case(self,name='demo',**changed):
        reg,_=self.release(name)
        r=self.reg(reg)
        self.assertEqual(r['state'],'REGISTERED',r)
        test=b'fixture build test receipt'
        art=b'candidate bytes'
        patch_b=b'fixture patch'
        candidate='f'*40
        packet=bf3.json_bytes(dict(candidate=candidate,test_sha=bf2.sha(test),
            changed_files=[['artifact.py',bf2.sha(art)]],patch_sha=bf2.sha(patch_b),
            focused=1,full=1,repin='none'))
        out=self.mount('output-'+name,{'artifact.py':art,'test.json':test,
                       'changes.patch':patch_b,'packet.json':packet})
        mf,identity=bf3.snapshot(out)
        p=dict(record_id=name,pin=r['receipt']['work_order_pin'],tuple=r['receipt']['tuple_digest'],
               generation=1,issued=100,expires=200,builders=['builder'],repairers=['repairer'],
               grader='independent',seat=3,needs_pc=False,chief_affected=False,
               output_manifest=bf2.digest(mf),output_snapshot=identity,candidate=candidate,
               test_path='test.json',test_sha=bf2.sha(test),patch_path='changes.patch',
               packet_path='packet.json',packet_sha=bf2.sha(packet))
        p.update(changed)
        return out,p

    def grade(self,out,p,**extras):
        return self.q.grade(self.profile,operator=self.op,ident=p['record_id'],output=out,
                            proof=signed('grade',p),now=120,**extras)

    def test_strict_pass_and_exact_audit_register_once(self):
        k,_=self.release(protected=True)
        r=self.reg(k)
        self.assertEqual(r['state'],'REGISTERED',r)
        self.assertEqual(set(r['receipt']),{'record_id','work_order_pin','tuple_digest','manifest_digest'})
        self.assertEqual(self.reg(k)['state'],'RECOVERED')
        self.assertEqual(self.package_files(),['demo.json'])

    def test_audited_flag_rejected_before_native_create(self):
        k,flag=self.release(protected=True)
        p=k['approval']['payload']|{'receipt':bf2.digest(flag)}
        with patch.object(bf3,'_native_prepare') as native:
            self.assertEqual(self.reg(k|{'verdict':flag,'approval':signed('release',p)})['reason'],
                             'strict-pass-required')
            native.assert_not_called()
        self.assertEqual(self.package_files(),[])

    def test_manifest_restage_draft_extra_and_same_bytes_new_inode(self):
        for name,rel,data,reason in [
            ('draft','BUILD-BRIEF.md',b'# changed draft','restaged-manifest'),
            ('extra','approved-extra.txt',b'changed extra','restaged-manifest'),
            ('inode','approved-extra.txt',b'unchanged extra','restaged-snapshot')]:
            k,_=self.release(name)
            dest=k['stage']/rel
            temp=k['stage']/'replacement';temp.write_bytes(data);temp.replace(dest)
            r=self.reg(k)
            self.assertEqual((r['state'],r['reason']),('HELD',reason),r)
        self.assertEqual(self.package_files(),[])

    def test_restage_at_native_write_boundary_holds(self):
        k,_=self.release()
        real=bf3._native_prepare
        def drift(*args):
            rec,run=real(*args)
            def mutate_then_run(write):
                (k['stage']/'approved-extra.txt').write_bytes(b'late change')
                run(write)
            return rec,mutate_then_run
        with patch.object(bf3,'_native_prepare',side_effect=drift):
            self.assertEqual(self.reg(k)['reason'],'restaged-manifest')
        self.assertEqual(self.package_files(),[])

    def test_wrong_generation_stale_tuple_audit_and_order_hold(self):
        k,_=self.release(protected=True)
        self.assertEqual(self.reg(k|{'policy':replace(k['policy'],generation=2)})['reason'],
                         'policy-generation')
        self.assertEqual(self.reg(k|{'brief':k['brief']+b'\n'})['reason'],'stale-release-tuple')
        self.assertEqual(self.reg(k|{'audit':replace(k['audit'],tuple_digest='0'*64)})['reason'],
                         'audit-required-or-stale')
        self.assertEqual(self.reg(k|{'raw':k['raw']|{'effort':'high'}})['reason'],
                         'native-order-mismatch')

    def test_out_of_order_then_duplicate_replays_without_create(self):
        second,_=self.release('two',stream='same',event=2)
        one,_=self.release('one',stream='same')
        self.assertEqual(self.reg(second)['reason'],'out-of-order')
        self.assertEqual(self.reg(one)['state'],'REGISTERED')
        self.assertEqual(self.reg(second)['state'],'REGISTERED')
        self.assertEqual(self.reg(one)['state'],'RECOVERED')
        self.assertEqual(self.package_files(),['one.json','two.json'])

    def test_crash_after_native_before_receipt_recovers_exact_record(self):
        k,_=self.release()
        with patch.object(self.q,'_post_record',side_effect=RuntimeError('crash')):
            with self.assertRaises(RuntimeError):
                self.reg(k)
        self.assertEqual(self.package_files(),['demo.json'])
        self.q=bf3.ScratchQueue(self.q.root,KEY)
        self.assertEqual(self.reg(k)['state'],'RECOVERED')
        self.assertEqual(self.package_files(),['demo.json'])

    def test_crash_after_receipt_replays_and_foreign_record_refuses(self):
        k,_=self.release()
        store=self.q._store
        def crash(ledger):
            store(ledger)
            if ledger['streams']:
                raise RuntimeError('crash after fsync')
        with patch.object(self.q,'_store',side_effect=crash):
            with self.assertRaises(RuntimeError): self.reg(k)
        self.q=bf3.ScratchQueue(self.q.root,KEY)
        self.assertEqual(self.reg(k)['state'],'RECOVERED')
        k2,_=self.release('foreign')
        file=self.q.root/'packages/foreign.json'
        file.write_text(json.dumps({'package_id':'foreign','work_order_pin':'0'*64}))
        self.assertEqual(self.reg(k2)['reason'],'foreign-pin-collision')
        self.assertEqual(json.loads(file.read_text())['work_order_pin'],'0'*64)

    def test_tampered_protected_receipt_is_not_used(self):
        k,_=self.release()
        self.assertEqual(self.reg(k)['state'],'REGISTERED')
        file=self.q.root/'ledger.json'
        v=json.loads(file.read_text());v['payload']['records']['demo']['manifest']='0'*64
        file.write_text(json.dumps(v))
        self.assertEqual(self.reg(k)['reason'],'receipt-tamper')

    def test_no_writer_builder_repair_or_chief_grade_and_no_replay_without_proof(self):
        out,p=self.grade_case()
        for principal in ['writer','cowriter','builder','repairer']:
            self.assertEqual(self.grade(out,p|{'grader':principal,'seat':2})['reason'],
                             'same-principal-grade')
        self.assertEqual(self.grade(out,p|{'chief_affected':True})['reason'],
                         'chief-staffing-unavailable')
        self.assertEqual(self.grade(out,p,saved_intent=True)['reason'],'stale-saved-intent')
        ok=self.grade(out,p)
        self.assertEqual(ok['state'],'READY',ok)
        self.assertEqual(self.grade(out,p,saved_intent=True)['state'],'RECONCILE')
        r=self.q.grade(self.profile,operator=self.op,ident='demo',output=out,now=120,saved_intent=True)
        self.assertEqual(r['reason'],'grader-proof-unavailable')
        self.assertEqual(ok['effects'],dict.fromkeys(bf3.EFFECTS,0))

    def test_output_mutation_missing_packet_and_exact_outbox_once(self):
        out,p=self.grade_case()
        self.assertEqual(self.grade(out,p|{'packet_path':'absent.json'})['reason'],'landing-packet-missing')
        a=self.grade(out,p)
        self.assertEqual(a['state'],'READY',a)
        v=dict(outcome='ACCEPT',intent=a['intent'],candidate=p['candidate'],
               grader=p['grader'],record_id='demo',packet_sha=p['packet_sha'])
        def land(verdict=v):
            return self.q.landing(self.profile,operator=self.op,ident='demo',output=out,
                                  proof=signed('grade',p),verdict=signed('grade-result',verdict))
        self.assertEqual(land(v|{'grader':'writer'})['reason'],'grade-result-mismatch')
        first=land();again=land()
        self.assertEqual((first['state'],again['state']),('OUTBOX','REPLAY'))
        self.assertEqual(first['instruction'],again['instruction'])
        self.assertEqual(first['effects'],dict.fromkeys(bf3.EFFECTS,0))
        (out/'artifact.py').write_bytes(b'mutated')
        self.assertEqual(self.grade(out,p)['reason'],'output-mutation')
        self.assertEqual(land()['reason'],'output-mutation')

    def test_pc_parking_is_per_stream(self):
        a,_=self.release('pc-step',needs_pc=True)
        b,_=self.release('unrelated')
        self.assertEqual(self.reg(a)['state'],'PARKED')
        self.assertEqual(self.reg(b)['state'],'REGISTERED')
        with self.q._locked() as view:
            self.assertEqual(view['parks']['register:pc-step']['reason'],'pc-required')
        self.assertEqual(self.package_files(),['unrelated.json'])

    def test_off_reads_nothing_and_reports_zero_effects(self):
        with patch.object(self.q,'_read_text',side_effect=AssertionError('read off')):
            for action in (self.q.register,self.q.grade,self.q.landing):
                self.assertEqual(action(),bf3.effect_result('OFF','off'))
