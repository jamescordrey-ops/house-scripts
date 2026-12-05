#!/usr/bin/env python3
"""Desktop stream server, GST engine (bake-off build).

End-to-end GStreamer media plane, replacing the aiortc + PyAV path of
~/desktop-stream/streamer.py:

  ScreenCast portal session (own restore token in this dir, seeded once
  from the house token) -> per-peer pipeline:
  pipewiresrc -> BGRA (newest-only, paced 30/s) [PROD-VIDEO; was videorate -> videoconvert NV12]
  -> nvh264enc (p1, ultra-low-latency tune, zerolatency, CBR)
  -> h264parse -> rtph264pay -> webrtcbin

Python only does signaling (aiohttp: GET /, GET /state, POST /offer,
GET /input-ws), exactly the HTTP contract the viewer page already
speaks, so the page needs no changes. Input events arrive ONLY over
/input-ws (round 4: the page no longer creates a WebRTC datachannel;
the SCTP association behind it errored for every phone session, and
a channel that reports open while carrying nothing silently starved
input). The server-side datachannel handler is kept for any legacy
client but is unused by the shipped page. Input events go to the
same InputInjector design as the aiortc build: relative deltas
summed on a worker thread and flushed to the house node's
abs_pointerd socket; buttons via the housenode /input endpoint.
No verified drive jobs on the streamed-input path.
"""
import asyncio
import json
import re
import os
import socket
import collections
from concurrent.futures import Future
from contextlib import ExitStack, contextmanager
import gc
from importlib import import_module
import sys
import threading
import time
import urllib.request
from pathlib import Path

from rate_watchdog import RateWatchdog
from frame_pacer import FramePacer
from sender_rates import RateConflict, SenderRates, answer_30, answer_60, offer_options, peer_reference, read_sps, select_60

from aiohttp import web

import gi

gi.require_version("Gio", "2.0")
gi.require_version("Gst", "1.0")
gi.require_version("GstWebRTC", "1.0")
gi.require_version("GstSdp", "1.0")
from gi.repository import Gio, GLib, Gst, GstWebRTC, GstSdp

HOST = os.environ.get("DS_GST_HOST", "0.0.0.0")
PORT = int(os.environ.get("DS_GST_PORT", "8912"))
HERE = Path(__file__).resolve().parent
PAGE_FILE = HERE / "page.html"
TOKEN_FILE = HERE / "restore-token"
HOUSE_TOKEN_FILE = Path.home() / ".config/housenode/portal-restore-token"
STATE_FILE = HERE / "stream-state.json"
DRIVE_URL = "http://127.0.0.1:8910/drive"
ABS_SOCK = Path.home() / ".local/share/housenode/abs.sock"


def _load_capture_hold():
    try:
        return import_module("capture_hold")
    except ModuleNotFoundError as exc:
        if exc.name != "capture_hold":
            raise

    for directory in (HERE.parent, Path.home() / ".local/lib/housenode"):
        if (directory / "capture_hold.py").is_file():
            sys.path.insert(0, str(directory))
            try:
                return import_module("capture_hold")
            finally:
                sys.path.pop(0)
    return None


try:
    capture_hold = _load_capture_hold()
except Exception:
    capture_hold = None


@contextmanager
def _capture_writer():
    """Hold the shared lock through frame acceptance or encoder input."""
    with ExitStack() as stack:
        allowed = False
        if capture_hold is not None:
            try:
                allowed = stack.enter_context(capture_hold.writer()) is True
            except Exception:
                # A failed lock or state read cannot authorize a frame.
                pass
        yield allowed


FPS = 30
BITRATE = 8000  # kbit/sec (nvh264enc bitrate units). Round 14: raised 4000 -> 8000 for sharpness (James, 2026-11-10: "could be sharper and nicer"). The 4000 note it replaces was measured on the OLD lossy chain; round 13's mtu=1200 changed the loss picture (b13 phone test: every loss retransmit-recovered, pli0 fd0), so 8000 gets a fresh trial. TRIPWIRE: if the phone's pr2 L/N/X growth balloons vs the b13 baseline (L704 at ~35s), step back to 4000.
BUILD = "b26-r2-native"  # production build tag; the page reports it, /state echoes it
PEER_CONNECT_DEADLINE_S = 30  # LEAKFIX: see Peer._connect_watchdog


def _ts():
    """Wall-clock prefix for round-4 instrumentation lines."""
    return time.strftime("%H:%M:%S")


# Round-4 input instrumentation: every input transport event is
# counted and (sparsely) logged, so a phone session is diagnosable
# from stream.log alone. Before this, the log held ZERO input lines
# while every peer logged an SCTP error, and nobody could tell
# which transport a session used or whether input arrived at all.
INPUT_STATS = {
    "ws_sessions": 0,      # total /input-ws connections accepted
    "ws_active": 0,        # currently connected
    "ws_msgs": 0,          # total ws input messages pushed
    "ws_bad": 0,           # unparseable ws messages
    "dc_msgs": 0,          # total datachannel messages (legacy path)
    "last_input_at": 0.0,  # monotonic time of the last input push
    "by_type": {},         # event "t" -> count, both transports
}
INPUT_LOCK = threading.Lock()


def _input_count(transport, ev):
    with INPUT_LOCK:
        if transport == "ws":
            INPUT_STATS["ws_msgs"] += 1
        else:
            INPUT_STATS["dc_msgs"] += 1
        INPUT_STATS["last_input_at"] = time.monotonic()
        t = ev.get("t") if isinstance(ev, dict) else None
        if t:
            INPUT_STATS["by_type"][t] = \
                INPUT_STATS["by_type"].get(t, 0) + 1


def _node_token():
    try:
        cfg = json.loads(
            (Path.home() / ".housenode" / "client.json").read_text())
        return cfg.get("token", "")
    except Exception:
        return ""


NODE_TOKEN = _node_token()

DEST = "org.freedesktop.portal.Desktop"
OBJ = "/org/freedesktop/portal/desktop"
REQ = "org.freedesktop.portal.Request"
SC = "org.freedesktop.portal.ScreenCast"


class StreamSize:
    """Desktop (w, h); seeded 1920x1080, corrected from stream caps."""

    def __init__(self):
        self.size = (1920, 1080)
        self.lock = threading.Lock()
        self.gen = 0  # round 6: bumped on every real size change

    def set(self, w, h):
        with self.lock:
            if w > 0 and h > 0 and (w, h) != self.size:
                self.size = (w, h)
                self.gen += 1

    def get(self):
        with self.lock:
            return self.size


SIZE = StreamSize()

# ---------------------------------------------------------------- portal


class Portal:
    """ScreenCast portal session, same flow as the aiortc build but with
    its own session token + restore-token file, so the two engines never
    touch each other's state. OpenPipeWireRemote is called per peer."""

    def __init__(self):
        self.session = None
        self.node_id = None
        self.state = "starting"
        self.error = None
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        sender = self.bus.get_unique_name().replace(":", "").replace(".", "_")
        self.sender = sender
        self.counter = 0
        self.outcome = {}

    def _request(self, method, params):
        self.counter += 1
        n = self.counter
        path = f"{OBJ}/request/{self.sender}/dsg{n}"
        token = f"dsg{n}"
        loop = GLib.MainLoop()
        timer = [0]
        outcome = {}

        def on_signal(conn, sender_name, obj, iface_name, signal, args):
            code, results = args.unpack()
            outcome["code"] = code
            outcome["results"] = results
            if timer[0]:
                GLib.source_remove(timer[0])
                timer[0] = 0
            loop.quit()

        sub_id = self.bus.signal_subscribe(
            DEST, REQ, "Response", path, None,
            Gio.DBusSignalFlags.NONE, on_signal)
        self.bus.call_sync(DEST, OBJ, SC, method, params(token), None,
                           Gio.DBusCallFlags.NONE, 10000, None)

        def _timeout():
            loop.quit()
            return False

        timer[0] = GLib.timeout_add_seconds(30, _timeout)
        loop.run()
        # NOTE: do NOT signal_unsubscribe here. On this portal build,
        # unsubscribing a Response handler mid-flight silently kills
        # the NEXT request's response delivery (measured: Start after
        # SelectSources never answered once an unsubscribe landed
        # between them). Handlers accumulate harmlessly: each is keyed
        # to a unique request path and fires at most once.
        if "code" not in outcome:
            raise RuntimeError(f"{method}: no response (dialog waiting?)")
        if outcome["code"] != 0:
            raise RuntimeError(f"{method}: portal refused, "
                               f"code {outcome['code']}")
        return outcome["results"]

    def _seed_token(self):
        if TOKEN_FILE.exists():
            return TOKEN_FILE.read_text().strip()
        if HOUSE_TOKEN_FILE.exists():
            tok = HOUSE_TOKEN_FILE.read_text().strip()
            TOKEN_FILE.write_text(tok)
            TOKEN_FILE.chmod(0o600)
            return tok
        return None

    def open_session(self):
        results = self._request("CreateSession", lambda tok: GLib.Variant(
            "(a{sv})", ({
                "handle_token": GLib.Variant("s", tok),
                "session_handle_token": GLib.Variant("s", "desktopstreamgst"),
            },)))
        session = results["session_handle"]
        opts = {
            "types": GLib.Variant("u", 1),
            "multiple": GLib.Variant("b", False),
            "cursor_mode": GLib.Variant("u", 2),
            "persist_mode": GLib.Variant("u", 2),
        }
        tok = self._seed_token()
        if tok:
            opts["restore_token"] = GLib.Variant("s", tok)
        self._request("SelectSources", lambda tok_: GLib.Variant(
            "(oa{sv})", (session, {
                **opts, "handle_token": GLib.Variant("s", tok_)})))
        results = self._request("Start", lambda tok_: GLib.Variant(
            "(osa{sv})", (session, "", {
                "handle_token": GLib.Variant("s", tok_)})))
        streams = results.get("streams") or []
        if not streams:
            raise RuntimeError("Start returned no streams")
        self.session = session
        self.node_id = streams[0][0]
        props = streams[0][1] if len(streams[0]) > 1 else {}
        sz = props.get("size") if isinstance(props, dict) else None
        if sz:
            try:
                SIZE.set(int(sz[0]), int(sz[1]))
            except Exception:
                pass
        new_token = results.get("restore_token")
        if new_token:
            TOKEN_FILE.write_text(new_token)
            TOKEN_FILE.chmod(0o600)
        self.state = "live"
        self.error = None
        print(f"desktop-stream-gst: portal session up, node {self.node_id}, "
              f"size {SIZE.get()}", flush=True)

    def ensure_session(self):
        if self.session is not None:
            return True
        try:
            self.open_session()
            return True
        except Exception as exc:
            self.state = "error"
            self.error = str(exc)
            print(f"desktop-stream-gst: session failed: {exc}", flush=True)
            return False

    def open_remote_fd(self):
        """A fresh PipeWire remote fd for one peer pipeline."""
        res, fd_list = self.bus.call_with_unix_fd_list_sync(
            DEST, OBJ, SC, "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self.session, {})), None,
            Gio.DBusCallFlags.NONE, 10000, None, None)
        (handle,) = res.unpack()
        return fd_list.get(handle)


PORTAL = Portal()

# ---------------------------------------------------------------- input
# InputInjector: relative trackpad model on a worker thread (copied in
# design from the aiortc build's fix rounds; STORE replaced by SIZE).


