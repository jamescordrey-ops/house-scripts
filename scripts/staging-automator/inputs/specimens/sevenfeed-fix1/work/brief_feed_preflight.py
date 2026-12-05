"""BF-2: strict, offline brief-feed evidence evaluation; never registers.

Protected objects (Policy, Review and Audit) are supplied by the controller,
NOT decoded from writer artifacts. The caller owns provenance of each object,
monotonic run sequence and receipt persistence in the brief-feed/v1 store.
"""
from dataclasses import dataclass
from pathlib import Path
import hashlib
import json
import math
import os
import stat
import time
import re
import tempfile

import brief_feed
import brief_preflight as native
import lane_ctl


COMMAND = ('python3', '-m', 'unittest', 'discover', '-s', 'tests')
HEAD = '## Read from the code'
KINDS = frozenset({'behavior', 'proposal', 'scope', 'test', 'gate'})
CRITICAL = frozenset({'sign-in-submit', 'credentials', 'gate-tickets', 'money-movement'})
FLAGS = frozenset({'unknown-impact', 'incomplete-call-path', 'authority-ambiguity',
                   'inherited-interlock', 'frozen-reconciliation', 'prior-repair'})
SHADOW_EFFECTS = (*brief_feed.EFFECTS, 'registration')
COUNTS = ('tests_run', 'passed', 'failed', 'errors', 'skipped')
ID = r'[A-Za-z0-9][A-Za-z0-9_.:-]{0,95}'


class Stop(ValueError):
    def __init__(self, outcome, reason):
        super().__init__(reason)
        self.outcome, self.reason = outcome, reason


def need(condition, reason, outcome='DEFECTIVE'):
    if not condition:
        raise Stop(outcome, reason)


def shape(x, keys, reason):
    need(type(x) is dict and set(x) == set(keys), reason)


def hexid(x, n=64):
    return type(x) is str and re.fullmatch('[0-9a-f]{%d}' % n, x) is not None


def token(x):
    return type(x) is str and re.fullmatch(ID, x) is not None


def path(x):
    return (type(x) is str and 0 < len(x) <= 256 and 1 <= len(x.split('/')) <= 10
            and all(re.fullmatch(r'[A-Za-z0-9_][A-Za-z0-9_.-]{0,95}', s) for s in x.split('/')))


def sha(b):
    return hashlib.sha256(b).hexdigest()


def digest(value):
    return sha(json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'),
                          allow_nan=False).encode('ascii'))


def blob(b):
    return hashlib.sha1(f'blob {len(b)}\0'.encode() + b).hexdigest()


def pairs(values):
    out = {}
    for key, value in values:
        need(key not in out, 'duplicate-json-key')
        out[key] = value
    return out


def parse_json(b):
    need(type(b) is bytes and 0 < len(b) <= 128 * 1024, 'artifact-size')
    return json.loads(b, object_pairs_hook=pairs,
                      parse_constant=lambda _: need(False, 'nonfinite-json'))


@dataclass(frozen=True)
class Policy:
    # Canonical tuples sorted by the controller (records are checked again).
    generation: int
    policy: str
    rubric: str
    repo: str
    base: str
    finding: str
    attempt: str
    scope: tuple
    writers: tuple  # all writers/co-writers/repairers, stable principals
    reviewers: tuple
    auditor: str
    manifest: tuple  # approved immutable source + approved extras
    fixture_paths: tuple
    entries: tuple
    queries: tuple
    frozen: tuple
    allowed_reconciliations: tuple  # (change ID, test path, exact approved explanation)
    expected_gates: tuple  # (gate name, path, symbol, canonical expected JSON)
    cwd: str
    host: str  # exact local offline profile or unsupported PC-only profile
    order: str  # protected canonical native order projection digest; no registration
    declared: tuple
    path_classes: tuple  # approved prefix -> class; unclassified path audits
    capabilities: tuple
    flags: tuple


