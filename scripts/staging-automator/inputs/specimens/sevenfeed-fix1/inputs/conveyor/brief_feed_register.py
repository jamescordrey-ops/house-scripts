"""BF-3: isolated scratch registrar, grade hold and landing-instruction shadow outbox.

The key and signed payloads belong to a protected controller, never to draft
or worker artifacts. This module has no live transport, launch or deploy API.
A future integration must supply its own authority, never reuse a scratch
queue or interpret READY as an actual dispatch receipt.
"""
import ast
import builtins
from contextlib import contextmanager
from copy import deepcopy
import fcntl
import hashlib
import hmac
import json
import os
from pathlib import Path
import stat
import tempfile
from types import FunctionType, SimpleNamespace

import brief_feed
import brief_feed_preflight as strict
import conveyor
import registration_validator

NATIVE_HASH = '7631a1c5851072b98706b0a173782ec26817b25edaf1e0d78208841d9d1ce466'
HOME = Path(tempfile.gettempdir()).resolve()
EFFECTS = ('seat_dispatch','relay','production_store','landing','deploy')
RECEIPT_FIELDS = {'input_digest','tuple_digest','sequence','support_sha256',
                  'suite_sha256','audit_sha256','audit_required','audit_satisfied',
                  'outcome','reason','route','classification','effects'}
RAW_FIELDS = {'package_id','driver','family','built_by_five','safety_path','machine',
              'sandbox','model','effort','timeout_s','grade_follows','seat_pool','work_dir',
              'grade_folder','work_orders'}
ORD_FIELDS = {'family','model','effort','timeout_s','brief_path','brief_sha256',
              'dependencies','result_paths'}


class Hold(ValueError):
    """Diagnostic reason codes contain no data from the package."""


def require(check, reason):
    if not check:
        raise Hold(reason)


def json_bytes(value):
    return json.dumps(value, sort_keys=True, ensure_ascii=True, separators=(',',':'),
                      allow_nan=False).encode('ascii')


def seal(key, purpose, payload):
    """Protected controller-only authentication, domain-separated by receipt type."""
    require(type(key) is bytes and len(key)>=32,'authority-key')
    return hmac.new(key,purpose.encode()+b'\0'+json_bytes(payload),hashlib.sha256).hexdigest()


def authenticate(key, purpose, value, reason):
    require(type(value) is dict and set(value)=={'payload','seal'}
            and type(value['payload']) is dict and strict.hexid(value['seal']),reason)
    p=deepcopy(value['payload'])
    require(hmac.compare_digest(value['seal'],seal(key,purpose,p)),reason)
    return p


def effect_result(state, reason, **fields):
    return {'state':state,'reason':reason,'effects':dict.fromkeys(EFFECTS,0),**fields}


def _stamp(m):
    return [m.st_dev,m.st_ino,m.st_mode,m.st_size,m.st_mtime_ns,m.st_ctime_ns]


def snapshot(stage):
    """Independent staged inventory plus local identity including inode revisions."""
    start=_stamp(stage.lstat())
    caps=strict.capture_tree(stage)
    manifest=sorted((name,strict.sha(buf)) for name,_,buf in caps)
    identities=[(name,_stamp((stage/name).lstat())) for name,_,_ in caps]
    require(start==_stamp(stage.lstat()),'snapshot-changed')
    return manifest,strict.digest([start,identities,manifest])


def native_order_digest(raw):
    """Exact submitted native order; post-registration receipt also pins its output."""
    return strict.digest(raw)


