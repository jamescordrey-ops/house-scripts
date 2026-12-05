"""Fail-closed desktop capture exclusion shared by both house writers.

Both on and off transitions carry timestamps. The record survives a crashed holder. The lock serializes transition and I/O,
so take() returns only after every earlier persisted frame has finished.
"""
from contextlib import contextmanager
import fcntl
import json
import math
import os
import stat
from pathlib import Path
import time
import uuid

CONTRACT = 'capture-hold-v1'

STATE = Path(os.environ.get('HOUSENODE_HOME', Path.home()/'.local/share/housenode'))


@contextmanager
def locked():
    STATE.mkdir(mode=0o700, parents=True, exist_ok=True)
    fd = os.open(STATE/'capture.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def _state():
    path = STATE/'capture-hold.json'
    try:
        info = path.lstat()
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
            raise ValueError()
        data = json.loads(path.read_text())
        if (not isinstance(data, dict)
                or data.keys() != {'on', 'since', 'owner', 'pid'}
                or type(data['on']) is not bool
                or type(data['since']) not in (int, float)
                or not math.isfinite(data['since'])
                or not isinstance(data['owner'], str) or not data['owner']
                or type(data['pid']) is not int or data['pid'] <= 0):
            raise ValueError()
        return data
    except FileNotFoundError:
        return {'on':False, 'since':None}
    except (OSError, ValueError, OverflowError, RecursionError):
        return {'on':True, 'since':None, 'invalid':True}


def status():
    with locked():
        return _state()


def _write(record):
    tmp = STATE/('capture-state-'+uuid.uuid4().hex+'.tmp')
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'w') as stream:
            json.dump(record, stream)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, STATE/'capture-hold.json')
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except OSError:
            pass
        raise
    directory = os.open(STATE,os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(directory)
    finally:
        os.close(directory)


def take():
    with locked():
        if _state()['on']:
            raise RuntimeError('capture hold already on')
        record = dict(on=True, since=time.time(), owner=uuid.uuid4().hex, pid=os.getpid())
        _write(record)
        return record


def release(record):
    with locked():
        if _state() != record:
            raise RuntimeError('capture hold ownership changed')
        _write(dict(record,on=False,since=time.time()))


@contextmanager
def writer():
    with locked():
        yield not _state()['on']
