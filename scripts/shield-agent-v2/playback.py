"""Isolated Shield v2 launcher. Run resolve on the PC and run on ThinkCentre."""
import argparse
from contextlib import contextmanager
from dataclasses import dataclass, field
import fcntl
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit

from cue import Cue, Step, read_session
from remux import RemuxConfig, RemuxError, stage, serve
from search import ResolveError, Resolver


class Busy(RuntimeError):
    pass


@dataclass(frozen=True)
class Item:
    media_id: str
    url: str = field(repr=False)
    title: str | None = None
    duration_ms: int | None = None


class Queue:
    def __init__(self, items):
        self.items = tuple(items)
        self.loaded = 0
        self.failed = False

    def next(self, player, kind='jp'):
        if self.failed or self.loaded == len(self.items):
            return False
        self.failed = not player.load(self.items[self.loaded], kind)
        if not self.failed:
            self.loaded += 1
        return not self.failed


def unpack(manifest, *, remux):
    rows = manifest.get('items') if isinstance(manifest, dict) else None
    if not isinstance(rows, list) or not 1 <= len(rows) <= 100 or (remux and len(rows) != 1):
        raise ValueError('Expected a validated queue of 1 to 100 items (one for remux).')
    items = []
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError('Invalid queue entry.')
        key, url = row.get('media_id'), row.get('url')
        title, duration = row.get('title'), row.get('duration_ms')
        if not isinstance(key, str) or not re.fullmatch(r'tt[0-9]+(?::[0-9]+:[0-9]+)?', key):
            raise ValueError('Invalid IMDb key.')
        if not isinstance(url, str) or not url.isascii() or any(ord(c) < 33 or c in "'\\\x7f" for c in url):
            raise ValueError('Invalid playback URL.')
        parsed = urlsplit(url)
        if parsed.scheme not in ('http', 'https') or not parsed.hostname or parsed.username is not None:
            raise ValueError('Expected a web URL with no userinfo.')
        if title is not None and (not isinstance(title, str) or not title.strip()):
            raise ValueError('Invalid media-session title.')
        if duration is not None and (type(duration) is not int or duration <= 0):
            raise ValueError('Invalid duration.')
        items.append(Item(key, url, title, duration))
    return items


class RunState:
    def __init__(self, root):
        self.root = root
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        if root.is_symlink() or root.stat().st_uid != os.getuid() or root.stat().st_mode & 0o077:
            raise ValueError('State directory must be private and owned by this user.')

    def publish(self, phase, loaded, total):
        temp = tempfile.NamedTemporaryFile(mode='w', dir=self.root, delete=False)
        try:
            with temp:
                json.dump(dict(phase=phase, loaded=loaded, total=total), temp)
            os.replace(temp.name, self.root / 'status.json')
        finally:
            Path(temp.name).unlink(missing_ok=True)

    def read(self):
        try:
            return json.loads((self.root / 'status.json').read_text())
        except FileNotFoundError:
            return {'phase': 'no-run'}


@contextmanager
def own(root):
    fd = os.open(root / 'playback.lock', os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, 'r+') as handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise Busy('Another v2 playback run holds the lock.') from None
        yield


PLAYERS = {'jp': ('com.brouken.player', 'com.brouken.player/.PlayerActivity'),
           'vlc': ('org.videolan.vlc', 'org.videolan.vlc/.StartActivity')}


class Shield:
    def __init__(self, adb, serial):
        self.command = [adb, '-s', serial]
        self.loaded_sample = None

    def shell(self, *args):
        try:
            result = subprocess.run(self.command + ['shell', shlex.join(args)], capture_output=True,
                                    timeout=8, text=True)
        except (OSError, subprocess.TimeoutExpired):
            raise Busy('Shield ADB unavailable.') from None
        if result.returncode:
            raise Busy('Shield ADB command failed.')
        return result.stdout

    def snapshot(self, kind):
        package, _ = PLAYERS[kind]
        activity = self.shell('dumpsys', 'activity', 'activities')
        if not re.search(r'mResumedActivity:.*\s' + re.escape(package) + '/', activity):
            return None
        return read_session(self.shell('dumpsys', 'media_session'), package)

    @staticmethod
    def guard_legacy():
        result = subprocess.run(['systemctl', 'is-active', 'shield-cue'], capture_output=True,
                                text=True, timeout=5)
        if result.stdout.strip() != 'inactive':
            raise Busy('Golden cue is active or its state could not be confirmed inactive.')

    def idle(self):
        self.guard_legacy()
        media = self.shell('dumpsys', 'media_session')
        if re.search(r'Media button session is (?!null)\S+', media):
            raise Busy('Shield already has a media session. No playback was started.')

    def load(self, item, kind):
        self.guard_legacy()
        prior = self.snapshot(kind)
        _, activity = PLAYERS[kind]
        output = self.shell('am', 'start', '-a', 'android.intent.action.VIEW', '-n', activity,
                            '-t', 'video/*', '-d', item.url)
        if 'Error' in output:
            return False
        deadline = time.monotonic() + 15
        while time.monotonic() < deadline:
            current = self.snapshot(kind)
            if (current and current.state in (2, 3) and (not prior or current.updated_ms > prior.updated_ms)
                    and (item.title is None or item.title == current.item)):
                self.loaded_sample = current
                return True
            time.sleep(0.5)
        return False


