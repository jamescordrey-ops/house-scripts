"""Executed over the pilot's pinned SSH route. Does not edit house drivers."""
import base64
import fcntl
import glob
import datetime
import math
import hashlib
import ast
import json
import os
import re
import stat
from pathlib import Path
import subprocess
import sys
import time
import tomllib
from urllib.parse import unquote, urlsplit
import tempfile
import shutil


# Runs inside the transient unit. The child records successful acquisition
# before exec, so a failing driver can never trigger an uninhibited rerun.
INHIBIT_CHILD = """
import json, os, sys
from pathlib import Path
path = Path(sys.argv[1])
tmp = path.with_suffix('.tmp')
tmp.write_text(json.dumps({'status': 'acquired', 'what': 'idle:sleep'}))
tmp.replace(path)
os.execv(sys.argv[2], sys.argv[2:])
"""
INHIBIT_RUNNER = """
import json, subprocess, sys
from pathlib import Path
path = Path(sys.argv[1])
driver = sys.argv[3:]
command = ['systemd-inhibit', '--no-ask-password', '--what=idle:sleep', '--mode=block',
           '--who=windmill-conveyor', '--why=lane job running', '--',
           sys.executable, '-c', sys.argv[2], str(path)] + driver
try:
    rc = subprocess.call(command)
    failure = {'status': 'failed', 'reason': 'inhibitor exited before job start', 'rc': rc}
except OSError as exc:
    rc = 127
    failure = {'status': 'failed', 'reason': type(exc).__name__, 'errno': exc.errno}
if path.exists() and json.loads(path.read_text()).get('status') == 'acquired':
    sys.exit(rc)
tmp = path.with_suffix('.tmp')
tmp.write_text(json.dumps(failure))
tmp.replace(path)
sys.exit(subprocess.call(driver))
"""


def run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=25)


def digest(path):
    try:
        data = Path(path).read_bytes()
        st = os.stat(path)
        return {"exists": True, "size": len(data), "sha256": hashlib.sha256(data).hexdigest(), "mtime": st.st_mtime}
    except FileNotFoundError:
        return {"exists": False}


# Bound job text at collection. Suppress the whole line on recognized
# sensitive material; clipping only the match could retain a fragment.
PROBE_FIRST_LINE_BYTES = 256
_PROBE_READ_BYTES = 4096
_LEGACY_SECRET_NAME = re.compile(
    r"(?:authorization|[a-z0-9_-]*"
    r"(?:token|pass(?:word|wd|phrase)?|secret|credential|api[-_]?key|"
    r"access[-_]?key|private[-_]?key|session[-_]?id)|key)", re.I
)
_FIELD_ASSIGNMENT = re.compile(r'(?<![\w-])(?P<name>[a-z0-9_-]+)[\x22\x27]?\s*[:=]', re.I)
_FIELD_ARGUMENT = re.compile(r'(?<!\w)--(?P<name>[a-z0-9_-]+)\s+', re.I)
_FIELD_BOUNDARY = re.compile(r'[-_]+|(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])')
_SECRET_COMPONENTS = frozenset({
    'authorization', 'token', 'pass', 'password', 'passwd', 'passphrase',
    'pwd', 'secret', 'credential', 'key', 'apikey', 'accesskey',
    'privatekey', 'sessionid',
})
_AUTH_SCHEME = re.compile(r'\b(?:bearer|basic)\s+[^\s\x00-\x1f]+', re.I)
_URL = re.compile(r'\b[A-Za-z][A-Za-z0-9+.-]*://[^\s<>\x22\x27]+')
_EMAIL_ADDRESS = re.compile(r'\b[\w.+%-]+@[\w.-]+\.[a-z]{2,}\b', re.I)
_ENCODED_CREDENTIAL = re.compile(
    r'\b(?:github_pat_[a-z0-9_]{20,}|gh[pousr]_[a-z0-9]{24,}|'
    r'xox[baprs]-[a-z0-9-]{12,}|sk-(?:proj-)?[a-z0-9_-]{20,}|'
    r'eyJ[a-z0-9_-]{8,}\.[a-z0-9_-]{8,}\.[a-z0-9_-]{8,})\b', re.I)


def _probe_marker(text):
    # Match the consumers' stripping and prefix checks.
    clean = text.lstrip()
    return next((word for word in ('BLOCKED', 'DONE') if clean.startswith(word)), '')


def _has_secret_field(text, pattern=_FIELD_ASSIGNMENT):
    for match in pattern.finditer(text):
        name = match['name'].lstrip('-')
        # Preserve compact legacy names, then look for whole name components
        # anywhere in the field, not for bare substrings such as in "keyboard".
        if _LEGACY_SECRET_NAME.fullmatch(name):
            return True
        parts = [part.lower().rstrip('0123456789') for part in _FIELD_BOUNDARY.split(name)]
        if (_SECRET_COMPONENTS.intersection(parts)
                or any(a == 'session' and b == 'id' for a, b in zip(parts, parts[1:]))):
            return True
    return False


def _has_credential_url(text):
    for match in _URL.finditer(text):
        try:
            url = urlsplit(match.group())
        except ValueError:
            return True  # A malformed URI is not useful evidence.
        if '@' in url.netloc or _has_secret_field(unquote(url.query + '&' + url.fragment)):
            return True
    return False


def probe_first_line(path):
    with open(path, 'rb') as file:
        raw = file.readline(_PROBE_READ_BYTES + 1)
    text = raw.decode('utf-8', errors='replace').rstrip('\r\n')
    if len(raw) > _PROBE_READ_BYTES:
        note = '[truncated]'
    elif (_has_secret_field(text) or _AUTH_SCHEME.search(text)
          or _has_secret_field(text, _FIELD_ARGUMENT) or _has_credential_url(text)
          or _EMAIL_ADDRESS.search(text) or _ENCODED_CREDENTIAL.search(text)):
        note = '[redacted]'
    else:
        capped = text.encode('utf-8')[:PROBE_FIRST_LINE_BYTES].decode('utf-8', errors='ignore')
        marker = _probe_marker(text)
        return (marker + ' [truncated]') if marker and not _probe_marker(capped) else capped
    return ' '.join(filter(None, (_probe_marker(text), note)))


# Exact filenames actually produced by grade_files. Never suppress generic
# dotfiles, nested aliases, or similar names from candidate source.
GRADE_BRIEF_NAME = ".conveyor-grade-brief.md"
GRADE_MANIFEST_NAME = ".conveyor-deliverables.json"
GRADE_METADATA_NAMES = frozenset({GRADE_BRIEF_NAME, GRADE_MANIFEST_NAME})


def grade_source_walk(root):
    """Yield source entries in a grade folder, never its reserved controls."""
    root = Path(root)
    for entry in sorted(root.rglob("*")):
        if entry.relative_to(root).parts[0] not in GRADE_METADATA_NAMES:
            yield entry