class InputInjector:
    """Serialize desktop input away from the video and WebSocket loops.

    Absolute pointer motion coalesces within each worker flush. Button
    edges and keyboard actions run in order through housenode /input.
    The older relative events remain supported for already open pages.
    """

    SCALE = 1.12

    def __init__(self):
        self.q = []
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stop_flag = False
        # pointer model, desktop pixels; seeded on first use from the
        # stream size (daemon holds no readback, so this model is the
        # source of truth; absolute MOVEs make it exact by construction)
        self.pos = None
        self.abs_sock = None
        self.abs_failed = False
        self.thread = threading.Thread(target=self._run, daemon=True)
        self.thread.start()

    # -- queue side (called from the asyncio loop / ws handler) --
    def push(self, ev):
        with self.lock:
            self.q.append(ev)
        self.wake.set()

    def _drain(self):
        with self.lock:
            evs, self.q = self.q, []
        return evs

    # -- absolute pointer daemon (persistent socket, unverified) --
    def _abs_move(self, x, y):
        """One MOVE write to abs_pointerd. Returns True on success."""
        for attempt in (0, 1):
            try:
                if self.abs_sock is None:
                    s = socket.socket(socket.AF_UNIX,
                                      socket.SOCK_STREAM)
                    s.settimeout(0.5)
                    s.connect(str(ABS_SOCK))
                    self.abs_sock = s
                self.abs_sock.sendall(
                    ("MOVE %r %r\n" % (x, y)).encode("ascii"))
                reply = b""
                while not reply.endswith(b"\n"):
                    part = self.abs_sock.recv(64)
                    if not part:
                        raise OSError("abs daemon closed")
                    reply += part
                if reply.strip() == b"OK":
                    return True
                raise OSError("abs daemon: %r" % reply)
            except OSError:
                if self.abs_sock is not None:
                    try:
                        self.abs_sock.close()
                    except OSError:
                        pass
                    self.abs_sock = None
                if attempt == 1:
                    return False
        return False

    def _abs_flush(self, x, y, *, fallback=True):
        if not self._abs_move(x, y) and fallback:
            # daemon unreachable: fall back to ONE unverified glide_to
            # drive job (abs transport inside drive.py, no screenshot
            # verification) rather than the verified move_to.
            self._drive([{"do": "glide_to", "x": x, "y": y}])

    # -- unverified input endpoint (buttons) --
    def _input(self, actions):
        body = {"actions": actions}
        if len(actions) == 1 and actions[0]["do"] == "click":
            body["fast"] = True
        payload = json.dumps(body).encode()
        req = urllib.request.Request(
            "http://127.0.0.1:8910/input", data=payload,
            headers={"Content-Type": "application/json",
                     "X-House-Token": NODE_TOKEN})
        try:
            timeout = 17 if actions[0]["do"] == "type" else 5
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                results = json.load(resp)["results"]
                if len(results) == len(actions) and all(r["rc"] == 0 for r in results):
                    return True
        except (OSError, ValueError, KeyError):
            pass
        print(f"desktop-stream: input failed ({actions[0]['do']}, {len(payload)} bytes)",
              flush=True)
        return False

    def _drive(self, steps):
        payload = json.dumps({"steps": steps, "timeout_s": 30}).encode()
        req = urllib.request.Request(
            DRIVE_URL, data=payload,
            headers={"Content-Type": "application/json",
                     "X-House-Token": NODE_TOKEN})
        try:
            with urllib.request.urlopen(req, timeout=35) as resp:
                resp.read()
        except Exception as exc:
            print(f"desktop-stream: drive {steps} failed: {exc}",
                  flush=True)

    # -- worker --
    def _run(self):
        held = None  # (socket ID, button)
        next_flush = 0.0
        while not self.stop_flag:
            # Wake immediately from idle. Under a flood, merge deltas up to
            # 120Hz; schedule from dispatch time, never after socket work.
            self.wake.wait()
            self.wake.clear()
            if self.stop_flag:
                break
            delay = next_flush - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            evs = self._drain()
            if not evs:
                continue
            next_flush = time.monotonic() + 1.0 / 120.0
            w, h = SIZE.size
            if self.pos is None:
                self.pos = [w / 2.0, h / 2.0]
            dx = dy = 0.0
            absolute = False
            for ev in evs:
                t = ev.get("t")
                try:
                    if t == "keyboard":
                        result = ev["result"]
                        if result.set_running_or_notify_cancel():
                            self._flush_move(dx, dy, w, h, fallback=not absolute)
                            dx = dy = 0.0
                            absolute = False
                            result.set_result(self._input([ev["action"]]))
                    elif t in ("up", "disconnect"):
                        if held is None or ev.get("sid") != held[0]:
                            continue
                        self._flush_move(dx, dy, w, h, fallback=not absolute)
                        dx = dy = 0.0
                        absolute = False
                        code = "272:0" if held[1] == "left" else "273:0"
                        self._input([{"do": "key", "keys": code}])
                        held = None
                    elif not w or not h:
                        continue
                    elif t == "point":
                        x, y = self._point(ev, w, h)
                        dx, dy = x - self.pos[0], y - self.pos[1]
                        absolute = True
                    elif t == "rel":
                        dx += float(ev.get("dx", 0)) * self.SCALE
                        dy += float(ev.get("dy", 0)) * self.SCALE
                    elif t == "tap":
                        self._flush_move(dx, dy, w, h, fallback=not absolute)
                        dx = dy = 0.0
                        absolute = False
                        self._input([{"do": "click", "button": "left"}])
                    elif t == "tap2":
                        self._flush_move(dx, dy, w, h, fallback=not absolute)
                        dx = dy = 0.0
                        absolute = False
                        self._input([{"do": "click", "button": "right"}])
                    elif t in ("down", "click"):
                        positioned = True
                        if "x" in ev and "y" in ev:
                            point = self._point(ev, w, h)
                            positioned = self._abs_move(*point)
                            if positioned:
                                self.pos = list(point)
                        else:
                            self._flush_move(dx, dy, w, h, fallback=not absolute)
                        dx = dy = 0.0
                        absolute = False
                        if not positioned:
                            # A relative fallback can put the click on another target.
                            continue
                        button = ev.get("button") or "left"
                        if t == "click":
                            self._input([{"do": "click", "button": button}])
                        elif held is None:
                            code = "272:1" if button == "left" else "273:1"
                            held = (ev.get("sid"), button)
                            self._input([{"do": "key", "keys": code}])
                except (TypeError, ValueError, KeyError, OverflowError):
                    continue
            self._flush_move(dx, dy, w, h, fallback=not absolute)
            # Any arrivals during dispatch have already set wake.

    @staticmethod
    def _point(ev, w, h):
        x = min(max(round(float(ev["x"]) * w), 0), w - 1)
        y = min(max(round(float(ev["y"]) * h), 0), h - 1)
        return x, y

    def _flush_move(self, dx, dy, w, h, *, fallback):
        if dx == 0 and dy == 0:
            return
        self.pos[0] = min(max(self.pos[0] + dx, 0.0), w - 1.0)
        self.pos[1] = min(max(self.pos[1] + dy, 0.0), h - 1.0)
        self._abs_flush(*self.pos, fallback=fallback)


INJECTOR = InputInjector()
PCS = set()
LOOP_REF = [None]

# ---------------------------------------------------------------- capture
# ONE shared capture pipeline (the shape the aiortc build proves):
#   pipewiresrc -> videorate 30fps -> videoconvert -> NV12 -> appsink
# It terminates at appsink, which never refuses a buffer or a caps
# event, so the portal stream can NEVER be killed by a downstream
# negotiation failure. That failure is exactly what sank the fused
# per-peer pipelines: webrtcbin's sink chain returns not-negotiated
# until its transceiver holds codec caps, codec caps require media
# to have flowed, and the refusal propagates back into
# pipewiresrc's stream thread, which exits for good after 1-2
# frames (measured repeatedly, bus errors: basesrc + queue
# "streaming stopped, reason not-negotiated (-4)"; debug log:
# "_find_codec_preferences: Could not find caps for mline 0").
#
# Each peer instead runs a SEND pipeline fed by appsrc:
#   appsrc (fixed NV12 caps) -> queue -> nvh264enc -> h264parse ->
#   rtph264pay -> rtp capsfilter -> webrtcbin
# appsrc's caps are constants known up front, and the capture side
# pushes frames continuously (videorate duplicates the last frame
# to hold 30fps on a static screen), so the webrtcbin sink pad has
# negotiated caps within a frame or two of the peer existing --
# before the offer is answered, the ordering webrtcbin requires.
# Buffers are shared, not copied: the pump hands each peer a
# GstBuffer.copy() of the captured sample (a shallow, refcounted
# copy; the pixels are not duplicated).
#
# Round 6 RESHAPE (the crash fix): the encoder moved OUT of the
# per-peer pipelines into ONE shared encoder owned by Capture:
#   appsink fan-out -> shared appsrc -> queue -> nvh264enc ->
#   h264parse -> tee -> per-peer queue -> rtph264pay -> webrtcbin
# Evidence (coredump gdb, 2026-11-10): every SIGSEGV faults at the
# SAME instruction in libnvcuvid (the NVENC driver's encode thread),
# and every SIGABRT is systemd's TimeoutStopFailureMode=abort firing
# on a wedged stop, not a second bug. The correlate is per-peer
# NVENC session churn: a refresh storm creates/destroys encoder
# sessions while others are mid-flight, and the driver's session
# registry races. One encoder for the whole service means session
# count is 1 forever: peer churn only creates/destroys payloader +
# webrtcbin branches, and the encoder's lifetime is the service's.
# Consequences, accepted: peers share one encode, so output
# timestamps form ONE continuous stream anchored at the encoder's
# first frame; a peer joining mid-stream starts at the next IDR
# (h264parse + payloader config-interval=-1 repeats SPS/PPS, and
# late joiners converge at the 1s GOP boundary), and every peer's
# RTP timestamps share the encoder clock (per-peer rebasing is
# gone; webrtcbin/clocksync handle a running clock fine — the
# original clocksync stall was a per-peer epoch artifact).

def dup_buffer(buf):
    """A timestamp-isolated copy of a Gst.Buffer. NOTE:
    buf.copy() does NOT isolate in this PyGObject build -
    mutating the "copy" rewrites the original's timestamps
    (measured). copy_into with explicit flags does."""
    nb = Gst.Buffer.new()
    nb.copy_into(buf,
                 Gst.BufferCopyFlags.FLAGS
                 | Gst.BufferCopyFlags.TIMESTAMPS
                 | Gst.BufferCopyFlags.META
                 | Gst.BufferCopyFlags.MEMORY,
                 0, buf.get_size())
    return nb


# PROD-VIDEO (staging, VIDEO-REPORT.md): no videorate, no CPU colour
# conversion. The portal already delivers BGRA, so videoconvert is a
# passthrough (kept only as a fallback if the portal ever offers
# another RGB layout); NVENC does RGB->YUV on the GPU. Measured:
# text RGB fidelity +3..+9 dB vs the NV12/videoconvert path, ~4.7 ms
# and ~12% of a CPU core per frame saved. appsink keeps ONLY the
# newest sample; _pace_tick releases it (see _on_sample).
CAPTURE_DESC = (
    "pipewiresrc name=src do-timestamp=true "
    "! videoconvert ! video/x-raw,format=BGRA "
    "! appsink name=sink emit-signals=true max-buffers=1 "
    "drop=true sync=false"
)

# Round 6: the SHARED encoder pipeline (Capture owns it). The
# encoder's output caps are pinned to a conservative H.264 profile
# for WKWebView: constrained-baseline-compatible profile-level-id
# 42c01f (the same string Chromium offers and decodes; see the
# encoder "profile" pin in Capture._build_shared). The capsfilter
# after h264parse restates those caps so the bitstream profile
# every peer negotiates is the pinned one, whatever NVENC picked.
SHARED_ENC_DESC = (
    "appsrc name=shsrc is-live=true format=time do-timestamp=false "
    "block=false "
    "! queue max-size-buffers=4 leaky=downstream "
    "! nvh264enc name=shenc bitrate={bitrate} gop-size=300 "
    "! h264parse config-interval=-1 "
    "! tee name=shtee allow-not-linked=true "
    "shtee. ! queue ! fakesink name=shpark sync=false "
    "shtee. ! queue name=brq max-size-buffers=8 leaky=downstream "
    "! appsink name=brsink emit-signals=true max-buffers=2 drop=true"
)

# LEAKFIX (2026-11-11, LEAK-REPORT-2026-11-11.md): the peer appsrc
# had no drop policy. With block=false and the default
# leaky-type=none, max-bytes only emits "enough-data" and every
# push-buffer is still queued. A peer whose browser never connected
# stalls its appsrc task (it waits on the queue for an allocation
# query that webrtcbin's pre-DTLS block never answers), so every
# encoded AU stayed queued: 8.2 GB anon RSS by the OOM kill at
# 02:21:10. Cap the queue at 120 AUs (4 s) and drop the oldest.
SEND_DESC = (
    "appsrc name=mysrc is-live=true format=time do-timestamp=false "
    "block=false max-buffers=120 max-bytes=0 leaky-type=downstream "
    "! queue name=peerq max-size-buffers=8 leaky=downstream "
    "! rtph264pay name=payloader config-interval=-1 pt=96 mtu=1200 "
    "aggregate-mode=zero-latency "
    "webrtcbin name=wb"
)

# Codec caps for the video transceiver, identical to the chain's
# fixed RTP caps.
# Loose on purpose: no payload type or fmtp fields. The bin
# intersects codec preferences with the offer's caps when it
# associates transceivers and builds answers; pinning the
# encoder's payload (96) against the browser's offered payload
# (102) empties that intersection.
VIDEO_RTP_CAPS = (
    "application/x-rtp,media=video,encoding-name=H264,"
    "clock-rate=90000")