@dataclass(frozen=True)
class Review:
    principal: str
    binding: str
    # Exact line, stable claim ID, kind, digest of line bytes, support verdict,
    # reason, reviewed source spans (path, first, last), and scope policy digest.
    rows: tuple
    scan: str


@dataclass(frozen=True)
class Audit:
    principal: str
    tuple_digest: str
    decision: str
    flag_receipt: str | None = None


@dataclass(frozen=True)
class PriorFlag:
    input_digest: str
    tuple_digest: str
    flag_receipt: str
    sequence: int


def manifest(items, reason):
    need(type(items) in (tuple, list) and 0 < len(items) <= 256, reason)
    result = {}
    for row in items:
        need(type(row) in (tuple, list) and len(row) == 2, reason)
        p, h = row
        need(path(p) and hexid(h) and p not in result, reason)
        result[p] = h
    need(all(not any('/'.join(f.split('/')[:i]) in result for i in range(1, len(f.split('/'))))
                 for f in result), reason)
    return result


def capture_tree(root):
    """Fresh complete enumeration of the controller's isolated staging root.

    No draft path selects the root. The caller holds it in protected scratch.
    Use relative descriptors, reject all links and special files, and refuse
    bytes or directory names that changed over the capture window.
    """
    flags = os.O_CLOEXEC | os.O_NONBLOCK | os.O_NOFOLLOW
    end = time.monotonic() + 2.0
    rows, observed = [], []
    remaining = 4 * 1024 * 1024
    visited = 0

    def stamp(x):
        return (x.st_dev, x.st_ino, x.st_mode, x.st_size, x.st_mtime_ns, x.st_ctime_ns)

    def timed():
        need(time.monotonic() < end, 'snapshot-deadline', 'UNAVAILABLE')

    def visit(fd, prefix):
        nonlocal remaining, visited
        timed()
        before = stamp(os.fstat(fd))
        with os.scandir(fd) as listing:
            for e in listing:
                timed()
                visited += 1
                need(visited <= 512, 'snapshot-entry-limit')
                name = prefix + e.name
                need(path(name), 'snapshot-path-or-kind')
                meta = os.stat(e.name, dir_fd=fd, follow_symlinks=False)
                if stat.S_ISDIR(meta.st_mode):
                    child = os.open(e.name, os.O_RDONLY | os.O_DIRECTORY | flags, dir_fd=fd)
                    try:
                        need(stamp(os.fstat(child)) == stamp(meta), 'snapshot-changed', 'UNAVAILABLE')
                        visit(child,name+'/')
                    finally:
                        os.close(child)
                else:
                    need(stat.S_ISREG(meta.st_mode) and meta.st_nlink == 1, 'snapshot-path-or-kind')
                    need(len(rows)<256 and 0<=meta.st_size<=remaining, 'snapshot-byte-limit')
                    with os.fdopen(os.open(e.name, os.O_RDONLY | flags, dir_fd=fd),'rb') as f:
                        need(stamp(os.fstat(f.fileno()))==stamp(meta), 'snapshot-changed','UNAVAILABLE')
                        raw=f.read(meta.st_size+1)
                        need(len(raw)==meta.st_size and stamp(os.fstat(f.fileno()))==stamp(meta),
                             'snapshot-changed','UNAVAILABLE')
                    remaining-=len(raw)
                    rows.append((name,'regular',raw))
                need(stamp(os.stat(e.name,dir_fd=fd,follow_symlinks=False))==stamp(meta),
                     'snapshot-changed','UNAVAILABLE')
                observed.append((name,stamp(meta)))
        need(stamp(os.fstat(fd))==before, 'snapshot-changed','UNAVAILABLE')

    rootfd=os.open(root,os.O_RDONLY | os.O_DIRECTORY | flags)
    try:
        start=stamp(os.fstat(rootfd))
        visit(rootfd,'')
        for name, info in observed:
            timed()
            need(stamp(os.stat(name,dir_fd=rootfd,follow_symlinks=False))==info,
                 'snapshot-changed','UNAVAILABLE')
        need(stamp(os.fstat(rootfd))==start==stamp(os.lstat(root)), 'snapshot-changed','UNAVAILABLE')
    finally:
        os.close(rootfd)
    return tuple(sorted(rows))