def grade_files(c, prepare=False):
    """Copy only declared inputs; never clean or overwrite an existing folder."""
    context = c['grade_context']
    work = Path(c['work_dir'])
    build = Path(context['build_work_dir']).resolve()
    manifest_name = GRADE_MANIFEST_NAME
    payload = json.dumps(context['manifest'], sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(payload).hexdigest() != context['sha256']:
        raise ValueError('deliverable manifest hash mismatch in record')
    if not work.is_absolute() or work.is_symlink():
        raise ValueError('grade folder must be an absolute non-symlink path')
    work = work.resolve()
    if work == build or build in work.parents or work in build.parents:
        raise ValueError('grade folder overlaps build folder')

    def target(name):
        path = Path(name)
        if path.is_absolute() or '..' in path.parts or path == Path('.'):
            raise ValueError('grade input must have a relative file path: ' + name)
        dest = work / path
        if dest.is_symlink() or any(p.is_symlink() for p in dest.parents):
            raise ValueError('symlink in grade input path: ' + name)
        return dest

    brief_name = GRADE_BRIEF_NAME
    inputs = {brief_name: (context['brief_source'], c['brief_sha256'])}
    for dep in c['dependencies']:
        name = dep['path']
        if Path(name).parts and Path(name).parts[0] in GRADE_METADATA_NAMES:
            raise ValueError('grade input collides with reserved metadata: ' + name)
        pair = (dep['source_path'], dep['sha256'])
        if name in inputs and inputs[name][1] != pair[1]:
            raise ValueError('conflicting grade input hashes: ' + name)
        inputs[name] = pair
    allowed = set(inputs) | {manifest_name}
    for name in allowed:
        target(name)
    if prepare:
        if work.exists():
            directories = {str(parent) for name in allowed for parent in Path(name).parents
                           if parent != Path('.')}
            for name in GRADE_METADATA_NAMES:
                control = work / name
                if control.is_symlink() or (control.exists() and not control.is_file()):
                    raise ValueError('invalid grade metadata: ' + name)
            for path in grade_source_walk(work):
                expected = directories if path.is_dir() else allowed
                if path.is_symlink() or str(path.relative_to(work)) not in expected:
                    raise ValueError('unexpected existing grade folder content: ' + str(path))
        work.mkdir(parents=True, exist_ok=True)
        for name, (source, expected) in inputs.items():
            dest = target(name)
            data = Path(source).read_bytes()
            if hashlib.sha256(data).hexdigest() != expected:
                raise ValueError('source hash mismatch: ' + str(source))
            if dest.exists():
                if dest.read_bytes() != data:
                    raise ValueError('existing grade input differs: ' + name)
            else:
                dest.parent.mkdir(parents=True, exist_ok=True)
                with dest.open('xb') as f:
                    f.write(data)
        dest = target(manifest_name)
        if not dest.exists():
            with dest.open('xb') as f:
                f.write(payload)
    if target(manifest_name).read_bytes() != payload:
        raise ValueError('grade folder manifest changed')
    if hashlib.sha256(target(brief_name).read_bytes()).hexdigest() != c['brief_sha256']:
        raise ValueError('grade brief changed')
    checks = []
    for name, expected in context['manifest'].items():
        for origin, path in [('build', build / name), ('grade', target(name))]:
            meta = digest(path)
            checks.append({'origin': origin, 'path': str(path), 'expected_sha256': expected, **meta})
    mismatches = [x for x in checks if x.get('sha256') != x['expected_sha256']]
    return {'ok': not mismatches, 'outcome': 'mismatch' if mismatches else 'match',
            'reason': 'build deliverable changed or missing' if mismatches else '',
            'checks': checks, 'manifest_sha256': context['sha256']}


def verify_deliverables(work_dir, manifest):
    if not isinstance(manifest, dict) or not manifest:
        raise ValueError('build manifest must be a non-empty path/hash object')
    build = Path(work_dir).resolve()
    checks = []
    for name, expected in manifest.items():
        rel = Path(name)
        if rel.is_absolute() or '..' in rel.parts or rel == Path('.'):
            raise ValueError('manifest paths must be relative files')
        target = (build / rel).resolve()
        if build not in target.parents or not isinstance(expected, str) or not re.fullmatch('[a-f0-9]{64}', expected):
            raise ValueError('invalid manifest entry')
        checks.append({'origin': 'build', 'path': name, 'expected_sha256': expected, **digest(target)})
    return checks


def verify_manifest(c):
    path = Path(c['manifest_path'])
    if digest(path).get('sha256') != c['manifest_sha256']:
        raise ValueError('build manifest missing or hash mismatch')
    manifest = json.loads(path.read_text())
    for checked in verify_deliverables(c['work_dir'], manifest):
        if checked.get('sha256') != checked['expected_sha256']:
            raise ValueError('manifest deliverable missing or hash mismatch: ' + checked['path'])
    return {'ok': True, 'manifest': manifest, 'manifest_sha256': c['manifest_sha256']}


def rehash_deliverables(c):
    manifest = c['manifest']
    payload = json.dumps(manifest, sort_keys=True, separators=(',', ':')).encode()
    if hashlib.sha256(payload).hexdigest() != c['manifest_sha256']:
        raise ValueError('deliverable manifest hash mismatch in record')
    checks = verify_deliverables(c['work_dir'], manifest)
    matches = all(check.get('sha256') == check['expected_sha256'] for check in checks)
    return {'ok': matches, 'outcome': 'match' if matches else 'mismatch',
            'reason': '' if matches else 'build deliverable changed or missing',
            'checks': checks, 'manifest_sha256': c['manifest_sha256']}


def project_graded_source(c, source, scratch):
    # Stage only the sealed candidate dependencies, never arbitrary files
    # created after prepare-grade. A source path must remain regular and
    # must hash to its pinned input immediately before copying.
    paths = {dep['path']: dep['sha256'] for dep in c['dependencies']}
    for name, expected in c['grade_context']['manifest'].items():
        if paths.get(name) != expected:
            raise ValueError('grade source manifest conflicts with declared dependencies')
    entries = {}
    for entry in grade_source_walk(source):
        if entry.is_symlink():
            raise ValueError('symlink in graded source')
        if entry.is_dir():
            continue
        if not entry.is_file():
            raise ValueError('unsupported entry in graded source')
        relative = str(entry.relative_to(source))
        if relative not in paths:
            raise ValueError('unlisted entry in graded source')
        entries[relative] = entry
    if set(entries) != set(paths):
        raise ValueError('declared graded source is missing')
    scratch.mkdir()
    for relative, entry in entries.items():
        data = entry.read_bytes()
        if hashlib.sha256(data).hexdigest() != paths[relative]:
            raise ValueError('graded source bytes changed')
        dest = scratch / relative
        dest.parent.mkdir(parents=True, exist_ok=True)
        with dest.open('xb') as file:
            file.write(data)


def tree_hash(root, *, graded_source=False, strict=False):
    h = hashlib.sha256()
    if strict:
        def raise_walk_error(exc):
            raise exc

        # Include directory entries so directory symlinks cannot disappear
        # from the observation when the walk skips their targets.
        paths = sorted(Path(directory) / name
                       for directory, dirs, files in os.walk(root, onerror=raise_walk_error)
                       for name in dirs + files)
    else:
        paths = grade_source_walk(root) if graded_source else sorted(Path(root).rglob('*'))
    for path in paths:
        if strict:
            mode = path.lstat().st_mode
            if stat.S_ISDIR(mode):
                continue
            if not stat.S_ISREG(mode):
                raise ValueError('unsupported entry in suite source')
        elif not path.is_file() or path.is_symlink():
            continue
        h.update(str(path.relative_to(root)).encode() + b'\0' + path.read_bytes())
    return h.hexdigest()


def _literal(node, values):
    if isinstance(node, ast.Constant): return node.value
    if isinstance(node, (ast.List, ast.Tuple)):
        vals = [_literal(x, values) for x in node.elts]
        return vals if isinstance(node, ast.List) else tuple(vals)
    if isinstance(node, ast.Dict): return {_literal(k, values): _literal(v, values) for k, v in zip(node.keys, node.values)}
    if isinstance(node, ast.Name) and node.id in values: return values[node.id]
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        v = _literal(node.operand, values); return -v if isinstance(node.op, ast.USub) else +v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult)):
        a, b = _literal(node.left, values), _literal(node.right, values)
        return a + b if isinstance(node.op, ast.Add) else a - b if isinstance(node.op, ast.Sub) else a * b
    raise ValueError('not a literal expression')


def gate_value(path, symbol):
    return _gate_value_bytes(Path(path).read_bytes(), symbol)


def _gate_value_bytes(data, symbol):
    tree = ast.parse(data); values = {}
    for node in tree.body:
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            try: value = _literal(node.value, values)
            except Exception: continue
            for target in (node.targets if isinstance(node, ast.Assign) else [node.target]):
                if isinstance(target, ast.Name): values[target.id] = value
        if isinstance(node, ast.FunctionDef) and node.name == symbol:
            if node.args.args or node.args.vararg or node.args.kwarg or node.args.kwonlyargs:
                raise ValueError('gate function must take zero arguments')
            body = [x for x in node.body if not (isinstance(x, ast.Expr) and isinstance(x.value, ast.Constant) and isinstance(x.value.value, str))]
            if len(body) != 1 or not isinstance(body[0], ast.Return): raise ValueError('function has side effects or non-literal body')
            return _literal(body[0].value, values)
    if symbol not in values: raise ValueError('missing or indeterminate symbol')
    return values[symbol]


