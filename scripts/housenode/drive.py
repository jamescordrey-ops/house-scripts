#!/usr/bin/env python3
"""House node drive runner (PC only).

Executes a batched GUI job locally on the PC: pointer/keyboard steps,
waits, screen-change checks, and template-anchored clicks, with a
calibrated pointer gain and stop-on-mismatch throughout. Called by
housenode's POST /drive with a job file path as argv[1]; prints one
JSON result line to stdout.

Job spec: {"steps": [step, ...], "timeout_s": 120}
Steps:
  {"do": "calibrate"}                     measure pointer gain
  {"do": "slam"}                          pointer to (0,0), position known
  {"do": "move_rel", "dx": n, "dy": n}    raw relative move
  {"do": "move_to", "x": n, "y": n}       verified absolute or relative move
  {"do": "move_abs", "x": n, "y": n}      verified absolute move
  {"do": "glide_to", "x": n, "y": n,
   "step": 26}                            smooth unverified approach
  {"do": "click", "button": "left"}       ydotool click (0xC0/1/2)
  {"do": "double_click"}
  {"do": "key", "keys": "28:1 28:0"}      ydotool key tokens
  {"do": "type", "text": "..."}           ydotool type
  {"do": "wait", "ms": n}
  {"do": "wait_change", "timeout_ms": n, "soft": false}
  {"do": "mark"}                          remember the current frame
  {"do": "expect_region", "x": n, "y": n, "w": n, "h": n,
   "min": 0.006, "timeout_ms": 0}         fail unless the region
                                          changed since the mark
                                          (poll if timeout_ms > 0)
  {"do": "expect_image", "template": name, "threshold": 0.87,
   "soft": false}
  {"do": "click_image", "template": name, "threshold": 0.87}
  {"do": "note", "text": "..."}
A failed step stops the job (unless soft) and reports which step and
why. Templates live in <state>/templates/<name>.png and are cropped
from live frames by the calling agent.
"""
import json
import math
import socket
from capture_hold import writer
import subprocess
import sys
import time
from pathlib import Path

import numpy as np
from PIL import Image
from housenode import ensure_state_dir, state_home

STATE = state_home()
LIVE_FRAME = STATE / "frame-live.jpg"
TEMPLATES = STATE / "templates"
POINTER_FILE = STATE / "pointer.json"
ABS_SOCKET = STATE / "abs.sock"
CLICK_CODES = {"left": "0xC0", "right": "0xC1", "middle": "0xC2"}


def ydotool(*args):
    subprocess.run(["ydotool", *args], check=True,
                   capture_output=True, timeout=15)


def load_frame() -> Image.Image:
    ensure_state_dir(STATE)
    with writer() as allowed:
        if not allowed:
            raise ValueError("desktop capture hold is on")
        return _load_frame_allowed()


def _load_frame_allowed() -> Image.Image:
    if LIVE_FRAME.exists():
        return Image.open(LIVE_FRAME).convert("L")
    out = STATE / "drive-fallback.png"
    subprocess.run(["spectacle", "-b", "-n", "-p", "-o", str(out)],
                   check=True, capture_output=True, timeout=30)
    return Image.open(out).convert("L")


def frame_array() -> np.ndarray:
    return np.asarray(load_frame(), dtype=np.float32)


