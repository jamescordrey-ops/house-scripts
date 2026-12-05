"""Synthetic protected receipts exercise BF-2, with native sandbox mocked only at its I/O seam."""
from dataclasses import replace
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import brief_feed as feed
import brief_feed_preflight as bf


BASE='b'*40
POL='a'*64
SRC='src/code.py'
TEST='src/tests/test_fixture.py'
FIX='src/fixtures/sibling.txt'
ANCHOR=Path(bf.__file__).with_name('conveyor.py').read_bytes()
ANCHOR_LINES=ANCHOR.decode().splitlines()
NO_CLAIMS_LINE=next(i for i,line in enumerate(ANCHOR_LINES,1)
                   if "w['preflight'] = {'outcome': 'not-verified'" in line)
COMPAT='\n'.join(ANCHOR_LINES[NO_CLAIMS_LINE-2:NO_CLAIMS_LINE+2])
GOOD='The native claimless compatibility path records not-verified and continues.'
BAD='The native claimless compatibility path blocks the driver.'
FILES={SRC:ANCHOR,TEST:b'# bf2_synthetic_fixture_search_key\n',FIX:b'ok'}

def js(x):
    return json.dumps(x,sort_keys=True).encode()

class StrictTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        for p,b in FILES.items():
            (self.root/p).parent.mkdir(parents=True,exist_ok=True)
            (self.root/p).write_bytes(b)
        self.inv=tuple(sorted((k,bf.sha(v)) for k,v in FILES.items()))
        self.profile=feed.Profile(1,'shadow',POL,('owner/repo',),('controller',),'c'*64)
        self.operator=feed.OperatorReview(1,feed.profile_digest(self.profile))
        self.policy=bf.Policy(1,POL,'d'*64,'owner/repo',BASE,'finding','attempt',(SRC,),
                ('writer','repairer'),('reader','writer','repairer'),'five',
                self.inv,(FIX,),(TEST,),('bf2_synthetic_fixture_search_key',),(TEST,),(),
                (('gate',SRC,'GATE','true'),),'src','offline-unittest-v1','e'*64,
                ('ordinary',),(('src','ordinary'),),(),())
        self.baseline=dict(tests_run=1,passed=1,failed=0,errors=0,skipped=0,failures=[])
        self.claims=dict(suite=dict(self.baseline,cwd='src',command=list(bf.COMMAND)),
                         gates=[dict(name='gate',code_ref=dict(path=SRC,symbol='GATE'),expected=True)],
                         frozen_tests=[TEST],behavior_changes=[])
        self.writer=dict(id='fact',kind='behavior',line=1,path=SRC,start=NO_CLAIMS_LINE,end=NO_CLAIMS_LINE+1,
                         commit=BASE,blob=bf.blob(ANCHOR),proves=GOOD)
        self.fscan=js(dict(count=3,inventory=bf.digest(list(self.inv)),entries=[TEST],
                queries=['bf2_synthetic_fixture_search_key'],matches=[[TEST,1,'bf2_synthetic_fixture_search_key','fixture']],
                limits='lexical-only; dynamic edges require independent review'))
        self.mock=patch.object(bf.lane_ctl,'preflight_suite',side_effect=self.suite)
        self.runner=self.mock.start()
        self.addCleanup(self.mock.stop)

    def suite(self,c):
        self.assertEqual(tuple(c['command']),bf.COMMAND)
        self.assertEqual(c['timeout_s'],20)
        self.assertEqual(c['sandbox'],'workspace-write')
        tmp=Path(c['work_dir'])
        self.assertNotEqual(tmp,self.root)
        self.assertEqual({str(x.relative_to(tmp)):x.read_bytes()
                          for x in tmp.rglob('*') if x.is_file()},FILES)
        tree=bf.lane_ctl.tree_hash(tmp/c['cwd'],strict=True)
        return dict(self.baseline,ok=True,sandbox='workspace-write',gates=[dict(name='gate',actual=True)],
                    tree_sha256_before=tree,tree_sha256_after=tree)

    def go(self,*,material=GOOD,claims=None,writer=None,policy=None,verdict=None,
           run=1,prior=None,audit=None,src=None,principal='reader',review=True,transcript=None):
        policy=policy or self.policy
        c=self.claims if claims is None else claims
        doc=(material+'\n'+bf.HEAD+'\n- fact\n'+bf.native.HEADING+'\n```json\n'
             +js(c).decode()+'\n```\n').encode() if transcript is None else transcript
        cit=js([writer or self.writer])
        inv=js(self.inv)
        key=bf.binding(policy,doc,cit,inv,self.fscan)
        # Independent fixture reviewer uses the submitted brief text and
        # pinned code, not writer's interpretation or claimed verdict.
        if verdict is None:
            verdict='contradicted' if ("'outcome': 'not-verified'" in COMPAT
                                       and material==BAD) else 'supported'
        rows=((1,'fact','behavior',bf.sha(material.splitlines()[0].encode()),verdict,
               'Read the native branch, its continuation, and approved scope.',
               ((SRC,NO_CLAIMS_LINE,NO_CLAIMS_LINE+1),(SRC,NO_CLAIMS_LINE-1,NO_CLAIMS_LINE+2)),POL),)
        rv=bf.Review(principal,key,rows,bf.sha(self.fscan)) if review else None
        return bf.evaluate(self.profile,operator=self.operator, policy=policy,brief=doc,
                citations=cit,inventory=inv,fixture_search=self.fscan,snapshot=src or self.root,
                review=rv,run_seq=run,prior=prior,audit=audit)

    def prior(self,out):
        return bf.PriorFlag(out['input_digest'],out['tuple_digest'],out['flag_receipt'],out['sequence'])

    def test_complete_good_and_no_effects(self):
        before={p:(self.root/p).read_bytes() for p in FILES}
        result=self.go()
        self.assertEqual(result['outcome'],'PASS',result)
        self.assertTrue(bf.hexid(result['tuple_digest']))
        self.assertEqual(result['effects']['actual'],dict.fromkeys(bf.SHADOW_EFFECTS,0))
        self.assertEqual(result['effects']['attempted'],dict.fromkeys(bf.SHADOW_EFFECTS,0))
        self.assertEqual(before,{p:(self.root/p).read_bytes() for p in FILES})
        self.runner.assert_called_once()

    def test_valid_false_anchor_and_uncited_instruction(self):
        self.assertEqual(self.go(material=BAD)['reason'],'citation-unsupported')
        self.assertEqual(self.go(material=GOOD+'\nChange a gate quietly.')['reason'],'coverage-gap-or-duplicate')
        self.runner.assert_not_called()
        self.assertEqual(self.go()['outcome'],'PASS')

    def test_bad_commit_span_and_self_verification(self):
        self.assertEqual(self.go(writer=self.writer|{'commit':'c'*40})['reason'],'citation-commit')
        self.assertEqual(self.go(writer=self.writer|{'end':len(ANCHOR_LINES)+1})['reason'],'citation-range')
        self.assertEqual(self.go(principal='writer')['outcome'],'UNAVAILABLE')
        self.assertEqual(self.go(principal='repairer')['outcome'],'UNAVAILABLE')

    def test_missing_sibling_and_extra_and_symlink(self):
        (self.root/FIX).unlink()
        (self.root/'src/sibling.txt').write_text('ok') # same bytes, wrong sibling placement
        self.assertEqual(self.go()['reason'],'inventory-mismatch')
        (self.root/'src/sibling.txt').unlink()
        (self.root/FIX).symlink_to(self.root/SRC)
        self.assertEqual(self.go()['reason'],'snapshot-path-or-kind')

    def test_duplicate_and_traversal_rows(self):
        self.assertFalse(bf.path('src/../outside'))
        with self.assertRaises(bf.Stop):
            bf.manifest([self.inv[0],self.inv[0]],'duplicate')
        self.assertEqual(self.go(writer=self.writer|{'path':'src/../code.py'})['reason'],'citation-path')

    def test_claims_missing_malformed_counts_and_command(self):
        self.assertEqual(self.go(transcript=b'No claims') ['reason'],'claims-block-count')
        self.assertEqual(self.go(claims={'suite':{}})['reason'],'claims-schema')
        suite=self.claims['suite']
        self.assertEqual(self.go(claims=self.claims|{'suite':suite|{'passed':42}})['reason'],'suite-counts')
        self.assertEqual(self.go(claims=self.claims|{'suite':suite|{'command':['echo','passed']}})['reason'],'runner-profile')
        self.runner.assert_not_called()

    def test_frozen_absence_or_unapproved_reconciliation(self):
        self.assertEqual(self.go(policy=replace(self.policy,frozen=('src/tests/missing.py',)))['reason'],'frozen-policy')
        c=self.claims|{'frozen_tests':['src/tests/missing.py']}
        self.assertEqual(self.go(policy=replace(self.policy,frozen=('src/tests/missing.py',)),
                                 claims=c)['reason'],'frozen-test-absent')
        c=self.claims|{'behavior_changes':[dict(id='change',code_paths=[SRC],affected_tests=[TEST],
                                               reconciliations={TEST:'lower the guard'})]}
        self.assertEqual(self.go(claims=c)['reason'],'forbidden-frozen-reconciliation')

    def test_pc_or_verifier_unavailable_without_mutation(self):
        first=bf.capture_tree(self.root)
        self.assertEqual(self.go(review=False)['outcome'],'UNAVAILABLE')
        self.assertEqual(self.go(policy=replace(self.policy,host='pc-only'))['reason'],'required-host-unavailable')
        self.assertEqual(bf.capture_tree(self.root),first)
        self.runner.assert_not_called()

    def test_complete_mandatory_and_uncertain_audit_union(self):
        self.assertEqual(self.go()['classification'],())
        for kind in sorted(bf.CRITICAL):
            self.assertEqual(self.go(policy=replace(self.policy,capabilities=(kind,)))['classification'],(kind,))
        mixed=replace(self.policy,path_classes=(('src','ordinary'),(SRC,'credentials')))
        self.assertEqual(self.go(policy=mixed)['route'],'audit-required')
        uncertain=replace(self.policy,path_classes=())
        self.assertEqual(self.go(policy=uncertain)['classification'],('unknown-impact',))

    def test_audit_cannot_skip_new_pass_and_binding(self):
        flagged=self.go(verdict='unproved')
        prior=self.prior(flagged)
        resolve=bf.Audit('five',prior.tuple_digest,'resolved',prior.flag_receipt)
        self.assertEqual(self.go(verdict='unproved',run=2,prior=prior,audit=resolve)['outcome'],'FLAG')
        fresh=self.go(run=2,prior=prior,audit=resolve)
        self.assertEqual(fresh['reason'],'audit-required')
        exact=self.prior(fresh)
        approve=bf.Audit('five',exact.tuple_digest,'approved',exact.flag_receipt)
        self.assertEqual(self.go(run=3,prior=exact,audit=approve)['outcome'],'PASS')
        self.assertEqual(self.go(run=3)['reason'],'missing-flag-lineage')
        for p in (replace(self.policy,scope=(TEST,)),replace(self.policy,host='pc-only'),
                  replace(self.policy,generation=2),replace(self.policy,order='f'*64)):
            self.assertEqual(self.go(policy=p,run=3,prior=exact,audit=approve)['outcome'],'UNAVAILABLE')
        self.assertEqual(self.go(run=3,prior=exact,audit=replace(approve,principal='writer'))['reason'],'stale-audit')
        self.assertEqual(self.go(run=exact.sequence,prior=exact,audit=approve)['reason'],'stale-flag-revalidate')

    def test_sandbox_unavailable_has_no_pass_receipt(self):
        self.runner.side_effect=None
        self.runner.return_value={'ok':False,'outcome':'unavailable'}
        self.assertEqual(self.go()['reason'],'runner-or-tree-unavailable')

    def test_off_ignores_inputs(self):
        self.assertEqual(bf.evaluate(snapshot=self.root)['outcome'],'OFF')
        self.runner.assert_not_called()


    def gate_fixture(self, code, expected, *, named='src/settings.py'):
        """Measure values through the real native projection/literal reader."""
        for name,data in {'settings.py':b'LIMIT = 2\n','src/settings.py':code}.items():
            (self.root/name).write_bytes(data)
        files={name: data for name,_,data in bf.capture_tree(self.root)}
        self.inv=tuple(sorted((name,bf.sha(data)) for name,data in files.items()))
        search=json.loads(self.fscan)
        search.update(count=len(files),inventory=bf.digest(list(self.inv)))
        self.fscan=js(search)
        self.policy=replace(self.policy,manifest=self.inv,expected_gates=(
            ('gate',named,'LIMIT',json.dumps(expected,sort_keys=True,separators=(',',':'))),))
        self.claims['gates']=[dict(name='gate',code_ref=dict(path=named,symbol='LIMIT'),
                                  expected=expected)]

        def measured(config):
            self.assertEqual(tuple(config['command']),bf.COMMAND)
            tree=Path(config['work_dir'])/config['cwd']
            inputs={str(f.relative_to(tree)):f.read_bytes()
                    for f in tree.rglob('*') if f.is_file()}
            gates=bf.lane_ctl._preflight_gates(config,tree,inputs)
            tree_sha=bf.lane_ctl.tree_hash(tree,strict=True)
            return dict(self.baseline,ok=True,sandbox='workspace-write',gates=gates,
                        tree_sha256_before=tree_sha,tree_sha256_after=tree_sha)

        self.runner.side_effect=measured

    def test_fix_root_gate_cannot_alias_suite_local_file(self):
        self.gate_fixture(b'LIMIT = 1\n',1,named='settings.py')
        result=self.go()
        self.assertEqual((result['outcome'],result['reason']),
                         ('DEFECTIVE','gate-outside-runner-projection'))
        self.runner.assert_not_called()

    def test_fix_suite_local_same_name_exact_value_passes(self):
        self.gate_fixture(b'LIMIT = 1\n',1)
        self.assertEqual(self.go()['outcome'],'PASS')
        self.runner.assert_called_once()

    def test_fix_integer_cannot_satisfy_boolean_gate(self):
        self.gate_fixture(b'LIMIT = 1\n',True)
        self.assertEqual(self.go()['reason'],'gate-mismatch')
        self.runner.assert_called_once()

    def test_fix_nested_integer_cannot_satisfy_nested_boolean(self):
        self.gate_fixture(b"LIMIT = {'enabled': [False, {'limit': 1}]}\n",
                          {'enabled':[False,{'limit':True}]})
        self.assertEqual(self.go()['reason'],'gate-mismatch')
        self.runner.assert_called_once()

    def test_fix_exact_boolean_gate_passes(self):
        self.gate_fixture(b'LIMIT = True\n',True)
        self.assertEqual(self.go()['outcome'],'PASS')
        self.runner.assert_called_once()
