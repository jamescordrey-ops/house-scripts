"""BF-4A/B offline repair preview and scratch rehearsal. No live adapters.

Receipts enter from a protected fixture controller, never from worker text. The
journal and native queue have separate locks; the only nested order is BF4->BF3.
Nothing here is imported by the driver or enables offers, dispatch or promotion.
"""
from contextlib import contextmanager
import fcntl
import os
import stat
import tempfile
import time

import brief_feed as feed
import brief_feed_preflight as bf2
import brief_feed_register as bf3
import conveyor

EVENT = frozenset("""generation policy repo base candidate rubric lineage revision
    attempt package pin brief manifest producer event kind status final independent
    builders grader findings declared capabilities paths path_classes chief settled
    prior_grades previous_attempt_failed seats_busy design needs_pc reason""".split())
FINDING = frozenset('id path line evidence sequence reach exception scope'.split())
COMMON = frozenset('generation policy lineage revision seed'.split())
CLASSES = bf2.CRITICAL | {'live-config-pins'}
EXCEPTIONS = frozenset(('money', 'secrets', 'wrong-account', 'data-loss',
                        'unapproved-commit', 'next-step'))
DEFECTS = {'brief-defect', 'staging-defect'}
# Pinned BF2 brief syntax/shape reasons only. A controller attribution does
# not make a policy refusal, unknown defect or sandbox failure repairable.
BF2_BRIEF_DEFECTS = frozenset(('claims-schema','claims-block-count','claims-block-shape',
                              'citation-index-heading','citation-index-position',
                              'citation-index-shape','citation-index-duplicate'))
NO_REVISION_SLOT = {'previous-attempt-unsettled','grade-identity-drift','nonterminal-event',
                    'independent-grade-required','not-a-repair-trigger','not-a-brief-defect',
                    'initial-revision-required','stale-or-closed-revision'}
AUDIT_FLAG = {'citation-unproved', 'frozen-conflict', 'audit-required'}
TERMINAL = {'stopped-audit-rejected', 'stopped-by-five', 'landing-ready'}
REVIEW_STATES = {'repair-draft','revalidate','manual-audit','child-prepared',
         'child-registered-held','awaiting-rebuild','awaiting-grade','wait-pc','held-staffing'}
MAX_WAIT = 900  # bounded scratch review interval, not a live policy

SETTLED = {'accepted', 'rejected', 'cancelled'}
hexdigest = bf2.digest
need = bf3.require


def integer(x, lo=1, hi=2**63-1):
    return type(x) is int and lo <= x <= hi


def exact(x, fields, reason='receipt-schema'):
    need(type(x) is dict and set(x) == set(fields), reason)


def tokens(x, minimum=0):
    return (type(x) is list and minimum <= len(x) <= 64
            and all(bf2.token(a) for a in x) and len(set(x)) == len(x))


def paths(x, minimum=1):
    return (type(x) is list and minimum <= len(x) <= 64
            and all(bf2.path(a) for a in x) and len(set(x)) == len(x))


def read_only_result(state, reason, **fields):
    return bf3.effect_result(state, reason, **fields)


def impact(declared, capabilities, affected, classes):
    """Unclassified paths are manual; capability evidence can only add risk."""
    if (not tokens(declared, 1) or not tokens(capabilities) or not paths(affected)
            or type(classes) is not dict or not 0 < len(classes) <= 64
            or not all(bf2.path(k) and tokens(v, 1) for k, v in classes.items())):
        return ('unknown-impact',)
    result = set(declared) | set(capabilities)
    for path in affected:
        found = {v for prefix, values in classes.items()
                 if path == prefix or path.startswith(prefix + '/') for v in values}
        result |= found or {'unknown-impact'}
    return tuple(sorted(result - {'ordinary'}))


def outcome(verdict):
    """Interpret the five BF2 outcomes; do not promote an audit or a policy reason."""
    if type(verdict) is not dict:
        return 'held-evidence'
    state, reason, route = (verdict.get(k) for k in ('outcome', 'reason', 'route'))
    if state == 'FLAG':
        if (reason, route) == ('audit-rejected', 'stop'):
            return 'stopped-audit-rejected'
        if route == 'audit-required' and type(reason) is str and reason in AUDIT_FLAG:
            return 'manual-audit'
        return 'held-evidence'
    if state == 'PASS':
        return 'revalidate' if (reason, route) == ('strict-pass', 'shadow-receipt') else 'held-evidence'
    if state == 'DEFECTIVE':
        return 'held-policy' if bf2.token(reason) else 'held-evidence'
    if state == 'OFF':
        return 'off'
    return 'held-evidence'