def _ncc_at_scale(img, tpl, scale):
    """Best normalized cross-correlation of tpl in img at a resize
    scale. Returns (score, cx, cy) with the center in ORIGINAL image
    coordinates (approximate at coarse scales)."""
    if scale != 1.0:
        img_s = np.asarray(
            Image.fromarray(img.astype(np.uint8)).resize(
                (max(1, int(img.shape[1] * scale)),
                 max(1, int(img.shape[0] * scale))),
                Image.BILINEAR), dtype=np.float32)
        tpl_s = np.asarray(
            Image.fromarray(tpl.astype(np.uint8)).resize(
                (max(2, int(tpl.shape[1] * scale)),
                 max(2, int(tpl.shape[0] * scale))),
                Image.BILINEAR), dtype=np.float32)
    else:
        img_s, tpl_s = img, tpl
    ih, iw = img_s.shape
    th, tw = tpl_s.shape
    if th >= ih or tw >= iw:
        return 0.0, -1, -1
    tpl_c = tpl_s - tpl_s.mean()
    tpl_norm = float(np.sqrt((tpl_c ** 2).sum()))
    if tpl_norm == 0:
        return 0.0, -1, -1
    # cross-correlation via FFT
    shape = (ih + th, iw + tw)
    f_img = np.fft.rfft2(img_s, shape)
    f_tpl = np.fft.rfft2(tpl_c[::-1, ::-1], shape)
    cross = np.fft.irfft2(f_img * f_tpl, shape)[th - 1:ih, tw - 1:iw]
    # local sums via integral image (float64 BEFORE the cumsums:
    # float32 prefix sums lose thousands on a full frame and the
    # near-flat patches then get wildly wrong variances)
    img64 = img_s.astype(np.float64)
    integ = np.zeros((ih + 1, iw + 1), dtype=np.float64)
    integ[1:, 1:] = np.cumsum(np.cumsum(img64, axis=0), axis=1)
    integ2 = np.zeros((ih + 1, iw + 1), dtype=np.float64)
    integ2[1:, 1:] = np.cumsum(np.cumsum(img64 ** 2, axis=0), axis=1)

    def box(integral, y, x, h, w):
        return (integral[y + h, x + w] - integral[y, x + w]
                - integral[y + h, x] + integral[y, x])

    oh, ow = ih - th + 1, iw - tw + 1
    ys, xs = np.mgrid[0:oh, 0:ow]
    s1 = box(integ, ys, xs, th, tw)
    s2 = box(integ2, ys, xs, th, tw)
    n = th * tw
    var = np.maximum(s2 - s1 ** 2 / n, 0.0)
    denom = np.sqrt(var) * tpl_norm
    with np.errstate(divide="ignore", invalid="ignore"):
        score = np.where(denom > 0, cross[:oh, :ow] / denom, 0.0)
    idx = int(np.argmax(score))
    y, x = divmod(idx, score.shape[1])
    return (float(score[y, x]),
            (x + tw / 2) / scale, (y + th / 2) / scale)


def match(frame, tpl, coarse=0.35):
    """Coarse-to-fine template match. Returns (score, cx, cy) in
    full-resolution frame coordinates. Small templates skip the
    coarse stage (they vanish when downscaled)."""
    if min(tpl.shape) < 60:
        return _ncc_at_scale(frame, tpl, 1.0)
    score, cx, cy = _ncc_at_scale(frame, tpl, coarse)
    if cx < 0:
        return score, cx, cy
    r = 40
    x0 = max(0, int(cx - r))
    y0 = max(0, int(cy - r))
    x1 = min(frame.shape[1], int(cx + r))
    y1 = min(frame.shape[0], int(cy + r))
    crop = frame[y0:y1, x0:x1]
    if crop.shape[0] > tpl.shape[0] and crop.shape[1] > tpl.shape[1]:
        s2, cx2, cy2 = _ncc_at_scale(crop, tpl, 1.0)
        if s2 > 0:
            return s2, cx2 + x0, cy2 + y0
    return score, cx, cy


def edges(a: np.ndarray) -> np.ndarray:
    gx = np.gradient(a, axis=1)
    gy = np.gradient(a, axis=0)
    return np.hypot(gx, gy).astype(np.float32)


def frame_sig():
    try:
        st = LIVE_FRAME.stat()
        return (st.st_mtime_ns, st.st_size)
    except OSError:
        return None


def wait_frame_change(prev_sig, timeout_s):
    """Wait until the live capture writes a new frame AND the frame
    stream settles (two identical signatures 90 ms apart), so a
    following read shows the pointer at rest, not mid-flight."""
    if prev_sig is None:
        time.sleep(0.25)
        return
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if frame_sig() != prev_sig:
            s1 = frame_sig()
            time.sleep(0.09)
            if frame_sig() == s1:
                return
            prev_sig = s1
        time.sleep(0.03)
    time.sleep(0.05)