class Capture:
    """Shared portal capture. Runs on the GLib thread (started from
    the GLib loop's startup idle); the appsink callback fans samples
    out to registered peers."""

    def __init__(self):
        self._capture_writer = globals().get("_capture_writer")
        if not callable(self._capture_writer):
            # The frozen pacing harness executes only this class.
            from contextlib import nullcontext
            self._capture_writer = lambda: nullcontext(True)
        self.pipeline = None
        self.state = "starting"
        self.error = None
        self.caps = None            # negotiated NV12 caps string
        self.peers = set()
        self.lock = threading.Lock()
        self.frames = 0
        self._last_sample = None
        self._last_wall = 0.0
        self._dups = 0
        self._pending = collections.deque()  # PROD-VIDEO: unused,
        # kept empty so /state "pending" still reads (always 0)
        self._latest_seq = 0        # PROD-VIDEO: newest-sample pacing
        self._pushed_seq = 0
        self._last_fanout = 0.0
        self._pacedrops = 0
        self._caps_announced = False  # round 6: first-caps log once
        # round-4 diagnostics: if a viewer's framesReceived freezes
        # while the connection stays up, these counters (exposed via
        # /state) show which stage starved: capture frames in,
        # pace ticks out, keepalive pushes, per-peer push/flow stats.
        self.pace_ticks = 0
        from sender_rates import MediaClock
        self.media_clock = MediaClock()
        self.fps = FPS
        self.encoded_size = None
        self.sps = None
        self.pace_id = 0
        self._frame_pacer = FramePacer(FPS)
        self.keepalive_pushes = 0
        # round-6 shared encoder state (see the reshape note above)
        self.enc_pipeline = None
        self.enc_src = None         # the shared pipeline's appsrc
        self.tee = None
        self.kf_lock = threading.Lock()
        self.kf_last = 0.0          # monotonic of last forced keyframe
        self.kf_forced = 0
        self.kf_pli_seen = 0
        self.enc_pushed = 0
        self.enc_flow_bad = 0
        self.enc_probes = {"appsrc": 0, "enc": 0}
        self.enc_size_gen = -1      # SIZE.gen the encoder was built
        # for; a mismatch triggers a quiet encoder rebuild
        self.branch_appsrcs = {}    # round 6 v2: pid -> the branch
        # queue's appsink pull state is implicit; branches register
        # their payloader-feeding callback target here
        self.branch_sinks = {}      # pid -> Peer (encoded fan-out)

    def start(self):
        # GLib thread only (or a context pumping the default loop)
        if self.pipeline is not None:
            return True
        if not PORTAL.ensure_session():
            self.state = "error"
            self.error = PORTAL.error or "portal session unavailable"
            GLib.timeout_add_seconds(5, self._retry)
            return False
        try:
            fd = PORTAL.open_remote_fd()
        except Exception as exc:
            self.state = "error"
            self.error = f"OpenPipeWireRemote failed: {exc}"
            GLib.timeout_add_seconds(5, self._retry)
            return False
        pipeline = Gst.parse_launch(CAPTURE_DESC)
        src = pipeline.get_by_name("src")
        src.set_property("fd", fd)
        if src.find_property("path"):
            src.set_property("path", str(PORTAL.node_id))
        elif src.find_property("target-object"):
            src.set_property("target-object", str(PORTAL.node_id))
        sink = pipeline.get_by_name("sink")
        sink.connect("new-sample", self._on_sample)
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_message)
        self.pipeline = pipeline
        pipeline.set_state(Gst.State.PLAYING)
        # Round 6 readiness: build the shared encoder NOW (its
        # caps are the fixed NV12 encoder caps — the capture caps
        # string deliberately EXCLUDES pixel-aspect-ratio, which
        # the portal stream advertises and which poisoned the
        # encoder's input VideoInfo on the first deploy: every
        # frame's memcpy read a bogus layout and SIGSEGV'd in
        # libgstnvcodec's copy_system on frame 1-3). The encoder
        # must be fully live BEFORE the first peer can attach;
        # building it after the first sample (the round-6 first
        # cut) raced peer creation and left early peers with a
        # silent, never-erroring branch.
        self._build_shared()
        self.state = "live"
        self.error = None
        # PROD-VIDEO: the pace tick now also emits the static-screen
        # duplicate, so the separate keepalive timer is not started
        # (two feeders would double the encoder's input rate).
        if not self.pace_id:
            self.pace_id = GLib.timeout_add(8 if self.fps == 60 else 33, self._pace_tick)
        print("desktop-stream-gst: capture pipeline live", flush=True)
        return False

    @staticmethod
    def raw_caps(fps):
        w, h = SIZE.get()
        return Gst.Caps.from_string(
            f"video/x-raw,format=BGRA,width={w},height={h},framerate={fps}/1")

    def set_rate(self, fps, size=None):
        """Run on GLib. Keep capture, encoder and input connection alive."""
        if size is not None and size != SIZE.get():
            raise ValueError("requested video size must match capture")
        if (fps, size) == (self.fps, self.encoded_size):
            return
        self.sps = None
        if self.enc_src is not None:
            self.enc_src.set_property("caps", self.raw_caps(fps))
        self.fps, self.encoded_size = fps, size
        self._frame_pacer = FramePacer(fps)
        if self.pace_id:
            GLib.source_remove(self.pace_id)
            self.pace_id = GLib.timeout_add(8 if fps == 60 else 33, self._pace_tick)

    def _enc_probe(self, key):
        def probe(_pad, _info):
            self.enc_probes[key] += 1
            return Gst.PadProbeReturn.OK
        return probe

    def _build_shared(self):
        """Round 6: build the ONE shared encoder pipeline. Called
        from start() (GLib thread) after the capture pipeline is
        PLAYING. If the encoder fails to build, the service keeps
        running capture-only and retries on the capture rebuild
        path — a dead encoder must not take the HTTP layer down."""
        if self.enc_pipeline is not None:
            return
        try:
            pipe = Gst.parse_launch(
                SHARED_ENC_DESC.format(bitrate=BITRATE))
            src = pipe.get_by_name("shsrc")
            self.enc_size_gen = SIZE.gen
            # FIXED encoder caps for the CURRENT stream size
            # (deliberately NOT self.caps: the portal caps carry
            # pixel-aspect-ratio, which corrupts the encoder's
            # input layout — see start()).
            self.sps = None
            source = SIZE.get()
            if self.fps == 60:
                self.encoded_size = source
                for peer in list(RATES.peers.values()):
                    if peer.fps != 60 or peer.encoded_size == source:
                        continue
                    if select_60(peer.offer_text, source, payload=peer.h264_pt) is None:
                        GLib.idle_add(peer.native_rejected)
                    else:
                        peer.encoded_size = source
            src.set_property("caps", self.raw_caps(self.fps))
            enc = pipe.get_by_name("shenc")
            # Round 14 (sharpness): preset p1 -> p4. p1 is the
            # FASTEST (lowest-quality) preset in this build's enum
            # (p1 fastest .. p7 slowest); p4 "medium" spends more
            # encoder effort per frame at the same bitrate, and the
            # RTX 3070 has the headroom at 1080p30. spatial-aq=true
            # lets NVENC spend bits where the eye looks (edges/text)
            # instead of uniformly. tune stays ultra-low-latency and
            # rc-mode stays cbr ON PURPOSE: rc-lookahead / bframes /
            # two-pass multi-pass would buy quality with reordering
            # delay, which fights the interactive latency this stream
            # exists for (and zerolatency forbids B-frames anyway).
            # Every set is attempted and logged; the ROUND-14 quality
            # report reads enc.get_property back and prints the
            # APPLIED set, so a refused property shows up in the log
            # instead of being silently assumed.
            for prop, val in (("preset", "p4"),
                              ("tune", "ultra-low-latency"),
                              ("zerolatency", True),
                              ("rc-mode", "cbr"),
                              # PROD-VIDEO: measured on text,
                              # spatial-aq ON costs 2.6 dB text
                              # PSNR (worst frame -3.7 dB);
                              # temporal-aq ON adds +0.8 dB at no
                              # measurable latency (VIDEO-REPORT.md)
                              ("spatial-aq", False),
                              ("temporal-aq", True)):
                try:
                    enc.set_property(prop, val)
                except Exception as exc:
                    print(f"desktop-stream-gst: shenc {prop}={val} "
                          f"refused: {exc}", flush=True)
            try:
                _applied = {p: enc.get_property(p) for p in
                            ("preset", "tune", "rc-mode", "bitrate",
                             "gop-size", "zerolatency", "spatial-aq",
                             "temporal-aq", "bframes", "rc-lookahead",
                             "multi-pass", "qp-max-i", "qp-max-p")}
                print("desktop-stream-gst: shenc APPLIED (round 14): "
                      + ", ".join(f"{k}={v}" for k, v in
                                  _applied.items()), flush=True)
            except Exception as exc:
                print(f"desktop-stream-gst: shenc read-back failed: "
                      f"{exc}", flush=True)
            # Round 6 note: this build's nvh264enc has NO "profile"
            # property (probed live: set attempts raise TypeError);
            # the profile comes from the encoder's negotiated caps
            # and the clients' codec preferences. What it emits is
            # measured from the real output caps (probe below), not
            # assumed.
            for elname, key in (("shsrc", "appsrc"),
                                ("shenc", "enc")):
                el = pipe.get_by_name(elname)
                if el is not None:
                    pad = el.get_static_pad("src")
                    if pad is not None:
                        pad.add_probe(Gst.PadProbeType.BUFFER,
                                      self._enc_probe(key))

            def _caps_probe(_pad, info):
                ev = info.get_event()
                if ev is not None and \
                        ev.type == Gst.EventType.CAPS:
                    _c = ev.parse_caps()
                    if _c is not None:
                        print("desktop-stream-gst: shared encoder "
                              f"output caps: {_c.to_string()}",
                              flush=True)
                return Gst.PadProbeReturn.OK
            encpad = enc.get_static_pad("src")
            if encpad is not None:
                encpad.add_probe(Gst.PadProbeType.EVENT_DOWNSTREAM,
                                 _caps_probe)
            # Round 6 v2: the ONE permanent branch (tee -> queue ->
            # funnel -> appsink) delivers every encoded buffer to
            # _on_branch_sample, which fans out to peers' send
            # pipelines through their appsrcs (buffers cross
            # pipelines as data, never as pad links — this build
            # refuses cross-pipeline pad links entirely).
            _bsink = pipe.get_by_name("brsink")
            if _bsink is not None:
                _bsink.connect("new-sample", self._on_branch_sample)
            bus = pipe.get_bus()
            bus.add_signal_watch()
            bus.connect("message", self._on_enc_message)
            ret = pipe.set_state(Gst.State.PLAYING)
            if ret == Gst.StateChangeReturn.FAILURE:
                print("desktop-stream-gst: shared encoder failed "
                      "to reach PLAYING", flush=True)
                return
            self.enc_pipeline = pipe
            self.enc_src = src
            self.tee = pipe.get_by_name("shtee")
            self.media_clock.reset()
            print("desktop-stream-gst: shared encoder live "
                  "(one NVENC session for the service)", flush=True)
        except Exception as exc:
            print(f"desktop-stream-gst: shared encoder build "
                  f"failed: {exc}", flush=True)

    def force_keyframe(self, why):
        """Round 11: ask the shared encoder for an IDR now.
        Called from the Peer PLI probes and on peer join.
        Rate-limited to one per 400ms: a PLI storm must not
        turn the stream into all-IDR (bitrate collapse). The
        event goes to the encoder's sink pad, the standard
        GstVideoEncoder force-key-unit path."""
        now = time.monotonic()
        with self.kf_lock:
            if now - self.kf_last < 0.4:
                return False
            self.kf_last = now
        pipe = self.enc_pipeline
        if pipe is None:
            return False
        enc = pipe.get_by_name("shenc")
        if enc is None:
            return False
        st = Gst.Structure.new_from_string(
            "GstForceKeyUnit, all-headers=(boolean)true")
        ev = Gst.Event.new_custom(Gst.EventType.CUSTOM_UPSTREAM, st)
        # Element-level send is the only accepted route: the
        # event handed to the encoder's sink pad directly is
        # refused as "wrong direction" (measured on this host),
        # while GstElement.send_event routes it to the pad's
        # upstream-event handler, where GstVideoEncoder
        # processes GstForceKeyUnit (measured: IDR 3 AUs later).
        ok = enc.send_event(ev)
        self.kf_forced += 1
        print(f"desktop-stream-gst: [{_ts()}] force-key-unit "
              f"({why}) sent={ok} total={self.kf_forced}",
              flush=True)
        return ok

    def _on_branch_sample(self, sink):
        """Encoded fan-out (round 6 v2): pull the encoded AU from
        the permanent branch appsink and hand a refcounted copy to
        every registered peer branch. Runs on the encoder
        pipeline's streaming thread; per-peer work is one appsrc
        emit each (the same shape the capture fan-out used for
        five rounds)."""
        sample = sink.emit("pull-sample")
        if sample is None:
            return Gst.FlowReturn.OK
        with self.lock:
            targets = list(self.branch_sinks.values())
        # Old AUs can still be queued while appsrc renegotiates. Deliver
        # each only to peers that negotiated its actual encoded frame rate.
        caps = sample.get_caps()
        if caps:
            info = caps.get_structure(0)
            valid, num, den = info.get_fraction("framerate")
            size = info.get_int("width")[1], info.get_int("height")[1]
            buf = sample.get_buffer()
            if size != SIZE.get():
                return Gst.FlowReturn.OK
            if valid and num == self.fps * den:
                if not buf.has_flags(Gst.BufferFlags.DELTA_UNIT):
                    profile = read_sps(buf)
                    if profile:
                        self.sps = size, profile
            for peer in targets:
                if (not valid or num != peer.fps * den or
                        (peer.encoded_size is not None and peer.encoded_size != size)):
                    if peer.media_clock.ticks and peer.rate_pause_ns is None:
                        peer.rate_pause_ns = time.monotonic_ns()
                    continue
                if peer.rate_pause_ns is not None:
                    # Resume on an IDR with an RTP time gap for the pause.
                    # Both the branch and its clock belong to this callback.
                    if sample.get_buffer().has_flags(Gst.BufferFlags.DELTA_UNIT):
                        continue
                    peer.media_clock.skip(time.monotonic_ns() - peer.rate_pause_ns, peer.fps)
                    peer.rate_pause_ns = None
                observed = self.sps
                if observed is None or observed[0] != size:
                    continue
                if peer.answer_level is not None and int(observed[1][4:], 16) > peer.answer_level:
                    if not peer.resize_rejection_pending:
                        peer.resize_rejection_pending = True
                        GLib.idle_add(peer.native_rejected)
                    continue
                if peer.send_size != size:
                    peer.set_send_caps(size)
                peer.push_encoded(sample)
        return Gst.FlowReturn.OK

    # (fan-out helper lives on Peer.push_encoded; flags are handled
    # there per copy)

    def _on_enc_message(self, _bus, msg):
        if msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            err = ""
            if msg.type == Gst.MessageType.ERROR:
                e, _d = msg.parse_error()
                err = f": {e}"
            print(f"desktop-stream-gst: shared encoder stream "
                  f"ended ({msg.type}){err}; rebuilding", flush=True)
            if self.enc_pipeline is not None:
                try:
                    self.enc_pipeline.set_state(Gst.State.NULL)
                except Exception:
                    pass
                self.enc_pipeline = None
                self.enc_src = None
                self.tee = None
            GLib.timeout_add_seconds(1, self._retry_enc)

    def _retry_enc(self):
        self._build_shared()
        return False

    def _push_shared(self, sample):
        """Round 11 CFR discipline: the encoder feed clock is
        OURS, not the portal's. Every buffer is stamped with
        next_out, which advances by exactly one frame period
        per buffer from 0. The capture clock is never consulted:
        the round-11 audit measured it leaping +1.5667s every
        ~9s of stream time while frames arrived at a dense wall
        rate, and crawling at ~1/3 wall speed under the old
        keepalive stepping; the old epoch-subtraction imported
        both behaviours into the stream, and under sustained
        motion the payloader -> webrtcbin chain parked with the
        client PLI-begging (server-side proof: buffers out of
        the peer appsrc climbing while buffers into the wb sink
        pad froze). A perfectly uniform clock gives even a
        strict client nothing to object to. Content timing is
        carried by the feed itself: the pace tick releases one
        queued sample per 33ms wall tick and the keepalive now
        ticks at the frame cadence, so on real content the
        clock tracks wall time; duplicates are how a CFR
        stream says "nothing changed"."""
        if self.enc_src is None:
            return
        buf = sample.get_buffer()
        if buf is None:
            return
        try:
            b = dup_buffer(buf)
            self.media_clock.stamp(b, self.fps)
            ret = self.enc_src.emit("push-buffer", b)
            self.enc_pushed += 1
            with self.lock:
                _tps = list(self.peers)
            for _tp in _tps:
                _tp.pushed += 1
            if ret != Gst.FlowReturn.OK:
                self.enc_flow_bad += 1
                if self.enc_flow_bad == 1 or \
                        self.enc_flow_bad % 300 == 0:
                    print(f"desktop-stream-gst: [{_ts()}] shared "
                          f"enc push flow={ret} (bad "
                          f"x{self.enc_flow_bad}, pushed "
                          f"{self.enc_pushed})", flush=True)
        except Exception:
            pass

    def _retry(self):
        self.pipeline = None
        self.start()
        return False

    def _on_message(self, _bus, msg):
        if msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            print("desktop-stream-gst: capture stream ended "
                  f"({msg.type}); rebuilding", flush=True)
            if self.pipeline is not None:
                try:
                    self.pipeline.set_state(Gst.State.NULL)
                except Exception:
                    pass
                self.pipeline = None
            self.state = "rebuilding"
            GLib.timeout_add_seconds(1, self._retry)

    def _write_frame(self, write, *args):
        with self._capture_writer() as allowed:
            if allowed:
                write(*args)
            else:
                self._last_sample = None
                self._pushed_seq = self._latest_seq

    def _on_sample(self, sink):
        sample = sink.emit("pull-sample")
        if sample is not None:
            self._write_frame(self._accept_sample, sample)
        return Gst.FlowReturn.OK

    def _accept_sample(self, sample):
        # Round 6: refresh caps + SIZE from EVERY sample, not just
        # the first. The compositor serves the stream at its UI
        # scale (1536x864 at 125% on this box), and the size can
        # change across capture rebuilds; a stale SIZE leaves the
        # shared encoder's caps describing a different frame size
        # than the buffers it receives, which corrupts NVENC's
        # input layout and SIGSEGVs in libgstnvcodec copy_system.
        _caps = sample.get_caps()
        if _caps is not None:
            self.caps = _caps.to_string()
            try:
                _st = _caps.get_structure(0)
                SIZE.set(_st.get_int("width")[1],
                         _st.get_int("height")[1])
            except Exception:
                pass
            if not self._caps_announced:
                self._caps_announced = True
                print(f"desktop-stream-gst: capture caps {self.caps}",
                      flush=True)
        self.frames += 1
        self._last_sample = sample
        self._last_wall = time.monotonic()
        # PROD-VIDEO pacing: keep ONLY the newest sample. The b14 FIFO
        # (videorate backfill -> deque -> one pop per tick) never
        # drains a backlog, because it fills at the same 30/s it
        # drains: measured on the live logic, every 1.5 s pause in
        # motion left a ~45-frame backlog and glass-to-decoded
        # latency of ~1.54 s p50 (results/chain-live-burst.json);
        # newest-only: 55-57 ms p50, last frame of every burst shown
        # within 54-73 ms. Still one push per 33 ms tick, so the send
        # side stays smooth (the original reason for pacing).
        self._latest_seq += 1

    def _pace_tick(self):
        self.pace_ticks += 1
        try:
            self._write_frame(self._pace_frame)
        except Exception as exc:
            print(f"desktop-stream-gst: pace error: {exc}",
                  flush=True)
        return True

    def _pace_frame(self):
        # Round 6: if the stream size changed since the shared
        # encoder was built (compositor scale flip, capture
        # rebuild), rebuild the encoder for the new size
        # instead of feeding it mismatched frames. Peers keep
        # their tee pads across the rebuild (Capture.tee is
        # re-pointed; branches re-attach on their next offer —
        # a size change mid-session is a rare, visible event).
        if self.enc_pipeline is not None and \
                SIZE.gen != self.enc_size_gen:
            print("desktop-stream-gst: stream size changed; "
                  "rebuilding shared encoder", flush=True)
            try:
                self.enc_pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass
            self.enc_pipeline = None
            self.enc_src = None
            self.tee = None
            self._build_shared()
        # PROD-VIDEO: newest sample if one arrived since the
        # last push; otherwise (static screen) a duplicate of it
        # while a peer is attached - the old keepalive's job, on
        # the same CFR cadence (_push_shared stamps the pts).
        # The shared writer lock serializes the sample and sequence
        # update with this read.
        seq = self._latest_seq
        sample = self._last_sample
        # GLib's 33ms timer can fire at 30.2 Hz. Each encoded AU
        # advances the peer's CFR timestamp by 1/30 second, so feeding
        # every callback makes those timestamps run into the future.
        # webrtcbin's clocksync then blocks the leaky encoded queue;
        # after it fills, dropped reference frames also trigger PLIs.
        # Admit raw frames by elapsed 1/30s slots before encoding.
        # A late callback sends the newest frame once, without backfill.
        if sample is not None and self._frame_pacer.admit(time.monotonic_ns()):
            if seq != self._pushed_seq:
                self._pushed_seq = seq
                self._last_fanout = time.monotonic()
                # Round 6: fan-out feeds the ONE shared encoder;
                # its tee distributes the encoded stream to the
                # peer branches.
                self._push_shared(sample)
            elif self.peers or (self.sps is None and RATES.peers):
                self._dups += 1
                self.keepalive_pushes += 1
                self._push_shared(sample)

    def _keepalive_tick(self):
        """Static-desktop keepalive (mouse lane finding): the
        portal stream is damage-driven and goes silent on a
        still screen; an aiortc viewer starved and dropped
        after ~22-24s of that. While the capture is silent,
        re-fan the last frame so each peer's encoder keeps
        emitting (near-empty P-frames) and the track stays fed
        indefinitely. Stops the moment a real frame lands.

        Round 4: the duplicate used to carry pts = last pts +
        the full elapsed silence. That inflated timestamp made
        each peer's output clock jump forward by the whole
        silence; the next real frames then sat permanently
        behind the duplicate's timestamp, and the send chain
        stopped delivering to the client entirely (measured:
        client framesReceived froze within ~10-25s of every
        session, Chromium and phone alike, while appsrc pushes
        kept returning OK and pushed counters kept climbing).
        The duplicate now keeps the last frame's own pts;
        push_sample's monotonic clamp steps each duplicate one
        frame past the previous output, which is all the chain
        needs to keep emitting."""
        try:
            self._write_frame(self._repeat_frame)
        except Exception as exc:
            print(f"desktop-stream-gst: keepalive error: {exc}",
                  flush=True)
        return True

    def _repeat_frame(self):
        if (self._last_sample is not None and self.peers
                and not self._pending):
            silent = time.monotonic() - self._last_wall
            if (silent > 0.05
                    and time.monotonic() - self._last_fanout
                    > 0.03):
                buf = self._last_sample.get_buffer()
                nb = dup_buffer(buf)
                # round 4: keep the last frame's own pts (see
                # docstring); the encoder feed steps it forward.
                nb.pts = buf.pts
                nb.dts = nb.pts
                dup = Gst.Sample.new(
                    nb, self._last_sample.get_caps(),
                    self._last_sample.get_segment(), None)
                # Round 6: keepalive now feeds the shared
                # encoder (its steps keep the single output
                # stream's clock advancing on a static screen).
                self._push_shared(dup)
                self._last_fanout = time.monotonic()
                self.keepalive_pushes += 1
                self._dups += 1
                if self._dups in (1, 50, 300):
                    print("desktop-stream-gst: keepalive dup "
                          f"#{self._dups} (silent "
                          f"{silent:.2f}s)", flush=True)

    def register(self, peer):
        with self.lock:
            self.peers.add(peer)

    def unregister(self, peer):
        with self.lock:
            self.peers.discard(peer)


