#!/usr/bin/env python3
"""ThinkCentre front door for direct playlists and automatically routed remuxes."""
import argparse
import json
from pathlib import Path
import subprocess
import sys

from agent_playlist import DEFAULT_STATE, MAX_MANIFEST_BYTES
from agent_remux import should_buffer
from playback import unpack

ROOT = Path(__file__).resolve().parent


def route(mode, manifest):
    heavy = mode == 'remux' and should_buffer(manifest.get('size_bytes'), manifest.get('bitrate_bps'))
    return 'buffered' if heavy else 'direct'


def launch(script, args, data=None):
    return subprocess.run([sys.executable, '-B', str(ROOT / script), *args], input=data).returncode


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('playlist', 'remux', 'status', 'stop'))
    parser.add_argument('--dry-run', action='store_true')
    parser.add_argument('--allow-lan', action='store_true', help='Use only with approval for this run')
    parser.add_argument('--duration-seconds', type=float)
    parser.add_argument('--state-dir', type=Path, default=DEFAULT_STATE)
    parser.add_argument('--spool', type=Path, default=Path('/srv/archive/shield-agent/spool'))
    args = parser.parse_args()
    state = ['--state-dir', str(args.state_dir)]
    if args.mode in ('status', 'stop'):
        return launch('agent_playlist.py', [args.mode, *state])
    try:
        data = sys.stdin.buffer.read(MAX_MANIFEST_BYTES + 1)
        if len(data) > MAX_MANIFEST_BYTES:
            raise ValueError
        manifest = json.loads(data)
        items = unpack(manifest, remux=args.mode == 'remux')
        selected = route(args.mode, manifest)
    except (ValueError, RecursionError):
        print('{"phase":"invalid-manifest"}', file=sys.stderr)
        return 1
    if args.dry_run:
        print(json.dumps({'phase': 'validated', 'route': selected, 'total': len(items)}))
        return 0
    if selected == 'direct':
        return launch('agent_playlist.py', ['run', '--watch-final', *state], data)
    if not args.allow_lan:
        print('{"phase":"lan-approval-required"}', file=sys.stderr)
        return 1
    cmd = ['run', *state, '--spool', str(args.spool), '--allow-lan',
           '--bind', '192.168.1.10', '--shield-ip', '192.168.1.10']
    if args.duration_seconds is not None:
        cmd.extend(['--duration-seconds', str(args.duration_seconds)])
    return launch('agent_remux.py', cmd, data)


if __name__ == '__main__':
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        sys.exit(130)
