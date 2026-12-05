"""Fix host operations shipped after grade_host.py on the PC."""

import ctypes
import errno
from pathlib import Path

# The host runner supplies the grade_host globals used by these operations.
FIX_PACKAGE = r'[A-Za-z0-9][A-Za-z0-9_.-]{0,127}'
FIX_UNIT = r'lane-fix-[a-f0-9]{32}'
CHECKLIST = 'EVIDENCE-checklist.json'
FIX_EVIDENCE = (
    'inputs/EVIDENCE-AUTO-FIX-GRADE-VERDICT.md',
    'inputs/EVIDENCE-PARENT-BUILD-BRIEF.md',
    'inputs/EVIDENCE-PARENT-GRADE-BRIEF.md',
    'inputs/EVIDENCE-PARENT-FOLLOW-ON.json',
)


def parent_evidence(inputs):
    if inputs is None:
        return []
    if not isinstance(inputs, dict):
        raise ValueError('invalid-grade-input-selection')
    evidence = []
    for target, source in inputs.items():
        if not isinstance(source, str):
            raise ValueError('invalid-grade-input-selection')
        target = Path(target)
        origin = Path(source.removeprefix('package:'))
        if origin.is_relative_to('candidate') or target.is_relative_to('candidate'):
            continue
        names = (target.name, origin.name)
        name = target.as_posix()
        if (any(name.startswith('EVIDENCE-') for name in names)
                and CHECKLIST not in names and name not in FIX_EVIDENCE):
            evidence.append(name)
    return evidence


def fix_read(path, limit):
    fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    with os.fdopen(fd, 'rb') as stream:
        if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
            raise Hold('fix-input-not-regular')
        payload = stream.read(limit + 1)
    if len(payload) > limit:
        raise Hold('fix-input-too-large')
    return payload


def fix_optional_text(path):
    try:
        return fix_read(path, 65536).decode()
    except (OSError, ValueError):
        return None


def fix_context(args):
    job = Path(args['job_dir'])
    stage = Path(fix_read(job / 'stage-dir.txt', 4096).decode().strip())
    root = Path(args['staging_root']).resolve(strict=True)
    grade = stage.parent
    package = grade.name.removesuffix('-grade')
    if (not stage.is_absolute() or not JOB_ID.fullmatch(job.name) or job.is_symlink()
            or stage.name != '.codex-rc-' + job.name or not re.fullmatch(FIX_PACKAGE, package)
            or grade.resolve() != root / (package + '-grade') or grade.is_symlink()):
        raise Hold('fix-grade-outside-staging')
    package_dir = Path(args['packages_root']).resolve(strict=True) / package
    follow_on = None
    if not package_dir.is_symlink():
        follow_on = fix_optional_text(package_dir / 'follow-on.json')
    return {'package': package, 'grade_dir': canonical(grade.resolve()),
            'package_dir': canonical(package_dir), 'follow_on': follow_on,
            'verdict': fix_optional_text(grade / 'GRADE-VERDICT.md')}


def fix_destinations(args):
    package = args['fix_package']
    destination = Path(args['fix_dir'])
    parent = Path(args['packages_root']).resolve(strict=True)
    grade_root = Path(args['staging_root']).resolve(strict=True)
    if (not re.fullmatch(FIX_PACKAGE, package) or destination.name != package
            or destination.parent.resolve() != parent):
        raise Hold('fix-package-outside-root')
    grade = Path(args['fix_grade_dir'])
    if grade.name != package + '-grade' or grade.parent.resolve() != grade_root:
        raise Hold('fix-grade-outside-staging')
    return parent / package, grade_root / grade.name


def fix_baseline_files(root):
    if not stat.S_ISDIR(root.lstat().st_mode):
        raise Hold('nonregular-grade-input')
    # Match the staging automator's source walk for a live baseline tree.
    for path in sorted(root.iterdir()):
        mode = path.lstat().st_mode
        name = path.name
        if stat.S_ISDIR(mode):
            if name != '__pycache__' and '.bak' not in name and not name.startswith('.codex-rc-'):
                yield from fix_baseline_files(path)
        elif not stat.S_ISREG(mode):
            raise Hold('nonregular-grade-input')
        elif (name not in {'build-brief.md', 'grade-brief.md', 'package.json'}
              and '.bak' not in name and not name.endswith('.pyc')):
            yield path