def _check_native_paths(raw, stage, approved, brief):
    require(type(raw) is dict and set(raw)<=RAW_FIELDS,'native-fields')
    require(raw.get('driver') in ('conveyor','windmill')
            and raw.get('machine') in ('pc','handheld')
            and raw.get('grade_follows') is True
            and raw.get('sandbox') in ('read-only','workspace-write')
            and raw.get('work_dir')==str(stage)
            and strict.token(raw.get('package_id')),'native-scratch-order')
    orders=raw.get('work_orders')
    require(type(orders) is dict and set(orders)=={'build','grade'},'native-stages')
    for name,order in orders.items():
        require(type(order) is dict and set(order)<=ORD_FIELDS,'native-order-fields')
        bp=Path(order['brief_path'])
        require(bp.is_absolute() and bp.is_relative_to(stage),'native-brief-path')
        rel=bp.relative_to(stage).as_posix()
        require(strict.path(rel) and approved.get(rel)==order.get('brief_sha256')
                and rel in approved,'native-brief-hash')
        if name=='build':
            require(approved[rel]==strict.sha(brief),'draft-order-mismatch')
        require(type(order['dependencies']) is list and len(order['dependencies'])<=256,
                'native-dependencies')
        for dep in order['dependencies']:
            require(type(dep) is dict and set(dep)=={'path','sha256'}
                    and strict.path(dep['path']) and dep['path'] in approved
                    and dep['sha256']==approved[dep['path']],'native-dependency-mismatch')
        require(type(order['result_paths']) is list and all(strict.path(x) for x in
                order['result_paths']),'native-result-path')
    if 'grade_folder' in raw:
        require(raw['grade_folder']==str(stage)+'-grade-'+raw['package_id'],
                'native-grade-folder')


def _native_prepare(queue, raw):
    """Load the pinned registrar; substitute only its external I/O bindings.

    Do not import register.py directly: its CLI runs at import with the
    production root hard-coded. Keep native raw staging validator, filtering,
    C3 defaults, pin, native validate calls, lock and no-overwrite branch.
    """
    src=Path(__file__).with_name('register.py').read_bytes()
    require(strict.sha(src)==NATIVE_HASH,'native-registrar-drift')
    tree=ast.parse(src)
    nodes=tree.body
    i=next(n for n,x in enumerate(nodes) if isinstance(x,ast.Assign)
           and any(isinstance(t,ast.Name) and t.id=='root' for t in x.targets))
    j=next(n for n,x in enumerate(nodes) if isinstance(x,ast.With))
    require(j==len(nodes)-2 and isinstance(nodes[i+1],ast.Assign),'native-registrar-shape')

    def denied(*args,**kwargs):
        raise Hold('no-remote-in-scratch')

    def local_import(name,*args,**kwargs):
        if name=='conveyor':
            return SimpleNamespace(remote=denied,work_order_pin=conveyor.work_order_pin)
        return builtins.__import__(name,*args,**kwargs)

    env=dict(registration_validator.validate_registration.__globals__)
    # The synthetic scratch lane is known to the caller. Only the transport
    # selector is substituted; actual registration_staging reads the fixture.
    env.update(local_machine=lambda:raw['machine'],
               __builtins__=dict(vars(builtins),__import__=local_import))
    native_validator=FunctionType(registration_validator.validate_registration.__code__,env)
    def native_open(path,mode):
        require(path==queue/'drive.lock' and mode=='a','native-scratch-lock')
        fd=os.open(path,os.O_WRONLY|os.O_APPEND|os.O_NOFOLLOW|os.O_CLOEXEC|os.O_NONBLOCK)
        try:
            m=os.fstat(fd)
            require(stat.S_ISREG(m.st_mode) and m.st_nlink==1 and m.st_uid==os.getuid(),
                    'native-scratch-lock')
            return os.fdopen(fd,'a')
        except BaseException:
            os.close(fd)
            raise

    ctx={'open':native_open,'Path':Path,'fcntl':fcntl,'json':json,'root':queue,'submitted':deepcopy(raw),
         'validate_registration':native_validator,'validate':conveyor.validate,
         'work_order_pin':conveyor.work_order_pin,
         'reject_credential_fields':conveyor.reject_credential_fields,
         'verify_manifest':denied,'print':lambda *_:None}

    def run(seq):
        exec(compile(ast.Module(body=seq,type_ignores=[]),'pinned register.py','exec'),ctx)

    setup=[x for x in nodes[:i] if isinstance(x,(ast.Assign,ast.FunctionDef))]
    run(setup+nodes[i+2:j])
    expected=dict(ctx['p'],state=ctx['p'].get('state','queued'))
    require(expected['state']=='queued','native-not-queued')

    def commit(atomic):
        ctx['atomic']=atomic
        run(nodes[j:])

    return expected,commit