def captured(items):
    # Input is an independent enumeration, not the writer's inventory. The
    # capture boundary must provide complete (path, lstat kind, stable bytes)
    # records from the immutable staged snapshot, never open paths from prose.
    need(type(items) in (list, tuple) and 0 < len(items) <= 256, 'snapshot-size')
    files = {}
    total = 0
    for triple in items:
        need(type(triple) in (tuple, list) and len(triple) == 3, 'snapshot-entry')
        name, kind, data = triple
        need(path(name) and kind == 'regular' and name not in files, 'snapshot-path-or-kind')
        need(type(data) is bytes, 'snapshot-unreadable-or-changed', 'UNAVAILABLE')
        total += len(data)
        need(total <= 4 * 1024 * 1024, 'snapshot-byte-limit')
        files[name] = data
    return files


def classified(policy, affected):
    """Same policy-owned floor usable at intake and independently at preflight."""
    declared = set(policy.declared)
    impact = set(policy.capabilities) | declared
    if not declared or declared - ({'ordinary'} | CRITICAL):
        impact.add('unknown-impact')
    for p in affected:
        classes = {kind for prefix, kind in policy.path_classes
                   if p == prefix or p.startswith(prefix + '/')}
        impact |= classes or {'unknown-impact'}
    impact.update(policy.flags)
    critical = impact & CRITICAL
    uncertain = impact - ({'ordinary'} | CRITICAL)
    return tuple(sorted(critical | uncertain))


def scan(files, queries):
    # Closed, independently reproducible whole-tree lexical scan. Its limit
    # (cannot prove dynamic dependencies) is explicit and does not count as
    # semantic support. An independent review adjudicates each cited match.
    need(type(queries) is tuple and 0 < len(queries) <= 12
         and len(set(queries)) == len(queries)
         and all(type(q) is str and re.fullmatch(r'[A-Za-z0-9_./-]{1,80}', q)
                 for q in queries), 'fixture-query-policy', 'UNAVAILABLE')
    hits = []
    for name, data in sorted(files.items()):
        lines = data.decode('utf-8').splitlines()
        for number, line in enumerate(lines, 1):
            for q in queries:
                if q in line:
                    hits.append([name, number, q])
                    need(len(hits) <= 512, 'fixture-scan-limit', 'UNAVAILABLE')
    return hits


def binding(policy, brief, citations, inventory, fixtures):
    return digest([policy.generation, policy.policy, policy.rubric, policy.repo,
                   policy.base, policy.finding, policy.attempt, policy.scope,
                   policy.order, policy.host, policy.cwd, sha(brief), sha(citations),
                   sha(inventory), sha(fixtures), digest(policy.manifest),
                   digest([policy.fixture_paths, policy.entries, policy.queries,
                           policy.frozen, policy.allowed_reconciliations,
                           policy.expected_gates, policy.writers, policy.reviewers, policy.auditor,
                           policy.declared, policy.path_classes, policy.capabilities, policy.flags])])


