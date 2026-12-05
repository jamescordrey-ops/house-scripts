
AGY_HOME = ('pc', 'seven-gemini')
HOMES[AGY_HOME] = ('/home/bazzite/agy-jobs', 'seven-gemini')
AGY_STAMP = re.compile(r'[0-9]{8}-[0-9]{6}-[0-9]+\Z')
_AGY_CARRIERS = ('status.txt', 'brief.md', 'inbox.txt', 'result.txt', 'rules.md',
                 'transcript.txt', 'usage.txt', 'usage-before.txt', 'usage-after.txt')
_AGY_STATUS = re.compile(
    r'STATUS (OK|FAIL) job=(\S+) model=([^\r\n]+?) '
    r'effort=(low|medium|high|xhigh|max) secs=[0-9]+ rc=([0-9]+) session=agy'
    r'(?: reason=[^\r\n]+)?\n\Z')
_AGY_DIR_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC | os.O_NONBLOCK
_AGY_EMPTY_MARK = [0, 0, hashlib.sha256(b'').hexdigest()]


def _agy_ring_stamps(home, ring_path):
    path = Path(ring_path)
    if not _matches_source_pin(path):
        raise ValueError('agy finish log is not pinned')
    parent = os.open(path.parent, _AGY_DIR_FLAGS)
    try:
        budget = _SourceBudget()
        budget.remaining = _RING_BYTES
        raw, _, _ = _bounded_source_at(parent, path.name, budget)
    finally:
        os.close(parent)
    if raw.count(b'\n') > _RING_ROWS or (raw and not raw.endswith(b'\n')):
        raise ValueError('invalid agy finish log')
    prefix = re.escape(os.fsencode(home))
    pattern = rb'^[0-9]+\.[0-9]{3} [0-9]{2}:[0-9]{2}:[0-9]{2} RING pc file ' + prefix
    return {match.decode('ascii') for match in re.findall(
        pattern + rb'/([0-9]{8}-[0-9]{6}-[0-9]+)/status\.txt$', raw, re.MULTILINE)}


def _agy_job_at(root, stamp, home, budget):
    if not AGY_STAMP.fullmatch(stamp):
        raise ValueError('invalid agy job stamp')
    job = os.open(stamp, _AGY_DIR_FLAGS, dir_fd=root)
    try:
        before = _fingerprint(os.fstat(job))
        contents, marks, identities = {}, {}, {}
        for name in _AGY_CARRIERS:
            try:
                os.stat(name, dir_fd=job, follow_symlinks=False)
            except FileNotFoundError:
                if name == 'status.txt':
                    return None
                continue
            raw, _, identity = _bounded_source_at(job, name, budget)
            contents[name] = raw.decode('utf-8')
            if '\x00' in contents[name]:
                raise ValueError('invalid agy text carrier')
            # Receipt proofs survive copies that preserve bytes but lose ns mtimes.
            marks[name] = [0, len(raw), hashlib.sha256(raw).hexdigest()]
            identities[name] = identity
        status = _AGY_STATUS.fullmatch(contents['status.txt'])
        if not status or status[2] != str(Path(home) / stamp):
            raise ValueError('invalid agy status carrier')
        if status[1] == 'OK' and (status[5] != '0' or not contents.get('result.txt')):
            raise ValueError('agy success requires a result')
        if (any(_fingerprint(os.stat(name, dir_fd=job, follow_symlinks=False)) != identity
                for name, identity in identities.items())
                or _fingerprint(os.fstat(job)) != before
                or _fingerprint(os.stat(stamp, dir_fd=root, follow_symlinks=False)) != before):
            raise ValueError('agy job changed during read')
        return {'path': str(Path(home) / stamp / 'status.txt'),
                'status': 'COMPLETE' if status[1] == 'OK' else 'PARTIAL',
                'mark': marks['status.txt'], 'carriers': marks}
    finally:
        os.close(job)


def _agy_read_home(home, ring_path):
    path = Path(home)
    if not _matches_source_pin(path):
        raise ValueError('agy home is not pinned')
    budget = _SourceBudget()
    root = os.open(path, _AGY_DIR_FLAGS)
    try:
        before = _fingerprint(os.fstat(root))
        finished = _agy_ring_stamps(home, ring_path)
        reports = []
        with os.scandir(root) as jobs:
            for entry in jobs:
                budget.step()
                if entry.name in finished:
                    report = _agy_job_at(root, entry.name, home, budget)
                    if report is not None:
                        reports.append(report)
        if _fingerprint(path.lstat()) != before:
            raise ValueError('agy home changed during read')
        return {'reports': sorted(reports, key=lambda row: row['path'])}
    finally:
        os.close(root)


def _agy_rows(raw, home, key):
    if type(raw) is not dict or set(raw) != {'reports'} or type(raw['reports']) is not list:
        raise ValueError('invalid agy snapshot')
    for row in raw['reports']:
        if type(row) is not dict or set(row) != {'path', 'mark', 'status', 'carriers'}:
            raise ValueError('invalid agy report')
        carriers = row['carriers']
        if (row['status'] not in ('COMPLETE', 'PARTIAL') or type(carriers) is not dict
                or set(carriers) - set(_AGY_CARRIERS) or carriers.get('status.txt') != row['mark']
                or (row['status'] == 'COMPLETE' and 'result.txt' not in carriers)
                or any(type(mark) is not list or len(mark) != 3
                       or type(mark[0]) is not int or mark[0] != 0
                       or type(mark[1]) is not int or not 0 <= mark[1] <= _SOURCE_BYTES
                       or type(mark[2]) is not str or not re.fullmatch(r'[0-9a-f]{64}', mark[2])
                       for mark in carriers.values())):
            raise ValueError('invalid agy carrier proofs')
    snap = _rows({**raw, 'state': {'running': [], 'last_reading': 0, 'attributed': 0},
                  'launches': [], 'state_mark': _AGY_EMPTY_MARK,
                  'launches_mark': _AGY_EMPTY_MARK}, home, key)
    for row in raw['reports']:
        snap['reports'][row['path']]['carriers'] = row['carriers']
    return snap
