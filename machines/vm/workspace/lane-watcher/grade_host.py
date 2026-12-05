"""Host operations shipped by the watcher over its existing SSH route."""
import base64
from contextlib import contextmanager, ExitStack
import fcntl
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import time


PIN = 'GRADE-INPUTS.sha256'
RECEIPT = 'STAGING-PASS.json'
PIN_LINE = re.compile(r'([0-9a-fA-F]{64})  ([^ ].*)')
TRIGGERS_ADMISSION_VERSION = 1
GRADE_SANDBOXES = {'read-only', 'workspace-write', 'danger-full-access'}
JOB_ID = re.compile(r'\d{8}-\d{6}-\d+')
UNIT = re.compile(r'lane-grade-[a-f0-9]{32}-[12]')
SUITE_TIMEOUT = 900
SUITE_UNAVAILABLE = 'suite-unavailable'
SUITE_COUNT_BLOCK = re.compile(r'^\x60\x60\x60suite-counts[ \t]*\n(.*?)^\x60\x60\x60[ \t]*$', re.M | re.S)

# Instrument the stdlib unittest CLI through a read-only site hook before
# the candidate directory enters Python's import path.
SUITE_RUNNER = """
import json
import os
import sys
import unittest

class Result(unittest.TextTestResult):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.ids = set()

    def startTest(self, test):
        super().startTest(test)
        self.ids.add(test.id())

measurement = os.fdopen(os.dup(1), 'w')
with open(os.devnull, 'w') as sink:
    os.dup2(sink.fileno(), 1)
    os.dup2(sink.fileno(), 2)

class Runner(unittest.TextTestRunner):
    resultclass = Result

    def run(self, test):
        result = super().run(test)
        failures = [test.id() for test, _ in result.failures]
        failures.extend(test.id() for test in result.unexpectedSuccesses)
        errors = [test.id() for test, _ in result.errors]
        skips = [test.id() for test, _ in result.skipped]
        with measurement:
            json.dump(dict(run=result.testsRun, ids=sorted(result.ids),
                           failures=sorted(failures), errors=sorted(errors), skips=sorted(skips),
                           passed=result.testsRun - len(failures) - len(errors) - len(skips)),
                      measurement)
        return result

# Preserve ordinary child Python startup and whole-tree imports in the suite.
if __name__ != '__main__':
    os.environ.pop('PYTHONPATH', None)
    os.environ.pop('PYTHONSAFEPATH', None)
    os.environ.pop('PYTHONNOUSERSITE', None)
    sys.path.remove(os.path.dirname(__file__))
    sys.path.insert(0, os.getcwd())
    unittest.runner.TextTestRunner = Runner
else:
    sys.path.insert(0, os.getcwd())
    unittest.main(module=None, argv=['unittest', 'discover', '-s', sys.argv[1]],
                  testRunner=Runner, exit=False)
"""


class Hold(ValueError):
    """A fixed reason safe to include in a wake."""