def fix_grade_pin(parent_grade):
    # The verdict and driver artifacts are written after the grade pin.
    # Verify the original entries without including those later additions.
    pin = fix_read(parent_grade / PIN, 1024 * 1024)
    entries = {}
    for line in pin.decode().splitlines():
        row = re.fullmatch(r'([a-f0-9]{64})  (.+)', line)
        if row is None:
            raise Hold('staging-hash-mismatch')
        path = relative(row[2]).as_posix()
        if path in entries:
            raise Hold('staging-hash-mismatch')
        entries[path] = row[1]
    try:
        for name, digest in entries.items():
            path = source_file(parent_grade, name)
            fd = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            with os.fdopen(fd, 'rb') as stream:
                if (not stat.S_ISREG(os.fstat(stream.fileno()).st_mode)
                        or hashlib.file_digest(stream, 'sha256').hexdigest() != digest):
                    raise Hold('staging-hash-mismatch')
    except (OSError, Hold) as error:
        raise Hold('staging-hash-mismatch') from error
    return entries


def fix_pinned_read(root, name, pins):
    payload = fix_read(source_file(root, name), 1024 * 1024)
    if pins.get(relative(name).as_posix()) != sha(payload):
        raise Hold('staging-hash-mismatch')
    return payload


def fix_baseline_paths(pinned, parent_inputs, parent_brief):
    # A mapped candidate root loses its staging prefix. Individually mapped
    # files outside that root keep their grade-relative destinations.
    mapped = {relative(target).as_posix(): relative(source.removeprefix('package:'))
              for target, source in (parent_inputs or {}).items()
              if relative(target).as_posix() != parent_brief}
    roots = ['candidate', *(target for target, source in mapped.items()
                            if source == Path('candidate'))]
    prefixes = [root + '/' for root in roots]
    targets = {target for target, source in mapped.items()
               if source.is_relative_to('candidate')}
    paths = {}
    for name in pinned:
        if name == parent_brief:
            continue
        prefix = next((prefix for prefix in prefixes if name.startswith(prefix)), None)
        if prefix is not None:
            paths[name] = name.removeprefix(prefix)
    if paths:
        for name in pinned:
            if name != parent_brief and name not in paths and any(
                    name == target or name.startswith(target + '/') for target in targets):
                paths[name] = name
    else:
        metadata = {'baseline', 'build-brief.md', 'grade-brief.md', 'grade-inputs.json',
                    'follow-on.json', 'OPERATOR-NOTE.md', 'RESULTS.md', 'LANDING.md',
                    'changes.patch', PIN}

        def flat_payload(name):
            root = name.split('/', 1)[0]
            return (name != parent_brief and root not in metadata and not root.endswith('.sha256')
                    and not root.startswith(('EVIDENCE-', 'LANDING-')))

        # The grade stager has already resolved each origin to its destination.
        # Use the pinned destinations, including those mapped from the package root.
        evidence = set(parent_evidence(parent_inputs))
        targets.update(target for target in mapped if flat_payload(target) and target not in evidence)
        for target in sorted(targets):
            matches = [name for name in pinned if name != parent_brief
                       and (name == target or name.startswith(target + '/'))]
            if not matches:
                raise Hold('staging-hash-mismatch')
            paths.update((name, name) for name in matches)
        if not targets:
            # Prepopulated and legacy flat grades can have no explicit payload map.
            paths = {name: name for name in pinned if flat_payload(name)}
    if not paths:
        raise Hold('fix-candidate-empty')
    if len(set(paths.values())) != len(paths):
        raise Hold('fix-baseline-path-collision')
    return paths