# Executed with isolated Python before any candidate path is on sys.path.
# This channel is deliberately separate from candidate stdout/stderr.
_PREFLIGHT_RUNNER = r"""
import io, json, os, sys, traceback, unittest
from pathlib import Path
runner = unittest.TextTestRunner(stream=io.StringIO(), verbosity=0)
loader = unittest.TestLoader()
write_json = json.dumps
result_path = Path(sys.argv[1])
sys.path.insert(0, os.getcwd())
suite = loader.discover('tests')
result = runner.run(suite)
failures = [dict(test=test.id(), kind=kind, reason=reason.strip()[-600:])
            for kind, rows in [('failure', result.failures), ('error', result.errors)]
            for test, reason in rows]
# Unexpected successes are failures for admission. Keep counts internally
# consistent, including subtest failures whose count can exceed testsRun.
for test in result.unexpectedSuccesses:
    failures.append(dict(test=test.id(), kind='failure', reason='unexpected success'))
failed = sum(row['kind'] == 'failure' for row in failures)
errors = sum(row['kind'] == 'error' for row in failures)
ran = result.testsRun
payload = dict(tests_run=ran, passed=max(0, ran-failed-errors-len(result.skipped)),
               failed=failed, errors=errors, skipped=len(result.skipped), failures=failures)
result_path.write_text(write_json(payload))
sys.exit(0 if result.wasSuccessful() else 1)
"""


def _preflight_command(policy, td, scratch, output):
    bwrap = shutil.which('bwrap', path='/usr/bin:/bin')
    if bwrap is None:
        raise ValueError('bubblewrap unavailable; no unconfined fallback')
    # Protect the controls even under full host access. Gate bytes and hashes
    # have already been captured in the controller process before this call.
    command = [bwrap, '--unshare-all', '--die-with-parent', '--new-session',
               '--cap-drop', 'ALL',
               '--bind' if policy == 'danger-full-access' else '--ro-bind', '/', '/',
               '--ro-bind', str(td), str(td)]
    if policy != 'read-only':
        command += ['--bind', str(scratch), str(scratch)]
    command += ['--bind', str(output), str(output), '--proc', '/proc', '--dev', '/dev',
                '--chdir', str(scratch), sys.executable, '-I', '-S',
                str(td / 'runner.py'), str(output / 'result.json')]
    return command


def _preflight_gates(c, inputs, input_bytes):
    gates = []
    for gate in c.get('gates', []):
        code_ref = gate.get('code_ref', {})
        relpath = Path(code_ref.get('path', ''))
        cwd_parts = Path(c['cwd']).parts
        try:
            if relpath.is_absolute() or '..' in relpath.parts:
                raise ValueError('gate path escapes staged tree')
            if relpath.parts[:len(cwd_parts)] == cwd_parts:
                relpath = Path(*relpath.parts[len(cwd_parts):])
            target = (inputs / relpath).resolve()
            if inputs.resolve() not in target.parents:
                raise ValueError('gate path escapes staged tree')
            data = input_bytes[str(target.relative_to(inputs))]
            value = _gate_value_bytes(data, code_ref['symbol'])
        except Exception as exc:
            value = {'unverifiable': type(exc).__name__ + ': ' + str(exc)}
        gates.append({'name': gate.get('name'), 'expected': gate.get('expected'), 'actual': value})
    return gates


def preflight_suite(c):
    if c.get('command') != ['python3', '-m', 'unittest', 'discover', '-s', 'tests']:
        return {'ok': False, 'outcome': 'unverifiable', 'cause': 'unallowlisted command'}
    policy = c.get('sandbox', 'workspace-write')
    if policy not in ('read-only', 'workspace-write', 'danger-full-access'):
        return {'ok': False, 'outcome': 'unavailable', 'cause': 'unsupported sandbox policy'}
    work = Path(c['work_dir']).resolve(); rel = Path(c['cwd']); source = work / rel
    if rel.is_absolute() or '..' in rel.parts or not source.is_dir():
        return {'ok': False, 'outcome': 'unavailable', 'cause': 'scratch setup: unsafe or missing suite subtree'}
    graded_source = 'grade_context' in c and source == work
    try:
        if graded_source and not grade_files(c)['ok']:
            return {'ok': False, 'outcome': 'unavailable', 'cause': 'grade inputs changed'}
        before = tree_hash(source, graded_source=graded_source)
        with tempfile.TemporaryDirectory(prefix='conveyor-preflight-') as td_name:
            td = Path(td_name).resolve()
            inputs, scratch, output = td / 'inputs', td / 'tree', td / 'output'
            if graded_source:
                project_graded_source(c, source, inputs)
            else:
                for path in source.rglob('*'):
                    if path.is_symlink() or not (path.is_file() or path.is_dir()):
                        raise ValueError('unsupported entry in suite source')
                shutil.copytree(source, inputs)
            input_bytes = {str(path.relative_to(inputs)): path.read_bytes()
                           for path in sorted(inputs.rglob('*')) if path.is_file()}
            snapshot_hash = hashlib.sha256()
            for name, data in input_bytes.items():
                snapshot_hash.update(name.encode() + b'\0' + data)
            if snapshot_hash.hexdigest() != before:
                raise ValueError('suite source changed during snapshot')
            # Parse and hash the same bytes, retained in parent memory. Never
            # re-read a gate from the execution tree after candidate code runs.
            gates = _preflight_gates(c, inputs, input_bytes)
            gate_hashes = {name: hashlib.sha256(data).hexdigest()
                           for name, data in input_bytes.items()}
            shutil.copytree(inputs, scratch)
            output.mkdir()
            (td / 'runner.py').write_text(_PREFLIGHT_RUNNER)
            env = {'PATH': '/usr/bin:/bin', 'HOME': str(output), 'TMPDIR': str(output),
                   'LANG': 'C.UTF-8', 'PYTHONDONTWRITEBYTECODE': '1'}
            try:
                proc = subprocess.run(_preflight_command(policy, td, scratch, output),
                                      cwd=td, env=env, capture_output=True, text=True,
                                      timeout=int(c['timeout_s']))
            except subprocess.TimeoutExpired:
                return {'ok': False, 'outcome': 'unavailable', 'cause': 'suite timeout'}
            except OSError as exc:
                return {'ok': False, 'outcome': 'unavailable', 'cause': 'runner crash: ' + type(exc).__name__}
            try:
                result = json.loads((output / 'result.json').read_text())
                counts = [result[k] for k in ('tests_run', 'passed', 'failed', 'errors', 'skipped')]
                ran, passed, failed, errors, skipped = counts
                failures = result['failures']
                if (any(type(n) is not int or n < 0 for n in counts)
                        or passed != max(0, ran-failed-errors-skipped)
                        or skipped > ran or not isinstance(failures, list)
                        or sum(f.get('kind') == 'failure' for f in failures) != failed
                        or sum(f.get('kind') == 'error' for f in failures) != errors
                        or len(failures) != failed+errors
                        or any(not isinstance(f.get('test'), str) or not isinstance(f.get('reason'), str) for f in failures)
                        or proc.returncode != (1 if failed+errors else 0)):
                    raise ValueError('inconsistent structured result')
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                return {'ok': False, 'outcome': 'unavailable', 'cause': 'runner crash: missing or invalid structured result'}
            return {'ok': True, 'outcome': 'ran', **{k: result[k] for k in
                    ('tests_run', 'passed', 'failed', 'errors', 'skipped', 'failures')},
                    'gates': gates, 'input_sha256': gate_hashes, 'sandbox': policy,
                    'tree_sha256_before': before, 'tree_sha256_after': tree_hash(source, graded_source=graded_source),
                    'returncode': proc.returncode}
    except (OSError, shutil.Error, ValueError, KeyError, TypeError) as exc:
        return {'ok': False, 'outcome': 'unavailable', 'cause': 'scratch setup: ' + type(exc).__name__ + ': ' + str(exc)}