CAPTURE = Capture()
RATES = SenderRates()

# ---------------------------------------------------------------- peers

PEERS = {}          # peer_id -> Peer (asyncio side bookkeeping)
PEERS_LOCK = threading.Lock()
PEER_SEQ = [0]
LOOP_REF = [None]


class Peer:
    """One viewer: appsrc-fed send pipeline + webrtcbin.

    Signaling is TRICKLE-FOLDED: this build's webrtcbin never
    surfaces gathered ICE candidates through the local-description
    property (probed exhaustively: the property stays frozen while
    on-ice-candidate fires fine, and reading .sdp.as_text()
    mid-gathering can segfault). So the answer SDP text is captured
    from create-answer and each on-ice-candidate string is injected
    into it before the single HTTP reply, which the unmodified
    viewer page consumes. The browser's own candidates arrive via
    POST /offer/candidate and are added with add-ice-candidate.
    The whole offer->answer exchange is serialized across peers
    with _GST_LOCK: overlapping signaling flows crashed inside
    nice/libsrtp during probe testing."""

    def __init__(self, offer_sdp_text, fut, fps=30):
        PEER_SEQ[0] += 1
        self.pid = PEER_SEQ[0]
        self.offer_text = offer_sdp_text
        self.fut = fut
        self.pipeline = None
        self.wb = None
        self._ice_agent = None   # GstWebRTCNice wrapper (see build)
        self._nice_agent = None  # NiceAgent wrapper (see build)
        self._sig_regs = []    # (gobject, handler id): wb + dc signals
        self._probe_regs = []  # (pad, probe id): pad probes on peer pads
        self.appsrc = None        # round 6 v2: the peer's OWN
        # appsrc again — it receives ENCODED buffers from the
        # shared encoder's branch fan-out (Capture._on_branch_
        # sample) and feeds this peer's payloader + webrtcbin.
        self.resolved = False
        self.dead = False
        self._candidates = []
        self._answer_sdp_text = None
        self._lock_held = False
        self._rtp_pkts = 0
        # round-4 diagnostics (see Capture counters)
        self.created_at = time.monotonic()
        self.pushed = 0        # round 6: frames CAPTURE pushed (kept
        # for log compatibility; the per-peer probe is "pay" only)
        self.flow_bad = 0      # round 6: branch tee-pad releases
        self._dc_msgs = 0
        # buffers counted at each send-chain stage (pad probes), to
        # localize where a starving peer's frames stop. Round 6:
        # "appsrc"/"enc" are the SHARED stages (see /state "shared"),
        # so per-peer counting is payloader output only.
        self.probe_counts = {"appsrc": 0, "enc": 0, "pay": 0}
        # round-6 v2 branch plumbing: registration in Capture's
        # branch_sinks + this peer's encoded-feed timestamps
        from sender_rates import MediaClock
        self.media_clock = MediaClock()
        self.fps = fps
        self.encoded_size = None
        self.h264_pt = self.max_level = self.answer_level = None
        self.send_size = None
        self.resize_rejection_pending = False
        self.rate_pause_ns = None
        self.replace_peer_token = os.urandom(16).hex()
        self._branch_registered = False
        # LEAKFIX: set when webrtcbin reports CONNECTED; the
        # watchdog tears down a peer that never gets there.
        self._connected = False
        # GLib cancellation and streaming-thread completion share this lock.
        # Never hold it across appsrc.emit or pipeline teardown.
        self._watchdog_lock = threading.Lock()
        self.rate_watchdog = RateWatchdog()
        self.delivered_frames = {"enc": 0, "pay": 0}
        self._delivered_rtp_ts = {}
        self.rate_stats = {"status": "connecting"}
        self._rate_sample = None
        self._watchdog_idr = None
        self._watchdog_idr_gen = None
        self._watchdog_keyframe_pending = False
        self.watchdog_keyframes = 0
        # Pair the pid with a per-instance token so a service restart cannot
        # make a page mistake a reused pid for its old connection.
        self.peer_token = os.urandom(16).hex()

    def native_rejected(self):
        if not self.dead:
            if not self.resolved:
                self.reject_offer("native capture exceeds the negotiated receiver limits", 422)
            self._fail("native capture changed; renegotiate video")
        return False

    def set_send_caps(self, size):
        src = self.appsrc
        if src is not None:
            w, h = size
            src.set_property("caps", Gst.Caps.from_string(
                "video/x-h264,stream-format=byte-stream,alignment=au,"
                f"profile=constrained-baseline,width={w},height={h},framerate={self.fps}/1"))
            self.send_size = size

    def reject_offer(self, reason, status):
        payload = {"error": reason, "fps": CAPTURE.fps, "_status": status}
        def reject():
            if not self.fut.done():
                self.fut.set_result(payload)
        self.fut.get_loop().call_soon_threadsafe(reject)

    def _delivered_probe(self, key):
        """Count RTP frame markers, including packets in GstBufferLists.

        Historical probes count BUFFER packets, twice at pay, and miss
        BUFFER_LIST entirely. They remain available for old diagnostics.
        """
        def probe(_pad, info):
            if info.type & Gst.PadProbeType.BUFFER_LIST:
                buffers = info.get_buffer_list()
                packets = (buffers.get(i) for i in range(buffers.length()))
            else:
                packets = (info.get_buffer(),)
            for packet in packets:
                if packet is None or packet.get_size() < 12:
                    continue
                header = packet.extract_dup(0, 8)
                if header[0] >> 6 == 2 and header[1] & 0x80:
                    stamp = bytes(header[4:8])
                    if self._delivered_rtp_ts.get(key) != stamp:
                        self._delivered_rtp_ts[key] = stamp
                        self.delivered_frames[key] += 1
            return Gst.PadProbeReturn.OK
        return probe

    def _rate_watchdog_tick(self):
        """GLib thread: sample actual frame rates and recover this peer only."""
        with self._watchdog_lock:
            if self.dead:
                return False
            now = time.monotonic()
            current = (now, self.probe_counts["appsrc"],
                       self.delivered_frames["enc"], self.delivered_frames["pay"],
                       CAPTURE.enc_probes["appsrc"], CAPTURE.enc_probes["enc"],
                       CAPTURE.enc_flow_bad)
            previous, self._rate_sample = self._rate_sample, current
            if previous is None:
                return True
            dt = now - previous[0]
            # A delayed GLib callback cannot prove sustained collapse.
            if dt <= 0 or dt > 10:
                self.rate_watchdog.reset()
                self._watchdog_keyframe_pending = False
                self.rate_stats = {"status": "sampling"}
                return True
            rates = [(current[i] - previous[i]) / dt for i in range(1, 6)]
            connected = (self._connected and self.wb is not None
                         and self.wb.props.connection_state ==
                         GstWebRTC.WebRTCPeerConnectionState.CONNECTED)
            ready = min(self.delivered_frames.values()) >= 2
            shared_ok = (CAPTURE.state == "live" and CAPTURE.error is None
                         and CAPTURE.enc_pipeline is not None
                         and current[6] == previous[6]
                         and min(rates[3:]) >= 25)
            action = self.rate_watchdog.sample(
                now, connected=connected, probes_ready=ready,
                shared_healthy=shared_ok, input_fps=rates[0],
                enc_fps=rates[1], pay_fps=rates[2])
            self.rate_stats = {
                "status": ("monitoring" if connected and ready else "connecting"),
                "input_fps": round(rates[0], 2),
                "enc_fps": round(rates[1], 2),
                "pay_fps": round(rates[2], 2),
                "shared_healthy": shared_ok,
                "low_since": self.rate_watchdog.low_since,
                "keyframe_at": self.rate_watchdog.keyframe_at,
                "replay_wait_ticks": self.rate_watchdog.replay_wait_ticks,
                "replay_wait_limit_ticks": self.rate_watchdog.replay_wait_limit_ticks,
                "keyframes_replayed": self.watchdog_keyframes,
                "last_action": self.rate_watchdog.last_action,
            }
            if action != "keyframe":
                self._watchdog_keyframe_pending = False
            if action == "keyframe" and not self._watchdog_keyframe_pending:
                # No upstream event: it would be relayed to the shared encoder.
                # Replay this branch's latest complete IDR at its next AU slot.
                self._watchdog_keyframe_pending = True
                print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                      "rate watchdog requesting peer-local IDR replay", flush=True)
        if action == "rebuild":
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                  "rate watchdog dropping branch for automatic client re-offer",
                  flush=True)
            self.teardown()
            return False
        return True

    def _count_probe(self, key):
        def probe(_pad, _info):
            self.probe_counts[key] += 1
            return Gst.PadProbeReturn.OK
        return probe

    # -- round 6: branch attach/detach on the shared tee --
    #
    # push_sample is GONE: capture feeds the shared encoder and the
    # tee fans the encoded stream out. This peer's only media job
    # is plumbing: request a tee src pad, link it to the branch
    # queue in this peer's (tiny) pipeline, and release it cleanly
    # at teardown. Attach happens in build() BEFORE the pipeline
    # plays, so caps/events flow into the branch from the start;
    # detach is refcounted on Capture's lock (see teardown()).
    def _attach_branch(self):
        """Register this peer for the shared encoder's encoded
        fan-out (Capture._on_branch_sample hands each encoded AU
        to push_encoded). No pads cross pipelines: this GStreamer
        build refuses every cross-pipeline pad link tried (tee
        request pad -> foreign queue: NOCAPS; ghost pad -> foreign
        element sink: NOCAPS, both with ANY caps), so media
        crosses as buffer data through this peer's own appsrc —
        the exact mechanism the pre-round-6 fan-out used, one
        stage later in the chain."""
        if self.dead or self._branch_registered:
            return False
        with CAPTURE.lock:
            CAPTURE.branch_sinks[self.pid] = self
        self._branch_registered = True
        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
              "registered for shared-encoder fan-out", flush=True)
        return False

    def _detach_branch(self):
        """Unregister from the encoded fan-out. Idempotent; the
        fan-out snapshots its target list under Capture's lock,
        so an in-flight push_encoded into a tearing-down peer is
        the only overlap — push_encoded guards on dead/appsrc and
        teardown NULLs the appsrc right after this returns."""
        if not self._branch_registered:
            return
        self._branch_registered = False
        with CAPTURE.lock:
            CAPTURE.branch_sinks.pop(self.pid, None)

    def push_encoded(self, sample):
        """Receive ONE encoded AU from the shared encoder and
        feed it to this peer's appsrc. Timestamp policy mirrors
        the old per-peer push_sample (first frame out is pts 0;
        output is clamped monotonic; long gaps re-anchor), now
        applied to the shared stream: every peer rebases the
        same encoder clock onto its own pipeline base."""
        if self.dead or self.appsrc is None:
            return
        buf = sample.get_buffer()
        if buf is None:
            return
        try:
            with self._watchdog_lock:
                if self.dead:
                    return
                if not buf.has_flags(Gst.BufferFlags.DELTA_UNIT):
                    self._watchdog_idr = buf.copy_deep()
                    self._watchdog_idr_gen = SIZE.gen
                replay = (self._watchdog_keyframe_pending
                          and self._watchdog_idr is not None
                          and self._watchdog_idr_gen == SIZE.gen)
                if replay:
                    buf = self._watchdog_idr
                replay_generation = self.rate_watchdog.generation
            b = dup_buffer(buf)
            # Round 11: strict CFR stepping, the same discipline
            # as Capture._push_shared. The shared stream's own
            # stamps are never re-imported: this peer's RTP clock
            # advances exactly one frame period per AU from 0,
            # whatever the branch's arrival pattern was.
            self.media_clock.stamp(b, self.fps)
            # KEYFRAME FLAGS: rtph264pay and the receiving jitter
            # buffer recognize keyframes by the ABSENCE of the
            # DELTA_UNIT flag. dup_buffer's copy path does not
            # reliably carry flags through PyGObject, so restamp
            # them from the encoder's own buffer explicitly —
            # without this, every AU looks like a delta frame and
            # clients drop everything until each GOP's first AU
            # happens to align (measured: ~10 decoded fps from a
            # clean 30fps feed, PLIs climbing, zero freezes).
            try:
                if buf.has_flags(Gst.BufferFlags.DELTA_UNIT):
                    b.set_flags(Gst.BufferFlags.DELTA_UNIT)
                else:
                    b.unset_flags(Gst.BufferFlags.DELTA_UNIT)
            except Exception:
                pass
            # Preserve the encoder's buffer flags verbatim: the
            # DELTA_UNIT bit on this copy is what rtph264pay and
            # the bin's rtpjitterbuffer use to recognize keyframes.
            # (dup_buffer already copies them via copy_deep; the
            # explicit re-stamp guards against any future shallow
            # copy change silently dropping them — measured the
            # hard way: with flags lost, the client saw a keyframe
            # every ~2s of *stream time* but its jitter buffer
            # discarded everything between keyframes and decoded
            # ~10fps of a clean 30fps feed.)
            ret = self.appsrc.emit("push-buffer", b)
            self.pushed += 1
            if replay and ret == Gst.FlowReturn.OK:
                with self._watchdog_lock:
                    # emit may return after GLib cancelled this episode, even
                    # after a newer replay was requested. Leave both untouched.
                    if (not self.dead and self._watchdog_keyframe_pending
                            and self.rate_watchdog.keyframe_sent(
                                time.monotonic(), replay_generation)):
                        self._watchdog_keyframe_pending = False
                        self.watchdog_keyframes += 1
                        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                              "rate watchdog peer-local IDR replayed", flush=True)
            if ret != Gst.FlowReturn.OK:
                self.flow_bad += 1
                if self.flow_bad == 1 or self.flow_bad % 300 == 0:
                    print(f"desktop-stream-gst: [{_ts()}] peer "
                          f"{self.pid}: enc-feed flow={ret} "
                          f"(bad x{self.flow_bad})", flush=True)
        except Exception:
            pass

    # -- lifecycle: build() on a worker thread, negotiate() on the
    #    GLib loop thread --
    def build(self):
        # Round 6: the branch pipeline is just queue + payloader +
        # webrtcbin; the encoded stream arrives from Capture's
        # shared tee (linked in _build_glib once the pipeline
        # exists on the GLib thread).
        pipeline = Gst.parse_launch(SEND_DESC)
        if pipeline is None:
            self._fail("send pipeline parse failed")
            return
        self.pipeline = pipeline
        self.appsrc = pipeline.get_by_name("mysrc")
        # Round 6 v2: this appsrc carries the SHARED encoder's
        # byte-stream output (see SHARED_ENC_DESC / _build_shared
        # caps probe: constrained-baseline 1920x1080). Its caps
        # are those fixed encoded caps, set before PLAYING.
        self.set_send_caps(SIZE.get())
        for _elem_name, _key in (("mysrc", "appsrc"),
                                 ("payloader", "pay")):
            _el = pipeline.get_by_name(_elem_name)
            if _el is not None:
                _pad = _el.get_static_pad("src")
                if _pad is not None:
                    self._probe_regs.append((_pad, _pad.add_probe(
                        Gst.PadProbeType.BUFFER,
                        self._count_probe(_key))))
        # DIAGNOSTIC (round 6): what caps does the payloader's
        # sink actually negotiate? If the bin's association logic
        # discarded the appsrc caps event, this stays empty.
        _psink = pipeline.get_by_name("payloader").get_static_pad("sink")
        def _capslog(_pad, _info):
            _ev = _info.get_event()
            if _ev is not None and \
                    _ev.type == Gst.EventType.CAPS:
                print(f"desktop-stream-gst: peer {self.pid}: "
                      f"payloader sink caps: "
                      f"{_ev.parse_caps().to_string()[:160]}",
                      flush=True)
            return Gst.PadProbeReturn.OK
        self._probe_regs.append((_psink, _psink.add_probe(
            Gst.PadProbeType.EVENT_DOWNSTREAM, _capslog)))
        # Round 11: second PLI catch point (see _kf_probe_for).
        self._probe_regs.append((_psink, _psink.add_probe(
            Gst.PadProbeType.EVENT_UPSTREAM,
            self._kf_probe_for("payloader sink"))))
        wb = pipeline.get_by_name("wb")
        self.wb = wb
        # Round 7 (third root: the per-peer eventfd). libnice's
        # candidate gathering builds a GUPnP-IGD control point for
        # UPnP port mapping, and gupnp-igd gives it a private
        # GMainContext whose wakeup eventfd is never released when
        # the agent dies. Proven with an LD_PRELOAD eventfd trace:
        # exactly one surviving eventfd per peer, stack
        # g_main_context_new_with_flags <- libgupnp-igd <-
        # nice_agent_gather_candidates <- gstwebrtcnice <-
        # webrtcbin. The UPnP machinery was also the source of the
        # per-peer SSDP sockets and TCP connections to the router
        # seen in the fd inventories. It buys nothing here: peers
        # are on the LAN or the tailnet and host candidates do all
        # the work. Disable it on the agent now, before
        # set-remote-description starts gathering.
        try:
            _ice_agent = wb.get_property("ice-agent")
            _nice_agent = _ice_agent.get_property("agent")
            _nice_agent.set_property("upnp", False)
            # The two wrappers are parked on the peer until
            # teardown. On this PyGObject/GStreamer build the
            # ice-agent wrapper carries a toggle reference:
            # letting it die at the end of build() unrefs the
            # GstWebRTCNice out from under the bin (observed:
            # "gst_webrtc_ice_add_stream: assertion
            # 'GST_IS_WEBRTC_ICE (ice)' failed", then a segfault
            # and a systemd restart, on every peer), while
            # holding it for the process lifetime keeps the
            # GstWebRTCNice — and its private GMainContext, one
            # eventfd — alive forever (observed: +1 eventfd per
            # peer after settle). Peer-lifetime parking is the
            # middle path: teardown drops the wrappers only
            # after the pipeline is NULL, when nothing can call
            # into the agent again and its context can finalize
            # with it.
            self._ice_agent = _ice_agent
            self._nice_agent = _nice_agent
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"upnp disable failed: {exc}", flush=True)
        # ICE transport policy: all candidates (host + srflx). The
        # default on this build behaved like relay-only in early
        # probes: only an unroutable link-local srflx candidate
        # surfaced and the browser stuck in ICE "checking".
        try:
            wb.set_property("ice-transport-policy",
                            GstWebRTC.WebRTCICETransportPolicy.ALL)
        except Exception as exc:
            print(f"desktop-stream-gst: ice-transport-policy: {exc}",
                  flush=True)
        # One bundled transport for media + datachannel, like every
        # browser expects. With the default policy the bin runs two
        # transports; the chain into webrtcbin then stalls after a
        # single packet and the peer never connects (measured across
        # many runs). Earlier bundle tests were confounded by the
        # packetization-mode caps bug and the pad-park deadlock, both
        # since fixed; this is the clean test.
        try:
            wb.set_property(
                "bundle-policy",
                GstWebRTC.WebRTCBundlePolicy.MAX_BUNDLE)
        except Exception as exc:
            print(f"desktop-stream-gst: bundle-policy: {exc}",
                  flush=True)
        self._mline_transceivers = []
        try:
            self._sig_regs.append((wb, wb.connect(
                "on-new-transceiver", self._on_new_transceiver)))
        except Exception as exc:
            print(f"desktop-stream-gst: on-new-transceiver: {exc}",
                  flush=True)
        self._sig_regs.append((wb, wb.connect(
            "on-data-channel", self._on_data_channel)))
        self._sig_regs.append((wb, wb.connect(
            "on-ice-candidate", self._on_ice_candidate)))
        self._sig_regs.append((wb, wb.connect(
            "notify::connection-state", self._on_conn_state)))
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        self._bus = bus
        self._bus_handler = bus.connect("message", self._on_bus_message)
        # The negotiation trap, mapped from this build's own debug
        # logs: webrtcbin associates the sink pad's transceiver with
        # an m-line by the pad's CAPS at set-remote time ("has not
        # received any caps yet. Skipping" -> the transceiver stays
        # unassociated, mid (null), and its pad parks every buffer
        # forever). But letting real buffers reach the pad before
        # negotiation parks the streaming thread in webrtcbin's
        # block probe, and set-local-description then never
        # completes. Solution: a drop probe on the webrtcbin sink
        # pad. Events (stream-start/caps/segment) pass and register
        # the caps; buffers are dropped at the doorstep so no thread
        # ever parks. Negotiate once caps are present; lift the
        # probe in _on_local_set and media flows into an associated,
        # negotiated pad.
        # Transceiver-first construction. A sink pad born from a
        # parse-launch link gets a transceiver that
        # set-remote-description never associates with an m-line
        # (observed in this build's debug logs: "unassociated
        # transceiver, mid (null)", with caps present and with
        # codec-preferences set); its pad then parks media forever
        # while the m-line's own pad-less transceiver negotiates
        # happily. The API order that pairs them: declare the
        # transceiver first (add-transceiver with direction + codec
        # caps), then request the sink pad, which adopts it.
        # Pad linked from birth, buffers held off by a drop probe
        # (events pass, caps register, no thread parks in
        # webrtcbin's block probe). Association strategy: a dummy
        # create-offer in _negotiate() forces mid assignment onto
        # this pad's transceiver (the offerer path assigns mids to
        # existing transceivers), so the real offer's
        # set-remote-description can match it by mid. Every simpler
        # order was measured broken in this build: pad before,
        # during, or after negotiation is born an orphan (mid
        # None) that set-remote never adopts, whatever caps or
        # codec-preferences it carries.
        self._wb_sink_pad = None
        self._drop_probe_id = None
        ret = pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            self._fail("send pipeline failed to reach PLAYING")
            return
        self._caps_deadline = time.monotonic() + 2.5
        GLib.timeout_add(50, self._await_caps)
        # LEAKFIX: connect deadline (see _connect_watchdog).
        GLib.timeout_add_seconds(5, self._connect_watchdog)
        GLib.timeout_add_seconds(5, self._rate_watchdog_tick)
        from peer_diagnostics import PeerDiagnostics
        self.diagnostics = PeerDiagnostics(self)

    def _connect_watchdog(self):
        """LEAKFIX (2026-11-11): teardown only ever ran on FAILED,
        CLOSED or a bus ERROR. A peer whose browser left before
        ICE started (page reload during the offer) stays in
        connection state NEW forever and never reaches any of
        them: peer 8 of the b15 run lived 5h21m that way, still
        registered for the encoded fan-out. Give every peer
        PEER_CONNECT_DEADLINE_S to reach CONNECTED, then fail it."""
        if self.dead or self._connected:
            return False
        if time.monotonic() - self.created_at < PEER_CONNECT_DEADLINE_S:
            return True
        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: not "
              f"CONNECTED after {PEER_CONNECT_DEADLINE_S}s, tearing "
              "down (leakfix watchdog)", flush=True)
        self._fail("peer never connected")
        return False

    def _drop_buffer(self, _pad, _info):
        return Gst.PadProbeReturn.DROP

    def _await_caps(self):
        # Historical gate, retired: negotiation no longer waits
        # for pad caps (the pad is requested after set-remote in
        # the current flow). Negotiate on the first tick.
        if self.dead:
            return False
        self._negotiate()
        return False

    def _release_lock(self):
        tid = getattr(self, "_lock_timeout_id", None)
        if tid:
            self._lock_timeout_id = None
            GLib.source_remove(tid)
        if self._lock_held:
            self._lock_held = False
            try:
                _GST_LOCK.release()
            except RuntimeError:
                pass

    def _lock_timeout(self):
        # Safety valve: never let one peer's signaling wedge
        # the shared lock (and every later peer) forever.
        self._lock_timeout_id = None
        if self._lock_held:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  "signaling lock safety release", flush=True)
            self._release_lock()
        return False

    def _negotiate(self):
        if self.dead:
            return False
        wb = self.wb
        ret, sdp = GstSdp.SDPMessage.new_from_text(self.offer_text)
        if ret != GstSdp.SDPResult.OK or sdp is None:
            self._fail("could not parse browser offer SDP")
            return False
        offer = GstWebRTC.WebRTCSessionDescription.new(
            GstWebRTC.WebRTCSDPType.OFFER, sdp)
        _ovid = []
        _inv = False
        for _ln in self.offer_text.split("\r\n"):
            if _ln.startswith("m="):
                _inv = _ln.startswith("m=video")
            if _inv and (_ln.startswith("a=send") or
                         _ln.startswith("a=recv") or
                         _ln.startswith("a=inactive") or
                         _ln.startswith("a=mid") or
                         _ln.startswith("a=rtpmap:96") or
                         _ln.startswith("a=rtpmap:102") or
                         _ln.startswith("a=setup")):
                _ovid.append(_ln)
        print(f"desktop-stream-gst: peer {self.pid}: offer video: "
              + " | ".join(_ovid[:8]), flush=True)
        # Round 6: full offer fmtp lines. WKWebView silently refuses
        # some H.264 profile/level combos; negotiating blind (the old
        # log filter dropped fmtp entirely) made that undiagnosable.
        _ofmtp = [ln for ln in self.offer_text.split("\r\n")
                  if ln.startswith("a=fmtp:")]
        if _ofmtp:
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                  "offer fmtp: " + " | ".join(_ofmtp[:6]),
                  flush=True)
        _GST_LOCK.acquire()
        self._lock_held = True
        promise = Gst.Promise.new_with_change_func(self._on_remote_set)
        wb.emit("set-remote-description", offer, promise)
        self._lock_timeout_id = GLib.timeout_add_seconds(
            10, self._lock_timeout)
        return False

    def _inject_candidates(self, sdp_text):
        """Fold the gathered ICE candidates into the answer SDP
        (the page speaks single-answer, non-trickle signaling):
        insert them, plus end-of-candidates, right after the
        first a=mid: line of the bundled m-line."""
        if not sdp_text or not self._candidates:
            return sdp_text
        out = []
        injected = False
        for ln in sdp_text.split("\r\n"):
            out.append(ln)
            if not injected and ln.startswith("a=mid:"):
                for cand in self._candidates:
                    out.append("a=" + cand)
                out.append("a=end-of-candidates")
                injected = True
        return "\r\n".join(out)

    def _on_ice_candidate(self, _wb, _mlineindex, candidate):
        # The end-of-gathering signal arrives as an empty candidate;
        # injecting it would put a bare "a=" line in the answer,
        # which Chromium rejects as unparseable SDP.
        if not candidate or not candidate.strip():
            return
        # keep IPv4 only: the IPv6 candidates this stack emits are
        # global-scope addresses on the tail node's own prefixes
        # that the browser nominates but never completes DTLS over
        # (measured: pairs stuck in-progress, respRecv trickling,
        # conn stuck "connecting" for 30s+). IPv4 covers LAN +
        # tailnet (100.64/10) + srflx, every real path here.
        parts = candidate.split()
        ip = parts[4] if len(parts) > 5 else ""
        if ":" in ip:
            return
        self._candidates.append(candidate)
        if self._answer_sdp_text is not None and \
                len(self._candidates) >= 3:
            # wait for a useful set: routable host candidates
            # (tailnet/LAN IPv4), not just the first srflx
            self._resolve()

    def _on_new_transceiver(self, _wb, transceiver):
        self._mline_transceivers.append(transceiver)
        # Fires during set-remote-description, right after the
        # bin creates the m-line's transceiver (born RECVONLY,
        # mirroring the viewer's offer). Two app duties here:
        # (1) declare SENDONLY: request_new_pad refuses to bind
        # a sink pad to a RECVONLY transceiver ("tried to request
        # a new sink pad for existing m-line, but the
        # transceiver's direction is recvonly"), and the answer
        # direction is computed from this field.
        # (2) set the codec preferences the answer is built from.
        try:
            transceiver.set_property(
                "direction",
                GstWebRTC.WebRTCRTPTransceiverDirection.SENDONLY)
            # Round 5: do-nack is an application-set transceiver
            # property (default FALSE in gstwebrtcbin 1.28); the bin
            # only adds RTX to the answer (_media_add_rtx) and only
            # wires rtprtxsend retransmission when it is TRUE.
            # Without this, NACKs are counted and ignored.
            try:
                transceiver.set_property("do-nack", True)
            except Exception as exc:
                print(f"desktop-stream-gst: peer {self.pid}: "
                      f"do-nack set failed: {exc}", flush=True)
            # Round 5: add an RTX codec-preference alongside H264 so
            # the answer negotiates retransmission. apt must name the
            # H264 payload type this peer will actually send (the
            # first H264 PT in the offer, same choice _link_media
            # makes for the payloader). Without an RTX structure in
            # the preferences, the bin intersects the offer's rtx
            # codec away and NACKs have nothing to answer them.
            prefs = VIDEO_RTP_CAPS
            if self.h264_pt is not None:
                prefs += f",payload=(int){self.h264_pt},packetization-mode=(string)1"
            _caps = Gst.Caps.from_string(prefs)
            _m = re.search(r"a=rtpmap:(\d+) H264/90000",
                           self.offer_text or "")
            _hpt = self.h264_pt if self.h264_pt is not None else (int(_m.group(1)) if _m else 96)
            # Only add RTX when the client offered an rtx codec
            # bound to that same H264 PT (apt=<pt> in its fmtp).
            if re.search(r"a=fmtp:\d+ apt=%d\b" % _hpt,
                         self.offer_text or ""):
                _rtx = Gst.Caps.from_string(
                    "application/x-rtp,media=video,encoding-name=RTX,"
                    "clock-rate=90000,apt=(string)%d" % _hpt)
                _caps.append_structure(
                    _rtx.get_structure(0).copy())
                print(f"desktop-stream-gst: peer {self.pid}: RTX "
                      f"pref added (apt={_hpt})", flush=True)
            transceiver.set_property("codec-preferences", _caps)
            print(f"desktop-stream-gst: peer {self.pid}: m-line "
                  "transceiver armed SENDONLY + H264 prefs",
                  flush=True)
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"transceiver arming failed: {exc}", flush=True)

    def _kf_probe_for(self, where):
        """Round 11: an EVENT_UPSTREAM probe that relays PLI to
        the shared encoder. A client's PLI makes webrtcbin emit
        a GstForceKeyUnit event aimed at the encoder, but the
        chain dead-ends at this peer's appsrc (a source element
        has no sink for upstream events), so before this round
        PLIs were counted by clients and answered by nobody
        (audit: pli 11 -> 56 across one freeze, keyframes
        decoded frozen). The rate limiter in force_keyframe
        coalesces duplicates from both probe points."""
        def _probe(_pad, _info):
            _ev = _info.get_event()
            if _ev is not None and \
                    _ev.type == Gst.EventType.CUSTOM_UPSTREAM:
                _st = _ev.get_structure()
                if _st is not None and \
                        _st.get_name() == "GstForceKeyUnit":
                    CAPTURE.kf_pli_seen += 1
                    if hasattr(self, "diagnostics"):
                        counts = self.diagnostics.force_events
                        counts[where] = counts.get(where, 0) + 1
                    print(f"desktop-stream-gst: [{_ts()}] peer "
                          f"{self.pid}: ForceKeyUnit event at "
                          f"{where} (#{CAPTURE.kf_pli_seen})",
                          flush=True)
                    CAPTURE.force_keyframe("pli")
            return Gst.PadProbeReturn.OK
        return _probe

    def _link_media(self):
        """Request the webrtcbin sink pad for m-line 0 and link
        the payloader to it. Called after set-remote-description:
        the bin has just created (and mid-associated) a
        transceiver for the offer's video m-line, and
        request_new_pad binds the new pad to THAT transceiver
        (its lock-mline path). A pad that exists before any
        description gets its own orphan transceiver instead,
        which never associates: the bin's matcher intersects the
        pad's received caps with the offer's caps, and the
        encoder's payload type / sprop never equal the
        browser's, so the intersection is empty by construction
        (gstwebrtcbin.c _create_and_associate_transceivers)."""
        if self._wb_sink_pad is not None:
            return
        payloader = self.pipeline.get_by_name("payloader")
        # Payload type: the answer lists the browser's offered
        # H264 payload types (102+); a sender must emit one of
        # them or the browser drops every packet as
        # unnegotiated. Point the payloader at the first H264
        # payload type in the offer. The stream's own SPS/PPS
        # ride in-band (config-interval=-1), so the decoder
        # locks onto the encoder's real parameters.
        import re as _re
        _m = _re.search(r"a=rtpmap:(\d+) H264/90000",
                        self.offer_text or "")
        _pt = self.h264_pt if self.h264_pt is not None else (int(_m.group(1)) if _m else 96)
        try:
            payloader.set_property("pt", _pt)
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"payloader pt set failed: {exc}", flush=True)
        print(f"desktop-stream-gst: peer {self.pid}: payloader "
              f"pt={_pt}", flush=True)
        srcpad = payloader.get_static_pad("src")
        self._probe_regs.append((srcpad, srcpad.add_probe(
            Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST,
            self._delivered_probe("pay"))))
        # Round 6 DIAGNOSTIC (temporary): count buffers reaching
        # the payloader output and the webrtcbin sink — the two
        # points that localize a starved branch (tee->queue vs
        # payloader->bin).
        if not getattr(self, "_diag_probes", False):
            self._diag_probes = True

            def _mk(key):
                def _probe(_pad, _info):
                    self.probe_counts[key] += 1
                    return Gst.PadProbeReturn.OK
                return _probe
            self._probe_regs.append((srcpad, srcpad.add_probe(
                Gst.PadProbeType.BUFFER, _mk("pay"))))
        # get_request_pad with the explicit m-line index in the
        # name: request_new_pad parses the number as the m-line
        # serial and binds the pad to that m-line's transceiver.
        pad = self.wb.get_request_pad("sink_0")
        if pad is not None and getattr(self, "_diag_probes", False):
            def _wprobe(_pad, _info):
                self.probe_counts["enc"] += 1
                return Gst.PadProbeReturn.OK
            self._probe_regs.append((pad, pad.add_probe(
                Gst.PadProbeType.BUFFER, _wprobe)))
        if pad is not None:
            self._probe_regs.append((pad, pad.add_probe(
                Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST,
                self._delivered_probe("enc"))))
            # Round 11: primary PLI catch point (see _kf_probe_for).
            self._probe_regs.append((pad, pad.add_probe(
                Gst.PadProbeType.EVENT_UPSTREAM,
                self._kf_probe_for("wb sink pad"))))
        if pad is None:
            print(f"desktop-stream-gst: peer {self.pid}: media "
                  "pad request failed", flush=True)
            return
        res = srcpad.link(pad)
        self._wb_sink_pad = pad
        try:
            _mid = pad.get_property(
                "transceiver").get_property("mid")
        except Exception:
            _mid = "?"
        print(f"desktop-stream-gst: peer {self.pid}: media linked "
              f"to {pad.get_name()} (link={res}), pad transceiver "
              f"mid={_mid}", flush=True)
        # NB: capture registration waits for _on_local_set. The
        # bin lifts the pad's block probe in its caps-event
        # handler, and only if the transceiver's
        # current_direction is already SENDONLY/SENDRECV - which
        # is assigned when the local ANSWER is processed. Media
        # flowing before that sends the one and only caps event
        # too early and the pad stays parked forever.

    def _on_remote_set(self, promise, _user_data=None):
        try:
            promise.wait()
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"set-remote-description wait: {exc}", flush=True)
        if self.dead:
            self._release_lock()
            return
        self._link_media()
        promise2 = Gst.Promise.new_with_change_func(
            self._on_answer_created)
        self.wb.emit("create-answer", None, promise2)

    def _on_answer_created(self, promise, _user_data=None):
        try:
            promise.wait()
            reply = promise.get_reply()
        except Exception as exc:
            self._release_lock()
            self._fail(f"create-answer failed: {exc}")
            return
        if reply is None or not reply.has_field("answer"):
            self._release_lock()
            self._fail("create-answer returned no answer")
            return
        answer = reply.get_value("answer")
        self._answer_sdp_text = answer.sdp.as_text()
        print(f"desktop-stream-gst: peer {self.pid}: answer created",
              flush=True)
        # Round 7: make the answer tell the truth about the
        # stream. webrtcbin builds the answer's H264 fmtp from the
        # OFFER's caps, so it mirrors whatever the client offered
        # (Chromium: profile-level-id=42001f; the iPhone:
        # 640c1f/42e01f) while the shared encoder actually emits
        # Constrained Baseline at level 4.0, 1920x1080 (SPS bytes
        # measured on this host 2026-11-10: 67 42 c0 28, i.e.
        # profile-level-id 42c028; 1080p alone requires level
        # >= 4.0, and the profile differs outright for the
        # iPhone's mirrored High-profile answer). Chromium ignores
        # the fmtp and decodes from the in-band SPS; WKWebView
        # configures its decoder from the SDP and on the real
        # phone decoded ~27 frames then stalled, picture black.
        # Rewrite every profile-level-id in the answer to the
        # encoder's real value, and set THAT as the local
        # description too, so bin state and wire text agree.
        if self.dead:
            return
        observed = CAPTURE.sps
        source = SIZE.get()
        if observed is None or observed[0] != source or CAPTURE.fps != self.fps:
            if time.monotonic() - self.created_at > 8:
                self._fail("no matching native encoder SPS")
            else:
                GLib.timeout_add(50, self._on_answer_created, promise)
            return
        profile_level = observed[1]
        self.answer_level = int(profile_level[4:], 16)
        if self.fps == 60:
            if (self.encoded_size != source or not profile_level.startswith("42")
                    or self.answer_level > self.max_level):
                self.native_rejected()
                return
            _rew = answer_60(self._answer_sdp_text, self.h264_pt, profile_level)
            if _rew is None:
                self._fail("no compatible H.264 payload in answer")
                return
            _n = 1
        else:
            pt = self.pipeline.get_by_name("payloader").get_property("pt")
            _rew = answer_30(self._answer_sdp_text, pt, profile_level)
            if _rew is None:
                self._fail("no matching H.264 payload in native answer")
                return
            _n = 1
        if _n:
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                  f"answer profile-level-id rewritten x{_n} "
                  f"to {profile_level}", flush=True)
            self._answer_sdp_text = _rew
            _ret2, _sdp2 = GstSdp.SDPMessage.new_from_text(_rew)
            if _ret2 != GstSdp.SDPResult.OK or _sdp2 is None:
                self._fail("could not parse native H.264 answer")
                return
            answer = GstWebRTC.WebRTCSessionDescription.new(
                GstWebRTC.WebRTCSDPType.ANSWER, _sdp2)
        # Round 13: the permanent SSRC fix, server-side (Fable
        # consult 2 mechanism 1, CONFIRMED by James's b12 phone
        # test 2026-11-10: pr2 read ss:X under the page-side strip
        # and the picture appeared for the first time). webrtcbin's
        # answer names an SSRC the wire does not carry, so the
        # client decodes on an unsignalled default stream with no
        # sink wired to the track. Drop every a=ssrc: /
        # a=ssrc-group: line from the answer text: with nothing
        # signalled, libwebrtc binds whatever arrives on the
        # m-line to the lone video receiver. The round-12 page
        # strip is retired in b13; this is the only strip now and
        # it applies to every peer. It runs AFTER the profile
        # rewrite above and edits only the text handed to the
        # page (_answer_sdp_text); the local description keeps
        # the profile-rewritten SDPMessage exactly as before.
        _ssrc_re = re.compile(r"^a=ssrc(-group)?:")
        _lines = self._answer_sdp_text.split("\r\n")
        _kept = [ln for ln in _lines if not _ssrc_re.match(ln)]
        _nssrc = len(_lines) - len(_kept)
        if _nssrc:
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                  f"answer SSRC lines stripped x{_nssrc} "
                  "(round 13, server-side)", flush=True)
            self._answer_sdp_text = "\r\n".join(_kept)
        _vid = []
        _inv = False
        for _ln in self._answer_sdp_text.split("\r\n"):
            if _ln.startswith("m="):
                _inv = _ln.startswith("m=video")
            if _inv and (_ln.startswith("a=send") or
                         _ln.startswith("a=recv") or
                         _ln.startswith("a=inactive") or
                         _ln.startswith("a=mid") or
                         _ln.startswith("a=ssrc") or
                         _ln.startswith("a=rtpmap") or
                         _ln.startswith("a=setup")):
                _vid.append(_ln)
        print(f"desktop-stream-gst: peer {self.pid}: answer video: "
              + " | ".join(_vid[:8]), flush=True)
        # Round 6: full answer fmtp lines (profile-level-id /
        # packetization-mode actually sent to the client) — the
        # negotiation evidence the black-screen diagnosis needs.
        _afmtp = [ln for ln in self._answer_sdp_text.split("\r\n")
                  if ln.startswith("a=fmtp:")]
        if _afmtp:
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
                  "answer fmtp: " + " | ".join(_afmtp[:6]),
                  flush=True)
        # set-local-description MUST use a change func: interrupting
        # a bare Gst.Promise from inside another promise callback
        # deadlocks against webrtcbin's task thread (measured: the
        # interrupt promise never fires when waited on inline).
        promise3 = Gst.Promise.new_with_change_func(self._on_local_set)
        self.wb.emit("set-local-description", answer, promise3)

    def _on_local_set(self, promise, _user_data=None):
        try:
            promise.wait()
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"set-local-description: {exc}", flush=True)
        self._release_lock()
        if self.dead:
            return
        CAPTURE.register(self)
        # Round 11: attach the media branch only now (see
        # offer_handler): pipeline built, answer processed, so
        # the first AU this peer receives is the forced IDR
        # below, not whatever the shared stream happened to be
        # mid-GOP in.
        self._attach_branch()
        # Round 11: a joining peer gets an IDR at the head of
        # its stream, not at the next GOP boundary (up to 2s
        # away), and its opening PLIs deserve an answer.
        CAPTURE.force_keyframe("join")
        if len(self._candidates) >= 3:
            self._resolve()
        elif self._candidates:
            GLib.timeout_add(1200, self._resolve_floor)
        else:
            GLib.timeout_add(2000, self._resolve_floor)
    def _resolve_floor(self):
        self._resolve()
        return False

    def _resolve(self):
        if self.resolved or self.dead:
            return
        if self._answer_sdp_text is None:
            return
        size = SIZE.get()
        if self.fps == 60 and (self.encoded_size != size or CAPTURE.sps is None
                               or CAPTURE.sps[0] != size or CAPTURE.fps != 60):
            self.native_rejected()
            return
        self.resolved = True
        payload = {"sdp": self._inject_candidates(self._answer_sdp_text),
                   "type": "answer", "pid": self.pid, "fps": self.fps,
                   "encoded_width": size[0], "encoded_height": size[1],
                   "desktop_width": size[0], "desktop_height": size[1],
                   "replace_peer_token": self.replace_peer_token,
                   "peer_token": self.peer_token}
        loop = LOOP_REF[0]
        if loop is not None:
            loop.call_soon_threadsafe(self._deliver, payload)

    def _deliver(self, payload):
        with PEERS_LOCK:
            if self.dead or self.fut.done():
                return
            PEERS[self.pid] = self
        self.fut.set_result(payload)

    def _fail(self, why):
        print(f"desktop-stream-gst: peer {self.pid} failed: {why}",
              flush=True)
        self._release_lock()
        loop = LOOP_REF[0]
        if loop is not None and not self.fut.done():
            loop.call_soon_threadsafe(
                lambda: not self.fut.done() and self.fut.set_result(
                    {"error": why}))
        self.teardown()

    def add_remote_candidate(self, candidate, mlineindex):
        """Trickled browser candidate (POST /offer/candidate)."""
        try:
            self.wb.emit("add-ice-candidate", int(mlineindex),
                         candidate)
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"add-ice-candidate: {exc}", flush=True)

    def _on_data_channel(self, _wb, channel):
        # Legacy path: the round-4 page creates no datachannel, so
        # this never fires for it. Kept (and now counted/logged) so
        # any older cached page is still diagnosable.
        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
              "datachannel opened by client (legacy input path)",
              flush=True)

        def on_message(_ch, message):
            try:
                ev = json.loads(message)
            except Exception:
                return
            self._dc_msgs += 1
            _input_count("dc", ev)
            if self._dc_msgs == 1 or self._dc_msgs % 100 == 0:
                print(f"desktop-stream-gst: [{_ts()}] peer "
                      f"{self.pid}: dc input msgs={self._dc_msgs} "
                      f"last={ev.get('t') if isinstance(ev, dict) else '?'}",
                      flush=True)
            INJECTOR.push(ev)
        self._sig_regs.append((channel, channel.connect(
            "on-message-string", on_message)))

    def _on_conn_state(self, _wb, _pspec):
        state = self.wb.props.connection_state
        if state == GstWebRTC.WebRTCPeerConnectionState.CONNECTED \
                and not self._connected:
            self._connected = True  # LEAKFIX: disarms the watchdog
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid} "
                  f"CONNECTED after "
                  f"{time.monotonic() - self.created_at:.1f}s",
                  flush=True)
        if state in (GstWebRTC.WebRTCPeerConnectionState.FAILED,
                     GstWebRTC.WebRTCPeerConnectionState.CLOSED):
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid} "
                  f"conn {state}, tearing down", flush=True)
            GLib.timeout_add_seconds(1, self._teardown_idle)

    def _on_bus_message(self, _bus, msg):
        if msg.type == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            # NOTE (round 4): an SCTP association error here is, in
            # the measured log, a teardown artifact as often as a
            # cause: it fires when the client closes the association
            # (Refresh, page close) in Chromium sessions whose input
            # and video worked. It is logged with a timestamp so its
            # position in the peer's life is visible, but on its own
            # it does not prove SCTP killed a live session.
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid} "
                  f"pipeline error: {err} ({dbg})", flush=True)
            GLib.idle_add(self._teardown_idle)

    def _teardown_idle(self):
        self.teardown()
        return False

    def teardown(self):
        with self._watchdog_lock:
            if self.dead:
                return
            self.dead = True
            self.rate_watchdog.reset()
            self._watchdog_keyframe_pending = False
            self._watchdog_idr = None
        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
              f"teardown after {time.monotonic() - self.created_at:.1f}s, "
              f"pushed={self.pushed} flow_bad={self.flow_bad} "
              f"dc_msgs={self._dc_msgs}", flush=True)
        self._release_lock()
        CAPTURE.unregister(self)
        with PEERS_LOCK:
            PEERS.pop(self.pid, None)
        # Round 6 teardown ordering (the crash fix's other half):
        # (1) unlink the branch ghost pad from the payloader so
        # this peer's pipeline stops receiving; (2) remove the
        # branch from the shared pipeline under a tee pad block,
        # so the encoder's fan-out is never mid-buffer into a
        # dying branch; (3) brief drain; (4) NULL this peer's
        # pipeline (payloader + webrtcbin only — no NVENC session
        # is created or destroyed here anymore).
        self._detach_branch()
        GLib.idle_add(release_rate, self)
        self.appsrc = None
        # Round 7 (second root): the pad probes and the
        # webrtcbin/data-channel signal handlers are C-side
        # registrations whose closures hold this peer (probe data
        # and signal closures keep the bound methods/closures
        # alive; the peer holds the pipeline; the pipeline holds
        # the pads and the bin). That cycle is invisible to
        # CPython's GC, so without removing them the pipeline was
        # never finalized and each dead peer kept ~2 fds after
        # settle (its NiceAgent UPnP TCP connections to the
        # router, its bus poll eventfd). Remove them all here,
        # deterministically, before the NULL below.
        for _pad, _probe_id in self._probe_regs:
            try:
                _pad.remove_probe(_probe_id)
            except Exception:
                pass
        self._probe_regs = []
        for _obj, _handler_id in self._sig_regs:
            try:
                _obj.disconnect(_handler_id)
            except Exception:
                pass
        self._sig_regs = []
        # Round 7 (the fd leak): the bus signal watch is a C-side
        # root that keeps every dead peer's pipeline alive forever.
        # The GLib main context holds the watch source; the source
        # holds the bus; the bus's "message" handler list holds
        # this Peer (a bound method); the Peer holds the pipeline.
        # Reachable from C the whole graph, Python's GC can never
        # finalize the pipeline, so each dead peer kept its full
        # webrtcbin/NiceAgent socket set (~48 fds measured: ICE
        # UDP/TCP listeners on every interface, UPnP/SSDP sockets,
        # TCP connections to the router's UPnP/GENA endpoints):
        # 10 churn cycles took the service 211 -> 690 fds, still
        # 687 after a 30s settle. Remove the watch and disconnect
        # the handler BEFORE nulling, drop the element/pad refs,
        # then force a collection so finalization happens here,
        # deterministically, not whenever the allocator gets to it.
        _bus = getattr(self, "_bus", None)
        if _bus is not None:
            self._bus = None
            try:
                _bus.remove_signal_watch()
            except Exception:
                pass
            _hid = getattr(self, "_bus_handler", None)
            if _hid:
                self._bus_handler = None
                try:
                    _bus.disconnect(_hid)
                except Exception:
                    pass
        self._wb_sink_pad = None
        time.sleep(0.15)
        if self.pipeline is not None:
            try:
                self.pipeline.set_state(Gst.State.NULL)
            except Exception:
                pass
            self.pipeline = None
        self.wb = None
        # Drop the agent wrappers only now, after NULL (see the
        # parking note in build()): their toggle reference goes
        # away, the GstWebRTCNice finalizes, and its private
        # GMainContext closes its eventfd.
        self._ice_agent = None
        self._nice_agent = None
        gc.collect()