def fix_baseline_input(parent_grade, paths, pinned, scratch):
    candidate = parent_grade / 'candidate'
    direct = all(name == 'candidate/' + dest for name, dest in paths.items())
    if direct:
        walked = {file.relative_to(parent_grade).as_posix() for file in fix_baseline_files(candidate)}
        if walked - pinned.keys():
            raise Hold('staging-hash-mismatch')
        direct = walked == paths.keys() and all(
            not any(part.lower() == '.git' for part in Path(dest).parts)
            and not Path(dest).name.startswith('EVIDENCE-')
            and Path(dest).name not in {'BASELINE.sha256', PIN, 'TREE-MANIFEST.sha256',
                                        'dryrun-pins.sha256'}
            for dest in paths.values())
    tree = candidate if direct else scratch / 'baseline-input'
    if not direct:
        tree.mkdir()
    aliases = {}
    inventory = {}
    total = 0
    if len(paths) > 512:
        raise Hold('fix-inventory-too-large')
    for index, (name, dest) in enumerate(paths.items()):
        source = source_file(parent_grade, name)
        data = fix_read(source, 8 * 1024 * 1024)
        total += len(data)
        if total > 32 * 1024 * 1024:
            raise Hold('fix-inventory-too-large')
        if sha(data) != pinned[name]:
            raise Hold('staging-hash-mismatch')
        dest = 'baseline/' + dest
        stage_name = dest
        if not direct:
            # The automator reserves names such as package.json even below baseline.
            # Stage under neutral names, then restore the verified logical paths.
            alias = f'file-{index}'
            file = tree / alias
            file.write_bytes(data)
            shutil.copymode(source, file, follow_symlinks=False)
            stage_name = 'baseline/' + alias
            aliases[stage_name] = dest
        inventory[stage_name] = pinned[name]
    return {'kind': 'tree', 'path': str(tree), 'dest': 'baseline'}, inventory, aliases


def fix_publish_baseline(output, destination, aliases, inventory, order):
    encoded = output.with_name('encoded-baseline')
    (output / 'baseline').rename(encoded)
    for alias, dest in aliases.items():
        final = output / dest
        final.parent.mkdir(parents=True, exist_ok=True)
        (encoded / Path(alias).name).rename(final)
    digests = {aliases.get(name, name): digest for name, digest in inventory.items()}
    for name in ('follow-on.json', 'status.txt'):
        digests[name] = sha((output / name).read_bytes())
    names = sorted(aliases.get(name, name) for name in order[:-2]) + order[-2:]
    (output / 'BASELINE.sha256').write_text(''.join(f'{digests[name]}  {name}\n' for name in names),
                                          encoding='utf-8')
    # Publish on the same filesystem without replacing a destination created by another job.
    rename = ctypes.CDLL(None, use_errno=True).renameat2
    rename.argtypes = [ctypes.c_int, ctypes.c_char_p, ctypes.c_int, ctypes.c_char_p, ctypes.c_uint]
    if rename(-100, os.fsencode(output), -100, os.fsencode(destination), 1):
        code = ctypes.get_errno()
        if code == errno.EEXIST:
            raise Hold('fix-destination-exists')
        raise OSError(code, os.strerror(code))


