"""One-shot live cue test, attaching to the paused Archer episode without refiring it."""
import json
from pathlib import Path
import time

from cue import Cue, Step
from playback import Shield, RunState, own, unpack


def main():
    target = 'Archer.S01E08.The.Rock.1080p.Blu-ray.DTS.x264-CtrlHD'
    path = Path('handoff-input.json')
    data = json.loads(path.read_text())
    path.unlink()
    successor, = unpack(data, remux=False)
    shield = Shield('/home/server/platform-tools/adb', '192.168.1.10:5555')
    state = RunState(Path('state'))
    with own(state.root):
        shield.guard_legacy()
        current = shield.snapshot('jp')
        if not current or current.item != target or current.state not in (2, 3):
            print('Current item did not match; nothing started.', flush=True)
            return 1
        cue = Cue(target, data['duration_ms'])
        deadline = time.monotonic() + 240
        print(f'Armed at state={current.state} position={current.position_ms}', flush=True)
        last = None
        while time.monotonic() < deadline:
            sample = shield.snapshot('jp')
            if sample != last:
                print(f'Current sample: {sample}', flush=True)
                last = sample
            if sample and sample.item != target:
                print('Current item changed; nothing started.', flush=True)
                return 1
            if cue.observe(sample) == Step.ADVANCE:
                print('Natural end detected; sending one next intent.', flush=True)
                if shield.load(successor, 'jp'):
                    after = shield.loaded_sample
                    print(f'Next session: {after}', flush=True)
                    return 0 if 'S01E09' in after.item.upper() else 2
                print('Next load did not verify.', flush=True)
                return 2
            time.sleep(0.2)
        print('Timed out without a qualifying end; nothing started.', flush=True)
        return 3


if __name__ == '__main__':
    raise SystemExit(main())