def _literal_gate_value(path, symbol):
    if not path.is_file(): raise ValueError('gate path missing')
    return gate_value(path, symbol)


def _receipt_count(stage, order):
    """Only a verified grade suffix is removed by registration_inputs()."""
    deps = _deps(order)
    receipt = order.get('bound_dependencies')
    if stage != 'grade' or not isinstance(receipt, list) or not receipt:
        return len(deps)
    count = len(deps) - len(receipt)
    encode = lambda pair: json.dumps(pair, sort_keys=True, separators=(',', ':'))
    if count >= 0 and sorted(map(encode, deps[count:])) == sorted(map(encode, receipt)):
        return count
    return len(deps)


def _resolve(value, work):
    p = Path(value)
    return p if p.is_absolute() else work / p


def _baseline_path(value, work):
    path = _resolve(value, work).resolve()
    if not path.is_relative_to(work):
        raise ValueError('baseline path outside work folder')
    return path


def preflight_baseline(c):
    """Observe the assigned lane's staged inputs without running or staging them."""
    from brief_preflight import FrozenTestUnavailable, screen_conflicts

    def unavailable(cause):
        return {'ok': False, 'outcome': 'unavailable', 'cause': 'scratch setup: ' + cause}

    try:
        work = Path(c['work_dir']).resolve()
        rel = Path(c['cwd'])
        if rel.is_absolute() or '..' in rel.parts:
            return unavailable('unsafe suite cwd')
        source = _baseline_path(rel, work)
        try:
            is_directory = stat.S_ISDIR(source.stat().st_mode)
        except (FileNotFoundError, NotADirectoryError):
            is_directory = False
        if not is_directory:
            return unavailable('staged suite subtree unavailable')
        before = tree_hash(source, strict=True)
        pins = []
        for index, dep in enumerate(c['dependencies'], 1):
            path = _baseline_path(dep['path'], work)
            try:
                if not stat.S_ISREG(path.stat().st_mode):
                    return unavailable(f'registered dependency {index} missing or not a file')
                sha256 = hashlib.sha256(path.read_bytes()).hexdigest()
            except (FileNotFoundError, NotADirectoryError):
                return unavailable(f'registered dependency {index} missing or not a file')
            except OSError as exc:
                return unavailable(f'registered dependency {index} unreadable: {type(exc).__name__}')
            if sha256 != dep['sha256']:
                return unavailable(f'registered dependency {index} hash mismatch')
            pins.append(sha256)
        claims = c['screen_claims']
        if claims['frozen_tests'] and any(change['code_paths'] for change in claims['behavior_changes']):
            for path in claims['frozen_tests']:
                _baseline_path(path, work)
            for change in claims['behavior_changes']:
                for path in change['code_paths']:
                    _baseline_path(path, work)
        hits = screen_conflicts(claims, work, strict=True)
        if tree_hash(source, strict=True) != before:
            return unavailable('staged tree changed during baseline observation')
        return {'ok': True, 'tree_sha256': before, 'dependency_sha256': pins, 'screen_hits': hits}
    except FrozenTestUnavailable as exc:
        return unavailable(str(exc))
    except (OSError, KeyError, TypeError, ValueError, RuntimeError) as exc:
        if isinstance(exc, ValueError) and str(exc) in (
                'baseline path outside work folder', 'unsupported entry in suite source'):
            return unavailable(str(exc))
        return unavailable(type(exc).__name__)


def preflight_brief(c):
    """Read only the requested brief, using registration's path resolution."""
    path = _resolve(c['brief_path'], Path(c['work_dir']))
    unavailable = {'ok': False, 'reason': 'lane brief missing or unreadable'}
    try:
        if not path.is_file():
            return unavailable
        # Nonblocking open plus a descriptor check also covers a file replaced
        # with a FIFO between the path check and open.
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NONBLOCK), 'rb') as brief:
            if not stat.S_ISREG(os.fstat(brief.fileno()).st_mode):
                return unavailable
            raw = brief.read()
    except OSError:
        return unavailable
    return {'ok': True, 'brief_b64': base64.b64encode(raw).decode('ascii')}


def _manifest(root):
    p = root / 'EVIDENCE-staging-manifest.json'
    if not p.is_file():
        return None
    try:
        data = json.loads(p.read_text())
        return data.get('briefs', {}) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def _deps(w):
    return w.get('dependencies', [])


def _authored_names(build, work):
    w = build
    if 'manifest_path' in w:
        try:
            m = json.loads(_resolve(w['manifest_path'], work).read_text())
            if not isinstance(m, dict):
                raise ValueError('manifest must be a JSON object')
            return set(m)
        except (OSError, ValueError) as exc:
            raise ValueError('registration refused: manifest-authored-set: build ' + str(_resolve(w['manifest_path'], work)) + ' (' + str(exc) + ')') from exc
    return set(w.get('result_paths', []))


def _is_evidence(dep, work, authored):
    names = [Path(str(dep.get(key, ''))).name for key in ('path', 'source_path')]
    return any(name.startswith('EVIDENCE-') or
               (Path(name).suffix.lower() in ('.md', '.txt', '.json', '.csv', '.tsv', '.yaml', '.yml', '.pdf', '.html', '.log', '') and re.search(r'(^|[-_.])(RESULTS?|GRADE|VERDICT|SETTLEMENT|AUDIT)(?=$|[-_.])', name, re.I)) or
               any(name == Path(x).name for x in authored) for name in names)


# Match registration's one-second filesystem/clock rounding tolerance.
START_TOLERANCE_SECONDS = 1.0