def fix_stage(args):
    destination, fix_grade = fix_destinations(args)
    if any(os.path.lexists(path) for path in (destination, fix_grade)):
        raise Hold('fix-destination-exists')
    package = Path(args['package_dir']).resolve(strict=True)
    parent_grade = Path(args['grade_dir']).resolve(strict=True)
    if (package.parent != destination.parent or package.name + '-fix1' != destination.name
            or parent_grade != fix_grade.parent / (package.name + '-grade')):
        raise Hold('fix-parent-context-mismatch')
    parent_inputs = args.get('parent_inputs')
    pinned = fix_grade_pin(parent_grade)
    parent_brief = args.get('parent_brief', 'grade-brief.md')
    verdict = fix_read(parent_grade / 'GRADE-VERDICT.md', 65536)
    if sha(verdict) != args['verdict_sha']:
        raise Hold('fix-verdict-changed')
    build_brief = base64.b64decode(args['build_brief_b64'], validate=True)
    grade_brief = base64.b64decode(args['grade_brief_b64'], validate=True)
    follow_on = args['follow_on_text'].encode()
    with tempfile.TemporaryDirectory(prefix='.fix-input-', dir=destination.parent) as folder:
        scratch = Path(folder)
        paths = fix_baseline_paths(pinned, parent_inputs, parent_brief)
        baseline_input, inventory, aliases = fix_baseline_input(parent_grade, paths, pinned, scratch)
        inputs = [baseline_input]
        evidence = dict(zip(FIX_EVIDENCE, (
            verdict, fix_read(package / 'build-brief.md', 1024 * 1024),
            fix_pinned_read(parent_grade, parent_brief, pinned),
            fix_read(package / 'follow-on.json', 1024 * 1024))))
        for name in parent_evidence(parent_inputs):
            evidence[name] = fix_pinned_read(parent_grade, name, pinned)
        for index, (dest, data) in enumerate(evidence.items()):
            path = scratch / (Path(dest).name if dest in FIX_EVIDENCE else f'evidence-{index}')
            path.write_bytes(data)
            inventory[dest] = sha(data)
            kind = 'evidence' if Path(dest).name.startswith('EVIDENCE-') else 'file'
            inputs.append({'kind': kind, 'path': path.name, 'dest': dest})
        (scratch / 'brief.md').write_bytes(build_brief)
        (scratch / 'follow-on.json').write_bytes(follow_on)
        output = scratch / 'staged' if aliases else destination
        spec = dict(version=1, shape='seat-build', package=destination.name, fixture=None,
                    brief=dict(path='brief.md', dest='build-brief.md',
                               title=build_brief.decode().splitlines()[0], sha256=sha(build_brief)),
                    brief_path=str(output / 'build-brief.md'), inputs=inputs, inventory=inventory,
                    follow_on=dict(path='follow-on.json', sha256=sha(follow_on)),
                    manifest_order=sorted(inventory) + ['follow-on.json', 'status.txt'], relay=None)
        spec_path = scratch / 'spec.json'
        spec_path.write_text(json.dumps(spec))
        result = subprocess.run(['python3', '-B', args['automator'], str(spec_path),
                                 '--output', str(output)], capture_output=True, text=True, timeout=40)
        lines = result.stdout.splitlines()
        count = len(inventory) + 4  # Brief, follow-on, status and manifest.
        if result.returncode or not lines or lines[0] != f'Verified {count} files at {output}':
            raise Hold('fix-automator-refused')
        if aliases:
            fix_publish_baseline(output, destination, aliases, inventory, spec['manifest_order'])
    fix_grade.mkdir(mode=0o700)
    with (fix_grade / 'grade-brief.md').open('xb') as stream:
        stream.write(grade_brief)
        stream.flush()
        os.fsync(stream.fileno())
    return {'verified_files': count}


def fix_replace(path, data):
    with tempfile.TemporaryDirectory(prefix='.fix-grade-', dir=path.parent) as folder:
        temporary = Path(folder) / path.name
        temporary.write_bytes(data)
        shutil.copymode(path, temporary)
        os.replace(temporary, path)


def fix_discovery(discover, packages_root):
    """Finalize the fix grade map after the builder can produce its receipt."""
    def discover_with_checklist(args):
        found = discover(args)
        if not found.get('successful') or 'raw' not in found:
            return found
        root = Path(found['stream']).resolve()
        if root.parent != Path(packages_root).resolve() or not (root / CHECKLIST).is_file():
            return found
        raw = found['raw']
        try:
            follow = json.loads(raw)
        except ValueError:
            return found
        auto = follow.get('auto_fix') if isinstance(follow, dict) else None
        if (not isinstance(auto, dict) or type(auto.get('round')) is not int or auto['round'] != 1
                or not isinstance(auto.get('lineage'), str) or root.name != auto['lineage'] + '-fix1'
                or follow.get('package') != root.name
                or not isinstance(follow.get('grade_inputs'), dict)):
            return found
        regular(root / CHECKLIST)
        inputs = follow['grade_inputs']
        already_mapped = inputs.get(CHECKLIST) == CHECKLIST
        inputs.pop(CHECKLIST, None)
        old = json.dumps(follow) if already_mapped else raw
        inputs[CHECKLIST] = CHECKLIST
        updated = raw if already_mapped else json.dumps(follow)

        # The staging automator pins the initial follow-on in BASELINE.sha256.
        # Advance only that entry, including after an interrupted publication.
        pin_path = root / 'BASELINE.sha256'
        pin = fix_read(pin_path, 1024 * 1024)
        old_row = (sha(old.encode()) + '  follow-on.json').encode()
        new_row = (sha(updated.encode()) + '  follow-on.json').encode()
        rows = pin.splitlines(keepends=True)
        needs_repin = new_row + b'\n' not in rows
        if needs_repin and rows.count(old_row + b'\n') != 1:
            raise Hold('fix-follow-on-pin-mismatch')
        if not already_mapped:
            fix_replace(root / 'follow-on.json', updated.encode())
        if needs_repin:
            fix_replace(pin_path, pin.replace(old_row + b'\n', new_row + b'\n'))
        found['raw'] = updated
        return found

    return discover_with_checklist