_GST_LOCK = threading.Lock()


# ---------------------------------------------------------------- http


async def index_handler(request):
    # Round 6: the page must NEVER be cacheable. web.FileResponse
    # serves ETag/Last-Modified and answers If-None-Match with 304;
    # a WKWebView (or the Space's iframe) holding a stale page across
    # builds shows exactly the round-5 symptom: an old stats line
    # with no build tag on a healthy new stream. Read the file fresh
    # and pin no-store on every response.
    if PAGE_FILE.exists():
        return web.Response(
            body=PAGE_FILE.read_bytes(),
            content_type="text/html",
            headers={"Cache-Control": "no-store, no-cache, "
                                      "must-revalidate, max-age=0",
                     "Pragma": "no-cache",
                     "Expires": "0"})
    return web.Response(text="page.html missing", status=500)


async def state_handler(request):
    with PEERS_LOCK:
        peer_list = list(PEERS.values())
    with INPUT_LOCK:
        inp = dict(INPUT_STATS)
        by_type = dict(inp.pop("by_type"))
    last_age = None
    if inp["last_input_at"]:
        last_age = round(time.monotonic() - inp["last_input_at"], 1)
    return web.json_response({
        "engine": "gstreamer-webrtcbin",
        "build": BUILD,
        "encoder": "nvh264enc",
        "fps": CAPTURE.fps,
        "capture": CAPTURE.state,
        "error": CAPTURE.error,
        "stream_size": list(SIZE.get()),
        "peers": len(peer_list),
        "port": PORT,
        # round-4 diagnostics
        "capture_frames": CAPTURE.frames,
        "pending": len(CAPTURE._pending),
        "pace_ticks": CAPTURE.pace_ticks,
        "keepalive_pushes": CAPTURE.keepalive_pushes,
        "pace_drops": CAPTURE._pacedrops,
        "pace_early_ticks": CAPTURE._frame_pacer.early_ticks,
        "pace_missed_slots": CAPTURE._frame_pacer.missed_slots,
        # round-6 shared-encoder diagnostics
        "shared_enc": {"pushed": CAPTURE.enc_pushed,
                       "flow_bad": CAPTURE.enc_flow_bad,
                       "kf_forced": CAPTURE.kf_forced,
                       "kf_pli_seen": CAPTURE.kf_pli_seen,
                       "probes": CAPTURE.enc_probes},
        "input": {**inp, "by_type": by_type,
                  "last_input_age_s": last_age},
        "peer_stats": [{
            "pid": p.pid,
            "age_s": round(time.monotonic() - p.created_at, 1),
            "pushed": p.pushed,
            "flow_bad": p.flow_bad,
            "dc_msgs": p._dc_msgs,
            "probes": p.probe_counts,
            "peer_token": p.peer_token,
            "delivered_frames": dict(p.delivered_frames),
            "rate_watchdog": p.rate_stats,
            "diagnostics": p.diagnostics.snapshot if hasattr(p, "diagnostics") else {},
        } for p in peer_list],
    })