def brief_lines(brief):
    need(type(brief) is bytes and 0 < len(brief) <= 64 * 1024, 'brief-size')
    text = brief.decode('utf-8')
    lines = text.splitlines()
    need(len(lines) <= 512 and all(len(s) <= 4096 for s in lines), 'brief-line-limit')
    need(lines.count(native.HEADING) == 1, 'claims-block-count')
    need(lines.count(HEAD) == 1, 'citation-index-heading')
    start = lines.index(native.HEADING)
    need(start + 3 < len(lines) and lines[start+1] == '```json', 'claims-block-shape')
    ends = [i for i in range(start+2, len(lines)) if lines[i] == '```']
    need(len(ends) == 1 and ends[0] == len(lines)-1, 'claims-block-shape')
    raw = '\n'.join(lines[start+2:ends[0]])
    explicit = parse_json(raw.encode())
    shape(explicit, {'suite', 'gates', 'frozen_tests', 'behavior_changes'}, 'claims-schema')
    try:
        claims = native.parse_claims(text)
    except native.ClaimsError as exc:
        raise Stop('DEFECTIVE', exc.category) from exc
    # Every nonblank line outside the closed structural grammar is material,
    # including unknown headings, fences, conditions and commands. The protected
    # verifier must hold compound/ambiguous spans until split, never certify
    # a partial interpretation as support for the entire line.
    idx = lines.index(HEAD)
    need(idx < start, 'citation-index-position')
    ids = lines[idx+1:start]
    need(ids and all(re.fullmatch(r'- ' + ID, x) for x in ids), 'citation-index-shape')
    claims_ids = [x[2:] for x in ids]
    need(len(set(claims_ids)) == len(claims_ids), 'citation-index-duplicate')
    material = {i+1: sha(line.encode()) for i, line in enumerate(lines[:idx]) if line.strip()}
    need(0 < len(material) <= 64, 'material-limit')
    return claims, material, claims_ids


def anchor(files, p, lo, hi):
    need(path(p) and p in files, 'citation-path')
    lines = files[p].decode().splitlines()
    need(type(lo) is int and type(hi) is int and 1 <= lo <= hi <= len(lines)
         and hi-lo < 120, 'citation-range')
    return lines[lo-1:hi]


def verify_review(policy, files, citation_bytes, fixture_bytes, material, ids, review, key):
    writer = parse_json(citation_bytes)
    need(type(writer) is list and len(writer) == len(ids), 'citation-count')
    citations = {}
    for x in writer:
        shape(x, {'id','kind','line','path','start','end','commit','blob','proves'}, 'citation-schema')
        i = x['id']
        need(token(i) and i not in citations and type(x['kind']) is str and x['kind'] in KINDS
             and type(x['line']) is int and x['line'] in material
             and type(x['proves']) is str and 0 < len(x['proves']) <= 640, 'citation-fields')
        need(x['commit'] == policy.base, 'citation-commit')
        anchor(files, x['path'], x['start'], x['end'])
        need(x['blob'] == blob(files[x['path']]), 'citation-blob')
        citations[i] = x
    need(set(citations) == set(ids), 'citation-index-mismatch')
    need(set(material) == {x['line'] for x in citations.values()}
         and len(citations) == len(material), 'coverage-gap-or-duplicate')
    f = parse_json(fixture_bytes)
    shape(f, {'count','inventory','entries','queries','matches','limits'}, 'fixture-schema')
    need(type(f['count']) is int and f['count'] == len(files)
         and f['inventory'] == digest(sorted((p, sha(b)) for p,b in files.items()))
         and f['entries'] == list(policy.entries) and f['queries'] == list(policy.queries)
         and f['limits'] == 'lexical-only; dynamic edges require independent review', 'fixture-scan-incomplete')
    need(all(p in files for p in policy.entries), 'fixture-entry-missing')
    hits = scan(files, policy.queries)
    need(type(f['matches']) is list and len(f['matches']) == len(hits), 'fixture-match-count')
    for x,y in zip(f['matches'],hits):
        need(type(x) is list and len(x)==4 and x[:3] == y and x[3] in
             ('fixture','wrapper','not-applicable'), 'fixture-match-mismatch')
    need(type(review) is Review and review.binding == key and token(review.principal)
         and review.principal in policy.reviewers and review.principal not in policy.writers,
         'independent-verifier-missing', 'UNAVAILABLE')
    need(review.scan == sha(fixture_bytes), 'independent-scan-missing', 'UNAVAILABLE')
    need(type(review.rows) is tuple and len(review.rows) == len(material), 'coverage-gap-or-duplicate')
    remaining = dict(material)
    for row in review.rows:
        need(type(row) is tuple and len(row)==8, 'review-row')
        line,i,kind,line_sha,verdict,reason,anchors,authority = row
        need(type(line) is int and line in remaining and token(i) and i in citations
             and line_sha == remaining[line], 'coverage-gap-or-duplicate')
        x = citations[i]
        need(x['line'] == line and x['kind'] == kind, 'claim-class-or-span-mismatch')
        need(type(reason) is str and bool(reason.strip()) and len(reason) <= 1500
             and type(anchors) is tuple and 0 < len(anchors) <= 12, 'support-reason-missing')
        need((x['path'],x['start'],x['end']) in anchors, 'support-anchor-missing')
        for a in anchors:
            need(type(a) is tuple and len(a)==3, 'support-anchor')
            anchor(files,*a)
        if verdict == 'contradicted':
            raise Stop('DEFECTIVE','citation-unsupported')
        need(verdict == 'supported' and authority == policy.policy,
             'citation-unproved', 'FLAG')
        del remaining[line]
    need(not remaining, 'coverage-gap-or-duplicate')
    return digest([review.principal,review.binding,review.rows,review.scan])