class RepairQueue:
    """Protected scratch controller over the exact landed BF3 fixture queue.

    Complete authenticated snapshots are stored in successive immutable slots.
    Checkpoints are observations, never an import/restore path. A consumer can
    require its independently retained anchor before mutating after recovery.
    An entire filesystem rollback requires that outside anchor; no local journal
    can detect rollback of itself and every witness at once.
    """
    @classmethod
    def create(cls, native, profile, operator):
        q = cls(native, profile, operator)
        need(q._enabled(), 'profile-off')
        q.root.mkdir(mode=0o700)
        (q.root/'lock').touch(mode=0o600, exist_ok=False)
        with q._locked(initial=True):
            q._persist(dict(scope=q.scope, sequence=0, previous=None, rows={},
                            events={}, paused=False, ids={}))
        return q

    def __init__(self, native, profile, operator):
        need(type(native) is bf3.ScratchQueue, 'not-bf3-scratch')
        self.native, self.profile, self.operator = native, profile, operator
        self.root = native.root/'repair'
        self.scope = feed.profile_digest(profile) if self._enabled() else None

    def _enabled(self):
        try:
            return feed._profile(self.profile, self.operator)
        except (AttributeError, ValueError, TypeError):
            return False

    @contextmanager
    def _locked(self, initial=False):
        need(self.root.resolve() == self.root, 'scratch-root')
        m = self.root.lstat()
        need(stat.S_ISDIR(m.st_mode) and m.st_uid == os.getuid()
             and m.st_mode & 0o077 == 0, 'scratch-root')
        fd = os.open(self.root/'lock', os.O_NOFOLLOW | os.O_CLOEXEC | os.O_RDWR)
        try:
            s = os.fstat(fd)
            need(stat.S_ISREG(s.st_mode) and s.st_nlink == 1 and s.st_uid == os.getuid(),
                 'scratch-lock')
            fcntl.flock(fd, fcntl.LOCK_EX)
            slots = sorted(self.root.glob('s-*.json'))
            need(len(slots) <= 1024, 'journal-limit')
            if initial:
                need(not slots, 'journal-already-initialized')
                yield None
            else:
                need(bool(slots), 'journal-missing')
                need(slots[-1].name == f's-{len(slots)-1:08d}.json', 'journal-sequence')
                cur = self._read(slots[-1], len(slots)-1)
                if len(slots) > 1:
                    prev = self._read(slots[-2], len(slots)-2)
                    need(cur['previous'] == hexdigest(prev), 'journal-chain')
                else:
                    need(cur['previous'] is None, 'journal-chain')
                yield cur
        finally:
            os.close(fd)

    def _read(self, path, sequence):
        raw = bf2.parse_json(self.native._read_text(path).encode())
        data = bf3.authenticate(self.native.key, 'bf4-journal', raw, 'journal-tamper')
        need(data.get('scope') == self.scope and type(data.get('sequence')) is int
             and data['sequence'] == sequence, 'stale-checkpoint')
        return data

    def _persist(self, journal):
        data = bf3.json_bytes(dict(payload=journal,
                    seal=bf3.seal(self.native.key, 'bf4-journal', journal)))
        need(len(data) <= 1024*1024 and journal['sequence'] < 1024, 'journal-limit')
        dest = self.root/f's-{journal["sequence"]:08d}.json'
        fd, name = tempfile.mkstemp(prefix='.bf4-', dir=self.root)
        try:
            with os.fdopen(fd, 'wb') as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            need(not dest.exists() and not dest.is_symlink(),'journal-slot-present')
            os.replace(name,dest)
        finally:
            if os.path.exists(name):
                os.unlink(name)
        self.native._sync(self.root)

    def _commit(self, ledger, before):
        if hexdigest(ledger) != before:
            ledger['sequence'] += 1
            ledger['previous'] = before
            self._persist(ledger)

    def _auth(self, kind, proof):
        need(type(kind) is str and len(kind)<=48 and type(proof) is dict
             and len(bf3.json_bytes(proof))<=128*1024,'receipt-too-large-or-invalid')
        p = bf3.authenticate(self.native.key, 'bf4-'+kind, proof, 'unverified-evidence')
        need(p.get('generation') == self.profile.generation
             and type(p.get('generation')) is int and p.get('policy') == self.profile.policy,
             'stale-generation')
        return p

    def _observation(self, ledger):
        return dict(generation=self.profile.generation, sequence=ledger['sequence'],
                    digest=hexdigest(ledger))

    def anchor(self):
        if self._enabled():
            with self._locked() as ledger:
                return self._observation(ledger)
        return None

    def view(self, lineage):
        if self._enabled() and bf2.token(lineage):
            with self._locked() as ledger:
                return ledger['rows'].get(lineage)
        return None

    def _event(self, p):
        fields=EVENT|{'attribution'} if p.get('kind')=='preflight' and 'attribution' in p else EVENT
        exact(p, fields, 'event-schema')
        need(all(bf2.token(p[k]) for k in
                 ('producer','event','lineage','attempt','package')) and ':' not in p['package']
             and integer(p['revision']) and p['producer'] in self.profile.producers
             and p['repo'] in self.profile.repositories and bf2.hexid(p['base'], 40)
             and bf2.hexid(p['candidate'], 40) and (p['pin'] is None or bf2.hexid(p['pin']))
             and all(bf2.hexid(p[k]) for k in ('rubric','brief','manifest')), 'event-scope')
        need(all(type(p[x]) is bool for x in ('final','independent','chief','settled',
             'previous_attempt_failed','seats_busy','design','needs_pc')) and integer(p['prior_grades'],0,64)
             and tokens(p['builders']) and (p['grader'] is None or bf2.token(p['grader'])),
             'event-schema')
        f = p['findings']
        need(type(f) is list and (1 if p['final'] and p['settled'] else 0) <= len(f) <= 32,
             'finding-schema')
        for x in f:
            exact(x, FINDING, 'finding-schema')
            need(bf2.token(x['id']) and bf2.path(x['path']) and integer(x['line'],1,1000000)
                 and bf2.hexid(x['evidence']) and tokens(x['sequence'])
                 and x['reach'] in ('real','injection','unverified')
                 and (x['exception'] is None or x['exception'] in EXCEPTIONS)
                 and tokens(x['scope'],1), 'finding-schema')
        need(len({x['id'] for x in f}) == len(f), 'finding-duplicate')

    def _classify(self, ledger, p):
        old = ledger['rows'].get(p['lineage'])
        if old:
            if p['revision'] != old['revision']+1 or old['state'] in TERMINAL:
                return 'held-evidence','stale-or-closed-revision',None,[]
            if (old['state'] != 'awaiting-trigger' or not p['previous_attempt_failed']
                    or not old['spent'] or p['package'] != old['current_package']
                    or p['pin'] != old['current_pin'] or p['repo'] != old['repo']
                    or p['base'] != old['base'] or p['candidate'] != old.get('built_candidate',old['candidate'])
                    or p['attempt'] in old['attempts']
                    or (old['chief'] and not p['chief'])):
                return 'held-effect','previous-attempt-unsettled',None,[]
        elif p['revision'] != 1:
            return 'held-evidence','initial-revision-required',None,[]
        if not p['final'] or not p['settled']:
            return 'held-evidence','nonterminal-event',None,[]
        if p['kind']=='grade':
            if (p['status']!='NOT ACCEPT' or p['reason']!='grade-rejected'
                    or p['grader'] is None or not p['independent']
                    or not p['builders'] or p['grader'] in p['builders']):
                return 'held-evidence','independent-grade-required',None,[]
            if old and (old.get('failure_kind')!='grade' or p['grader']!=old.get('grader')
                        or p['builders']!=old.get('builders')):
                return 'held-evidence','grade-identity-drift',None,[]
        elif p['kind']=='blocked':
            if p['status']!='BLOCKED' or p['reason'] not in DEFECTS:
                return 'no-repair','not-a-brief-defect',None,[]
        elif p['kind']=='preflight':
            if (p['status']!='DEFECTIVE' or p['reason'] not in BF2_BRIEF_DEFECTS
                    or p.get('attribution') not in DEFECTS):
                return 'no-repair','not-a-brief-defect',None,[]
        else:
            return 'no-repair','not-a-repair-trigger',None,[]
        findings = [x for x in p['findings'] if x['reach']=='real' and x['sequence']]
        limits = [x['id'] for x in p['findings'] if x['reach']=='injection']
        if any(x['reach']=='unverified' or (x['reach']=='real' and not x['sequence'])
               for x in p['findings']):
            return 'held-evidence','reachability-unverified',None,limits
        if not findings:
            return 'named-limit' if limits else 'no-repair','no-real-trigger',None,limits
        scope = impact(p['declared'],p['capabilities'],p['paths'],p['path_classes'])
        if scope or any(set(x['scope']) != {'ordinary'} or x['path'] not in p['paths'] for x in findings):
            return 'manual-audit','protected-or-unknown-scope',None,limits
        spent = old['spent'] if old else 0
        if spent >= 2:
            return 'exhausted','repair-cap',None,limits
        if (p['kind']=='grade' or p['prior_grades']>0 or spent) and not any(x['exception'] for x in findings):
            return 'held-policy','fresh-exception-required',None,limits
        if p['needs_pc']:
            return 'wait-pc','pc-required',None,limits
        if p['chief']:
            return 'held-chief-grade','chief-staffing-unavailable',None,limits
        if ledger['paused']:
            return 'held-policy','operator-paused',None,limits
        return 'repair-draft','eligible','astra' if spent else ('six' if p['seats_busy'] or p['design'] else 'sol'),limits

    def _event_route(self, proof, persist, anchor):
        if not self._enabled():
            return read_only_result('OFF','off')
        try:
            p = self._auth('event',proof)
            self._event(p)
            identity = hexdigest([p['producer'],p['event'],p['revision']])
            payload = hexdigest(p)
            with self._locked() as ledger:
                need(anchor is None or bf2.same_json(anchor, self._observation(ledger)), 'stale-checkpoint')
                before = hexdigest(ledger)
                dup = ledger['events'].get(identity)
                if dup is not None:
                    need(dup['digest'] == payload, 'conflicting-event')
                    return read_only_result(dup['state'],'duplicate-event',route=dup['route'])
                old = ledger['rows'].get(p['lineage'])
                state, why, route, limits = self._classify(ledger,p)
                if not persist or why=='operator-paused':
                    return read_only_result(state,why,route=route,limits=limits)
                ledger['events'][identity] = dict(digest=payload,state=state,route=route)
                # Deduplicate observations without letting a running grade or
                # failed terminal-evidence check consume the revision slot.
                if why not in NO_REVISION_SLOT and (not old or (
                        p['revision']==old['revision']+1 and old['state']=='awaiting-trigger')):
                    owner = ledger['ids'].get(p['package'])
                    need(owner in (None,p['lineage']), 'foreign-parent')
                    ledger['ids'][p['package']] = p['lineage']
                    row = dict(state=state,reason=why,route=route,limits=limits,seed=payload,
                               repo=p['repo'],base=p['base'],candidate=p['candidate'],rubric=p['rubric'],
                               lineage=p['lineage'],revision=p['revision'],attempt=p['attempt'],
                               package=p['package'],pin=p['pin'],brief=p['brief'],manifest=p['manifest'],
                               chief=p['chief'],findings=p['findings'],paths=p['paths'],
                               builders=p['builders'],prior_grader=p['grader'],
                               excluded=sorted(set(p['builders'])|set(old['excluded'] if old else [])),
                               spent=old['spent'] if old else 0, attempts=(old['attempts'] if old else [])+[p['attempt']],
                               ancestors=(([dict(seed=old['seed'],revision=old['revision'],
                                   state=old['state'],spent=old['spent'],package=old['package'],
                                   current=old['current_package'],pin=old['current_pin'],
                                   failure=old['failure_kind'],history=old['history'])]+old['ancestors']) if old else []),
                               current_package=p['package'],current_pin=p['pin'],parent_fenced=True,
                               active=None, reservation=None, completed={}, history=[],
                               trigger=p, closure=None)
                    ledger['rows'][p['lineage']] = row
                    self._state(row,state,why,identity,'reserve' if route else 'review')
                self._commit(ledger,before)
                return read_only_result(state,why,route=route,limits=limits)
        except (bf3.Hold,OSError,TypeError,ValueError,KeyError,AttributeError,RecursionError) as exc:
            return self._held(exc)

    def preview(self, proof, *, anchor=None):
        return self._event_route(proof,False,anchor)

    def submit(self, proof, *, anchor=None):
        return self._event_route(proof,True,anchor)

    @staticmethod
    def _held(exc):
        if isinstance(exc,bf3.Hold):
            return read_only_result('held-evidence',str(exc))
        return read_only_result('held-evidence','scratch-or-receipt-unavailable')

    @staticmethod
    def _state(row, state, reason, evidence, resume=None):
        row['state'],row['reason'] = state,reason
        if not row['history'] or any(row['history'][-1][k] != v for k,v in
                (('state',state),('reason',reason),('evidence',evidence))):
            row['history'].append(dict(state=state,reason=reason,evidence=evidence,resume=resume,
                  revision=row['revision'],at=int(time.time()),remaining=2-row['spent']))
            row['review_by']=row['history'][-1]['at']+MAX_WAIT if state in REVIEW_STATES else None
        return read_only_result(state,reason)

    def writer_order(self,lineage):
        if self._enabled() and bf2.token(lineage):
            with self._locked() as ledger:
                row=ledger['rows'].get(lineage)
                if (not ledger['paused'] and row and row['state']=='repair-draft'
                        and row.get('admitted') and int(time.time())<=row['review_by']):
                    return row['fix_order']
        return None

    def apply(self, kind, envelope, *, anchor=None, **data):
        if not self._enabled():
            return read_only_result('OFF','off')
        methods = {'reserve':self._reserve,'resolve':self._resolve,'pc':self._pc,
                   'stop':self._stop,'fail-attempt':self._fail_attempt,'closure':self._closure,'draft':self._draft,
                   'preflight':self._preflight,'prepare':self._prepare,'register':self._register,
                   'activate':self._activate,'built':self._built,'grade':self._grade,
                   'staffing':self._staffing,'renew':self._renew,
                   'settle-grade':self._settle_grade}
        try:
            p = self._auth(kind,envelope)
            with self._locked() as ledger:
                need(anchor is None or bf2.same_json(anchor,self._observation(ledger)), 'stale-checkpoint')
                before = hexdigest(ledger)
                if kind in ('pause','resume'):
                    exact(p,{'generation','policy','anchor','operator'})
                    need(p['operator']=='five' and bf2.same_json(p['anchor'],self._observation(ledger)), 'operator-fence')
                    ledger['paused'] = kind=='pause'
                    self._commit(ledger,before)
                    return read_only_result('paused' if ledger['paused'] else 'resumed','operator-fence')
                need(kind in methods and bf2.token(p.get('lineage')), 'unknown-operation')
                row = ledger['rows'].get(p['lineage'])
                need(row is not None and type(p.get('revision')) is int
                     and p['revision']==row['revision'] and p.get('seed')==row['seed'], 'stale-revision')
                key = hexdigest([kind,p])
                if row['state'] in TERMINAL and not (kind=='stop' and row['state']=='landing-ready'):
                    if key in row['completed'] and kind in ('preflight','stop','settle-grade'):
                        return read_only_result(row['state'],'duplicate-event')
                    return read_only_result(row['state'],'terminal-fence')
                need(not ledger['paused'] or kind=='stop', 'operator-paused')
                deadline=row.get('review_by')
                if deadline is not None and int(time.time())>deadline and kind not in ('stop','renew'):
                    return read_only_result('held-evidence','review-window-expired',
                                            resume='renew',evidence=row['history'][-1]['evidence'])
                result = methods[kind](ledger,row,p,key,**data)
                self._commit(ledger,before)
                return result
        except (bf3.Hold,OSError,TypeError,ValueError,KeyError,AttributeError,RuntimeError,RecursionError) as exc:
            return self._held(exc)

    def _renew(self,ledger,row,p,key):
        exact(p,COMMON|{'operator','state','evidence'})
        need(p['operator']=='five' and p['state']==row['state']
             and p['evidence']==row['history'][-1]['evidence'] and row['state'] in REVIEW_STATES
             and key not in row['completed'],'review-renewal-not-current')
        row['completed'][key]=True
        return self._state(row,row['state'],'operator-renewed-review',key,row['history'][-1]['resume'])

    def _staffing(self,ledger,row,p,key):
        exact(p,COMMON|{'operator','available','receipt'})
        need(p['operator']=='five' and type(p['available']) is bool and bf2.hexid(p['receipt'])
             and row['state'] in ('awaiting-grade','held-staffing')
             and not row['chief'] and not row.get('grade_intent'), 'staffing-not-current')
        return self._state(row,'awaiting-grade' if p['available'] else 'held-staffing',
                           'staffing-evidence-present' if p['available'] else 'independent-grader-unavailable',
                           key,'grade' if p['available'] else 'staffing')

    def _reserve(self, ledger,row,p,key):
        exact(p,COMMON|{'route'})
        old = row['reservation']
        if old:
            need(old['key']==key,'reservation-in-flight')
            return read_only_result(row['state'],'duplicate-reservation',reservation=old['id'])
        need(row['state']=='repair-draft' and p['route']==row['route'] and row['spent']<2
             and not row.get('admitted'), 'not-eligible-to-reserve')
        row['reservation']=dict(key=key,id=hexdigest([row['seed'],row['spent']+1,p['route'],len(row['history'])]))
        self._state(row,'held-effect','reservation-pending',key,'resolve')
        return read_only_result('held-effect','reservation-pending',reservation=row['reservation']['id'])

    def _resolve(self,ledger,row,p,key):
        exact(p,COMMON|{'reservation','decision','evidence'})
        if key in row['completed']:
            return read_only_result(row['state'],'duplicate-event')
        need(row['state']=='held-effect' and row['reservation']
             and row['reservation']['id']==p['reservation'] and bf2.hexid(p['evidence']),
             'effect-not-reconciled')
        if p['decision']=='unknown':
            return self._state(row,'held-effect','effect-unknown',key,'resolve')
        need(p['decision'] in ('admitted','no-effect'), 'unknown-effect-decision')
        if p['decision']=='admitted':
            need(row['spent']<2,'repair-cap')
            row['spent']+=1
            row['admitted']=p['reservation']
            row['fix_order']=dict(seed=row['seed'],lineage=row['lineage'],revision=row['revision'],
                    ordinal=row['spent'],route=row['route'],base=row['base'],candidate=row['candidate'],
                    rubric=row['rubric'],scope=row['paths'],brief=row['brief'],manifest=row['manifest'],
                    findings=[x for x in row['findings'] if x['reach']=='real'])
        row['reservation']=None
        row['completed'][key]=True
        return self._state(row,'repair-draft',p['decision'],key,'draft' if row.get('admitted') else 'reserve')

    def _pc(self,ledger,row,p,key):
        exact(p,COMMON|{'receipt'})
        need(row['state']=='wait-pc' and bf2.hexid(p['receipt']),'pc-proof')
        if row.get('pending_grade'):
            return self._state(row,'awaiting-grade','pc-proof',key,'grade')
        if row.get('child'):
            return self._state(row,'child-prepared','pc-proof',key,'register')
        trigger=dict(row['trigger'],needs_pc=False)
        scope = impact(trigger['declared'],trigger['capabilities'],trigger['paths'],trigger['path_classes'])
        need(not scope and not row['chief'] and row['spent']<2,'pc-ineligible')
        row['route']='astra' if row['spent'] else ('six' if trigger['seats_busy'] or trigger['design'] else 'sol')
        return self._state(row,'repair-draft','pc-proof',key,'reserve')

    def _stop(self,ledger,row,p,key):
        exact(p,COMMON|{'operator','reason'})
        need(p['operator']=='five' and bf2.token(p['reason']),'operator-stop')
        row['completed'][key]=True
        row['active']=None
        row.pop('landing_instruction',None)
        return self._state(row,'stopped-by-five','operator-stop',key)

    def _fail_attempt(self,ledger,row,p,key):
        exact(p,COMMON|{'decision','evidence','admission','effects_clear'})
        need((row['state'] in ('repair-draft','awaiting-rebuild')
              or (row['state']=='held-policy' and row.get('defective'))) and row.get('admitted')
             and row['reservation'] is None and p['admission']==row['admitted']
             and p['decision'] in ('brief-defect','staging-defect') and bf2.hexid(p['evidence'])
             and p['effects_clear'] is True, 'attempt-failure-unproved')
        row['active']=None
        row['failure_kind']='blocked'
        return self._state(row,'awaiting-trigger','verified-attempt-blocked',key,'submit')

    def _closure(self,ledger,row,p,key):
        exact(p,COMMON|{'operator','package','pin','record','effects_clear','readers_fenced'})
        need(p['operator']=='five' and p['package']==row['package'] and p['pin']==row['pin']
             and p['effects_clear'] is True and p['readers_fenced'] is True
             and row['parent_fenced'], 'parent-closure-proof')
        need(row['state'] in ('repair-draft','revalidate','manual-audit','child-prepared',
                             'child-registered-held'), 'parent-not-closable')
        self._check_parent(row,p)
        need(row['closure'] in (None,p), 'conflicting-parent-closure')
        row['closure']=p
        return read_only_result(row['state'],'parent-closure-confirmed')

    @contextmanager
    def _native_read_lock(self):
        fd=os.open(self.native.root/'drive.lock',os.O_RDONLY|os.O_NOFOLLOW|os.O_CLOEXEC)
        try:
            m=os.fstat(fd)
            need(stat.S_ISREG(m.st_mode) and m.st_uid==os.getuid() and m.st_nlink==1,'native-lock')
            fcntl.flock(fd,fcntl.LOCK_SH)
            yield
        finally:
            os.close(fd)

    def _check_parent(self,row,proof):
        with self.native._locked(), self._native_read_lock():
            _, rec = self.native._record(row['package'])
            if row['pin'] is None:
                need(rec is None and proof['record'] is None,'unexpected-native-parent')
                return
            need(type(rec) is dict and rec.get('package_id')==row['package']
                 and rec.get('driver')=='conveyor' and not row['chief']
                 and not conveyor.chief_grade_affected(rec)
                 and rec.get('work_order_pin')==row['pin']
                 and conveyor.work_order_pin(rec)==row['pin']
                 and rec.get('state') in SETTLED and proof['record']==hexdigest(rec),
                 'native-parent-not-settled')
            need(rec['state']!='accepted','accepted-parent-conflict')
            orders=rec.get('work_orders')
            need(type(orders) is dict and {'build','grade'}<=set(orders)
                 and all(type(w) is dict and w.get('state')!='running'
                     and not (w.get('intent') and not w.get('job')) for w in orders.values()),
                 'unsettled-native-effect')
            settlement=rec.get('settled')
            verb={'rejected':'reject','cancelled':'cancel'}[rec['state']]
            need(type(settlement) is dict and settlement.get('by')=='five'
                 and settlement.get('verb')==verb and not settlement.get('settlement_basis')
                 and type(settlement.get('reason')) is str and settlement['reason'].strip()
                 and not rec.get('awaiting_five'), 'native-settlement-evidence')
            if verb=='reject':
                need(type(rec.get('deliverable_manifest')) is dict and rec['deliverable_manifest']
                     and bf2.hexid(rec.get('deliverable_manifest_sha256'))
                     and bool(rec.get('build_artifact_dir')), 'native-settlement-evidence')

    def _draft_identity(self,row,policy,stage,brief,citations,inventory,fixture_search,raw):
        need(type(policy) is bf2.Policy and all(type(x) is bytes and 0<len(x)<=128*1024
                for x in (brief,citations,inventory,fixture_search))
             and policy.generation==self.profile.generation and policy.policy==self.profile.policy
             and policy.repo==row['repo'] and policy.base==row['base'] and policy.auditor=='five'
             and bf2.token(policy.attempt) and policy.attempt not in row['attempts']
             and bf2.token(policy.finding) and type(policy.scope) is tuple and policy.scope
             and set(policy.scope)<=set(row['paths']), 'draft-scope')
        need(policy.rubric==row['rubric'],'draft-rubric-mismatch')
        caps=set(bf2.classified(policy,policy.scope))
        caps |= (set(policy.declared)|set(policy.capabilities)|set(policy.flags)) & CLASSES
        need(not caps and not row['chief'], 'release-protected-or-unknown')
        stage=self.native._stage(stage)
        need(stage.name.startswith('stage-') and type(raw) is dict
             and bf2.token(raw.get('package_id')) and ':' not in raw['package_id']
             and raw['package_id']!=row['package'] and raw.get('driver')=='conveyor'
             and not raw.get('safety_path') and not raw.get('built_by_five')
             and raw.get('work_dir')==str(stage)
             and bf3.native_order_digest(raw)==policy.order, 'draft-native-scope')
        mf,snap=bf3.snapshot(stage)
        want=bf2.manifest(policy.manifest,'approved-manifest')
        need(dict(mf)==want and bf2.manifest(bf2.parse_json(inventory),'writer-inventory')==want,
             'draft-manifest')
        return dict(native_id=raw['package_id'],attempt=policy.attempt,stream=policy.finding,
                    input=bf2.binding(policy,brief,citations,inventory,fixture_search),
                    snapshot=snap,manifest=hexdigest(mf),order=policy.order,brief=bf2.sha(brief))

    def _draft(self,ledger,row,p,key,*,policy,stage,brief,citations,inventory,fixture_search,raw):
        exact(p,COMMON|{'base','candidate','rubric','writer','reviewer','identity',
                        'declared','capabilities','paths','path_classes'})
        need(row['state']=='repair-draft' and row.get('admitted')
             and all(p[k]==row[k] for k in ('base','candidate','rubric'))
             and type(policy) is bf2.Policy and p['writer'] in policy.writers
             and p['reviewer'] in policy.reviewers and p['reviewer'] not in (*policy.writers,*row['excluded'])
             and p['reviewer']!='five' and paths(p['paths']) and set(p['paths'])==set(policy.scope),
             'draft-evidence')
        if impact(p['declared'],p['capabilities'],p['paths'],p['path_classes']):
            return self._state(row,'manual-audit','protected-or-unknown-scope',key,'review')
        ident=self._draft_identity(row,policy,stage,brief,citations,inventory,fixture_search,raw)
        need(ident==p['identity'] and ident['manifest']!=row['manifest']
             and ident['brief']!=row['brief'] and ident['native_id'] not in ledger['ids'],
             'draft-not-fresh')
        ledger['ids'][ident['native_id']]=row['lineage']
        row['draft']=dict(ident,writer=p['writer'],reviewer=p['reviewer'],writers=list(policy.writers))
        row['scope']={k:p[k] for k in ('declared','capabilities','paths','path_classes')}
        return self._state(row,'revalidate','draft-bound',key,'preflight')

    def _current_draft(self,row,*,policy,stage,brief,citations,inventory,fixture_search,raw):
        actual=self._draft_identity(row,policy,stage,brief,citations,inventory,fixture_search,raw)
        need(row.get('draft') and all(row['draft'].get(k)==v for k,v in actual.items()),'draft-drift')
        s=row['scope']
        need(not impact(s['declared'],s['capabilities'],s['paths'],s['path_classes']),
             'release-protected-or-unknown')
        return actual

    def _preflight(self,ledger,row,p,key,*,policy,stage,brief,citations,inventory,
                   fixture_search,raw,review,audit=None):
        exact(p,COMMON|{'input','sequence','audit','review'})
        if key in row['completed']:
            return read_only_result(row['state'],'duplicate-event')
        need(row['state'] in ('revalidate','manual-audit') and not row.get('pass')
             and row.get('draft') and type(review) is bf2.Review
             and review.principal==row['draft']['reviewer'],'preflight-not-current')
        args=dict(policy=policy,stage=stage,brief=brief,citations=citations,
                  inventory=inventory,fixture_search=fixture_search,raw=raw)
        current=self._current_draft(row,**args)
        prior=bf2.PriorFlag(**row['flag']) if row.get('flag') else None
        run=p['sequence']
        need(integer(run) and run==row.get('run_seq',0)+1 and p['input']==current['input']
             and p['review']==hexdigest([review.principal,review.binding,
                                        review.rows,review.scan]),'preflight-receipt')
        if audit is None:
            need(p['audit'] is None,'audit-not-bound')
        else:
            need(type(audit) is bf2.Audit and p['audit']==hexdigest(
                [audit.principal,audit.tuple_digest,audit.decision,audit.flag_receipt]),'audit-not-bound')
        v=bf2.evaluate(self.profile,operator=self.operator,policy=policy,brief=brief,
                     citations=citations,inventory=inventory,fixture_search=fixture_search,
                     snapshot=stage,review=review,run_seq=run,prior=prior,audit=audit)
        state=outcome(v)
        if state=='stopped-audit-rejected':
            need(prior is not None and audit is not None and audit.principal=='five'
                 and audit.decision=='rejected' and audit.tuple_digest==prior.tuple_digest
                 and audit.flag_receipt==prior.flag_receipt
                 and v.get('input_digest')==current['input'],'audit-rejection-not-current')
            row['flag']=None
            row['active']=None
            row['terminal_receipt']=hexdigest([key,v,p['audit']])
        elif state=='manual-audit':
            need(v.get('input_digest')==current['input'] and v.get('sequence')==run
                 and bf2.hexid(v.get('tuple_digest')) and bf2.hexid(v.get('flag_receipt')),
                 'flag-not-current')
            row['flag']={k:v[k] for k in ('input_digest','tuple_digest','flag_receipt','sequence')}
        elif state=='revalidate':
            need(v.get('input_digest')==current['input'] and v.get('sequence')==run, 'pass-not-current')
            if prior is None:
                # Corrected ordinary bytes retain Five's audit duty even when
                # the first strict run passes. Bootstrap a controller prior
                # bound to those exact bytes, then revalidate using real BF2.
                row['flag']=dict(input_digest=current['input'],tuple_digest=v['tuple_digest'],
                   flag_receipt=hexdigest(['bf4-retained-audit',row['seed'],run,v]),sequence=run)
                state='manual-audit'
            else:
                need(v.get('audit_required') is True and v.get('audit_satisfied') is True
                     and v.get('audit_sha256')==p['audit'] and audit is not None
                     and audit.decision=='approved' and v['tuple_digest']==prior.tuple_digest,
                     'audited-pass-required')
                row['pass']=v
        elif state=='held-evidence':
            # A stale audit cannot close a correction or clear its prior flag.
            return read_only_result(state,'preflight-unavailable-or-unknown',
                                    outcome=v.get('outcome'), outcome_reason=v.get('reason'))
        row['run_seq']=run
        if v['outcome']=='DEFECTIVE':
            row['defective']=hexdigest(v)
        row['completed'][key]=True
        why='retained-repair-audit' if state=='manual-audit' and v['outcome']=='PASS' else v['reason']
        res=self._state(row,state,why,key,{'manual-audit':'preflight','revalidate':'prepare'}.get(state))
        return dict(res,outcome=v['outcome'],outcome_reason=v['reason'])

    def _prepare(self,ledger,row,p,key,*,policy,stage,brief,citations,inventory,fixture_search,raw):
        exact(p,COMMON|{'operator','tuple','audit','input','reviewed_manifest','child','event'})
        current=self._current_draft(row,policy=policy,stage=stage,brief=brief,citations=citations,
                                  inventory=inventory,fixture_search=fixture_search,raw=raw)
        v=row.get('pass')
        need(row['state']=='revalidate' and v and row['closure'] and p['operator']=='five'
             and p['input']==current['input'] and p['child']==current['native_id']
             and p['reviewed_manifest']==current['manifest'] and p['tuple']==v['tuple_digest']
             and p['audit']==v['audit_sha256'] and v['audit_satisfied'] is True and integer(p['event']),
             'relaunch-not-approved')
        self._check_parent(row,row['closure'])
        row['child']=dict(id=p['child'],tuple=p['tuple'],manifest=current['manifest'],
                          snapshot=current['snapshot'],order=current['order'],event=p['event'],
                          parent=row['package'],generation=self.profile.generation)
        return self._state(row,'child-prepared','child-identity-committed',key,'register')

    def _child_observed(self,child,receipt):
        exact(receipt,{'record_id','work_order_pin','tuple_digest','manifest_digest'},'child-receipt')
        need(receipt['record_id']==child['id'] and receipt['tuple_digest']==child['tuple']
             and receipt['manifest_digest']==child['manifest'] and bf2.hexid(receipt['work_order_pin']),
             'child-receipt-mismatch')
        with self.native._locked() as ledger:
            entry,_=self.native._entry(ledger,child['id'])
            need(self.native._public(child['id'],entry)==receipt
                 and entry['snapshot']==child['snapshot'] and entry['order']==child['order']
                 and entry['event']==child['event'] and entry['generation']==child['generation'],
                 'foreign-child-receipt')

    def _after_native_create(self):
        """Offline test fault boundary; no callback or external operation."""

    def _register(self,ledger,row,p,key,*,policy,stage,brief,citations,inventory,
                  fixture_search,raw,audit,approval):
        exact(p,COMMON|{'child','tuple','approval'})
        need(row['state'] in ('child-prepared','child-registered-held') and row['parent_fenced']
             and row['closure'] and not row['chief'], 'registration-fenced')
        child=row['child']
        self._current_draft(row,policy=policy,stage=stage,brief=brief,citations=citations,
                            inventory=inventory,fixture_search=fixture_search,raw=raw)
        need(p['child']==child['id'] and p['tuple']==child['tuple']
             and p['approval']==hexdigest(approval),'registration-approval-scope')
        self._check_parent(row,row['closure'])
        a=bf3.authenticate(self.native.key,'release',approval,'release-authority')
        exact(a,{'event','stream','generation','policy','receipt','tuple','manifest',
                 'snapshot','order','needs_pc'},'release-authority')
        need(all(a[k]==child[k] for k in ('event','tuple','manifest','snapshot','order'))
             and a['receipt']==hexdigest(row['pass']), 'registration-approval-scope')
        need(a['stream']==policy.finding and type(a['generation']) is int
             and a['generation']==self.profile.generation and a['policy']==self.profile.policy
             and type(a['needs_pc']) is bool and type(audit) is bf2.Audit
             and audit.principal=='five' and audit.decision=='approved'
             and hexdigest([audit.principal,audit.tuple_digest,audit.decision,audit.flag_receipt])
                 == row['pass']['audit_sha256'],'registration-approval-scope')
        if row['state']=='child-registered-held':
            need(row['registration_approval']==p['approval'],'registration-approval-drift')
            self._child_observed(child,row['child_receipt'])
            return read_only_result(row['state'],'exact-child-replay',receipt=row['child_receipt'])
        result=self.native.register(self.profile,operator=self.operator,policy=policy,stage=stage,
                 brief=brief,citations=citations,inventory=inventory,fixture_search=fixture_search,
                 raw=raw,verdict=row['pass'],audit=audit,approval=approval)
        if result['state']=='PARKED':
            return self._state(row,'wait-pc','pc-required',key,'pc')
        need(result['state'] in ('REGISTERED','RECOVERED'),'native-registrar-held')
        receipt=result['receipt']
        self._child_observed(child,receipt)
        self._after_native_create()
        row['child_receipt']=receipt
        row['registration_approval']=p['approval']
        res=self._state(row,'child-registered-held','child-receipt-confirmed',key,'activate')
        return dict(res,receipt=receipt)

    def _activate(self,ledger,row,p,key):
        exact(p,COMMON|{'parent','child','receipt','closure'})
        if key in row['completed']:
            return read_only_result(row['state'],'duplicate-activation')
        need(row['state']=='child-registered-held' and row['parent_fenced'] and row['active'] is None
             and row['closure'] is not None and p['closure']==hexdigest(row['closure'])
             and p['parent']==row['package'] and p['child']==row['child']['id']
             and p['receipt']==hexdigest(row['child_receipt'])
             and ledger['ids'].get(p['child'])==row['lineage'], 'lineage-cas')
        self._check_parent(row,row['closure'])
        self._child_observed(row['child'],row['child_receipt'])
        row['active']=row['current_package']=p['child']
        row['current_pin']=row['child_receipt']['work_order_pin']
        row['superseded']=p['parent']
        row['completed'][key]=True
        return self._state(row,'awaiting-rebuild','parent-superseded-child-active',key,'built')

    def _built(self,ledger,row,p,key):
        exact(p,COMMON|{'child','pin','candidate','packet','builders','chief','test'})
        need(row['state']=='awaiting-rebuild' and p['child']==row['active']
             and p['pin']==row['current_pin'] and bf2.hexid(p['candidate'],40)
             and p['candidate']!=row['candidate'] and bf2.hexid(p['packet'])
             and bf2.hexid(p['test']) and tokens(p['builders'],1) and type(p['chief']) is bool,
             'build-receipt')
        self._child_observed(row['child'],row['child_receipt'])
        row['built_candidate'],row['builders']=p['candidate'],p['builders']
        row['excluded']=sorted(set(row['excluded'])|set(p['builders'])|set(row['draft']['writers']))
        row['build_packet'],row['build_test']=p['packet'],p['test']
        row['chief']=row['chief'] or p['chief']
        return self._state(row,'held-chief-grade' if row['chief'] else 'awaiting-grade',
                           'chief-staffing-unavailable' if row['chief'] else 'fixture-build-receipt',
                           key,None if row['chief'] else 'grade')

    def _grade(self,ledger,row,p,key,*,output,proof,now,saved_intent=False):
        exact(p,COMMON|{'grade','output','saved'})
        need(not row['chief'],'chief-staffing-unavailable')
        need(row['state']=='awaiting-grade' and row['active'] and type(saved_intent) is bool
             and p['saved'] is saved_intent and p['grade']==hexdigest(proof), 'grade-fenced')
        g=bf3.authenticate(self.native.key,'grade',proof,'grader-proof-unavailable')
        participants=set(row['excluded'])|{row['prior_grader'],'five'}
        need(g.get('record_id')==row['active'] and g.get('pin')==row['current_pin']
             and g.get('candidate')==row['built_candidate'] and g.get('packet_sha')==row['build_packet']
             and g.get('test_sha')==row['build_test'] and g.get('output_snapshot')==p['output']
             and g.get('builders')==row['builders'] and g.get('repairers')==row['draft']['writers']
             and bf2.token(g.get('grader')) and g['grader'] not in participants
             and g.get('chief_affected') is False and integer(now) and integer(g.get('issued'))
             and integer(g.get('expires')) and g['issued']<=now<g['expires'], 'independent-grade-required')
        if row.get('grade_intent'):
            need(row['grade_input']==p['grade'] and row['grade_output']==p['output'],'grade-already-intended')
        result=self.native.grade(self.profile,operator=self.operator,ident=row['active'],
                                 output=output,proof=proof,now=now,saved_intent=saved_intent)
        if result['state']=='PARKED':
            row['pending_grade']=True
            return self._state(row,'wait-pc','pc-required',key,'pc')
        need(result['state'] in ('READY','RECONCILE'),'native-grade-held')
        row['pending_grade']=False
        row['grade_intent'],row['grade_input'],row['grade_output']=result['intent'],p['grade'],p['output']
        row['grader']=g['grader']
        res=self._state(row,'awaiting-grade','inert-grade-intent',hexdigest([row['grade_intent']]),'settle-grade')
        return dict(res,intent=row['grade_intent'])

    def _settle_grade(self,ledger,row,p,key,*,output,proof,verdict,now):
        exact(p,COMMON|{'grade','verdict','intent'})
        need(not row['chief'] and row['state']=='awaiting-grade' and row.get('grade_intent')
             and p['intent']==row['grade_intent'] and p['grade']==row['grade_input']==hexdigest(proof)
             and p['verdict']==hexdigest(verdict),'grade-result-fence')
        g=bf3.authenticate(self.native.key,'grade',proof,'grader-proof-unavailable')
        need(integer(now) and g['issued']<=now<g['expires'],'stale-grade-proof')
        v=bf3.authenticate(self.native.key,'grade-result',verdict,'grade-result-authority')
        expected=dict(intent=row['grade_intent'],candidate=row['built_candidate'],grader=row['grader'],
                      record_id=row['active'],packet_sha=row['build_packet'])
        need(v==dict(expected,outcome='ACCEPT') or v==dict(expected,outcome='NOT ACCEPT'),
             'grade-result-mismatch')
        need(self.native._verify_output(output,g)==row['grade_output'],'grade-output-drift')
        if v['outcome']=='NOT ACCEPT':
            row['completed'][key]=True
            row['active']=None
            row['failure_kind']='grade'
            return self._state(row,'awaiting-trigger','independent-not-accept',key,'submit')
        result=self.native.landing(self.profile,operator=self.operator,ident=row['active'],
                                   output=output,proof=proof,verdict=verdict)
        need(result['state'] in ('OUTBOX','REPLAY'),'native-outbox-held')
        row['completed'][key]=True
        row['landing_instruction']=result['instruction']
        res=self._state(row,'landing-ready','inert-landing-instruction',key,None)
        return dict(res,instruction=result['instruction'])