def registration_staging(c):
    """Observe registration staging on this machine. Never writes or launches."""
    record = c['record']
    work = Path(record['work_dir'])
    orders = record.get('work_orders', {})
    defects = []
    def fail(code, stage, path, detail=''):
        defects.append(f"{code}: {stage} {path}" + (f" ({detail})" if detail else ''))

    build = orders.get('build', {})
    build_work = Path(build.get('work_dir', str(work)))
    try:
        authored = _authored_names(build, build_work)
    except ValueError as exc:
        return {'ok': True, 'defects': [str(exc).removeprefix('registration refused: ')]}
    briefs = {}
    targets = set()
    for stage, w in orders.items():
        for key in ('brief_path',):
            if key in w and not Path(w[key]).is_absolute():
                fail('relative-brief-path', stage, key)
        if 'brief_path' not in w:
            continue
        bp = _resolve(w.get('brief_path', ''), work)
        briefs[stage] = bp
        targets.add(bp.resolve())
    if record.get('brief_path') is not None:
        if not Path(record['brief_path']).is_absolute():
            fail('relative-brief-path', 'record', 'brief_path')
        targets.add(Path(record['brief_path']).resolve())

    # Snapshot contamination is recursive but checks only snapshot roots.
    has_snapshot = False
    for name in ('patched', 'baseline'):
        for snap in work.rglob(name):
            if snap.is_dir():
                has_snapshot = True
                for forbidden in ('build-brief.md', 'grade-brief.md', 'package.json'):
                    if (snap / forbidden).exists():
                        fail('baseline-snapshot-contamination', name, str(snap / forbidden))

    manifest = _manifest(work)
    has_staging = manifest is not None or has_snapshot
    if has_staging and manifest is None:
        fail('brief-source-manifest-missing', 'work_orders', str(work / 'EVIDENCE-staging-manifest.json'))
    seen_bytes = {}
    for stage, w in orders.items():
        if 'brief_path' not in w and 'brief_sha256' not in w:
            continue  # Addendum 3: manifest-only work order is outside brief identity.
        if 'brief_path' not in w or 'brief_sha256' not in w:
            fail('brief-identity', stage, str(w.get('brief_path', 'brief_path')), 'incomplete brief-field pair')
            continue
        bp = _resolve(w['brief_path'], work)
        try:
            content = bp.read_bytes()
        except OSError:
            fail('brief-identity', stage, str(bp), 'missing staged brief')
            continue
        digest = hashlib.sha256(content).hexdigest()
        lines = content.decode('utf-8', errors='replace').splitlines()
        title = next((line.strip() for line in lines if line.strip()), '')
        if digest != w.get('brief_sha256') or not title.startswith('# '):
            fail('brief-identity', stage, str(bp), 'hash or Markdown title mismatch')
        if has_staging:
            entry = (manifest or {}).get(stage)
            if not entry:
                fail('brief-source-manifest-missing', stage, str(work / 'EVIDENCE-staging-manifest.json'))
            elif entry.get('title_line') != title or entry.get('sha256') != digest:
                fail('brief-identity', stage, str(bp), 'source staging manifest mismatch')
        if digest in seen_bytes and seen_bytes[digest] != bp.resolve():
            fail('brief-identity-collision', stage, str(bp), 'same bytes as ' + str(seen_bytes[digest]))
        seen_bytes[digest] = bp.resolve()

    # Dependency classes and work-dir resolution mirror lane_ctl's path use.
    evidence_basenames = {}
    for stage, w in orders.items():
        count = _receipt_count(stage, w)
        for index, dep in enumerate(_deps(w)):
            raw = str(dep.get('path', ''))
            order_work = Path(w.get('work_dir', str(work)))
            path = _resolve(raw, order_work)
            name = Path(raw).name
            paths = [path, path.resolve()]
            if dep.get('source_path'):
                source = _resolve(dep['source_path'], build_work)
                paths.extend((source, source.resolve()))
            if any(p.name == 'package.json' or p in targets or p.name in ('build-brief.md', 'grade-brief.md') for p in paths):
                fail('forbidden-pin-file', stage, raw)
            # A receipt clears only the two outcome classes, and only its tail.
            if index >= count:
                continue
            authored_paths = {_resolve(x, build_work).resolve() for x in authored}
            authored_bases = {Path(x).name for x in authored}
            if any(p in authored_paths or
                   (p.name in authored_bases and p.is_relative_to(build_work.resolve())) for p in paths):
                fail('build-authored-dependency', stage, raw)
            if _is_evidence(dep, work, authored):
                if path.parent.resolve() != work.resolve() or not name.startswith('EVIDENCE-'):
                    fail('evidence-name', stage, raw)
                if name in evidence_basenames and evidence_basenames[name] != path.resolve():
                    fail('evidence-name', stage, raw, 'duplicate EVIDENCE basename')
                evidence_basenames[name] = path.resolve()

    # External carriers must exist before registration and agree with the run start.
    if record.get('driver') == 'external':
        for stage, w in orders.items():
            if 'job_root' not in w:
                continue
            job = Path(w['job_root'])
            started = float(w['job_started_at'])
            if started > time.time() + START_TOLERANCE_SECONDS:
                fail('job-started-at-is-registration-time', stage, str(job), 'start is in the future')
            if not job.is_dir():
                fail('external-job-root-not-staged', stage, str(job), 'root missing')
                continue
            status, result = job / 'status.txt', job / 'result.txt'
            if not status.is_file() or not status.read_text(errors='replace').splitlines() or not status.read_text(errors='replace').splitlines()[0].startswith('RUNNING'):
                fail('external-job-root-not-staged', stage, str(status), 'RUNNING status required')
            if not result.is_file():
                fail('external-job-root-not-staged', stage, str(result), 'result carrier required')
            stale = []
            for carrier in (status, result):
                if carrier.exists() and carrier.stat().st_mtime + START_TOLERANCE_SECONDS < started:
                    stale.append(carrier)
            latest = max([job.stat().st_mtime] + [p.stat().st_mtime for p in job.iterdir() if p.is_file()])
            if latest + START_TOLERANCE_SECONDS < started:
                stale.append(job)
            if stale:
                fail('job-started-at-is-registration-time', stage, str(stale[0]), 'carrier predates job_started_at')
                fail('external-job-root-not-staged', stage, str(stale[0]), 'external probe stale rule')

    return {'ok': True, 'defects': defects}


def external_probe(c):
    if c.get('mode') == 'registration-staging':
        return registration_staging(c)
    root = Path(c['job_root'])
    if not root.is_dir():
        raise ValueError('external job root missing: ' + str(root))
    work = Path(c['work_dir'])
    for dep in [{'path': c['brief_path'], 'sha256': c['brief_sha256']}] + c['dependencies']:
        path = Path(dep['path'])
        if not path.is_absolute():
            path = work / path
        if digest(path).get('sha256') != dep['sha256']:
            raise ValueError('external pinned input missing or hash mismatch: ' + str(path))

    def meta(path):
        value = digest(path)
        value['first_line'] = None
        if value['exists']:
            if value['mtime'] < c['job_started_at']:
                raise ValueError('external job root stale: ' + str(path))
            if value['size']:
                value['first_line'] = probe_first_line(path)
        return value

    latest = max([root.stat().st_mtime] + [p.stat().st_mtime for p in root.iterdir() if p.is_file()])
    if latest < c['job_started_at']:
        raise ValueError('external job root stale: ' + str(root))
    files = {n: meta(root / n) for n in ('status.txt', 'result.txt', 'transcript.txt')}
    deliverables = {n: meta(work / n) for n in c['result_paths']}
    # External observations never run systemctl, tmux, auth or a lane driver.
    return {'ok': True, 'files': files, 'deliverables': deliverables,
            'stage_result': {'exists': False}, 'rollout': {},
            'unit_state': 'unknown', 'tmux_alive': False, 'now': time.time()}


def ensure_trust(home, work):
    # The reviewed work order authorizes this exact folder. Append only a trust
    # entry. Never rewrite existing configuration or override an explicit denial.
    config = home / '.codex/config.toml'
    doc = tomllib.loads(config.read_text()) if config.exists() else {}
    key = str(work.resolve())
    current = doc.get('projects', {}).get(key, {}).get('trust_level')
    if current is not None:
        return {'ok': current == 'trusted', 'path': key, 'trust_level': current, 'seeded': False}
    config.parent.mkdir(parents=True, exist_ok=True)
    entry = '\n[projects.' + json.dumps(key) + ']\ntrust_level = "trusted"\n'
    fd = os.open(config, os.O_WRONLY | os.O_APPEND | os.O_CREAT, 0o600)
    try:
        os.write(fd, entry.encode())
        os.fsync(fd)
    finally:
        os.close(fd)
    verified = tomllib.loads(config.read_text())['projects'][key]['trust_level'] == 'trusted'
    return {'ok': verified, 'path': key, 'trust_level': 'trusted', 'seeded': True}