def changed_centroid(before, after, exclude=()):
    """Centroid of the DENSEST cluster of changed pixels between two
    frames, skipping exclusion boxes (x0, y0, x1, y1). Used to locate
    the cursor after a move: distant noise (a clock tick, a tray
    animation) forms its own sparse cluster and is ignored. Returns
    (cx, cy, count) or None."""
    diff = np.abs(after - before) > 25
    for (x0, y0, x1, y1) in exclude:
        diff[max(0, y0):y1, max(0, x0):x1] = False
    count = int(diff.sum())
    if count < 40 or count > 60000:
        return None
    cell = 40
    gh = (diff.shape[0] + cell - 1) // cell
    gw = (diff.shape[1] + cell - 1) // cell
    grid = np.zeros((gh, gw), dtype=np.int32)
    ys, xs = np.nonzero(diff)
    np.add.at(grid, (ys // cell, xs // cell), 1)
    gy, gx = np.unravel_index(int(np.argmax(grid)), grid.shape)
    keep = ((np.abs(ys // cell - gy) <= 1)
            & (np.abs(xs // cell - gx) <= 1))
    if int(keep.sum()) < 30:
        return None
    return (float(xs[keep].mean()), float(ys[keep].mean()),
            int(keep.sum()))


def load_template(name):
    path = TEMPLATES / f"{name}.png"
    if not path.exists():
        raise ValueError(f"template not found: {name}")
    return np.asarray(Image.open(path).convert("L"), dtype=np.float32)


class AbsClient:
    """Connect on first use; a failed connection stays down for this job."""
    def __init__(self):
        self.sock = None
        self.failed = False

    def request(self, command, expected):
        if self.failed:
            return False
        try:
            if self.sock is None:
                self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                self.sock.settimeout(0.3)
                self.sock.connect(str(ABS_SOCKET))
            self.sock.sendall((command + "\n").encode("ascii"))
            reply = b""
            while not reply.endswith(b"\n") and len(reply) < 64:
                part = self.sock.recv(64)
                if not part:
                    break
                reply += part
            if reply != (expected + "\n").encode("ascii"):
                raise ValueError("unexpected absolute pointer response")
            return True
        except (OSError, ValueError):
            self.failed = True
            if self.sock is not None:
                try:
                    self.sock.close()
                except OSError:
                    pass
                self.sock = None
            return False

    @property
    def available(self):
        return not self.failed and (self.sock is not None
                                   or self.request("PING", "PONG"))

    def move(self, x, y):
        return self.request(f"MOVE {x} {y}", "OK")


class Drive:
    def __init__(self):
        ensure_state_dir(STATE)
        self.gain = None
        self.saved_gain_loaded = False
        self.pos = None
        self.abs = AbsClient()
        self.abs_off = [5.0, 12.0]
        if POINTER_FILE.exists():
            try:
                saved = json.loads(POINTER_FILE.read_text())
                if "gx" in saved and "gy" in saved:
                    self.gain = (saved["gx"], saved["gy"])
                    self.saved_gain_loaded = True
                offset = saved.get("abs_off", self.abs_off)
                if (len(offset) == 2
                        and all(math.isfinite(float(v)) for v in offset)):
                    self.abs_off = [float(v) for v in offset]
            except (OSError, ValueError, KeyError, TypeError):
                pass
        self.log = []

    def save_pointer(self):
        ensure_state_dir(STATE)
        try:
            saved = json.loads(POINTER_FILE.read_text())
        except (OSError, ValueError):
            saved = {}
        if self.gain is not None:
            saved.update(gx=self.gain[0], gy=self.gain[1])
        saved.update(abs_off=self.abs_off, ts=time.time())
        POINTER_FILE.write_text(json.dumps(saved))

    # -- pointer primitives -------------------------------------------------
    def move_rel(self, dx, dy):
        ydotool("mousemove", "-x", str(int(round(dx))),
                "-y", str(int(round(dy))))
        if self.pos is not None and self.gain is not None:
            self.pos = (self.pos[0] + dx * self.gain[0],
                        self.pos[1] + dy * self.gain[1])

    def find_cursor(self, frame, near=None):
        try:
            tpl = load_template("cursor")
        except ValueError:
            return None
        tpl_e = edges(tpl)
        if near is not None:
            r = 90
            x0 = max(0, int(near[0] - r))
            y0 = max(0, int(near[1] - r))
            x1 = min(frame.shape[1], int(near[0] + r))
            y1 = min(frame.shape[0], int(near[1] + r))
            area = frame[y0:y1, x0:x1]
            if area.shape[0] <= tpl.shape[0] or area.shape[1] <= tpl.shape[1]:
                return None
            score, cx, cy = _ncc_at_scale(edges(area), tpl_e, 1.0)
            if score >= 0.45:
                return (cx + x0, cy + y0, score)
            return None
        score, cx, cy = _ncc_at_scale(edges(frame), tpl_e, 1.0)
        if score >= 0.45:
            return (cx, cy, score)
        return None

    def measure_move(self, dx, dy, min_y=0, old=None):
        """Issue one move from `old` (defaults to the tracked
        position) and locate the cursor in the frame difference.
        Returns the new centroid or None."""
        if old is None:
            old = self.pos
        sig = frame_sig()
        before = frame_array()
        self.move_rel_raw(dx, dy)
        wait_frame_change(sig, 1.2)
        after = frame_array()
        exclude = [(0, 0, after.shape[1], min_y)] if min_y else []
        if old is not None:
            exclude.append((int(old[0]) - 55, int(old[1]) - 55,
                            int(old[0]) + 55, int(old[1]) + 55))
        return changed_centroid(before, after, exclude=exclude)

    def calibrate(self):
        # Known start: slam the pointer into the top-left corner. A
        # short test move lands it below the desktop icon row; locate
        # it in the frame difference (the only moving thing on a still
        # desktop) and derive the gain. Pointer acceleration makes the
        # gain distance-dependent, so this is a ballpark; move_to
        # iterates with its own measurements to absorb the variance.
        for attempt in range(1, 4):
            self.move_rel_raw(-5000, -5000)
            self.pos = (0.0, 0.0)
            time.sleep(0.2 if attempt == 1 else 0.4)
            try:
                issued = [0, 0]
                for hop in ((130, 98), (130, 98)):
                    found = self.measure_move(hop[0], hop[1], min_y=140,
                                              old=self.pos)
                    if found is None:
                        raise ValueError("cursor not isolated in frame difference")
                    self.pos = (found[0], found[1])
                    issued[0] += hop[0]
                    issued[1] += hop[1]
                gx = found[0] / issued[0]
                gy = found[1] / issued[1]
                if not (0.4 < gx < 5 and 0.4 < gy < 5):
                    raise ValueError(
                        f"implausible gain {gx:.2f},{gy:.2f} "
                        f"(cursor centroid at {int(found[0])},{int(found[1])})")
                expected = (issued[0] * 1.27, issued[1] * 1.32)
                if any(abs(found[i] - expected[i]) > 150 for i in (0, 1)):
                    raise ValueError(
                        f"cursor centroid at {int(found[0])},{int(found[1])} "
                        f"more than 150 px from expected landing "
                        f"{expected[0]:.1f},{expected[1]:.1f}")
            except ValueError:
                if attempt == 3:
                    raise
                continue
            self.gain = (gx, gy)
            self.pos = (found[0], found[1])
            self.save_pointer()
            return (f"gain {gx:.3f},{gy:.3f}; pointer centroid at "
                    f"{int(found[0])},{int(found[1])} (attempt {attempt})")

    def move_rel_raw(self, dx, dy):
        ydotool("mousemove", "-x", str(int(round(dx))),
                "-y", str(int(round(dy))))

    def move_abs(self, x, y):
        """Try frame-diff verification, accepting noise; None means transport is down."""
        self.abs_off = [5.0, 12.0]
        target = (x, y)
        old = self.pos
        def settle(cap):
            # Let delayed UI changes settle before either move's baseline.
            # On timeout, still try the existing frame-diff measurement.
            deadline = time.monotonic() + cap
            previous_sig = frame_sig()
            previous = frame_array()
            h, w = previous.shape
            sx0, sx1 = max(0, int(x) - 100), min(w, int(x) + 100)
            sy0, sy1 = max(0, int(y) - 100), min(h, int(y) + 100)
            previous = previous[sy0:sy1, sx0:sx1]
            settled = 0
            while settled < 2:
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    break
                time.sleep(min(0.12, remaining))
                current_sig = frame_sig()
                if current_sig is not None and current_sig == previous_sig:
                    continue
                current = frame_array()[sy0:sy1, sx0:sx1]
                previous_sig = current_sig
                diff = float(np.abs(current - previous).mean()) / 255.0
                settled = settled + 1 if diff < 0.004 else 0
                previous = current

        for attempt in range(2):
            settle(1.2 if attempt == 0 else 0.6)
            if attempt == 1:
                # Measure a fixed return leg, never steer from a centroid
                # that may describe a popup highlight instead of the cursor.
                old = (x + 24, y)
                sig = frame_sig()
                if not self.abs.move(*old):
                    self.pos = None
                    return None
                time.sleep(0.2)
                wait_frame_change(sig, 0.6)
            before = frame_array()
            sig = frame_sig()
            if not self.abs.move(*target):
                self.pos = None
                return None
            # Allow queued capture frames to pass the event before settling.
            time.sleep(0.2)
            wait_frame_change(sig, 0.6)
            after = frame_array()
            distance = (math.dist(old, target) if old is not None
                        else float("inf"))
            exclude = []
            if old is not None:
                # Leave the arrival sprite visible on shorter moves too.
                radius = min(55, max(1, int(distance / 3)))
                ox, oy = (old[i] + self.abs_off[i] for i in (0, 1))
                exclude.append((int(ox) - radius, int(oy) - radius,
                                int(ox) + radius, int(oy) + radius))
            # Restrict verification to changes near the commanded arrival.
            # Exclude the disappearing cursor at the old position.
            h, w = after.shape
            cx, cy = target
            x0, x1 = max(0, int(cx) - 100), min(w, int(cx) + 100)
            y0, y1 = max(0, int(cy) - 100), min(h, int(cy) + 100)
            exclude.extend([(0, 0, w, y0), (0, y1, w, h),
                            (0, 0, x0, h), (x1, 0, w, h)])
            got = changed_centroid(before, after, exclude=exclude)
            if got is None:
                continue
            corrected = (got[0] - self.abs_off[0],
                         got[1] - self.abs_off[1])
            residual = (x - corrected[0], y - corrected[1])
            self.save_pointer()
            if all(abs(v) <= 8 for v in residual):
                self.pos = target
                if attempt == 1:
                    return f"at {x:g},{y:g} (verified (probe))"
                return f"at {x:g},{y:g} (verified)"
        self.pos = target
        return f"at {x:g},{y:g} (accepted; screen noise)"

    def move_to(self, x, y):
        if self.abs.available:
            note = self.move_abs(x, y)
            if note is not None:
                return note
        if self.gain is None:
            raise ValueError("no gain: run calibrate first")
        if self.pos is None:
            # Fresh job: position is unknown, so slam to the corner
            # first (same as the slam step) instead of failing. This
            # makes single-step move_to jobs work; before this fix
            # they silently failed in callers that ignored the
            # result (found 2026-11-09 via login_pick hover scans).
            self.move_rel_raw(-5000, -5000)
            self.pos = (0.0, 0.0)
            time.sleep(0.15)
        # Hop-limited iteration: pointer acceleration makes any
        # single big jump land unpredictably, so move in hops of at
        # most ~130 issued units, measuring after each hop.
        verified = False
        for _ in range(24):
            rx = x - self.pos[0]
            ry = y - self.pos[1]
            if abs(rx) <= 6 and abs(ry) <= 6:
                verified = True
                break
            dx = max(-130.0, min(130.0, rx / self.gain[0]))
            dy = max(-130.0, min(130.0, ry / self.gain[1]))
            old = self.pos
            found = self.measure_move(dx, dy, old=old)
            if found is not None:
                self.pos = (found[0], found[1])
            else:
                self.pos = (old[0] + dx * self.gain[0],
                            old[1] + dy * self.gain[1])
        # Phase 0 (2026-11-09): an unverified move FAILS the step.
        # Before this, a long move could stop short (the old 8-hop
        # cap reached only ~1,320 px) and the step still reported
        # ok, so the next step clicked wherever the pointer was.
        if not verified:
            raise ValueError(
                f"move_to {int(x)},{int(y)} unverified; pointer at "
                f"{int(self.pos[0])},{int(self.pos[1])}")
        return f"at {int(self.pos[0])},{int(self.pos[1])} (verified)"

    def glide_to(self, x, y, step=26):
        if not math.isfinite(step) or step <= 0:
            raise ValueError("glide step must be positive and finite")
        if self.pos is None:
            if not self.abs.available or self.move_abs(0, 0) is None:
                self.move_rel_raw(-5000, -5000)
                self.pos = (0.0, 0.0)
                time.sleep(0.15)
        start = self.pos
        count = max(1, math.ceil(math.dist(start, (x, y)) / step))
        for i in range(1, count + 1):
            point = (start[0] + (x - start[0]) * i / count,
                     start[1] + (y - start[1]) * i / count)
            if not (self.abs.available and self.abs.move(*point)):
                if self.gain is None:
                    raise ValueError("no gain: run calibrate first")
                self.move_rel_raw((point[0] - self.pos[0]) / self.gain[0],
                                  (point[1] - self.pos[1]) / self.gain[1])
            self.pos = point
            if i < count:
                time.sleep(0.012)
        self.pos = (x, y)
        return f"glided to {x:g},{y:g} ({count} points)"

    # -- steps ---------------------------------------------------------------
    def step(self, spec):
        kind = spec.get("do")
        if kind == "note":
            return str(spec.get("text", ""))
        if kind == "wait":
            time.sleep(spec.get("ms", 0) / 1000.0)
            return f"waited {spec.get('ms', 0)}ms"
        if kind == "calibrate":
            if self.abs.available and self.saved_gain_loaded:
                return "calibrate skipped (abs active; saved gain kept)"
            return self.calibrate()
        if kind == "slam":
            self.move_rel_raw(-5000, -5000)
            self.pos = (0.0, 0.0)
            return "pointer at 0,0"
        if kind == "move_rel":
            self.move_rel(spec.get("dx", 0), spec.get("dy", 0))
            return "moved"
        if kind == "move_to":
            return self.move_to(float(spec["x"]), float(spec["y"]))
        if kind == "move_abs":
            note = self.move_abs(float(spec["x"]), float(spec["y"]))
            if note is None:
                raise ValueError("absolute pointer unavailable")
            return note
        if kind == "glide_to":
            return self.glide_to(float(spec["x"]), float(spec["y"]),
                                 float(spec.get("step", 26)))
        if kind == "click":
            ydotool("click",
                    CLICK_CODES.get(spec.get("button", "left"), "0xC0"))
            return "clicked"
        if kind == "double_click":
            ydotool("click", "0xC0")
            time.sleep(0.12)
            ydotool("click", "0xC0")
            return "double clicked"
        if kind == "key":
            tokens = str(spec["keys"]).split()
            ydotool("key", *tokens)
            return "key sent"
        if kind == "type":
            ydotool("type", "--", str(spec["text"]))
            return f"typed {len(str(spec['text']))} chars"
        if kind == "mark":
            self.marked = frame_array()
            return "frame marked"
        if kind == "expect_region":
            return self.expect_region(spec)
        if kind == "wait_change":
            return self.wait_change(spec)
        if kind == "expect_image":
            score, cx, cy = self.find_image(spec)
            if score < float(spec.get("threshold", 0.87)):
                raise ValueError(
                    f"template {spec['template']} score {score:.2f} "
                    f"below threshold")
            return f"found at {int(cx)},{int(cy)} score {score:.2f}"
        if kind == "click_image":
            score, cx, cy = self.find_image(spec)
            if score < float(spec.get("threshold", 0.87)):
                raise ValueError(
                    f"template {spec['template']} score {score:.2f} "
                    f"below threshold")
            if self.gain is None or self.pos is None:
                self.calibrate()
            note = self.move_to(cx, cy)
            ydotool("click", "0xC0")
            self.pos = (cx, cy)
            return f"clicked {spec['template']} at {int(cx)},{int(cy)} ({note})"
        raise ValueError(f"unknown step: {kind}")

    def expect_region(self, spec):
        marked = getattr(self, "marked", None)
        if marked is None:
            raise ValueError("expect_region without a prior mark")
        x, y = int(spec["x"]), int(spec["y"])
        w, h = int(spec["w"]), int(spec["h"])
        a = marked[y:y + h, x:x + w]
        need = float(spec.get("min", 0.006))
        timeout = spec.get("timeout_ms", 0) / 1000.0
        deadline = time.monotonic() + timeout
        while True:
            cur = frame_array()
            b = cur[y:y + h, x:x + w]
            if a.shape != b.shape or a.size == 0:
                raise ValueError("expect_region out of frame")
            diff = float(np.abs(a - b).mean()) / 255.0
            if not diff < need:
                return f"region changed (diff {diff:.4f})"
            remaining = deadline - time.monotonic()
            if timeout <= 0 or remaining <= 0:
                raise ValueError(
                    f"region barely changed (diff {diff:.4f} < {need})")
            time.sleep(min(0.12, remaining))

    def find_image(self, spec):
        tpl = load_template(spec["template"])
        return match(frame_array(), tpl)

    def wait_change(self, spec):
        timeout = spec.get("timeout_ms", 5000) / 1000.0
        base = np.asarray(
            Image.fromarray(frame_array().astype(np.uint8)).resize(
                (384, 216)), dtype=np.float32)
        deadline = time.time() + timeout
        while time.time() < deadline:
            time.sleep(0.08)
            cur = np.asarray(
                Image.fromarray(frame_array().astype(np.uint8)).resize(
                    (384, 216)), dtype=np.float32)
            diff = float(np.abs(cur - base).mean()) / 255.0
            if diff > 0.004:
                return f"screen changed (diff {diff:.3f})"
        if spec.get("soft"):
            return "no change seen (soft)"
        raise ValueError(f"no screen change within {int(timeout * 1000)}ms")


def main():
    spec = json.loads(Path(sys.argv[1]).read_text())
    steps = spec.get("steps", [])
    if len(steps) > 200:
        print(json.dumps({"ok": False, "abs": False,
                          "error": "too many steps"}))
        return
    drive = Drive()
    started = time.time()
    result = {"ok": True, "steps": [], "failed_step": None}
    for i, step_spec in enumerate(steps):
        t0 = time.time()
        entry = {"i": i, "do": step_spec.get("do")}
        try:
            entry["note"] = drive.step(step_spec)
            entry["ok"] = True
        except Exception as exc:  # keep the report, stop the job
            entry["ok"] = False
            entry["note"] = f"{type(exc).__name__}: {exc}"[:300]
            result["ok"] = False
            result["failed_step"] = i
        entry["ms"] = int((time.time() - t0) * 1000)
        result["steps"].append(entry)
        if not entry["ok"] and not step_spec.get("soft"):
            break
    result["ms_total"] = int((time.time() - started) * 1000)
    result["gain"] = list(drive.gain) if drive.gain else None
    result["abs"] = drive.abs.available
    result["pointer"] = ([int(drive.pos[0]), int(drive.pos[1])]
                         if drive.pos else None)
    print(json.dumps(result))


if __name__ == "__main__":
    main()