class ScratchQueue:
    """Use only a newly made private BF-3 fixture directory, or recover it."""

    @classmethod
    def create(cls,key):
        root=Path(tempfile.mkdtemp(prefix='bf3-fixture-',dir=HOME))
        (root/'packages').mkdir(mode=0o700)
        (root/'control.lock').touch(mode=0o600)
        (root/'drive.lock').touch(mode=0o600)
        (root/'marker').write_text(seal(key,'scratch',{'root':str(root)}))
        q=cls(root,key)
        q._store({'streams':{},'records':{},'outbox':{},'parks':{}})
        return q

    def __init__(self,root,key):
        self.root=Path(root)
        self.key=key
        require(self.root.parent==HOME and self.root.name.startswith('bf3-fixture-')
                and self.root.resolve()==self.root,'not-bf3-scratch')
        for p in (self.root,self.root/'packages'):
            m=p.lstat()
            require(stat.S_ISDIR(m.st_mode) and m.st_uid==os.getuid()
                    and (m.st_mode&0o077)==0,'not-private-bf3-scratch')
        require(self._read_text(self.root/'marker')==seal(key,'scratch',{'root':str(root)}),
                'not-bf3-scratch-marker')

    def _read_text(self,p):
        fd=os.open(p,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        with os.fdopen(fd,'rb') as f:
            m=os.fstat(f.fileno())
            require(stat.S_ISREG(m.st_mode) and m.st_nlink==1 and m.st_size<=2*1024*1024,
                    'invalid-scratch-file')
            return f.read(2*1024*1024+1).decode()

    @contextmanager
    def _locked(self):
        fd=os.open(self.root/'control.lock',os.O_RDWR|os.O_NOFOLLOW|os.O_NONBLOCK|os.O_CLOEXEC)
        try:
            require(stat.S_ISREG(os.fstat(fd).st_mode),'invalid-scratch-lock')
            fcntl.flock(fd,fcntl.LOCK_EX)
            yield authenticate(self.key,'ledger',json.loads(self._read_text(self.root/'ledger.json')),
                               'receipt-tamper')
        finally:
            os.close(fd)

    def _sync(self,path):
        fd=os.open(path,os.O_RDONLY|os.O_DIRECTORY|os.O_NOFOLLOW)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)

    def _store(self,ledger):
        p=self.root/'ledger.json'
        envelope={'payload':ledger,'seal':seal(self.key,'ledger',ledger)}
        require(len(json_bytes(envelope))<=1024*1024,'scratch-ledger-limit')
        # Use a private exclusive temporary path, then durably replace.
        fd,name=tempfile.mkstemp(prefix='.control-',dir=self.root)
        with os.fdopen(fd,'wb') as f:
            f.write(json_bytes(envelope))
            f.flush()
            os.fsync(f.fileno())
        os.replace(name,p)
        self._sync(self.root)

    def _stage(self,path):
        q=Path(path)
        require(q.parent==self.root and q.name.startswith(('stage-','output-'))
                and q.resolve()==q and q.is_dir(),'not-bf3-snapshot')
        m=q.lstat()
        require(m.st_uid==os.getuid() and (m.st_mode&0o077)==0,'not-private-bf3-snapshot')
        return q

    def _record(self,ident):
        require(strict.token(ident) and ':' not in ident,'record-id')
        p=self.root/'packages'/(ident+'.json')
        return p, json.loads(self._read_text(p)) if p.exists() or p.is_symlink() else None

    def _post_record(self):
        """Fault-injection seam; no effects in standalone code."""

    def _entry(self,ledger,ident):
        e=ledger['records'].get(ident)
        require(e is not None and e.get('status')=='registered','record-not-registered')
        _,present=self._record(ident)
        require(present is not None and strict.digest(present)==e['record_digest']
                and present.get('work_order_pin')==e['pin']
                and conveyor.work_order_pin(present)==e['pin'],'record-or-receipt-tamper')
        return e,present

    def register(self,profile=None,*,operator=None,policy=None,stage=None,brief=None,
                 citations=None,inventory=None,fixture_search=None,raw=None,verdict=None,
                 audit=None,approval=None):
        if not _active(profile,operator):
            return effect_result('OFF','off')
        try:
            require(type(policy) is strict.Policy and policy.generation==profile.generation
                    and policy.policy==profile.policy and policy.repo in profile.repositories
                    and strict.token(policy.finding) and strict.token(policy.attempt),'policy-generation')
            p=authenticate(self.key,'release',approval,'release-authority')
            require(type(p.get('event')) is int and 0<p['event']<2**63
                    and p.get('stream')==policy.finding and p.get('generation')==policy.generation
                    and p.get('policy')==policy.policy,'release-authority')
            require(type(verdict) is dict and set(verdict)==RECEIPT_FIELDS
                    and verdict.get('outcome')=='PASS' and verdict.get('reason')=='strict-pass'
                    and verdict.get('route')=='shadow-receipt'
                    and type(verdict.get('sequence')) is int and verdict['sequence']>0
                    and all(strict.hexid(verdict.get(k)) for k in
                            ('input_digest','tuple_digest','support_sha256','suite_sha256'))
                    and p.get('receipt')==strict.digest(verdict),'strict-pass-required')
            key=strict.binding(policy,brief,citations,inventory,fixture_search)
            release=strict.digest([key,verdict['support_sha256'],verdict['suite_sha256']])
            require(verdict['input_digest']==key and verdict['tuple_digest']==release
                    and p.get('tuple')==release,'stale-release-tuple')
            classification=strict.classified(policy,policy.scope)
            require(list(verdict['classification'])==list(classification)
                    and type(verdict['audit_required']) is bool
                    and type(verdict['audit_satisfied']) is bool,'strict-classification')
            if classification or verdict['audit_required']:
                require(verdict['audit_required'] and verdict['audit_satisfied']
                        and type(audit) is strict.Audit and audit.principal==policy.auditor
                        and audit.decision=='approved' and audit.tuple_digest==release
                        and strict.hexid(audit.flag_receipt)
                        and strict.digest([audit.principal,audit.tuple_digest,audit.decision,
                                           audit.flag_receipt])==verdict['audit_sha256'],'audit-required-or-stale')
            else:
                require(audit is None and not verdict['audit_satisfied'] and verdict['audit_sha256'] is None,
                        'unexpected-audit')
            if p.get('needs_pc') is True:
                with self._locked() as ledger:
                    if p['event'] != ledger['streams'].get(policy.finding,0)+1:
                        return effect_result('HELD','out-of-order')
                    self._park(ledger,'register:'+policy.finding,p['event'],release)
                return effect_result('PARKED','pc-required',stream=policy.finding)
            require(type(p.get('needs_pc')) is bool,'release-authority')
            stage=self._stage(stage)
            approved=strict.manifest(policy.manifest,'approved-manifest')
            want=sorted(approved.items())
            require(native_order_digest(raw)==policy.order==p.get('order'),'native-order-mismatch')
            _check_native_paths(raw,stage,approved,brief)
            require(not set(classification)&strict.CRITICAL or raw.get('safety_path') is True,
                    'native-safety-class-mismatch')

            def recheck():
                got,identity=snapshot(stage)
                require(got==want and p.get('manifest')==strict.digest(got),'restaged-manifest')
                require(p.get('snapshot')==identity,'restaged-snapshot')

            recheck()
            ident=raw['package_id']
            with self._locked() as ledger:
                seq=ledger['streams'].get(policy.finding,0)
                entry=ledger['records'].get(ident)
                link=dict(tuple=release,manifest=p['manifest'],snapshot=p['snapshot'],event=p['event'],
                          stream=policy.finding,order=policy.order,generation=policy.generation,
                          policy=policy.policy,writers=list(policy.writers))
                if entry is not None:
                    require(all(entry.get(k)==v for k,v in link.items()),'record-collision')
                    if entry['status']=='registered':
                        self._entry(ledger,ident)
                        return effect_result('RECOVERED','exact-replay',receipt=self._public(ident,entry))
                require(p['event']==seq+1,'out-of-order')
                expected,commit=_native_prepare(self.root,raw)
                dest,present=self._record(ident)
                pin=expected['work_order_pin']; rec=strict.digest(expected)
                if entry is None:
                    require(present is None,'foreign-pin-collision')
                    entry=dict(link,pin=pin,record_digest=rec,status='pending')
                    ledger['records'][ident]=entry
                    self._store(ledger)
                else:
                    require(entry['status']=='pending' and entry['pin']==pin
                            and entry['record_digest']==rec,'receipt-tamper')
                recheck()
                if present is None:
                    def write(path,value):
                        # This is called inside the native drive.lock, before
                        # the only native create; re-enumerate the entire tree.
                        require(path==dest and strict.digest(value)==rec,'native-scratch-write')
                        recheck()
                        require(not dest.exists() and not dest.is_symlink(),'foreign-pin-collision')
                        temp=dest.with_suffix('.tmp')
                        require(not temp.exists() and not temp.is_symlink(),'native-scratch-temp')
                        conveyor.atomic(dest,value)
                        self._sync(dest.parent)
                    commit(write)
                    self._post_record()
                else:
                    require(present.get('work_order_pin')==pin
                            and strict.digest(present)==rec,'foreign-pin-collision')
                recheck()
                entry['status']='registered'
                ledger['streams'][policy.finding]=p['event']
                ledger['parks'].pop('register:'+policy.finding,None)
                self._store(ledger)
                return effect_result('REGISTERED' if present is None else 'RECOVERED',
                                     'scratch-only',receipt=self._public(ident,entry))
        except (Hold,strict.Stop,ValueError,TypeError,KeyError,AttributeError,OSError,RecursionError) as exc:
            return effect_result('HELD',_reason(exc))

    def _park(self,ledger,key,event,scope):
        item=dict(reason='pc-required',event=event,tuple_digest=scope)
        old=ledger['parks'].get(key)
        require(old is None or old==item,'parked-scope-mismatch')
        if old is None:
            ledger['parks'][key]=item
            self._store(ledger)

    @staticmethod
    def _public(ident,e):
        return dict(record_id=ident,work_order_pin=e['pin'],
                    tuple_digest=e['tuple'],manifest_digest=e['manifest'])

    def grade(self,profile=None,*,operator=None,ident=None,output=None,proof=None,now=None,
              saved_intent=False):
        if not _active(profile,operator):
            return effect_result('OFF','off')
        try:
            with self._locked() as ledger:
                e,record=self._entry(ledger,ident)
                if conveyor.chief_grade_affected(record):
                    raise Hold('chief-staffing-unavailable')
                p=authenticate(self.key,'grade',proof,'grader-proof-unavailable')
                require(p.get('chief_affected') is False,'chief-staffing-unavailable')
                require(e['generation']==profile.generation and e['policy']==profile.policy
                        and p.get('generation')==profile.generation
                        and p.get('record_id')==ident and p.get('pin')==e['pin']
                        and p.get('tuple')==e['tuple'],'stale-grade-proof')
                require(type(now) is int and type(p.get('issued')) is int
                        and type(p.get('expires')) is int and p['issued']<=now<p['expires']
                        and 0<p['expires']-p['issued']<=600,'stale-grade-proof')
                require(type(p.get('builders')) is list and 0<len(p['builders'])<=64
                        and type(p.get('repairers')) is list and len(p['repairers'])<=64
                        and all(strict.token(x) for x in p['builders']+p['repairers'])
                        and strict.token(p.get('grader')) and type(p.get('seat')) is int
                        and p['seat'] in record['seat_pool'],'grader-proof-unavailable')
                require(p['grader'] not in e['writers']+p['builders']+p['repairers'],
                        'same-principal-grade')
                require(conveyor.safety_grade_allowed(record),'native-safety-grade')
                if p.get('needs_pc') is True:
                    self._park(ledger,'grade:'+ident,e['event'],e['tuple'])
                    return effect_result('PARKED','pc-required',record_id=ident)
                require(p.get('needs_pc') is False,'grader-proof-unavailable')
                out=self._verify_output(output,p)
                intent=strict.digest([p, out])
                if e.get('intent') is not None:
                    require(e['intent']==intent,'stale-saved-intent')
                    return effect_result('RECONCILE','inert-saved-intent',intent=intent)
                require(not saved_intent,'stale-saved-intent')
                e['intent']=intent
                ledger['parks'].pop('grade:'+ident,None)
                self._store(ledger)
                return effect_result('READY','inert-grade-intent',intent=intent)
        except (Hold,strict.Stop,ValueError,TypeError,KeyError,AttributeError,OSError,RecursionError) as exc:
            return effect_result('HELD',_reason(exc))

    def _verify_output(self,output,p):
        output=self._stage(output)
        require(output.name.startswith('output-'),'not-grade-output')
        manifest,identity=snapshot(output)
        entries=dict(manifest)
        require(p.get('output_manifest')==strict.digest(manifest)
                and p.get('output_snapshot')==identity,'output-mutation')
        require(strict.hexid(p.get('candidate'),40)
                and strict.path(p.get('test_path')) and p.get('test_path') in entries
                and p.get('test_sha')==entries[p['test_path']],'test-receipt-mismatch')
        name=p.get('packet_path')
        require(strict.path(name) and name in entries and entries[name]==p.get('packet_sha'),
                'landing-packet-missing')
        data=self._read_text(output/name).encode()
        require(strict.sha(data)==entries[name],'landing-packet-mismatch')
        packet=json.loads(data)
        fields={'candidate','test_sha','changed_files','patch_sha','focused','full','repin'}
        require(type(packet) is dict and set(packet)==fields
                and packet['candidate']==p['candidate'] and packet['test_sha']==p['test_sha']
                and all(entries.get(name)==digest for name,digest in
                        strict.manifest(packet['changed_files'],'landing-packet-incomplete').items())
                and strict.path(p.get('patch_path')) and p['patch_path'] in entries
                and entries[p['patch_path']]==packet['patch_sha'] and type(packet['focused']) is int
                and type(packet['full']) is int and 0<packet['focused']<=packet['full']
                and type(packet['repin']) is str and 0<len(packet['repin'])<=200,
                'landing-packet-incomplete')
        require(snapshot(output)==(manifest,identity),'output-mutation')
        return identity

    def landing(self,profile=None,*,operator=None,ident=None,output=None,proof=None,verdict=None):
        if not _active(profile,operator):
            return effect_result('OFF','off')
        try:
            with self._locked() as ledger:
                e,_=self._entry(ledger,ident)
                require(e['generation']==profile.generation and e['policy']==profile.policy,
                        'stale-grade-proof')
                p=authenticate(self.key,'grade',proof,'grader-proof-unavailable')
                out=self._verify_output(output,p)
                intent=strict.digest([p,out])
                v=authenticate(self.key,'grade-result',verdict,'grade-result-authority')
                require(e.get('intent')==intent and v==dict(outcome='ACCEPT',intent=intent,
                        candidate=p['candidate'],grader=p['grader'],record_id=ident,
                        packet_sha=p['packet_sha']),'grade-result-mismatch')
                if intent in ledger['outbox']:
                    return effect_result('REPLAY','inert-landing-outbox',instruction=ledger['outbox'][intent])
                instruction=dict(record_id=ident,candidate=p['candidate'],landing_packet=p['packet_path'],
                                 packet_sha=p['packet_sha'],intent=intent)
                ledger['outbox'][intent]=instruction
                self._store(ledger)
                return effect_result('OUTBOX','inert-landing-outbox',instruction=instruction)
        except (Hold,strict.Stop,ValueError,TypeError,KeyError,AttributeError,OSError,RecursionError) as exc:
            return effect_result('HELD',_reason(exc))


def _active(p,operator):
    try:
        return brief_feed._profile(p,operator)
    except (ValueError,TypeError,AttributeError):
        return False


def _reason(exc):
    if isinstance(exc,Hold):
        return str(exc)
    if isinstance(exc,strict.Stop):
        return exc.reason
    return 'native-or-snapshot-refused'