def fix_receipt(args):
    if not re.fullmatch(FIX_UNIT, args['unit']):
        raise Hold('invalid-fix-unit')
    directory = Path(args['staging_root']).resolve(strict=True) / '.fix-attempts'
    if directory.is_symlink():
        raise Hold('linked-fix-attempt-directory')
    return directory / (args['unit'] + '.json')


def fix_launch(args):
    receipt = fix_receipt(args)
    if os.path.lexists(receipt):
        raise Hold('fix-attempt-exists')
    directory, grade = fix_destinations(args)
    if directory.is_symlink() or grade.is_symlink():
        raise Hold('fix-destination-linked')
    regular(directory / 'build-brief.md')
    regular(grade / 'grade-brief.md')
    seat = args['seat']
    if free_seat(dict(args, seats=[seat]))['seat'] != seat:
        raise Hold('fix-seat-no-longer-free')
    driver, jobs = seat_paths(args, seat)
    receipt.parent.mkdir(mode=0o700, exist_ok=True)
    # Keep even an unconfirmed claim so a later call cannot submit it again.
    try:
        with receipt.open('x') as stream:
            json.dump({'status': 'claimed', 'seat': seat, 'fix_dir': str(directory)}, stream)
            stream.flush()
            os.fsync(stream.fileno())
    except FileExistsError:
        raise Hold('fix-attempt-exists') from None
    result = user_command('systemd-run', '--user', '--collect', '--service-type=exec',
                          '--expand-environment=no', '--setenv=CODEX_JOBROOT=' + str(jobs),
                          '--unit=' + args['unit'], str(driver),
                          '--brief', str(directory / 'build-brief.md'), '--dir', str(directory),
                          '--model', args['model'], '--effort', args['effort'],
                          '--timeout', str(args['timeout']))
    if result.returncode:
        raise Hold('fix-submission-unconfirmed')
    write_receipt(receipt, {'status': 'submitted', 'seat': seat, 'fix_dir': str(directory)})
    return {'status': 'submitted'}


def fix_probe(args):
    fix_receipt(args)
    directory, _ = fix_destinations(args)
    result = user_command('systemctl', '--user', 'show', args['unit'], '--property=ActiveState', '--value')
    activity = result.stdout.strip()
    if activity not in ('active', 'activating', 'deactivating', 'inactive', 'failed'):
        raise Hold('fix-unit-state-unavailable')
    _, jobs = seat_paths(args, args['seat'])
    matches = []
    for job in jobs.iterdir():
        if not JOB_ID.fullmatch(job.name) or job.is_symlink() or not job.is_dir():
            continue
        marker = fix_optional_text(job / 'stage-dir.txt')
        if marker is not None:
            stage = Path(marker.strip())
            if stage.name == '.codex-rc-' + job.name and stage.parent.resolve() == directory:
                matches.append(job)
    if len(matches) > 1:
        raise Hold('ambiguous-fix-job')
    job = matches[0] if matches else None
    return {'unit_state': activity, 'job': job.name if job else None,
            'job_finished': job is not None and (job / 'result.txt').is_file()}


def respond_fix(operation, args):
    operations = {'fix_context': fix_context, 'fix_stage': fix_stage,
                  'fix_launch': fix_launch, 'fix_probe': fix_probe}
    try:
        return operations[operation](args)
    except Hold as error:
        return {'error': str(error)}
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as error:
        return {'error': 'fix-' + type(error).__name__}