def chief_offer_action(c, homes):
    """Narrow lane offer operations. homes is the shared verified read map."""
    op = c['op']
    machine, chief = c['machine'], c['chief']
    if chief not in ('seven', 'eight') or (machine, chief) not in homes:
        return {'ok': False, 'reason': 'chief-home-not-allowlisted'}
    home_path, key = homes[machine, chief]

    def home_aliases(path):
        for parent in path.parents:
            if parent.name == 'home':
                suffix = path.relative_to(parent)
                if suffix.parts[:1] == ('bazzite',):
                    canonical = parent.parent / 'var' / 'home'
                    yield parent, canonical, canonical / suffix

    def resolve_offer_path(path, reason):
        if not path.is_absolute():
            raise ValueError(reason)
        resolved = path.resolve(strict=True)
        if resolved == path:
            return resolved
        # Match the ingest pin: admit the Bazzite /home alias while refusing
        # redirects beneath it, including symlinked streams and brief files.
        for parent, canonical, equivalent in home_aliases(path):
            if (parent.is_symlink() and parent.resolve(strict=True) == canonical
                    and resolved == equivalent):
                return resolved
        raise ValueError(reason)

    def contained_dir(path):
        resolved = resolve_offer_path(path, 'unverified directory')
        if not resolved.is_dir():
            raise ValueError('unverified directory')
        return resolved

    def read_file(path, limit):
        with os.fdopen(os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK), 'rb') as handle:
            before = os.fstat(handle.fileno())
            if not stat.S_ISREG(before.st_mode) or before.st_size > limit:
                raise ValueError('unverified file')
            data = handle.read(limit + 1)
            after = os.fstat(handle.fileno())
            if (len(data) > limit or len(data) != before.st_size
                    or before.st_mtime_ns != after.st_mtime_ns
                    or before.st_ctime_ns != after.st_ctime_ns):
                raise ValueError('moving file')
            return data

    def number(value):
        if type(value) not in (int, float) or not 0 <= value <= 100:
            raise ValueError('unverified number')
        return value

    def room():
        allowance = json.loads(read_file(home / ('allowance-' + key + '.json'), 32768))
        state = json.loads(read_file(home / ('state-' + key + '.json'), 131072))
        count, running, seats = allowance['max_concurrent'], state['running'], allowance['seats']
        if (type(count) is not int or not 1 <= count <= 16 or type(running) is not list
                or len(running) > 64 or type(seats) is not list or not seats
                or not all(type(seat) is int and 1 <= seat <= 16 for seat in seats)
                or state['day'] != allowance['date'] or allowance['date'] != time.strftime('%Y-%m-%d')):
            raise ValueError('unverified allowance/state')
        for item in running:
            if (type(item['seat']) is not int or item['seat'] not in seats
                    or not isinstance(item['unit'], str)
                    or not isinstance(item['dir'], str)):
                raise ValueError('unverified running entry')
        attributed = number(state['attributed'])
        budget = number(allowance['points_sub_budget'])
        last = number(state['last_reading'])
        return (len(running) >= count or set(seats) <= {item['seat'] for item in running}
                or attributed >= budget, running, attributed, budget, last)

    try:
        home = contained_dir(Path(home_path))
        if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', c['package_id']):
            raise ValueError('invalid package ID')
        stream_id = 'conveyor-offer-' + c['package_id']
        stream = home / stream_id
        if op == 'chief-offer-status':
            loaded, *_ = room()
            return {'ok': True, 'loaded': loaded}
        if op == 'chief-offer-stage':
            loaded, running, attributed, budget, last = room()
            if (loaded or attributed + (max(0, number(c['pool'])-last) if running else 0) >= budget):
                return {'ok': False, 'reason': 'chief-allowance'}
            work = contained_dir(Path(c['work_dir']))
            # The stream may not exist yet. Its only allowed location is
            # this direct child of the resolved home, checked before writing.
            if work == stream or work in stream.parents or stream in work.parents:
                raise ValueError('overlapping work tree')
            brief = resolve_offer_path(Path(c['brief_path']), 'unverified brief')
            raw = read_file(brief, 262144)
            if hashlib.sha256(raw).hexdigest() != c['brief_sha256']:
                return {'ok': False, 'reason': 'brief-hash-mismatch'}
            sandbox = ('read-only', 'workspace-write', 'danger-full-access')
            if (c['sandbox'] not in sandbox or set(c['orders']) - {'build', 'grade'}
                    or not c['orders'] or any(order['sandbox'] not in sandbox for order in c['orders'].values())):
                raise ValueError('unsupported sandbox')
            contract = {k: c[k] for k in ('package_id', 'work_dir', 'brief_path', 'brief_sha256',
                                          'work_order_pin', 'sandbox', 'orders', 'result_paths',
                                          'dependencies')}
            contract.update(work_dir=str(work), brief_path=str(brief))
            content = (f'# Chief offer: {c["package_id"]}\n\n'
                       'Use the standing CHIEF.md charter. Five owns independent grades and landing.\n'
                       'Use only the stated work directory and explicit sandbox per order.\n'
                       'Preserve boundaries and deliverables from the pinned build brief below.\n'
                       'The source brief does not authorize extra launch or deployment routes.\n\n'
                       + json.dumps(contract, sort_keys=True) + '\n\n').encode('utf-8') + raw
            if len(content) > 300000:
                raise ValueError('chief brief too large')
            try:
                stream.mkdir(mode=0o700)
            except FileExistsError:
                pass
            stream = contained_dir(stream)
            target = stream / 'chief-brief.md'
            fd, temp = tempfile.mkstemp(prefix='.chief-offer-', dir=stream)
            try:
                with os.fdopen(fd, 'wb') as out:
                    out.write(content)
                    out.flush()
                    os.fsync(out.fileno())
                try:
                    os.link(temp, target, follow_symlinks=False)
                except FileExistsError:
                    if read_file(target, 300000) != content:
                        raise ValueError('existing chief brief differs')
                d = os.open(stream, os.O_DIRECTORY | os.O_NOFOLLOW | os.O_RDONLY)
                try:
                    os.fsync(d)
                finally:
                    os.close(d)
            finally:
                os.unlink(temp)
            return {'ok': True}
        if op != 'chief-offer-observe':
            raise ValueError('unsupported offer operation')

        stream = contained_dir(stream)
        work = contained_dir(Path(c['work_dir']))
        _, running, *_ = room()
        log = read_file(home / 'launches.jsonl', 524288)
        if log and not log.endswith(b'\n'):
            raise ValueError('unverified launch log')
        launches = [json.loads(line) for line in log.splitlines()]
        # A launch may have been staged beneath the stream or work root.
        def under_offer(path):
            return path.is_relative_to(stream) or path.is_relative_to(work)

        def matches(value):
            path = Path(value)
            expected = path
            if not under_offer(path):
                for parent, canonical, equivalent in home_aliases(path):
                    if not under_offer(equivalent):
                        continue
                    try:
                        if parent.is_symlink() and parent.resolve(strict=True) == canonical:
                            expected = equivalent
                            break
                    except (OSError, RuntimeError):
                        continue
                else:
                    return False
            # Strict resolution is reserved for spellings that can bind to this offer.
            actual = path.resolve(strict=True)
            return actual == expected and stat.S_ISDIR(actual.stat().st_mode)

        relevant = [item for item in launches if matches(item['dir'])]
        running_here = [item for item in running if matches(item['dir'])]
        # Launcher contract does not durably bind any row to its job_dir.
        # Missing inactive evidence is not proof of no remaining tmux job.
        liveness = 'unknown' if relevant or running_here else 'none'
        if liveness == 'none':
            # Launcher can return success before it manages to append state/log.
            # Disqualify unaccounted active chief units and any detached tmux.
            systemd = subprocess.run(['systemctl', '--user', 'list-units', '--type=service',
                '--state=active,activating,deactivating', '--no-legend', '--no-pager',
                f'chief-{key}-s*.service'], capture_output=True, text=True, timeout=4,
                env={**os.environ, 'LC_ALL': 'C'})
            tmux = subprocess.run(['tmux', 'list-sessions'], capture_output=True, text=True,
                                  timeout=4, env={**os.environ, 'LC_ALL': 'C'})
            if (systemd.returncode or systemd.stdout.strip() or systemd.stderr.strip()
                    or tmux.returncode != 1 or tmux.stdout.strip()
                    or not tmux.stderr.startswith(('no server running on ', 'failed to connect to server: No such file or directory'))):
                liveness = 'unknown'
        reports = []
        fingerprint = hashlib.sha256()
        entries = 0
        for tree in (work, stream):
            todo = [(tree, 0)]
            while todo:
                folder, depth = todo.pop()
                with os.scandir(folder) as children:
                    for child in children:
                        entries += 1
                        if entries > 4096 or depth > 10:
                            raise ValueError('bounded activity evidence exceeded')
                        meta = child.stat(follow_symlinks=False)
                        if stat.S_ISLNK(meta.st_mode):
                            raise ValueError('activity contains unverified symlink')
                        if stat.S_ISDIR(meta.st_mode):
                            todo.append((Path(child.path), depth+1))
                        elif not stat.S_ISREG(meta.st_mode):
                            raise ValueError('activity contains special file')
                        fingerprint.update(json.dumps([child.path, meta.st_size, meta.st_mtime_ns,
                                                        meta.st_ctime_ns]).encode())
                        if folder == stream and re.fullmatch(r'CHIEF-REPORT[A-Za-z0-9._-]{0,60}', child.name):
                            raw = read_file(Path(child.path), 131072)
                            first = raw.splitlines()[0].decode('ascii')
                            match = re.fullmatch(r'STREAM ([^:\r\n]+): (COMPLETE|PARTIAL|BLOCKED)', first)
                            if match is None or match[1] != stream_id:
                                raise ValueError('report not bound to offered stream')
                            reports.append((meta.st_mtime_ns, child.name, match[2]))
        reports.sort(reverse=True)
        if len(reports) > 1 and reports[0][0] == reports[1][0] and reports[0][2] != reports[1][2]:
            raise ValueError('ambiguous report')
        report = reports[0] if reports else None
        return {'ok': True, 'accepted': report is not None or bool(relevant),
                'status': report[2] if report else None,
                'report': str(stream / report[1]) if report else None,
                'activity': fingerprint.hexdigest(), 'liveness': liveness}
    except (OSError, ValueError, KeyError, TypeError, IndexError, RuntimeError, subprocess.TimeoutExpired):
        return {'ok': False, 'reason': 'chief-evidence-unavailable'}