def claims_check(c,p,files):
    suite=c['suite']
    shape(suite,set(COUNTS)|{'cwd','command','failures'},'suite-schema')
    need(all(set(x) in ({'test','kind'}, {'test','kind','reason_contains'})
             and 0<len(x['test'])<=400 and len(x.get('reason_contains',''))<=600
             for x in suite['failures']),'failure-schema')
    need(suite['command'] == list(COMMAND) and suite['cwd'] == p.cwd, 'runner-profile')
    need(len(suite['failures']) <= 256, 'failure-count')
    ran,passed,failed,errors,skipped = (suite[k] for k in COUNTS)
    need(0 < ran <= 10000 and skipped<=ran and passed==max(0,ran-failed-errors-skipped)
         and sum(x['kind']=='failure' for x in suite['failures'])==failed
         and sum(x['kind']=='error' for x in suite['failures'])==errors
         and failed+errors==len(suite['failures']), 'suite-counts')
    for k in ('frozen_tests','behavior_changes'):
        need(len(c[k]) <= 64, 'claims-size')
    need(all(path(f) for f in c['frozen_tests']) and sorted(c['frozen_tests'])==sorted(p.frozen), 'frozen-policy')
    need(all(f in files for f in p.frozen), 'frozen-test-absent')
    ids=set()
    for x in c['behavior_changes']:
        need(set(x) in ({'id','code_paths','affected_tests'},
                        {'id','code_paths','affected_tests','reconciliations'}),
             'behavior-schema')
        i=x['id']; xs=x['code_paths']; tests=x['affected_tests']
        need(token(i) and i not in ids and len(xs)<=64 and len(tests)<=64
             and all(path(f) and f in p.scope and f in files for f in xs)
             and all(path(f) and f in files for f in tests), 'affected-set')
        ids.add(i)
        for f,prose in x.get('reconciliations',{}).items():
            need((i,f,prose) in p.allowed_reconciliations, 'forbidden-frozen-reconciliation')
    need(0<len(c['gates'])<=32 and all(set(g)=={'name','code_ref','expected'}
         and set(g['code_ref'])=={'path','symbol'} for g in c['gates']),'gate-schema')
    gates=tuple((g['name'],g['code_ref']['path'],g['code_ref']['symbol'],
                 json.dumps(g['expected'],sort_keys=True,separators=(',',':'))) for g in c['gates'])
    need(gates and gates==p.expected_gates and all(path(x[1]) and x[1] in files for x in gates), 'gate-policy')

    # Native _preflight_gates resolves paths in cwd's projected tree. Require
    # the protected repo-relative path to name a strict descendant of that
    # same cwd. An unprefixed root path must never alias a suite-local file.
    need(path(p.cwd) and all(x[1].startswith(p.cwd + '/') for x in gates),
         'gate-outside-runner-projection')


