"""Run a resolved Shield playlist through Just Player.

Pipe a direct resolver manifest into `run` on the ThinkCentre. The runner
stays in the foreground until the last item is verified loaded or the queue
is cancelled. Automatic handoff needs the exact Shield session title and
duration_ms of each nonfinal item; without them, that item loads and holds.
Use `status` from another process to see progress and `stop` to cancel
future handoffs without stopping Just Player. Run all commands as the same
deployment account and with the same state directory.
"""

import argparse
from contextlib import ExitStack, contextmanager
import fcntl
import json
import os
from pathlib import Path
import subprocess
import sys
import time

from cue import Cue, Step
from playback import Busy, Queue, RunState, Shield, own, unpack

DEFAULT_STATE = Path("/srv/archive/shield-agent/state")
MAX_MANIFEST_BYTES = 256 * 1024
BUFFER_PHASES = frozenset({"buffering", "buffered-playing", "stopping"})
ACTIVE_PHASES = frozenset({"preparing", "loaded", "holding-metadata", "watching-final"}) | BUFFER_PHASES
TERMINAL_PHASES = frozenset(
    {"queue-loaded", "load-unverified", "blocked", "stopped", "interrupted", "ended"}
)


@contextmanager
def _control(state):
    path = state.root / "playlist.control"
    fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
    with os.fdopen(fd, "r+") as handle:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield


def _publish(state, phase, queue):
    loaded, total = queue.loaded, len(queue.items)
    state.publish(phase, loaded, total)
    return {"phase": phase, "loaded": loaded, "total": total}


def _has_cue_metadata(item):
    return item.title is not None and item.duration_ms is not None


def _load_next(queue, player, state, watch_final=False):
    if not queue.next(player):
        return _publish(state, "load-unverified", queue)
    if queue.loaded == len(queue.items):
        return _publish(state, "watching-final" if watch_final else "queue-loaded", queue)
    current = queue.items[queue.loaded - 1]
    phase = "loaded" if _has_cue_metadata(current) else "holding-metadata"
    return _publish(state, phase, queue)


def _await_handoff(item, player, state, *, poll):
    initial = player.loaded_sample
    cue = Cue(item.title, item.duration_ms)
    if initial is not None:
        cue.observe(initial)
    while state.read()["phase"] != "stopped":
        time.sleep(poll)
        if not _has_cue_metadata(item):
            continue
        try:
            sample = player.snapshot("jp")
        except Busy:
            continue
        if sample is None or initial is None or sample.updated_ms <= initial.updated_ms:
            continue
        if cue.observe(sample) == Step.ADVANCE:
            return


def _watch_final(player, state, queue, poll):
    initial = player.loaded_sample
    lost = 0
    while state.read()['phase'] != 'stopped':
        time.sleep(poll)
        if state.read()['phase'] == 'stopped':
            break
        try:
            sample = player.snapshot('jp')
        except Busy:
            continue
        if sample and sample.item == initial.item:
            lost = 0
            if sample.state in (1, 7, 9) and sample.updated_ms > initial.updated_ms:
                break
        else:
            lost += 1
            if lost >= 10:
                break
    return _finish(state, 'ended', queue)


def _play(queue, player, state, *, poll, watch_final=False):
    while True:
        # Serialize an in-flight intent and its readback against stop. No ADB
        # launch can occur after stop has acknowledged this run.
        with _control(state):
            current = state.read()
            if current["phase"] == "stopped":
                return current
            if queue.loaded == 0:
                player.idle()
            current = _load_next(queue, player, state, watch_final)
        if current['phase'] == 'watching-final':
            return _watch_final(player, state, queue, poll)
        if current["phase"] not in {"loaded", "holding-metadata"}:
            return current
        _await_handoff(queue.items[queue.loaded - 1], player, state, poll=poll)


def _finish(state, phase, queue):
    with _control(state):
        current = state.read()
        if current["phase"] == "stopped":
            return current
        return _publish(state, phase, queue)