# Original discovery is bounded by run(timeout=25) plus thirty 1s polls.
LAUNCH_DISCOVERY_WINDOW_SECONDS = 60


def _write_launch_marker(marker, rec):
    tmp = marker.with_suffix('.reconcile.tmp')
    tmp.write_text(json.dumps(rec))
    tmp.replace(marker)


def reconcile_launch(marker, rec, home, root):
    """Recover identity from durable intent only. Never run a driver here."""
    if rec.get('job_id') and rec.get('job_dir'):
        return rec
    rec = dict(rec)

    def incomplete(reason, count=0):
        rec.update(receipt_state='incomplete', receipt_reason=reason,
                   receipt_candidates=count)
        return rec

    try:
        seat = rec['seat']
        start = rec['launched_at']
        if (type(seat) is not int or seat not in range(1, 6)
                or type(start) not in (int, float) or not math.isfinite(start)):
            return incomplete('invalid-launch-evidence')
        base = home / ('codex-jobs' if seat == 1 else 'codex-jobs-seat%d' % seat)
        driver = home / 'house-scripts/scripts' / ('codex-rc-job.sh' if seat == 1 else 'codex-rc-job-seat%d.sh' % seat)
        inhibit = root / (rec['attempt_id'] + '.inhibit.json')
        argv = rec.get('driver_argv', [])
        if (rec.get('inhibit_evidence_path') != str(inhibit)
                or str(inhibit) not in argv or str(driver) not in argv
                or '--unit=windmill-conveyor-' + rec['attempt_id'] not in argv
                or argv[argv.index('--dir') + 1] != rec['work_dir']):
            return incomplete('missing-launch-evidence')
        before = rec.get('discovery_before')
        if before is not None and (not isinstance(before, list)
                                   or any(type(x) is not str for x in before)):
            return incomplete('invalid-launch-evidence')
        brief = argv[argv.index('--brief') + 1]
        expected = next((check.get('expected_sha256') for check in rec.get('checks', [])
                         if check.get('path') == brief), None)
        candidates = []
        for path in base.iterdir():
            if path.is_symlink() or not path.is_dir() or (before is not None and path.name in before):
                continue
            named = re.fullmatch(r'([0-9]{8}-[0-9]{6})-[0-9]+', path.name)
            if named:
                stamp = datetime.datetime.strptime(named[1], '%Y%m%d-%H%M%S').timestamp()
            elif before is not None:
                stamp = path.stat().st_mtime
            else:
                continue
            if not math.floor(start) <= stamp <= start + LAUNCH_DISCOVERY_WINDOW_SECONDS:
                continue
            stage_file, brief_file = path / 'stage-dir.txt', path / 'brief.txt'
            if before is None and (not stage_file.is_file() or not brief_file.is_file() or not expected):
                continue
            if stage_file.exists() and stage_file.read_text().strip() != str(Path(rec['work_dir']) / ('.codex-rc-' + path.name)):
                continue
            if brief_file.exists() and (not expected or digest(brief_file).get('sha256') != expected):
                continue
            candidates.append(path)
        if len(candidates) != 1:
            return incomplete('no-candidate' if not candidates else 'ambiguous-candidates', len(candidates))
        rec.update(job_id=candidates[0].name, job_dir=str(candidates[0]))
        for key in ('receipt_state', 'receipt_reason', 'receipt_candidates'):
            rec.pop(key, None)
        _write_launch_marker(marker, rec)
        return rec
    except (OSError, ValueError, KeyError, TypeError, IndexError, OverflowError):
        return incomplete('unavailable-launch-evidence')


