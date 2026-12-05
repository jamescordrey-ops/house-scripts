"""Conservative Android session evidence for Shield v2 playlist cueing."""
from dataclasses import dataclass
from enum import Enum, auto
import re


@dataclass(frozen=True)
class Evidence:
    item: str
    state: int
    position_ms: int
    updated_ms: int


class Step(Enum):
    HOLD = auto()
    ADVANCE = auto()


_SESSION = re.compile(r'^ {4}\S.*\(userId=\d+\)\s*$', re.MULTILINE)
_STATE = re.compile(r'state=PlaybackState \{state=(\d+), position=(-?\d+),[^\n]*?updated=(\d+)')
_TITLE = re.compile(r'^\s+metadata:.*?description=(.*), [^,\n]+, [^,\n]+\s*$', re.MULTILINE)


def read_session(dump: str, package: str) -> Evidence | None:
    """Read an unambiguous session for the selected package only."""
    matches = []
    for block in _SESSION.split(dump)[1:]:
        if not re.search(rf'^\s+package={re.escape(package)}\s*$', block, re.MULTILINE):
            continue
        state, title = _STATE.search(block), _TITLE.search(block)
        if state and title and title[1] != 'null':
            matches.append(Evidence(title[1], *(int(n) for n in state.groups())))
    return matches[0] if len(matches) == 1 else None


@dataclass
class Cue:
    item: str
    duration_ms: int | None
    last_playing: Evidence | None = None
    announced_end: bool = False

    def _near_end(self, position_ms: int) -> bool:
        if self.duration_ms is None or self.duration_ms <= 0:
            return False
        tolerance = min(6000, self.duration_ms // 20)
        return self.duration_ms - tolerance <= position_ms <= self.duration_ms + tolerance

    def observe(self, sample: Evidence | None) -> Step:
        if sample is None or sample.item != self.item or self.announced_end:
            return Step.HOLD
        if sample.state == 3:
            if self.last_playing is None or sample.updated_ms > self.last_playing.updated_ms:
                self.last_playing = sample
            return Step.HOLD
        prior = self.last_playing
        if (sample.state == 1 and prior and sample.updated_ms > prior.updated_ms
                and self._near_end(prior.position_ms) and self._near_end(sample.position_ms)):
            self.announced_end = True
            return Step.ADVANCE
        return Step.HOLD