async def candidate_handler(request):
    params = await request.json()
    cand = params.get("candidate") or ""
    if cand:
        with PEERS_LOCK:
            targets = list(PEERS.values())
        for peer in targets:
            GLib.idle_add(peer.add_remote_candidate, cand,
                          params.get("sdpMLineIndex") or 0)
    return web.json_response({"ok": True})


WS_SEQ = [0]
KEY_CODES = {"Enter": 28, "Esc": 1, "Backspace": 14,
             "ArrowUp": 103, "ArrowDown": 108, "ArrowLeft": 105, "ArrowRight": 106}
POINTER_EVENTS = ("rel", "point", "tap", "tap2", "down", "up", "click")


def keyboard_action(ev):
    if ev["t"] == "type":
        value = ev.get("text")
        if (isinstance(value, str) and 0 < len(value) <= 240
                and all(" " <= c <= "~" or c in "\n\t" for c in value)):
            return {"do": "type", "text": value, "literal": True}
    else:
        key = ev.get("key")
        code = KEY_CODES.get(key) if isinstance(key, str) else None
        if code is not None:
            return {"do": "key", "keys": f"{code}:1 {code}:0"}
    return None


async def input_ws_handler(request):
    # Round-4 primary (only) input transport. Fully logged: connect,
    # a running count every 100 messages, and a disconnect summary,
    # so the next phone session can be diagnosed from stream.log
    # alone (previously this handler logged nothing at all).
    WS_SEQ[0] += 1
    sid = WS_SEQ[0]
    ws = web.WebSocketResponse()
    await ws.prepare(request)
    with INPUT_LOCK:
        INPUT_STATS["ws_sessions"] += 1
        INPUT_STATS["ws_active"] += 1
    t0 = time.monotonic()
    count = 0
    last_type = None
    _ua = (request.query.get("ua") or
           request.headers.get("User-Agent", ""))[:160]
    print(f"desktop-stream-gst: [{_ts()}] input-ws #{sid} connected "
          f"from {request.remote} ua={_ua!r}", flush=True)
    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    ev = json.loads(msg.data)
                except Exception:
                    with INPUT_LOCK:
                        INPUT_STATS["ws_bad"] += 1
                    continue
                kind = ev.get("t") if isinstance(ev, dict) else None
                if kind not in (*POINTER_EVENTS, "type", "key"):
                    continue
                count += 1
                last_type = kind
                _input_count("ws", ev)
                if count == 1 or count % 100 == 0:
                    print(f"desktop-stream-gst: [{_ts()}] input-ws "
                          f"#{sid} msgs={count} last={last_type}",
                          flush=True)
                if kind in ("type", "key"):
                    action = keyboard_action(ev)
                    ok = False
                    if action is not None:
                        result = Future()
                        INJECTOR.push({"t": "keyboard", "action": action, "result": result})
                        ok = await asyncio.wrap_future(result)
                    await ws.send_json({"t": "keyboard-result", "ok": ok})
                else:
                    INJECTOR.push({**ev, "sid": sid})
    finally:
        INJECTOR.push({"t": "disconnect", "sid": sid})
        with INPUT_LOCK:
            INPUT_STATS["ws_active"] -= 1
        print(f"desktop-stream-gst: [{_ts()}] input-ws #{sid} "
              f"disconnected after {time.monotonic() - t0:.1f}s, "
              f"msgs={count} last={last_type}", flush=True)
    return ws