def watch(player, queue, state, *, kind='jp', poll=0.5):
    total = len(queue.items)
    while True:
        sent = queue.next(player, kind)
        state.publish('loaded' if sent else 'load-unverified', queue.loaded, total)
        if not sent:
            return 1
        if queue.loaded == total and kind == 'jp':
            return 0
        item = queue.items[queue.loaded - 1]
        cue = Cue(player.loaded_sample.item, item.duration_ms)
        while True:
            time.sleep(poll)
            try:
                sample = player.snapshot(kind)
            except Busy:
                sample = None
            if cue.observe(sample) == Step.ADVANCE:
                if queue.loaded == total:
                    state.publish('ended', total, total)
                    return 0
                break


def resolve(args):
    rows = Resolver(args.manifest).resolve_playlist(args.ids, quality=args.quality)
    if any(row.error for row in rows):
        for row in rows:
            if row.error:
                print(f'{row.media_id}: {row.error.code}', file=sys.stderr)
        return 1
    metadata = json.loads(args.cue_metadata.read_text()) if args.cue_metadata else {}
    if not isinstance(metadata, dict):
        raise ValueError('Cue metadata must be an object.')
    items = []
    for row in rows:
        extra = metadata.get(row.media_id, {})
        if not isinstance(extra, dict):
            raise ValueError('Invalid cue metadata entry.')
        items.append(dict(media_id=row.media_id, url=row.stream.url,
                          title=extra.get('title'), duration_ms=extra.get('duration_ms')))
    manifest = {'items': items}
    unpack(manifest, remux=args.quality != 'direct')
    # Contains private playback URLs. Pipe directly to the ThinkCentre; don't log it.
    json.dump(manifest, sys.stdout)
    return 0


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest='command', required=True)
    lookup = sub.add_parser('resolve')
    lookup.add_argument('ids', nargs='+')
    lookup.add_argument('--manifest', type=Path)
    lookup.add_argument('--cue-metadata', type=Path, help='JSON map from IMDb key to exact session title and duration_ms')
    lookup.add_argument('--quality', default='direct', choices=('direct', 'remux', '1080p-remux', '2160p-remux'))
    run = sub.add_parser('run')
    run.add_argument('--dry-run', action='store_true')
    run.add_argument('--remux', action='store_true')
    run.add_argument('--spool', type=Path)
    run.add_argument('--max-source-bytes', type=int)
    run.add_argument('--bind')
    run.add_argument('--adb', default='/home/server/platform-tools/adb')
    run.add_argument('--serial', default='192.168.1.10:5555')
    status = sub.add_parser('status')
    for parser in (run, status):
        parser.add_argument('--state-dir', type=Path, default=Path.home() / '.shield-v2')
    args = cli.parse_args(argv)
    try:
        if args.command == 'resolve':
            return resolve(args)
        if args.command == 'status':
            if not args.state_dir.exists():
                print('{"phase":"no-run"}')
            else:
                print(json.dumps(RunState(args.state_dir).read()))
            return 0
        payload = sys.stdin.buffer.read(262145)
        if len(payload) > 262144:
            raise ValueError('Manifest is too large.')
        items = unpack(json.loads(payload), remux=args.remux)
        if len(items) > 1 and any(not item.title or item.duration_ms is None for item in items[:-1]):
            raise ValueError('Each cueable item needs an exact Shield session title and duration.')
        if args.remux and (not args.spool or not args.bind or not args.max_source_bytes):
            raise ValueError('Remux requires an approved LAN bind, spool path, and byte limit.')
        if args.dry_run:
            print(json.dumps({'items': [item.media_id for item in items], 'remux': args.remux}))
            return 0
        state = RunState(args.state_dir)
        shield = Shield(args.adb, args.serial)
        with own(state.root):
            shield.idle()
            state.publish('preparing', 0, len(items))
            try:
                if args.remux:
                    config = RemuxConfig(args.spool, args.max_source_bytes)
                    with stage(items[0].url, config) as media, serve(media, (args.bind, 8901)) as url:
                        shield.idle()
                        source = items[0]
                        return watch(shield, Queue([Item(source.media_id, url, duration_ms=source.duration_ms)]),
                                     state, kind='vlc')
                return watch(shield, Queue(items), state)
            except (Busy, RemuxError, ValueError, OSError):
                state.publish('blocked', state.read()['loaded'], len(items))
                raise
            except KeyboardInterrupt:
                state.publish('interrupted', state.read()['loaded'], len(items))
                return 130
    except (UnicodeError, ValueError, OSError, Busy, ResolveError, RemuxError, subprocess.SubprocessError):
        print('Shield v2 request rejected or blocked. Check state and inputs; no retry was sent.', file=sys.stderr)
        return 1


if __name__ == '__main__':
    sys.exit(main())