def main(c):
    if c.get('op') in {'chief-stream-read', 'chief-stream-ring'}:
        return chief_ingest.lane_operation(c)
    if c.get('op') in {'chief-offer-status', 'chief-offer-stage', 'chief-offer-observe'}:
        return chief_offer_action(c, chief_ingest.HOMES)
    if c['op'] in ('preflight-brief', 'preflight-baseline'):
        # A read must not create the launch directory or lock.
        return action(c, None, None)
    home = Path.home()
    root = home / 'windmill-generalize' / '.conveyor'
    root.mkdir(parents=True, exist_ok=True)
    with open(root / 'launch.lock', 'a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return action(c, home, root)


def action(c, home, root):
    machine = c.get('machine', 'handheld')
    if machine not in ('handheld', 'pc'):
        raise ValueError('unsupported machine')
    if c['op'] == 'preflight-brief':
        return preflight_brief(c)
    if c['op'] == 'preflight-baseline':
        return preflight_baseline(c)
    file_ops = {'verify-manifest': verify_manifest, 'rehash-deliverables': rehash_deliverables,
                'external-probe': external_probe}
    if 'grade_context' not in c:
        file_ops['rehash-grade'] = rehash_deliverables
    if c['op'] in file_ops:
        try:
            return file_ops[c['op']](c)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            failed = {'ok': False, 'reason': str(exc), 'error_class': 'staging'}
            if c['op'] in ('rehash-grade', 'rehash-deliverables'):
                failed.update(outcome='mismatch', checks=[])
            return failed
    if c['op'] == 'preflight-suite':
        return preflight_suite(c)
    sandbox = c.get('sandbox')
    if sandbox is not None and sandbox not in ('read-only', 'workspace-write', 'danger-full-access'):
        raise ValueError('unsupported sandbox')
    seat = int(c['seat'])
    if seat not in range(1, 6):
        raise ValueError('unsupported seat')
    if c['op'] in ('prepare-grade', 'rehash-grade'):
        try:
            return grade_files(c, prepare=c['op'] == 'prepare-grade')
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return {'ok': False, 'outcome': 'mismatch', 'error_class': 'staging', 'reason': str(exc)}
    base = home / ('codex-jobs' if seat == 1 else 'codex-jobs-seat%d' % seat)
    driver = home / 'house-scripts/scripts' / ('codex-rc-job.sh' if seat == 1 else 'codex-rc-job-seat%d.sh' % seat)
    if c['op'] == 'probe':
        def probe_digest(path):
            meta = digest(path) if path is not None else {'exists': False}
            meta['first_line'] = None
            if meta['exists'] and meta['size']:
                meta['first_line'] = probe_first_line(path)
            return meta

        j = c['job']
        reconciled = not (j.get('job_id') and j.get('job_dir'))
        if reconciled:
            marker = root / (j['attempt_id'] + '.json') if j.get('attempt_id') else None
            if marker is None or not marker.exists():
                return {'ok': True, 'receipt_state': 'incomplete',
                        'receipt_reason': 'missing-launch-marker', 'outcome': 'unknown'}
            j = reconcile_launch(marker, json.loads(marker.read_text()), home, root)
            if j.get('receipt_state') == 'incomplete':
                return {'ok': True, 'receipt_state': 'incomplete',
                        'receipt_reason': j['receipt_reason'],
                        'receipt_candidates': j['receipt_candidates'], 'outcome': 'unknown'}
        jobdir = Path(j['job_dir']) if j.get('job_dir') else None
        files = {n: probe_digest(jobdir / n if jobdir else None) for n in ('status.txt', 'result.txt', 'transcript.txt')}
        work = Path(c['work_dir'])
        staged = probe_digest(work / ('.codex-rc-' + j['job_id']) / 'result.txt' if j.get('job_id') else None)
        deliverables = {n: probe_digest(work / n) for n in c['result_paths']}
        sess = (jobdir / 'tmux-session.txt').read_text().strip() if jobdir and (jobdir / 'tmux-session.txt').exists() else ''
        tmux = bool(sess) and run(['tmux', 'has-session', '-t', sess]).returncode == 0
        unit = run(['systemctl', '--user', 'is-active', j['unit']]).stdout.strip()
        rollout = {}
        # Match session metadata by cwd. Other seats' rollouts are not this job's activity.
        for p in glob.glob(str(home / '.codex/sessions/*/*/*/*.jsonl')):
            try:
                st = os.stat(p)
                if st.st_mtime < j['launched_at'] - 2:
                    continue
                with open(p) as f:
                    first = json.loads(f.readline())
                if first.get('payload', {}).get('cwd') and Path(first['payload']['cwd']).resolve() == Path(c['work_dir']).resolve():
                    rollout[p] = {'size': st.st_size, 'mtime': st.st_mtime}
            except (OSError, ValueError):
                continue
        inhibit_path = root / (j['attempt_id'] + '.inhibit.json') if j.get('attempt_id') else None
        inhibit = json.loads(inhibit_path.read_text()) if inhibit_path and inhibit_path.exists() else {'status': 'pending-or-legacy'}
        return {**({'job': j} if reconciled else {}), 'ok': True, 'inhibit': inhibit, 'files': files, 'stage_result': staged, 'deliverables': deliverables,
                'tmux_alive': tmux, 'session': sess, 'unit_state': unit, 'rollout': rollout, 'now': time.time()}
    marker = root / (c['attempt_id'] + '.json')
    if marker.exists():
        return reconcile_launch(marker, json.loads(marker.read_text()), home, root)
    if 'grade_context' in c:
        try:
            checked = grade_files(c)
            if not checked['ok']:
                return {**checked, 'error_class': 'staging'}
        except (OSError, ValueError, KeyError) as exc:
            return {'ok': False, 'error_class': 'staging', 'reason': str(exc)}
    work = Path(c['work_dir']).resolve()
    if not work.is_dir():
        return {'ok': False, 'error_class': 'staging', 'reason': 'work folder missing'}
    for j in c.get('prior_jobs', []):
        paths = [work / n for n in c['result_paths']]
        if j.get('job_id'):
            paths += [work / ('.codex-rc-' + j['job_id']) / 'result.txt', Path(j['job_dir']) / 'result.txt']
        if any(p.exists() for p in paths):
            return {'ok': False, 'error_class': 'result-present', 'reason': 'prior attempt produced results; retry forbidden'}
    checks = []
    for dep in [{'path': c['brief_path'], 'sha256': c['brief_sha256']}] + c['dependencies']:
        p = Path(dep['path'])
        if not p.is_absolute():
            p = work / p
        if p.resolve() != work and work not in p.resolve().parents:
            return {'ok': False, 'error_class': 'staging', 'reason': 'dependency outside work folder: ' + str(p)}
        if dep.get('source_path') and not p.exists():
            source = Path(dep['source_path'])
            data = source.read_bytes()
            if hashlib.sha256(data).hexdigest() != dep['sha256']:
                return {'ok': False, 'error_class': 'staging', 'reason': 'source hash mismatch: ' + str(source)}
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(data)
        meta = digest(p)
        checks.append({'path': str(p), **meta, 'expected_sha256': dep['sha256']})
        if not meta['exists'] or meta['sha256'] != dep['sha256']:
            return {'ok': False, 'error_class': 'staging', 'reason': 'missing or hash-mismatched dependency: ' + str(p), 'checks': checks}
    if not c.get('prior_jobs') and any((work / name).exists() for name in c['result_paths']):
        return {'ok': False, 'error_class': 'result-present',
                'reason': 'pre-existing deliverable; initial launch forbidden'}
    base.mkdir(exist_ok=True)
    with open(base / '.lock', 'a') as busy:
        try:
            fcntl.flock(busy, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            return {'ok': False, 'error_class': 'busy', 'reason': 'house driver lock held'}
    # A detached session can outlive the driver lock. Refuse a seat with live evidence.
    for d in base.iterdir():
        if not d.is_dir():
            continue
        sp = d / 'tmux-session.txt'
        if sp.exists() and run(['tmux', 'has-session', '-t', sp.read_text().strip()]).returncode == 0:
            return {'ok': False, 'error_class': 'busy', 'reason': 'seat has live tmux session'}
    env = os.environ.copy()
    env['PATH'] = str(home / '.local/bin') + ':' + str(home / '.local/node/bin') + ':' + env.get('PATH', '/usr/bin:/bin')
    auth = subprocess.run(['codex', 'login', 'status'], env=env, capture_output=True, timeout=25)
    if not driver.is_file() or auth.returncode or run(['systemctl', '--user', 'is-system-running']).stdout.strip() not in ('running', 'degraded'):
        return {'ok': False, 'error_class': 'preflight', 'reason': 'driver, auth, or user manager unavailable'}
    trust = ensure_trust(home, work)
    if not trust['ok']:
        return {'ok': False, 'error_class': 'preflight', 'reason': 'work folder is explicitly untrusted; Five must resolve it', 'trust': trust}
    before = set(base.iterdir())
    unit = 'windmill-conveyor-' + c['attempt_id']
    rec = {'ok': True, 'driver': 'windmill', 'attempt_id': c['attempt_id'], 'unit': unit + '.service', 'job_id': None,
           'job_dir': None, 'discovery_before': sorted(p.name for p in before), 'seat': seat, 'lane_key': machine + '/codex/seat%d' % seat,
           'machine': machine, 'sandbox': sandbox, 'launched_at': time.time(), 'checks': checks, 'work_order_id': c['work_order_id'],
           'model': c['model'], 'effort': c['effort'], 'timeout_s': c['timeout_s'], 'work_dir': c['work_dir'], 'trust': trust}
    # Durable intent before side effect. Replay never launches a second unit.
    _write_launch_marker(marker, rec)
    driver_argv = [str(driver), '--brief', c['brief_path'],
             '--dir', c['work_dir'], '--model', c['model'], '--effort', c['effort'], '--timeout', str(c['timeout_s'])]
    if sandbox is not None:
        driver_argv += ['--sandbox', sandbox]
    inhibit_path = root / (c['attempt_id'] + '.inhibit.json')
    argv = ['systemd-run', '--user', '--unit=' + unit, '--', sys.executable, '-c',
            INHIBIT_RUNNER, str(inhibit_path), INHIBIT_CHILD] + driver_argv
    rec['inhibit_evidence_path'] = str(inhibit_path)
    rec['driver_argv'] = argv
    _write_launch_marker(marker, rec)
    r = run(argv)
    rec['launch_rc'] = r.returncode
    rec['inhibit'] = json.loads(inhibit_path.read_text()) if inhibit_path.exists() else {'status': 'pending'}
    for _ in range(30 if r.returncode == 0 else 0):
        found = reconcile_launch(marker, rec, home, root)
        if found.get('job_id') and found.get('job_dir'):
            rec = found
            break
        time.sleep(1)
    rec = reconcile_launch(marker, rec, home, root)
    _write_launch_marker(marker, rec)
    return rec