def release_rate(peer):
    old = RATES.release(peer)
    if old is not None:
        if old.fps == 60 and old.encoded_size != SIZE.get():
            if select_60(old.offer_text, SIZE.get(), payload=old.h264_pt) is None:
                old.native_rejected()
                return False
            old.encoded_size = SIZE.get()
        CAPTURE.set_rate(old.fps, old.encoded_size)
        CAPTURE.force_keyframe("rate rollback")
    elif not RATES.peers:
        CAPTURE.set_rate(FPS)
    return False


def build_offer(peer):
    try:
        if not peer.dead:
            peer.build()
    except Exception as exc:
        GLib.idle_add(peer._fail, str(exc))


def begin_offer(peer, pid, proof):
    if peer.dead or peer.fut.cancelled():
        return False
    if peer.fps == 60:
        choice = select_60(peer.offer_text, SIZE.get())
        if choice is None:
            peer.reject_offer("receiver cannot decode the native capture at 60 fps", 422)
            return False
        peer.h264_pt, peer.encoded_size, peer.max_level = choice
    try:
        RATES.reserve(peer, pid, proof)
    except RateConflict as exc:
        peer.reject_offer(str(exc), 409)
        return False
    try:
        CAPTURE.set_rate(peer.fps, peer.encoded_size)
        threading.Thread(target=build_offer, args=(peer,), daemon=True).start()
    except Exception as exc:
        peer._fail(str(exc))
    return False


