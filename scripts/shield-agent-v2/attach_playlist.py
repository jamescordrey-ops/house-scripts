"""Attach the v2 watcher to an already playing, exactly matched queue item."""
import argparse
import json
import subprocess
import sys

from agent_playlist import DEFAULT_STATE, MAX_MANIFEST_BYTES, _await_handoff, _control, _finish, _play, _publish, _watch_final
from playback import Busy, Queue, RunState, Shield, own, unpack


def attach(items, player, state, index=1):
    queue = Queue(items)
    if not 1 <= index <= len(items):
        raise ValueError('Queue item outside bounds.')
    current = queue.items[index - 1]
    final = index == len(items)
    with own(state.root):
        with _control(state):
            sample = player.snapshot('jp')
            if ((not final and current.duration_ms is None) or not sample
                    or not current.title or sample.item != current.title or sample.state not in (2, 3)):
                raise ValueError('Current item was not verified.')
            queue.loaded = index
            player.loaded_sample = sample
            _publish(state, 'watching-final' if final else 'loaded', queue)
        try:
            if final:
                return _watch_final(player, state, queue, 0.5)
            _await_handoff(current, player, state, poll=0.5)
            return _play(queue, player, state, poll=0.5, watch_final=True)
        except KeyboardInterrupt:
            return _finish(state, 'interrupted', queue)
        except (Busy, OSError, subprocess.SubprocessError):
            return _finish(state, 'blocked', queue)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', type=int, default=1)
    args = parser.parse_args()
    try:
        data = sys.stdin.buffer.read(MAX_MANIFEST_BYTES + 1)
        if len(data) > MAX_MANIFEST_BYTES:
            raise ValueError
        Shield.guard_legacy()
        result = attach(unpack(json.loads(data), remux=False),
                        Shield('/home/server/platform-tools/adb', '192.168.1.10:5555'),
                        RunState(DEFAULT_STATE), args.index)
    except (Busy, OSError, ValueError, RecursionError, subprocess.SubprocessError):
        print('{"phase":"attach-unverified"}')
        return 1
    print(json.dumps(result))
    return 0 if result['phase'] in ('stopped', 'ended') else 1


if __name__ == '__main__':
    sys.exit(main())