def same_json(expected, actual):
    """Type-and-value comparison over JSON values, without Python coercions."""
    if type(expected) is not type(actual):
        return False
    if type(expected) is dict:
        return (all(type(k) is str for k in actual)
                and expected.keys() == actual.keys()
                and all(same_json(v, actual[k]) for k, v in expected.items()))
    if type(expected) is list:
        return (len(expected) == len(actual)
                and all(same_json(e, a) for e, a in zip(expected, actual)))
    if type(expected) is float and not (math.isfinite(expected) and math.isfinite(actual)):
        return False
    return type(expected) in (type(None), bool, int, float, str) and expected == actual


def guarded_run(policy, claims, files):
    # Reuse the native bounded offline sandbox implementation, not the native
    # drive/cache or branch transport. Only a constant command, fixed budget,
    # protected profile and exact captured/hashed approved inputs may run.
    need(policy.host == 'offline-unittest-v1', 'required-host-unavailable', 'UNAVAILABLE')
    need(path(policy.cwd), 'runner-cwd')
    with tempfile.TemporaryDirectory(prefix='bf2-strict-') as tmp:
        root=Path(tmp)
        for p,b in files.items():
            dst=root / p
            dst.parent.mkdir(parents=True,exist_ok=True)
            dst.write_bytes(b)
        if native.screen_conflicts(claims,root,strict=True):
            raise Stop('FLAG','frozen-conflict')
        # Native runner projects only cwd. Never call this profile if a
        # required sibling lies outside that boundary: no test-double PASS.
        need(all(f.startswith(policy.cwd+'/') for f in policy.fixture_paths),
             'fixture-outside-runner-projection','UNAVAILABLE')
        sroot=root / policy.cwd
        before=lane_ctl.tree_hash(sroot,strict=True)
        result=lane_ctl.preflight_suite({'work_dir':str(root),'cwd':policy.cwd,
                'sandbox':'workspace-write','command':list(COMMAND),'timeout_s':20,
                'gates':claims['gates']})
        need(result.get('ok') is True and result.get('sandbox')=='workspace-write'
             and before==result.get('tree_sha256_before')==result.get('tree_sha256_after')
             and before==lane_ctl.tree_hash(sroot,strict=True)
             and all((root/p).read_bytes()==b for p,b in files.items()),
             'runner-or-tree-unavailable','UNAVAILABLE')
        need(not native.compare_suite(claims['suite'],result), 'suite-mismatch')
        actual = result.get('gates',[])
        need(len(actual)==len(claims['gates']) and all(
             type(g) is dict and g.get('name')==x['name'] and 'actual' in g
             and same_json(x['expected'],g['actual'])
             and not (isinstance(g.get('actual'),dict) and 'unverifiable' in g['actual'])
             for g,x in zip(actual,claims['gates'])), 'gate-mismatch')
        return digest([{k:result[k] for k in COUNTS},result['failures'],actual,before])