def run_playlist(items, player, state, *, poll=0.5, watch_final=False):
    """Run validated items under the shared lock and return redacted status."""
    queue = Queue(items)
    if not queue.items:
        raise ValueError("A playlist must contain at least one item.")
    with ExitStack() as ownership:
        with _control(state):
            ownership.enter_context(own(state.root))
            _publish(state, "preparing", queue)
        try:
            return _play(queue, player, state, poll=poll, watch_final=watch_final)
        except (Busy, OSError, subprocess.SubprocessError):
            return _finish(state, "blocked", queue)
        except KeyboardInterrupt:
            return _finish(state, "interrupted", queue)


def _read_public_status(state):
    data = state.read()
    phase = data.get("phase") if isinstance(data, dict) else None
    if phase == "no-run":
        return {"phase": phase}
    if not isinstance(phase, str) or phase not in ACTIVE_PHASES | TERMINAL_PHASES:
        raise ValueError("Invalid playlist status.")
    loaded, total = data.get("loaded"), data.get("total")
    if (
        type(loaded) is not int
        or type(total) is not int
        or not 0 <= loaded <= total <= 100
    ):
        raise ValueError("Invalid playlist progress.")
    return {"phase": phase, "loaded": loaded, "total": total}


def _inspect_state(root, action):
    try:
        root.lstat()
    except FileNotFoundError:
        return {"phase": "no-run"}
    state = RunState(root)
    with _control(state):
        progress = _read_public_status(state)
        if progress["phase"] not in ACTIVE_PHASES:
            return progress
        try:
            with own(root):
                return dict(progress, phase="abandoned")
        except Busy:
            if action == "stop":
                phase = 'stopping' if progress['phase'] in BUFFER_PHASES else 'stopped'
                state.publish(phase, progress["loaded"], progress["total"])
                return dict(progress, phase=phase)
            return progress


def _parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="action", required=True)
    run = commands.add_parser("run", help="Read a resolved direct manifest from stdin")
    run.add_argument("--dry-run", action="store_true", help="Validate without playback")
    run.add_argument("--watch-final", action="store_true")
    run.add_argument("--adb", default="/home/server/platform-tools/adb")
    run.add_argument("--serial", default="192.168.1.10:5555")
    status = commands.add_parser("status", help="Read redacted playlist progress")
    stop = commands.add_parser("stop", help="Cancel the queue, not the player")
    for command in (run, status, stop):
        command.add_argument("--state-dir", type=Path, default=DEFAULT_STATE)
    return parser.parse_args(argv)


def _run_command(args):
    try:
        payload = sys.stdin.buffer.read(MAX_MANIFEST_BYTES + 1)
        if len(payload) > MAX_MANIFEST_BYTES:
            raise ValueError("Manifest too large.")
        items = unpack(json.loads(payload), remux=False)
    except (ValueError, RecursionError):
        return {"phase": "invalid-manifest"}, 1
    if args.dry_run:
        return {"phase": "validated", "total": len(items)}, 0
    state = RunState(args.state_dir)
    result = run_playlist(items, Shield(args.adb, args.serial), state, watch_final=args.watch_final)
    exit_code = {"queue-loaded": 0, "ended": 0, "stopped": 0, "interrupted": 130}
    return result, exit_code.get(result["phase"], 1)


def main(argv=None):
    args = _parse_args(argv)
    try:
        if args.action == "run":
            result, code = _run_command(args)
        else:
            result, code = _inspect_state(args.state_dir, args.action), 0
    except Busy:
        result, code = {"phase": "busy"}, 1
    except (OSError, ValueError, RecursionError):
        result, code = {"phase": "state-error"}, 1
    except KeyboardInterrupt:
        result, code = {"phase": "interrupted"}, 130
    print(json.dumps(result))
    return code


if __name__ == "__main__":
    sys.exit(main())
