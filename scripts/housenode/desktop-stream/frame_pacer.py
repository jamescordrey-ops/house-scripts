"""Admit at most one raw frame per wall-clock 1/fps slot."""


class FramePacer:
    def __init__(self, fps):
        self.fps = fps
        self.origin_ns = None
        self.last_slot = -1
        self.early_ticks = 0
        self.missed_slots = 0

    def admit(self, now_ns):
        if self.origin_ns is None:
            self.origin_ns = now_ns
        slot = (now_ns - self.origin_ns) * self.fps // 1_000_000_000
        slots_elapsed = slot - self.last_slot
        if slots_elapsed <= 0:
            self.early_ticks += 1
            return False
        self.missed_slots += slots_elapsed - 1
        self.last_slot = slot
        return True
