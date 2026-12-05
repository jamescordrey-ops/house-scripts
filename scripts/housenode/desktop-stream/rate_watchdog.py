"""Peer-local rate recovery policy. No GStreamer or wall-clock dependencies."""


class RateWatchdog:
    def __init__(self, low_fps=10.0, collapse_s=30.0, recovery_s=15.0,
                 replay_wait_limit_ticks=3):
        self.low_fps = low_fps
        self.collapse_s = collapse_s
        self.recovery_s = recovery_s
        self.replay_wait_limit_ticks = replay_wait_limit_ticks
        self.low_since = None
        self.keyframe_at = None
        self.replay_wait_ticks = None
        self.last_action = None
        self.generation = 0

    def reset(self):
        # Invalidate every completion captured before this cancellation.
        self.generation += 1
        self.low_since = None
        self.keyframe_at = None
        self.replay_wait_ticks = None

    def sample(self, now, *, connected, probes_ready, shared_healthy,
               input_fps, enc_fps, pay_fps):
        # Once replay is requested, missing branch input must not cancel its
        # deadline. No later encoded sample is one reason replay can fail.
        if not (connected and probes_ready and shared_healthy
                and (input_fps >= 25 or self.replay_wait_ticks is not None)):
            self.reset()
            return None
        # Recovery at either stage must not hide a collapse at the other.
        if min(enc_fps, pay_fps) >= self.low_fps:
            self.reset()
            return None
        if self.keyframe_at is not None:
            if now - self.keyframe_at >= self.recovery_s:
                self.reset()
                self.last_action = "rebuild"
                return "rebuild"
            return None
        if self.replay_wait_ticks is not None:
            self.replay_wait_ticks += 1
            if self.replay_wait_ticks >= self.replay_wait_limit_ticks:
                self.reset()
                self.last_action = "rebuild"
                return "rebuild"
            return "keyframe"
        if self.low_since is None:
            self.low_since = now
        if now - self.low_since >= self.collapse_s:
            # Count subsequent eligible watchdog ticks, never push attempts.
            self.replay_wait_ticks = 0
            self.last_action = "keyframe"
            return "keyframe"
        return None

    def keyframe_sent(self, now, generation):
        # Start the recovery window only after an IDR was actually pushed.
        # The caller serializes this check and update with sample/reset.
        if generation != self.generation or self.replay_wait_ticks is None:
            return False
        self.keyframe_at = now
        self.replay_wait_ticks = None
        return True