def evaluate(profile=None,*, operator=None, policy=None, brief=None, citations=None,
             inventory=None, fixture_search=None, snapshot=None, review=None, run_seq=None,
             prior=None, audit=None):
    """Evaluate one scratch tuple. Return evidence, never mutate a feed or queue."""
    effects=brief_feed.Traps().report()
    # Registration has no callable route in BF-2; track it explicitly.
    for counters in effects.values():
        counters['registration'] = 0
    def out(state,reason,**rest):
        return dict(outcome=state,reason=reason,effects=effects,**rest)
    try:
        active = brief_feed._profile(profile,operator)
    except (ValueError,TypeError,AttributeError):
        active = False
    if not active:
        return out('OFF','unverified-or-off')
    try:
        need(type(policy) is Policy and policy.generation==profile.generation
             and policy.policy==profile.policy and hexid(policy.rubric) and hexid(policy.base,40)
             and hexid(policy.order) and policy.repo in profile.repositories
             and token(policy.finding) and token(policy.attempt)
             and type(run_seq) is int and 0<run_seq<2**63, 'controller-policy', 'UNAVAILABLE')
        need(all(type(x) is bytes and 0<len(x)<=128*1024 for x in
                 (brief,citations,inventory,fixture_search)), 'artifact-size')
        approved=manifest(policy.manifest,'approved-manifest')
        need(isinstance(snapshot, Path) and snapshot.is_absolute(),
             'snapshot-unavailable','UNAVAILABLE')
        files=captured(capture_tree(snapshot))
        actual={p:sha(b) for p,b in files.items()}
        need(actual==approved==manifest(parse_json(inventory),'writer-inventory'), 'inventory-mismatch')
        need(type(policy.scope) is tuple and 0<len(policy.scope)<=64
             and len(set(policy.scope))==len(policy.scope)
             and all(path(p) and p in files for p in policy.scope), 'scope-path')
        need(all(path(x) and x in files for x in policy.fixture_paths), 'fixture-missing')
        claims, material, ids=brief_lines(brief)
        key=binding(policy,brief,citations,inventory,fixture_search)
        classification=classified(policy,policy.scope)
        # Controller run numbers are per input tuple. A later run cannot
        # omit its protected FLAG lineage to launder audit into bypass.
        need(run_seq==1 or prior is not None, 'missing-flag-lineage','UNAVAILABLE')
        if prior is not None:
            need(type(prior) is PriorFlag and prior.input_digest==key
                 and hexid(prior.tuple_digest) and hexid(prior.flag_receipt)
                 and type(prior.sequence) is int and prior.sequence<run_seq,
                 'stale-flag-revalidate','UNAVAILABLE')
        if audit is not None:
            need(type(audit) is Audit and audit.principal==policy.auditor
                 and audit.decision in ('resolved','approved','rejected')
                 and prior is not None and audit.flag_receipt==prior.flag_receipt
                 and audit.tuple_digest==prior.tuple_digest, 'stale-audit','UNAVAILABLE')
            if audit.decision=='rejected':
                return out('FLAG','audit-rejected',input_digest=key,route='stop')
        try:
            support=verify_review(policy,files,citations,fixture_search,material,ids,review,key)
            claims_check(claims,policy,files)
            suite=guarded_run(policy,claims,files)
        except Stop as e:
            if e.outcome != 'FLAG':
                raise
            return out('FLAG',e.reason,input_digest=key,tuple_digest=key,route='audit-required',
                       flag_receipt=digest([key,run_seq,e.reason]),sequence=run_seq)
        release=digest([key,support,suite])
        record=dict(input_digest=key,tuple_digest=release,sequence=run_seq,
                    support_sha256=support,suite_sha256=suite)
        must_audit=bool(classification) or prior is not None
        # An audit of a mechanical FLAG may permit revalidation but is not
        # an approval of the new release evidence. Carry the audit duty.
        audit_ok=(audit is not None and audit.decision=='approved'
                  and audit.tuple_digest==release)
        if must_audit and not audit_ok:
            return out('FLAG','audit-required',route='audit-required',classification=classification,
                       flag_receipt=digest([release,run_seq,'audit-required']),**record)
        return out('PASS','strict-pass',route='shadow-receipt',classification=classification,
                   audit_required=must_audit,audit_satisfied=must_audit and audit_ok,
                   audit_sha256=digest([audit.principal,audit.tuple_digest,audit.decision,
                                        audit.flag_receipt]) if audit_ok else None,**record)
    except Stop as e:
        return out(e.outcome,e.reason)
    except (OSError,native.FrozenTestUnavailable,RuntimeError):
        return out('UNAVAILABLE','scratch-unavailable')
    except (ValueError,TypeError,KeyError,AttributeError,RecursionError):
        return out('DEFECTIVE','invalid-structured-evidence')