def unique_fields(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise Hold('duplicate-json-field')
        result[key] = value
    return result


def grade_sandbox(args):
    value = args.get('sandbox', 'danger-full-access')
    if not isinstance(value, str) or value not in GRADE_SANDBOXES:
        raise Hold('unsupported-grade-sandbox')
    return value


def sha(data):
    return hashlib.sha256(data).hexdigest()


def canonical(path):
    # Both Bazzite machines spell their physical home as /var/home.
    return re.sub(r'^/var/home(?=/|$)', '/home', str(path))


def relative(value):
    if not isinstance(value, str):
        raise Hold('invalid-input-path')
    path = Path(value)
    if not path.parts or path.is_absolute() or '..' in path.parts or '\n' in value or '\r' in value or '\\' in value:
        raise Hold('invalid-input-path')
    return path


def regular(path):
    if not stat.S_ISREG(path.lstat().st_mode):
        raise Hold('nonregular-grade-input')
    return path


def children(root):
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise Hold('nonregular-grade-input')
    for path in sorted(root.iterdir()):
        if stat.S_ISDIR(path.lstat().st_mode):
            yield from children(path)
        else:
            yield regular(path)


def manifest(root):
    lines = []
    for path in children(root):
        name = path.relative_to(root).as_posix()
        if name not in (PIN, RECEIPT):
            lines.append(f'{sha(path.read_bytes())}  ./{relative(name).as_posix()}\n')
    return ''.join(lines).encode()


def manifest_entries(payload):
    entries = {}
    for line in io.StringIO(payload.decode()):
        match = PIN_LINE.fullmatch(line.removesuffix('\n'))
        if match is None:
            raise Hold('staging-hash-mismatch')
        digest, name = match.groups()
        name = name.removeprefix('./')
        relative(name)
        if name in entries:
            raise Hold('staging-hash-mismatch')
        entries[name] = digest.lower()
    return entries


def verify(root, expected=None):
    try:
        pin = regular(root / PIN).read_bytes()
        pinned = manifest_entries(pin)
        actual = manifest_entries(manifest(root))
    except (OSError, Hold, UnicodeError) as error:
        raise Hold('staging-hash-mismatch') from error
    pin_digest = sha(pin)
    if actual != pinned or (expected is not None and pin_digest != expected):
        raise Hold('staging-hash-mismatch')
    return pin_digest


BOUND_PASS = 'EVIDENCE-build-staging-pass.json'
BOUND_EXEMPT_BASENAMES = {PIN, RECEIPT, 'status.txt', 'result.txt', 'build-status.txt'}
SHA256_HEX = re.compile(r'[0-9a-fA-F]{64}')


def bound_exempt(path):
    # Launch artifacts are exempt by class: the seal manifest itself, the
    # grade's own seal receipt, driver stage folders, and generated
    # carriers are produced around the launch and never gate it.
    return (path.name in BOUND_EXEMPT_BASENAMES
            or any(part.startswith('.codex-rc-') for part in path.parts))


def bound_dep_entries(root, args):
    deps = args.get('bound_deps') or []
    if not isinstance(deps, list):
        raise Hold('invalid-bound-deps')
    entries = []
    seen = set()
    for item in deps:
        if not isinstance(item, dict):
            raise Hold('invalid-bound-deps')
        path, digest = item.get('path'), item.get('sha256')
        if not isinstance(path, str) or not isinstance(digest, str) \
                or SHA256_HEX.fullmatch(digest) is None:
            raise Hold('invalid-bound-deps')
        rel = relative(path)
        if rel.as_posix() not in seen:
            seen.add(rel.as_posix())
            entries.append((rel, digest.lower()))
    # The build staging pass sealed into the grade tree names the build
    # manifest and its pin. That manifest is a bound dependency of the
    # grade whether or not the caller lists it, so derive it here.
    try:
        payload = json.loads(regular(root / BOUND_PASS).read_text())
    except (OSError, Hold, ValueError):
        payload = None
    if isinstance(payload, dict):
        name, digest = payload.get('manifest'), payload.get('manifest_sha256')
        if isinstance(name, str) and isinstance(digest, str) \
                and SHA256_HEX.fullmatch(digest) is not None:
            try:
                rel = relative(name)
            except Hold:
                rel = None
            if rel is not None and rel.as_posix() not in seen:
                entries.append((rel, digest.lower()))
    return entries


def bound_dep_problems(root, args):
    problems = []
    for rel, digest in bound_dep_entries(root, args):
        if bound_exempt(rel):
            continue
        try:
            target = regular(root / rel)
        except (OSError, Hold):
            problems.append('missing:' + rel.as_posix())
            continue
        if sha(target.read_bytes()) != digest:
            problems.append('mismatch:' + rel.as_posix())
    return problems


def enforce_bound_deps(root, args):
    problems = bound_dep_problems(root, args)
    if problems:
        raise Hold('grade-bound-deps-incomplete: ' + ', '.join(problems))


def discover(args):
    job = Path(args['status']).parent
    if job.parent != Path(args['root']) or not JOB_ID.fullmatch(job.name):
        return {'skip': True}
    stage_file = job / 'stage-dir.txt'
    if not stage_file.is_file() or not (job / 'tmux-session.txt').is_file():
        return {'skip': True}
    stage = Path(regular(stage_file).read_text().strip())
    if not stage.is_absolute() or stage.name != '.codex-rc-' + job.name:
        raise Hold('invalid-driver-stage')
    stream = stage.parent.resolve(strict=True)
    home = Path(args['home']).resolve()
    if any(stream.is_relative_to(home / name)
           for name in ('chief', 'chief-six', 'chief-seven', 'chief-eight', 'chief-nine', 'chief-ten')):
        return {'skip': True}
    if stream.is_relative_to(Path(args['staging_root']).resolve()):
        return {'skip': True, 'grade': True}
    spec = stream / 'follow-on.json'
    status = regular(job / 'status.txt').read_text().split()
    result = {'stream': canonical(stream), 'successful': status[:2] == ['STATUS', 'OK']}
    try:
        data = regular(spec).read_bytes()
    except FileNotFoundError:
        return result
    if len(data) > 65536:
        raise Hold('malformed-follow-on')
    result['raw'] = data.decode()
    try:
        spec = json.loads(data)
    except ValueError:
        return result  # The dispatcher reports malformed follow-ons.
    sidecar = stream / 'grade-inputs.json'
    if isinstance(spec, dict) and spec.get('grade_inputs') is None and sidecar.exists():
        result['input_sidecar'] = regular(sidecar).read_text()
    return result


def discover_many(args):
    fields = {key: args[key] for key in ('home', 'staging_root')}
    return {'jobs': {identity: respond('discover', dict(fields, **job))
                     for identity, job in args['jobs'].items()}}


def staging(args):
    root = Path(args['staging_root']).resolve()
    requested = Path(args['staging'])
    if not requested.is_absolute() or requested.resolve() != root / requested.name:
        raise Hold('grade-staging-outside-root')
    if requested.is_symlink():
        raise Hold('grade-staging-outside-root')
    return root / requested.name


def source_file(root, path):
    path = root / relative(path)
    if path.resolve() != path:
        raise Hold('linked-grade-input')
    return path


def copy_input(source, dest):
    if stat.S_ISDIR(source.lstat().st_mode):
        for path in children(source):
            copy_input(path, dest / path.relative_to(source))
        return
    regular(source)
    for part in dest.parts:
        if part in ('.git', '__pycache__') or part.startswith('.codex-rc-'):
            raise Hold('invalid-grade-input-selection')
    if dest.suffix == '.pyc':
        raise Hold('invalid-grade-input-selection')
    dest.parent.mkdir(parents=True, exist_ok=True)
    with source.open('rb') as src, dest.open('xb') as dst:
        shutil.copyfileobj(src, dst)
    shutil.copystat(source, dest)


BUILD_EFFORTS = ('low', 'medium', 'high', 'xhigh', 'max', 'ultra')
LANDING_DIGEST = re.compile(r'(?<!\w)[0-9a-fA-F]{64}(?!\w)')
LANDING_LIST = re.compile(r'^\s*(?:[-+*]|\d+[.)])\s+')


def landing_layout(root):
    candidates = [root / name for name in ('candidate', 'src') if (root / name).is_dir()]
    if len(candidates) != 1:
        return None
    candidate, = candidates
    bases = (root / 'baseline',)
    if candidate.name == 'candidate' and (root / 'parent-candidate').is_dir():
        bases += (root / 'parent-candidate',)
    return candidate, bases


def landing_lines(path, reason):
    try:
        return regular(path).read_text(encoding='utf-8').split('\n')
    except (OSError, UnicodeError, Hold) as error:
        raise Hold(reason) from error


def check_build_evidence(root, files):
    order_name = Path('EVIDENCE-build-order.json')
    if order_name not in files:
        return None
    try:
        with regular(root / 'EVIDENCE-build-status.txt').open('rb') as status:
            line = status.readline().decode('utf-8')
    except (OSError, UnicodeError, Hold) as error:
        raise Hold('build-status-missing') from error
    try:
        order = json.loads(regular(root / order_name).read_bytes(), object_pairs_hook=unique_fields)
    except (OSError, ValueError) as error:
        raise Hold('build-model-mismatch') from error
    model = order.get('model') if isinstance(order, dict) else None
    if not isinstance(model, str) or not model or re.findall(r'(?:^|\s)model=(\S+)', line) != [model]:
        raise Hold('build-model-mismatch')
    required = order.get('effort')
    efforts = re.findall(r'(?:^|\s)effort=(\S+)', line)
    observed = efforts[0] if len(efforts) == 1 else None
    if (required not in BUILD_EFFORTS or observed not in BUILD_EFFORTS
            or BUILD_EFFORTS.index(observed) < BUILD_EFFORTS.index(required)):
        actual = observed if observed in BUILD_EFFORTS else ('invalid' if efforts else 'missing')
        minimum = required if required in BUILD_EFFORTS else ('missing' if required is None else 'invalid')
        raise Hold(f'build-effort-insufficient: observed={actual} required={minimum}')
    return required


def landing_hash_rows(lines):
    fence = ''
    for line in lines:
        marker = line.lstrip()[:3]
        if marker in ('```', '~~~'):
            if marker == fence:
                fence = ''
            elif not fence:
                fence = marker
            continue
        if fence:
            continue
        if listed := LANDING_LIST.match(line):
            text = line[listed.end():]
            digest = LANDING_DIGEST.search(text)
            if digest is None:
                continue
            before = text[:digest.start()].removesuffix('`')
            after = text[digest.end():].removeprefix('`')
            for field in (before, after):
                field = field.strip(' :=—–()').removesuffix(' -').removeprefix('- ')
                field = re.sub(r'^sha-?256\b|\bsha-?256$', '', field, flags=re.IGNORECASE)
                field = field.strip(' :=—–()').removesuffix(' -').removeprefix('- ')
                if match := re.fullmatch(r'`([^`]+)`', field):
                    yield match[1], digest[0]
                    break
                if field and not any(char.isspace() or char == '`' for char in field):
                    yield field, digest[0]
                    break
        elif '|' in line:
            cells = [cell.strip().strip('`') for cell in line.strip().strip('|').split('|')]
            if len(cells) >= 2:
                for index, cell in enumerate(cells):
                    if SHA256_HEX.fullmatch(cell):
                        yield cells[0 if index else 1], cell


def check_landing_hashes(root, candidate, files, lines):
    rows = list(landing_hash_rows(lines))
    if not rows:
        raise Hold('results-hash-mismatch: no changed-file rows in RESULTS.md')
    for name, expected in rows:
        reason = f'results-hash-mismatch: {name}'
        try:
            rel = relative(name)
            if rel.parts[0] == candidate.name and rel in files:
                path = root / rel
            else:
                path = candidate / rel
            relative_path = path.relative_to(root)
            if relative_path not in files or path.resolve() != root.resolve() / relative_path:
                raise Hold(reason)
            if sha(regular(path).read_bytes()) != expected.lower():
                raise Hold(reason)
        except (OSError, ValueError, RuntimeError) as error:
            raise Hold(reason) from error


def check_landing_patch(root, bases):
    patch = root / 'changes.patch'
    try:
        payload = regular(patch).read_bytes()
    except (OSError, Hold) as error:
        raise Hold('patch-apply-failed: changes.patch') from error
    failures = []
    for base in bases:
        try:
            with tempfile.TemporaryDirectory(prefix='.grade-patch-', dir=root.parent) as folder:
                scratch = Path(folder)
                tree = scratch / 'tree'
                shutil.copytree(base, tree, symlinks=True)
                env = {name: value for name, value in os.environ.items() if not name.startswith('GIT_')}
                env.update(GIT_DIR=str(scratch.resolve() / 'no-repository'), GIT_CONFIG_NOSYSTEM='1',
                           GIT_CONFIG_GLOBAL=os.devnull, LC_ALL='C')
                applied = subprocess.run(['git', 'apply', '--check', '-p1', '-'], input=payload,
                                         cwd=tree, env=env, capture_output=True, timeout=8, check=False)
                if applied.returncode == 0:
                    return
                details = applied.stderr.decode('utf-8', errors='replace').splitlines()
                failure = ', '.join(details)[:400] if details else 'git apply declined'
        except (OSError, subprocess.SubprocessError) as error:
            failure = type(error).__name__
        failures.append(f'{base.name}: {failure}')
    raise Hold('patch-apply-failed: changes.patch (' + ', '.join(failures) + ')')


def legacy_fix_packet(root, files, brief_lines):
    """Recognize the pinned auto-fix router's packet without an effort contract."""
    evidence = {Path(name) for name in (
        'follow-on.json', 'BASELINE.sha256', 'inputs/EVIDENCE-AUTO-FIX-GRADE-VERDICT.md',
        'inputs/EVIDENCE-PARENT-BUILD-BRIEF.md', 'inputs/EVIDENCE-PARENT-GRADE-BRIEF.md',
        'inputs/EVIDENCE-PARENT-FOLLOW-ON.json',
    )}
    if not evidence <= files:
        return False
    try:
        follow_on = json.loads(regular(root / 'follow-on.json').read_bytes(),
                               object_pairs_hook=unique_fields)
        lineage = follow_on['auto_fix']['lineage']
        package = follow_on['package']
        round_number = follow_on['auto_fix']['round']
    except (OSError, ValueError, TypeError, KeyError):
        return False
    return (isinstance(lineage, str) and package == lineage + '-fix1'
            and type(round_number) is int and round_number == 1
            and brief_lines[0] == f'# Build brief: {package} — auto-opened fix round for {lineage}')


def verify_landing_packet(root, files):
    if not {Path('RESULTS.md'), Path('changes.patch')} <= files:
        return
    layout = landing_layout(root)
    if layout is None:
        return
    candidate, bases = layout
    effort = check_build_evidence(root, files)
    reason = 'results-effort-header-missing'
    lines = landing_lines(root / 'RESULTS.md', reason)
    if Path('build-brief.md') in files:
        brief_lines = landing_lines(root / 'build-brief.md', reason)
        header = next((line for line in brief_lines if line.startswith('Effort: ')), None)
        if header is None and effort is None and candidate.name == 'candidate':
            if legacy_fix_packet(root, files, brief_lines):
                return
    else:
        header = f'Effort: {effort} (minimum)' if effort is not None else None
    if header is None or header not in lines:
        raise Hold(reason)
    check_landing_hashes(root, candidate, files, lines)
    check_landing_patch(root, bases)


def validate_inventory(root, brief):
    files = {path.relative_to(root) for path in children(root)}
    packets = {path for path in files if path != brief and (
        path in (Path('RESULTS.md'), Path('LANDING.md')) or path.parts[0].startswith('LANDING-'))}
    # Flat packages put candidate files alongside the packet and staging metadata.
    metadata = {PIN, 'baseline', 'build-brief.md', 'grade-brief.md', 'grade-inputs.json',
                'follow-on.json', 'OPERATOR-NOTE.md', 'RESULTS.md', 'LANDING.md'}
    candidate = any(path.parts[0] not in metadata and not path.parts[0].endswith('.sha256')
                    and not path.parts[0].startswith(('EVIDENCE-', 'LANDING-'))
                    and path != Path('candidate') for path in files - packets - {brief})
    if not candidate or not packets:
        raise Hold('grade-input-inventory-missing')
    if brief not in files or not (root / brief).stat().st_size:
        raise Hold('grade-brief-missing')
    verify_landing_packet(root, files)


def publication_marker(root):
    return root.parent / ('.grade-publishing-' + root.name)


def staging_probe(args):
    try:
        root = staging(args)
        result = {'present': False}
        if args.get('include_source_inventory'):
            result['source_inventory'] = source_inventory(args)
        try:
            validate_inventory(root, relative(args['brief']))
            verify_inputs(root, None, input_paths(args, None))
        except FileNotFoundError:
            return result
        except Hold as error:
            if str(error) in ('grade-input-inventory-missing', 'grade-brief-missing'):
                return result
            raise
        if os.path.lexists(root / PIN):
            pin = verify(root)
            if args.get('verify_pin'):
                result['pin'] = pin
        elif os.path.lexists(publication_marker(root)):
            return result
        result['present'] = True
        return result
    except OSError as error:
        raise Hold('grade-dispatch-OSError') from error


def input_paths(args, stream):
    paths = args.get('inputs')
    if paths is None and stream is not None and stream.is_dir():
        inputs_file = stream / 'grade-inputs.json'
        if os.path.lexists(inputs_file):
            paths = json.loads(regular(inputs_file).read_text(), object_pairs_hook=unique_fields)
        else:
            names = ('candidate', 'build-brief.md', 'RESULTS.md', 'LANDING.md')
            paths = {p.name: p.name for p in stream.iterdir()
                     if p.name in names or p.name.startswith(('EVIDENCE-', 'LANDING-'))}
    if paths is None:
        return {}
    if not isinstance(paths, dict) or not paths:
        raise Hold('grade-input-inventory-missing')
    targets = {relative(target): relative(source.removeprefix('package:') if isinstance(source, str) else source)
               for target, source in paths.items()}
    if Path(PIN) in targets or len(targets) != len(paths):
        raise Hold('invalid-grade-input-selection')
    return targets


def input_hashes(path):
    if stat.S_ISDIR(path.lstat().st_mode):
        return {entry.relative_to(path): sha(entry.read_bytes()) for entry in children(path)}
    return {Path('.'): sha(regular(path).read_bytes())}


def input_digest(hashes):
    return sha(json.dumps(sorted((path.as_posix(), digest) for path, digest in hashes.items())).encode())


def source_inventory(args):
    stream = Path(args['stream']).resolve()
    targets = input_paths(args, stream)
    if not targets:
        raise Hold('grade-input-inventory-missing')
    inputs = {target.as_posix(): source.as_posix() for target, source in targets.items()}
    hashes = {}
    for target, source in inputs.items():
        try:
            files = input_hashes(source_file(stream, source))
        except OSError as error:
            raise Hold('grade-input-inventory-missing') from error
        if not files:
            raise Hold('grade-input-inventory-missing')
        hashes[target] = input_digest(files)
    return {'inputs': inputs, 'hashes': hashes}


def verify_inputs(root, stream, targets, *, require_source=False, source_hashes=None):
    if require_source and (not targets or (stream is None and source_hashes is None)):
        raise Hold('grade-input-inventory-missing')
    if source_hashes is not None and (
            not isinstance(source_hashes, dict) or set(source_hashes) != {p.as_posix() for p in targets}):
        raise Hold('grade-input-inventory-missing')
    for target, source in targets.items():
        try:
            staged = input_hashes(source_file(root, target.as_posix()))
        except FileNotFoundError as error:
            raise Hold('grade-input-inventory-missing') from error
        if not staged:
            raise Hold('grade-input-inventory-missing')
        if source_hashes is not None:
            if input_digest(staged) != source_hashes[target.as_posix()]:
                raise Hold('staging-hash-mismatch')
        elif stream is not None:
            try:
                expected = input_hashes(source_file(stream, source.as_posix()))
            except FileNotFoundError as error:
                if require_source:
                    raise Hold('grade-input-inventory-missing') from error
                continue
            if staged != expected:
                raise Hold('staging-hash-mismatch')


def stage(args):
    root = staging(args)
    root.parent.mkdir(parents=True, exist_ok=True)
    # Serialize stage writers on this host, including adoption and publication.
    lock = os.open(root.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        fcntl.flock(lock, fcntl.LOCK_EX)
        return stage_locked(args, root, lock)
    finally:
        os.close(lock)


def stage_locked(args, root, parent_fd):
    brief_rel = relative(args['brief'])
    if brief_rel == Path(PIN):
        raise Hold('invalid-grade-input-selection')
    stream = Path(args['stream']).resolve() if 'stream' in args else None
    marker = publication_marker(root)
    if args.get('pin') or os.path.lexists(root / PIN):
        pin = verify(root, args.get('pin'))
        validate_inventory(root, brief_rel)
        verify_inputs(root, stream, input_paths(args, stream))
        return {'pin': pin}
    if os.path.lexists(marker):
        raise Hold('grade-staging-already-populated')

    targets = input_paths(args, stream)
    staged_brief = source_file(root, brief_rel.as_posix())
    existing = list(children(root)) if root.exists() else []
    if existing and existing != [staged_brief]:
        try:
            validate_inventory(root, brief_rel)
        except Hold as error:
            if str(error) in ('grade-input-inventory-missing', 'grade-brief-missing'):
                raise Hold('grade-staging-already-populated') from error
            raise
        try:
            verify_inputs(root, stream, targets, require_source=True,
                          source_hashes=args.get('source_hashes'))
        except OSError as error:
            raise Hold('grade-input-inventory-missing') from error
        with tempfile.TemporaryDirectory(prefix='.grade-pin-', dir=root.parent) as folder:
            pin_file = Path(folder) / PIN
            payload = manifest(root)
            pin_file.write_bytes(payload)
            os.link(pin_file, root / PIN)
        return {'pin': verify(root, sha(payload))}

    brief_source = targets.pop(brief_rel, relative(args.get('brief_source', 'grade-brief.md')))
    # Use Five's prewritten brief in place when provided.
    brief = staged_brief if staged_brief.exists() else (
        source_file(stream, brief_source.as_posix()) if stream is not None else None)
    if brief is None or not brief.exists() or not regular(brief).stat().st_size:
        raise Hold('grade-brief-missing')
    if not targets or stream is None:
        raise Hold('grade-input-inventory-missing')
    with tempfile.TemporaryDirectory(prefix='.grade-stage-', dir=root.parent) as folder:
        tmp = Path(folder)
        for target, source in sorted(targets.items()):
            copy_input(source_file(stream, source.as_posix()), tmp / target)
        copy_input(brief, tmp / brief_rel)
        validate_inventory(tmp, brief_rel)
        payload = manifest(tmp)
        (tmp / PIN).write_bytes(payload)

        if not root.exists():
            tmp.rename(root)
        else:
            # Journal the in-place expansion of a prewritten brief before any copy.
            marker.touch(exist_ok=False)
            os.fsync(parent_fd)
            for path in children(tmp):
                target = path.relative_to(tmp)
                if target != Path(PIN) and not (target == brief_rel and staged_brief.exists()):
                    copy_input(path, root / target)
            os.link(tmp / PIN, root / PIN)
            verify(root, sha(payload))
            stage_fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(stage_fd)
            finally:
                os.close(stage_fd)
            marker.unlink()
        os.fsync(parent_fd)
        return {'pin': verify(root, sha(payload))}


def snapshot(args):
    root = staging(args)
    verify(root, args['pin'])
    output = io.BytesIO()
    with tarfile.open(fileobj=output, mode='w:gz') as bundle:
        for path in children(root):
            bundle.add(path, arcname=path.relative_to(root), recursive=False)
    return {'archive': base64.b64encode(output.getvalue()).decode('ascii')}


def probe_observer_capability(bwrap):
    if bwrap is None:
        return dict(mode='unavailable', bwrap='missing', netns='unknown')
    try:
        result = subprocess.run(
            [bwrap, '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
             '--die-with-parent', '--unshare-net', 'true'],
            capture_output=True, timeout=3)
        if result.returncode == 0:
            return dict(mode='unshared', bwrap='present', netns='ok')
    except (OSError, subprocess.SubprocessError):
        pass
    return dict(mode='fallback', bwrap='present', netns='failed')


OBSERVER_FILES = ('checklist/observe.py', 'checklist/rules.json')


def pinned_observer_sources(base, pins):
    # The checklist reads the rule pin from the first line of this manifest.
    with (base / 'MANIFEST.sha256').open('rb') as manifest_file:
        sources = {'MANIFEST.sha256': manifest_file.readline()}
    for name in OBSERVER_FILES:
        data = (base / name).read_bytes()
        if sha(data) != pins.get(name):
            raise Hold('observer-pin-mismatch')
        sources[name] = data
    return sources


def observer_base(args, resources):
    pins = args['observer_pins']
    try:
        base = Path(args['observer_base']).expanduser().resolve(strict=True)
        pinned_observer_sources(base, pins)
        return base
    except (FileNotFoundError, PermissionError, NotADirectoryError):
        sources = args.get('observer_sources')
        if sources is None:
            return None

    # The watcher may have the trusted base on a separate filesystem.
    base = Path(resources.enter_context(tempfile.TemporaryDirectory(prefix='grade-observer-')))
    (base / 'checklist').mkdir()
    for name in (*OBSERVER_FILES, 'MANIFEST.sha256'):
        (base / name).write_bytes(sources[name].encode('utf-8'))
    pinned_observer_sources(base, pins)
    return base


def snapshot_preserves_layout(root):
    # The old archive never writes directory entries and can emit hardlinks
    # which the snapshot observer refuses. Defer those layouts to that route.
    linked_files = set()
    for directory, subdirs, files in os.walk(root):
        if not subdirs and not files:
            return False
        for name in files:
            info = (Path(directory) / name).lstat()
            if info.st_nlink > 1:
                identity = (info.st_dev, info.st_ino)
                if identity in linked_files:
                    return False
                linked_files.add(identity)
    return True


def observe_in_place(args):
    root = staging(args)
    lock = os.open(root.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        # A shared lock excludes stage() writers through both pin checks.
        fcntl.flock(lock, fcntl.LOCK_SH)
        if staging(args) != root or not os.path.samestat(os.fstat(lock), root.parent.stat()):
            raise Hold('grade-staging-outside-root')
        pin = args.get('pin')
        if not isinstance(pin, str) or not SHA256_HEX.fullmatch(pin):
            raise Hold('staging-hash-mismatch')
        identity = root.lstat()
        verify(root, pin)
        if not snapshot_preserves_layout(root):
            return {'unavailable': True}

        with ExitStack() as resources:
            base = observer_base(args, resources)
            if base is None:
                return {'unavailable': True}
            mode = probe_observer_capability(shutil.which('bwrap'))['mode']
            # Preserve the snapshot route's isolation level when both hosts can run.
            if mode == 'unavailable' or args['observer_net_mode'] not in (mode, 'unavailable'):
                return {'unavailable': True}
            if staging(args) != root or not os.path.samestat(identity, root.lstat()):
                raise Hold('grade-staging-outside-root')
            # Snapshot extraction uses a fresh root. Give the same files a
            # fresh name so declared absolute paths keep their checklist meaning.
            view = resources.enter_context(tempfile.TemporaryDirectory(prefix='grade-observer-view-'))
            network_args = [] if mode == 'fallback' else ['--unshare-net']
            result = subprocess.run(
                ['bwrap', '--ro-bind', '/', '/', '--dev', '/dev', '--proc', '/proc',
                 '--die-with-parent', *network_args, '--ro-bind', str(root), view, '--chdir', view,
                 'python3', '-B', str(base / 'checklist/observe.py'), view, '--run-id', args['run_id']],
                capture_output=True, check=True, text=True, timeout=30)
        verify(root, pin)
        if staging(args) != root or not os.path.samestat(identity, root.lstat()):
            raise Hold('grade-staging-outside-root')
        if not snapshot_preserves_layout(root):
            raise Hold('staging-hash-mismatch')
        report = json.loads(result.stdout)
        if mode == 'fallback' and isinstance(report, dict):
            report['net_isolation'] = 'unavailable-fallback'
        return {'report': report}
    finally:
        os.close(lock)


def seat_paths(args, seat):
    home = Path(args['home'])
    suffix = '' if seat == 1 else f'-seat{seat}'
    driver = home / 'house-scripts/scripts' / f'codex-rc-job{suffix}.sh'
    return driver, home / f'codex-jobs-seat{seat}'


def free_seat(args):
    for seat in args['seats']:
        driver, jobs = seat_paths(args, seat)
        if not driver.is_file() or not os.access(driver, os.X_OK) or not jobs.is_dir():
            continue
        paths = [jobs / '.lock']
        if seat == 1:
            paths.append(Path(args['home']) / 'codex-jobs/.lock')
        try:
            for path in paths:
                if path.exists():
                    with path.open('rb') as lock:
                        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            continue
        return {'seat': seat}
    return {'seat': None}


def user_command(*args):
    env = dict(os.environ)
    runtime = env.setdefault('XDG_RUNTIME_DIR', f'/run/user/{os.getuid()}')
    env.setdefault('DBUS_SESSION_BUS_ADDRESS', f'unix:path={runtime}/bus')
    return subprocess.run(args, env=env, capture_output=True, check=False, text=True, timeout=12)


def receipt_path(args):
    if not UNIT.fullmatch(args['unit']):
        raise Hold('invalid-grade-unit')
    directory = Path(args['staging_root']).resolve() / '.dispatch-attempts'
    if directory.is_symlink():
        raise Hold('linked-grade-attempt-directory')
    return directory / (args['unit'] + '.json')


def write_receipt(path, value):
    tmp = path.with_suffix('.tmp')
    with tmp.open('x') as stream:
        json.dump(value, stream)
        stream.flush()
        os.fsync(stream.fileno())
    os.replace(tmp, path)


def suite_pairs(block):
    if not isinstance(block, dict) or set(block) != {'pairs'}:
        raise Hold('malformed-follow-on')
    pairs = block['pairs']
    if not isinstance(pairs, list) or not pairs:
        raise Hold('malformed-follow-on')
    result = []
    candidates = set()
    for pair in pairs:
        if not isinstance(pair, dict) or set(pair) not in (
                {'baseline', 'candidate'}, {'baseline', 'candidate', 'start_dir'}):
            raise Hold('malformed-follow-on')
        values = (pair['baseline'], pair['candidate'], pair.get('start_dir', 'tests'))
        try:
            base, candidate, start = (relative(value) for value in values)
        except Hold as error:
            raise Hold('malformed-follow-on') from error
        if (any(path.as_posix() != value or any(part.startswith('-') for part in path.parts)
                or '\0' in value for path, value in zip((base, candidate, start), values))
                or base.is_relative_to(candidate) or candidate.is_relative_to(base)
                or candidate in candidates):
            raise Hold('malformed-follow-on')
        candidates.add(candidate)
        result.append((base, candidate, start))
    return result


def suite_request(root, block):
    pairs = suite_pairs(block)
    trees = {}
    for base, candidate, _ in pairs:
        for path in (base, candidate):
            if path not in trees:
                tree = source_file(root, path.as_posix())
                if not tree.is_dir():
                    raise Hold(SUITE_UNAVAILABLE)
                trees[path] = input_digest(input_hashes(tree))
    key = sha(json.dumps([block, sorted((path.as_posix(), digest)
                                       for path, digest in trees.items())],
                         sort_keys=True, separators=(',', ':')).encode())
    directory = root.parent / '.pregrade-suite'
    if directory.resolve() != directory:
        raise Hold(SUITE_UNAVAILABLE)
    return pairs, directory / (key + '.json')


@contextmanager
def suite_lock(receipt, *, blocking=False):
    fd = os.open(receipt.with_suffix('.lock'), os.O_RDONLY | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        operation = fcntl.LOCK_EX if blocking else fcntl.LOCK_EX | fcntl.LOCK_NB
        fcntl.flock(fd, operation)
        yield
    finally:
        os.close(fd)


def suite_receipt(receipt):
    try:
        record = json.loads(regular(receipt).read_text())
    except FileNotFoundError:
        return None
    if not isinstance(record, dict) or record.get('state') not in (
            'pending', 'refused', 'measured', 'pass'):
        raise Hold(SUITE_UNAVAILABLE)
    return record


def write_suite_receipt(receipt, record):
    # The caller holds the key lock, including across recovery of a
    # partial temp file left by a killed worker.
    tmp = receipt.with_suffix('.tmp')
    tmp.unlink(missing_ok=True)
    try:
        write_receipt(receipt, record)
    finally:
        tmp.unlink(missing_ok=True)


def check_suite_claims(root, pairs, runs):
    reason = 'results-suite-count-discrepancy'
    try:
        blocks = SUITE_COUNT_BLOCK.findall((root / 'RESULTS.md').read_text())
        claims = json.loads(blocks[0], object_pairs_hook=unique_fields) if len(blocks) == 1 else {}
        for _, candidate, _ in pairs:
            name = candidate.as_posix()
            observed = runs[name]
            claimed = claims[name]['candidate']['run']
            if type(claimed) is not int:
                raise Hold(f'{reason}: {name} missing integer run claim')
            if claimed != observed:
                raise Hold(f'{reason}: {name} claimed {claimed}, observed {observed}')
    except Hold as error:
        if str(error) != 'duplicate-json-field':
            raise
        raise Hold(reason) from error
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise Hold(reason) from error


def suite_passed(root, pairs, record, *, promote=None):
    if record is None or record['state'] == 'pending':
        return False
    if record['state'] == 'refused':
        raise Hold(record['reason'])
    check_suite_claims(root, pairs, record['runs'])
    if record['state'] == 'measured':
        if promote is None:
            return False
        write_suite_receipt(promote, dict(record, state='pass'))
    return True


def pregrade_suite(args):
    root = staging(args)
    if not isinstance(args.get('pin'), str) or not SHA256_HEX.fullmatch(args['pin']):
        raise Hold('staging-hash-mismatch')
    verify(root, args['pin'])
    try:
        pairs, receipt = suite_request(root, args['pregrade_suite'])
        receipt.parent.mkdir(mode=0o700, exist_ok=True)
        with suite_lock(receipt):
            record = suite_receipt(receipt)
            if suite_passed(root, pairs, record, promote=receipt):
                return {'state': 'pass'}
            # The content key is also the service identity and owns the scratch
            # directory. Systemd removes that directory when the unit exits.
            unit = 'lane-pregrade-suite-' + receipt.stem
            if record is None:
                deadline = time.time() + SUITE_TIMEOUT + 20
                payload = {key: args[key] for key in ('staging', 'staging_root', 'pin', 'pregrade_suite')}
                payload.update(key=receipt.stem, deadline=deadline)
                write_suite_receipt(receipt, {'state': 'pending', 'deadline': deadline})
                try:
                    result = user_command(
                        'systemd-run', '--user', '--quiet', '--collect', '--service-type=exec',
                        '--expand-environment=no', '--unit=' + unit,
                        '--property=RuntimeDirectory=' + unit,
                        f'--property=RuntimeMaxSec={SUITE_TIMEOUT}',
                        '--property=TimeoutStopSec=5', '--property=KillMode=control-group',
                        'python3', '-c', args['helper'], 'suite-worker', json.dumps(payload))
                    if result.returncode == 0:
                        return {'state': 'pending'}
                except (OSError, subprocess.SubprocessError):
                    pass
            elif time.time() < record['deadline']:
                result = user_command('systemctl', '--user', 'show', unit,
                                      '--property=ActiveState', '--value')
                if result.returncode == 0 and result.stdout.strip() in ('active', 'activating'):
                    return {'state': 'pending'}
            write_suite_receipt(receipt, {'state': 'refused', 'reason': SUITE_UNAVAILABLE})
            raise Hold(SUITE_UNAVAILABLE)
    except Hold:
        raise
    except BlockingIOError:
        return {'state': 'pending'}
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        raise Hold(SUITE_UNAVAILABLE) from error


def require_suite_pass(root, block):
    try:
        pairs, receipt = suite_request(root, block)
        if not suite_passed(root, pairs, suite_receipt(receipt)):
            raise Hold(SUITE_UNAVAILABLE)
    except Hold:
        raise
    except (OSError, ValueError, TypeError, KeyError) as error:
        raise Hold(SUITE_UNAVAILABLE) from error


def suite_sandbox(scratch, tree, bwrap, mode, hook):
    # A read-only host root would still expose user session sockets and files.
    # Provide only the runtime and scratch instead, with no host /run or home.
    network = ['--unshare-net'] if mode == 'unshared' else []
    argv = [bwrap, '--die-with-parent', '--new-session', '--unshare-pid', '--unshare-ipc',
            '--unshare-uts', *network, '--cap-drop', 'ALL', '--clearenv',
            '--ro-bind', '/usr', '/usr', '--symlink', 'usr/bin', '/bin',
            '--symlink', 'usr/sbin', '/sbin', '--symlink', 'usr/lib', '/lib',
            '--symlink', 'usr/lib64', '/lib64', '--proc', '/proc', '--dev', '/dev',
            '--dir', '/etc', '--bind', str(scratch), '/work', '--symlink', '/work/tmp', '/tmp',
            '--setenv', 'PATH', '/usr/bin:/bin', '--setenv', 'LANG', 'C.UTF-8',
            '--setenv', 'HOME', '/work/home', '--setenv', 'TMPDIR', '/work/tmp',
            '--setenv', 'PYTHONDONTWRITEBYTECODE', '1',
            '--ro-bind', str(hook), '/measurement/sitecustomize.py',
            '--setenv', 'PYTHONPATH', '/measurement', '--setenv', 'PYTHONSAFEPATH', '1',
            '--setenv', 'PYTHONNOUSERSITE', '1']
    for name in ('ld.so.cache', 'passwd', 'group', 'localtime'):
        path = '/etc/' + name
        if os.path.isfile(path):
            argv.extend(('--ro-bind', path, path))
    # Keep the private proc mount usable for nested user namespaces (uid_map).
    return [*argv, '--remount-ro', '/', '--remount-ro', '/dev',
            '--chdir', str(Path('/work/grade') / tree),
            '/usr/bin/python3', '-B', '-m', 'unittest', 'discover', '-s']


def measure_suite(args, scratch, start, timeout):
    result = subprocess.run([*args, start.as_posix()], cwd=scratch, text=True,
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                            stdin=subprocess.DEVNULL, timeout=timeout)
    if result.returncode not in (0, 1, 5):
        raise Hold(SUITE_UNAVAILABLE)
    measurement = json.loads(result.stdout)
    if type(measurement['run']) is not int or measurement['run'] < 0:
        raise Hold(SUITE_UNAVAILABLE)
    for name in ('ids', 'failures', 'errors', 'skips'):
        if not isinstance(measurement[name], list) or any(
                not isinstance(test_id, str) for test_id in measurement[name]):
            raise Hold(SUITE_UNAVAILABLE)
    return measurement


def compare_suites(baseline, candidate):
    for outcome, reason in (('failures', 'suite-new-failure'), ('errors', 'suite-new-error'),
                            ('skips', 'suite-new-skip')):
        before, after = set(baseline[outcome]), set(candidate[outcome])
        if after - before:
            raise Hold(f'{reason}: {min(after - before)!r}')
    missing = set(baseline['ids']) - set(candidate['ids'])
    if missing:
        raise Hold(f'suite-test-missing: {min(missing)!r}')
    for outcome, reason in (('failures', 'suite-new-failure'), ('errors', 'suite-new-error'),
                            ('skips', 'suite-new-skip')):
        absent = set(baseline[outcome]) - set(candidate[outcome])
        if absent:
            raise Hold(f'{reason}: {min(absent)!r} (baseline outcome absent in candidate)')
    new = set(candidate['ids']) - set(baseline['ids'])
    delta = candidate['run'] - baseline['run']
    if delta != len(new):
        raise Hold(f'suite-count-mismatch: run delta {delta}, candidate-only IDs {len(new)}')


def paired_suites(root, pin, pairs, scratch, deadline):
    bwrap = shutil.which('bwrap')
    mode = probe_observer_capability(bwrap)['mode']
    if mode == 'unavailable':
        raise Hold(SUITE_UNAVAILABLE)
    runs = {}
    with tempfile.NamedTemporaryFile(mode='w', prefix='measure-', dir=scratch) as hook:
        hook.write(SUITE_RUNNER)
        hook.flush()
        for base, candidate, start in pairs:
            measurements = []
            for source in (base, candidate):
                # Keep the sibling trees and give both runs the same
                # candidate slot, environment and fresh scratch bytes.
                with tempfile.TemporaryDirectory(prefix='view-', dir=scratch) as folder:
                    run_home = Path(folder)
                    view = run_home / 'grade'
                    shutil.copytree(root, view, symlinks=True)
                    verify(view, pin)
                    if source != candidate:
                        shutil.rmtree(view / candidate)
                        shutil.copytree(view / source, view / candidate)
                    (run_home / 'home').mkdir()
                    (run_home / 'tmp').mkdir()
                    timeout = deadline - time.time()
                    if timeout <= 0:
                        raise Hold(SUITE_UNAVAILABLE)
                    command = suite_sandbox(run_home, candidate, bwrap, mode, hook.name)
                    measurements.append(measure_suite(command, run_home, start, timeout))
            compare_suites(*measurements)
            runs[candidate.as_posix()] = measurements[1]['run']
    return runs


def run_suite_worker(args):
    root = staging(args)
    directory = root.parent / '.pregrade-suite'
    if directory.resolve() != directory or not SHA256_HEX.fullmatch(args['key']):
        raise Hold(SUITE_UNAVAILABLE)
    receipt = directory / (args['key'] + '.json')
    try:
        verify(root, args['pin'])
        pairs, expected = suite_request(root, args['pregrade_suite'])
        if receipt != expected:
            raise Hold(SUITE_UNAVAILABLE)
        runtime = Path(os.environ['RUNTIME_DIRECTORY'])
        with tempfile.TemporaryDirectory(prefix='scratch-', dir=runtime) as folder:
            runs = paired_suites(root, args['pin'], pairs, Path(folder), args['deadline'])
        verify(root, args['pin'])
        try:
            check_suite_claims(root, pairs, runs)
            result = {'state': 'pass', 'runs': runs}
        except Hold:
            # Claim-only edits can be checked against the same measurement.
            result = {'state': 'measured', 'runs': runs}
    except Hold as error:
        result = {'state': 'refused', 'reason': str(error)}
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError):
        result = {'state': 'refused', 'reason': SUITE_UNAVAILABLE}
    with suite_lock(receipt, blocking=True):
        current = suite_receipt(receipt)
        if current is None or current['state'] != 'pending':
            return
        if time.time() >= current['deadline']:
            result = {'state': 'refused', 'reason': SUITE_UNAVAILABLE}
        write_suite_receipt(receipt, result)


def run_grade(args):
    receipt = receipt_path(args)
    try:
        sandbox = grade_sandbox(args)
    except Hold as error:
        write_receipt(receipt, {'status': str(error)})
        raise
    root = staging(args)
    driver, jobs = seat_paths(args, args['seat'])
    try:
        verify(root, args['pin'])
    except (OSError, Hold):
        write_receipt(receipt, {'status': 'hash-mismatch'})
        return
    try:
        problems = bound_dep_problems(root, args)
    except Hold as error:
        write_receipt(receipt, {'status': str(error)})
        return
    if problems:
        write_receipt(receipt, {'status': 'bound-deps-incomplete', 'problems': problems})
        return
    env = dict(os.environ, CODEX_JOBROOT=str(jobs))
    if args.get('dispatch_mapped'):
        env.update(WINDMILL_DISPATCH_ROUTE='watcher', WINDMILL_DISPATCH_UNIT=args['unit'] + '.service')
        token = args.get('dispatch_token')
        if token:
            env['WINDMILL_DISPATCH_TOKEN'] = token
        else:
            env.pop('WINDMILL_DISPATCH_TOKEN', None)
    argv = [str(driver), '--brief', str(root / relative(args['brief'])), '--dir', str(root),
            '--model', args['model'], '--effort', args['effort'], '--sandbox', sandbox]
    try:
        process = subprocess.Popen(argv, env=env, stdin=subprocess.DEVNULL)
    except OSError:
        write_receipt(receipt, {'status': 'dead'})
        return
    write_receipt(receipt, {'status': 'running', 'pid': process.pid})
    exit_code = process.wait()
    write_receipt(receipt, {'status': 'exited', 'pid': process.pid, 'code': exit_code})


def launch(args):
    root = staging(args)
    verify(root, args['pin'])
    enforce_bound_deps(root, args)
    if 'pregrade_suite' in args:
        require_suite_pass(root, args['pregrade_suite'])
    receipt = receipt_path(args)
    receipt.parent.mkdir(mode=0o700, exist_ok=True)
    if receipt.exists():
        raise Hold('grade-attempt-exists')
    # Carry the exact same trusted helper into the service to publish its PID and exit.
    result = user_command('systemd-run', '--user', '--collect', '--service-type=exec',
                          '--expand-environment=no',
                          '--unit=' + args['unit'], 'python3', '-c', args.pop('helper'),
                          'worker', json.dumps(args))
    if result.returncode:
        raise Hold('grade-submission-unconfirmed')
    return {'status': 'submitted'}


def preserve_dead_stage(args, job):
    if not JOB_ID.fullmatch(job):
        raise Hold('invalid-grade-job')
    root = staging(args)
    stage_dir = root / ('.codex-rc-' + job)
    if stage_dir.exists():
        if not stage_dir.is_dir() or stage_dir.is_symlink() or (stage_dir / 'result.txt').exists():
            raise Hold('grade-dead-stage-has-result')
        stage_dir.rename(receipt_path(args).with_suffix('.stage'))


def probe(args):
    receipt = receipt_path(args)
    _, jobs = seat_paths(args, args['seat'])
    try:
        record = json.loads(receipt.read_text())
    except FileNotFoundError:
        record = {}
    if record.get('status') in ('hash-mismatch', 'unsupported-grade-sandbox'):
        return {'status': record['status']}
    result = user_command('systemctl', '--user', 'show', args['unit'], '--property=ActiveState', '--value')
    activity = result.stdout.strip()
    if activity not in ('active', 'activating', 'deactivating', 'inactive', 'failed'):
        raise Hold('grade-unit-state-unavailable')
    matches = sorted(path for path in jobs.glob('*-' + str(record.get('pid')))
                     if JOB_ID.fullmatch(path.name))
    if len(matches) > 1:
        raise Hold('ambiguous-grade-job')
    if matches:
        job = matches[0]
        expected = canonical(staging(args) / ('.codex-rc-' + job.name))
        marker = job / 'stage-dir.txt'
        if marker.exists() and canonical(regular(marker).read_text().strip()) != expected:
            raise Hold('grade-job-stage-mismatch')
        transcript = job / 'transcript.txt'
        size = regular(transcript).stat().st_size if transcript.exists() else 0
        completed = (job / 'result.txt').is_file()
        evidence = {'job': job.name, 'size': size}
    else:
        completed, evidence = False, {}
    if activity == 'active' and record.get('status') == 'running':
        return dict(evidence, status='active')
    if activity in ('inactive', 'failed'):
        if record.get('status') == 'exited':
            # Startup refusal and immediate exit with no transcript are proven dead.
            if completed or record.get('code') == 0:
                return dict(evidence, status='finished')
            if record.get('code') in (2, 3, 6) or not evidence.get('size'):
                if matches:
                    preserve_dead_stage(args, evidence['job'])
                return dict(evidence, status='dead')
            return dict(evidence, status='uncertain')
        if record.get('status') == 'dead':
            return dict(evidence, status='dead')
    return dict(evidence, status='pending')


def respond(operation, args):
    operations = {'discover': discover, 'discover_many': discover_many, 'staging_probe': staging_probe,
                  'stage': stage, 'snapshot': snapshot, 'observe_in_place': observe_in_place,
                  'free_seat': free_seat, 'launch': launch, 'probe': probe,
                  'pregrade_suite': pregrade_suite}
    try:
        return operations[operation](args)
    except Hold as error:
        return {'error': str(error)}
    except (OSError, ValueError, TypeError, subprocess.SubprocessError) as error:
        label = type(error).__name__
        if operation == 'observe_in_place' and isinstance(error, subprocess.CalledProcessError):
            # Match the exception label recorded for a local snapshot checklist exit.
            return {'error': label}
        return {'error': operation + '-' + label}


if __name__ == '__main__' and len(sys.argv) == 3 and sys.argv[1] == 'worker':
    run_grade(json.loads(sys.argv[2]))

if __name__ == '__main__' and len(sys.argv) == 3 and sys.argv[1] == 'suite-worker':
    run_suite_worker(json.loads(sys.argv[2]))