def release_on_glib(pid, proof, fut):
    # Serialize retirement with admission, including the rate rollback.
    try:
        peer = RATES.authenticated_peer(pid, proof)
        if peer is not None:
            try:
                peer.teardown()
            finally:
                if peer.dead:
                    release_rate(peer)
        status = 204
    except RateConflict:
        status = 403
    except Exception:
        status = 500

    def finish():
        if not fut.done():
            fut.set_result(status)
    fut.get_loop().call_soon_threadsafe(finish)
    return False


async def release_handler(request):
    try:
        pid, proof = peer_reference(await request.json(), "pid")
    except ValueError:
        return web.json_response({"error": "invalid peer reference"}, status=400)
    fut = asyncio.get_running_loop().create_future()
    GLib.idle_add(release_on_glib, pid, proof, fut)
    return web.Response(status=await fut)


async def offer_handler(request):
    try:
        params = await request.json()
        fps, pid, proof = offer_options(params)
    except ValueError:
        return web.json_response({"error": "invalid SDP, fps or replacement reference"}, status=400)
    loop = asyncio.get_running_loop()
    LOOP_REF[0] = loop
    fut = loop.create_future()
    peer = Peer(params["sdp"], fut, fps)
    GLib.idle_add(begin_offer, peer, pid, proof)
    try:
        result = await fut
    except asyncio.CancelledError:
        GLib.idle_add(peer._teardown_idle)
        raise
    status = result.pop("_status", 500 if "error" in result else 200)
    return web.json_response(result, status=status)


class _GLibLoop(threading.Thread):
    """Dedicated GLib MainLoop. Portal D-Bus calls (blocking
    MainLoop.run) happen inside this thread's callbacks; nesting via
    MainContext iteration is what makes that work. Gst callbacks and
    every idle_add/timeout_add in this file land on the thread-default
    context this loop pumps."""

    def run(self):
        GLib.MainContext.default().push_thread_default()
        self.loop = GLib.MainLoop()

        GLib.idle_add(lambda: (CAPTURE.start(), False)[1])
        self.loop.run()


GLIB_THREAD = None


def main():
    global GLIB_THREAD
    Gst.init(None)
    GLIB_THREAD = _GLibLoop(daemon=True)
    GLIB_THREAD.start()
    app = web.Application()
    app.router.add_get("/", index_handler)
    app.router.add_get("/state", state_handler)
    app.router.add_post("/offer", offer_handler)
    app.router.add_post("/offer/release", release_handler)
    app.router.add_post("/offer/candidate", candidate_handler)
    app.router.add_get("/input-ws", input_ws_handler)
    print(f"desktop-stream-gst: serving on http://{HOST}:{PORT}",
          flush=True)
    web.run_app(app, host=HOST, port=PORT, print=None)


if __name__ == "__main__":
    main()
