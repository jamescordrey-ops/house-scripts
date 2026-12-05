#!/usr/bin/env python3
"""ScreenCast portal capture, shared NVENC video and per-peer WebRTC.

The HTTP listener stays up while capture is idle. Input uses /input-ws and
runs on a separate worker to keep desktop I/O out of the signaling loop.
"""
import asyncio
import ctypes
import json
import re
import os
import socket
import math
from concurrent.futures import Future
from contextlib import ExitStack, contextmanager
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
BITRATE = 8000
BUILD = "b27-r2-native"
PEER_CONNECT_DEADLINE_S = 30
PEER_DISCONNECT_GRACE_S = 15
IDLE_AFTER_S = 420


def _ts():
    return time.strftime("%H:%M:%S")


INPUT_STATS = {
    "ws_sessions": 0,      # total /input-ws connections accepted
    "ws_active": 0,        # currently connected
    "ws_msgs": 0,          # total ws input messages pushed
    "ws_bad": 0,           # unparseable ws messages
    "motion_flushes": 0,   # successful pointer dispatches
    "last_input_at": 0.0,  # monotonic time of the last input push
    "by_type": {},         # event "t" -> count
}
INPUT_LOCK = threading.Lock()


def _input_count(ev):
    with INPUT_LOCK:
        INPUT_STATS["ws_msgs"] += 1
        INPUT_STATS["last_input_at"] = time.monotonic()
        kind = ev["t"]
        by_type = INPUT_STATS["by_type"]
        by_type[kind] = by_type.get(kind, 0) + 1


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
    """One ScreenCast portal session for the capture pipeline."""

    def __init__(self):
        self.session = None
        self.node_id = None
        self.state = "idle"
        self.error = None
        self.bus = None
        self.counter = 0
        self.subscriptions = []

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

        self.subscriptions.append(self.bus.signal_subscribe(
            DEST, REQ, "Response", path, None,
            Gio.DBusSignalFlags.NONE, on_signal))
        self.bus.call_sync(DEST, OBJ, SC, method, params(token), None,
                           Gio.DBusCallFlags.NONE, 10000, None)

        def timeout():
            timer[0] = 0
            loop.quit()
            return False

        if "code" not in outcome:
            timer[0] = GLib.timeout_add_seconds(30, timeout)
            loop.run()
        if timer[0]:
            GLib.source_remove(timer[0])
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
        self.bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
        self.sender = self.bus.get_unique_name().replace(":", "").replace(".", "_")
        results = self._request("CreateSession", lambda tok: GLib.Variant(
            "(a{sv})", ({
                "handle_token": GLib.Variant("s", tok),
                "session_handle_token": GLib.Variant("s", f"desktopstreamgst{self.counter}"),
            },)))
        session = self.session = results["session_handle"]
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
            self.close()
            self.state = "error"
            self.error = str(exc)
            print(f"desktop-stream-gst: session failed: {exc}", flush=True)
            return False
        finally:
            # Keep all request subscriptions installed through Start.
            # Unsubscribing between requests broke response delivery on the PC.
            for sub_id in self.subscriptions:
                self.bus.signal_unsubscribe(sub_id)
            self.subscriptions.clear()

    def close(self):
        session, self.session = self.session, None
        self.node_id = None
        self.state = "idle"
        if session is not None:
            try:
                self.bus.call_sync(DEST, session, "org.freedesktop.portal.Session",
                                   "Close", None, None, Gio.DBusCallFlags.NONE,
                                   3000, None)
            except Exception as exc:
                print(f"desktop-stream-gst: portal close failed: {exc}", flush=True)

    def open_remote_fd(self):
        """Get the PipeWire remote fd for a new capture pipeline."""
        res, fd_list = self.bus.call_with_unix_fd_list_sync(
            DEST, OBJ, SC, "OpenPipeWireRemote",
            GLib.Variant("(oa{sv})", (self.session, {})), None,
            Gio.DBusCallFlags.NONE, 10000, None, None)
        (handle,) = res.unpack()
        return fd_list.get(handle)


PORTAL = Portal()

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
        for _ in range(2):
            try:
                if self.abs_sock is None:
                    self.abs_sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                    self.abs_sock.settimeout(0.5)
                    self.abs_sock.connect(str(ABS_SOCK))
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
        return False

    def _abs_flush(self, x, y, *, fallback=True):
        ok = self._abs_move(x, y)
        if not ok and fallback:
            ok = self._drive([{"do": "glide_to", "x": x, "y": y}])
        if ok:
            with INPUT_LOCK:
                INPUT_STATS["motion_flushes"] += 1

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
        except (OSError, ValueError, KeyError, TypeError):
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
            return True
        except Exception as exc:
            print(f"desktop-stream: drive {steps} failed: {exc}", flush=True)
            return False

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
            w, h = SIZE.get()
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
                        x = float(ev.get("dx", 0)) * self.SCALE
                        y = float(ev.get("dy", 0)) * self.SCALE
                        if math.isfinite(x) and math.isfinite(y):
                            dx += x
                            dy += y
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
        if (dx == 0 and dy == 0) or not (math.isfinite(dx) and math.isfinite(dy)):
            return
        self.pos[0] = min(max(self.pos[0] + dx, 0.0), w - 1.0)
        self.pos[1] = min(max(self.pos[1] + dy, 0.0), h - 1.0)
        self._abs_flush(*self.pos, fallback=fallback)


INJECTOR = InputInjector()


def _disable_ice_upnp(wb):
    # Older webrtcbin keeps its default ICE agent's floating reference.
    # PyGObject sinks it on property access, leaving the bin with a dangling
    # pointer when the wrapper dies. Read both properties as native refs.
    gobject = ctypes.CDLL("libgobject-2.0.so.0")
    gobject.g_object_get.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
    gobject.g_object_set.argtypes = (ctypes.c_void_p, ctypes.c_char_p)
    gobject.g_object_unref.argtypes = (ctypes.c_void_p,)
    for function in (gobject.g_object_get, gobject.g_object_set, gobject.g_object_unref):
        function.restype = None
    capsule_pointer = ctypes.pythonapi.PyCapsule_GetPointer
    capsule_pointer.argtypes = (ctypes.py_object, ctypes.c_char_p)
    capsule_pointer.restype = ctypes.c_void_p
    ice, nice = ctypes.c_void_p(), ctypes.c_void_p()
    try:
        gobject.g_object_get(capsule_pointer(wb.__gpointer__, None), b"ice-agent",
                             ctypes.byref(ice), None)
        if ice:
            gobject.g_object_get(ice, b"agent", ctypes.byref(nice), None)
        if nice:
            gobject.g_object_set(nice, b"upnp", ctypes.c_int(0), None)
    finally:
        for agent in (nice, ice):
            if agent:
                gobject.g_object_unref(agent)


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


# Keep only the newest raw portal sample. NVENC converts BGRA on the GPU.
CAPTURE_DESC = (
    "pipewiresrc name=src do-timestamp=true "
    "! videoconvert ! video/x-raw,format=BGRA "
    "! appsink name=sink emit-signals=true max-buffers=1 "
    "drop=true sync=false"
)

SHARED_ENC_DESC = (
    "appsrc name=shsrc is-live=true format=time do-timestamp=false "
    "block=false max-buffers=2 max-bytes=0 leaky-type=downstream "
    "! queue max-size-buffers=2 leaky=downstream "
    "! nvh264enc name=shenc bitrate={bitrate} gop-size=300 "
    "! h264parse config-interval=-1 "
    "! tee name=shtee allow-not-linked=true "
    "shtee. ! queue ! fakesink name=shpark sync=false "
    "shtee. ! queue name=brq max-size-buffers=8 leaky=downstream "
    "! appsink name=brsink emit-signals=true max-buffers=2 drop=true sync=false"
)

# A stalled or unconnected peer must not accumulate an unbounded AU queue.
SEND_DESC = (
    "appsrc name=mysrc is-live=true format=time do-timestamp=false "
    "block=false max-buffers=120 max-bytes=0 leaky-type=downstream "
    "! queue name=peerq max-size-buffers=8 leaky=downstream "
    "! rtph264pay name=payloader config-interval=-1 pt=96 mtu=1200 "
    "aggregate-mode=zero-latency "
    "webrtcbin name=wb"
)

# Let webrtcbin intersect these caps with the payload types in the offer.
VIDEO_RTP_CAPS = (
    "application/x-rtp,media=video,encoding-name=H264,"
    "clock-rate=90000")


class Capture:
    """Own the shared video pipelines and their viewer leases on GLib."""

    def __init__(self):
        self._capture_writer = globals().get("_capture_writer")
        if not callable(self._capture_writer):
            # The frozen pacing harness executes only this class.
            from contextlib import nullcontext
            self._capture_writer = lambda: nullcontext(True)
        self.pipeline = None
        self.state = "idle"
        self.error = None
        self.viewers = set()
        self.waiting = set()
        self.starting = False
        self.idle_id = self.pace_id = self.retry_id = 0
        self.capture_fd = None
        self.kf_pending = set()
        self.kf_source = 0
        self.caps = None
        self.peers = set()
        self.lock = threading.Lock()
        self.frames = 0
        self._last_sample = None
        self._latest_seq = 0        # PROD-VIDEO: newest-sample pacing
        self._pushed_seq = 0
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
        self._frame_pacer = FramePacer(FPS)
        self.keepalive_pushes = 0
        # round-6 shared encoder state (see the reshape note above)
        self.enc_pipeline = None
        self.enc_src = None         # the shared pipeline's appsrc
        self.kf_last = 0.0          # monotonic of last forced keyframe
        self.kf_forced = 0
        self.kf_pli_seen = 0
        self.enc_pushed = 0
        self.enc_flow_bad = 0
        self.enc_probes = {"appsrc": 0, "enc": 0}
        self.enc_size_gen = -1      # SIZE.gen the encoder was built
        # for; a mismatch triggers a quiet encoder rebuild
        self.branch_sinks = {}

    def admit(self, peer):
        if peer.dead:
            return False
        self.viewers.add(peer)
        self.waiting.add(peer)
        if self.idle_id:
            GLib.source_remove(self.idle_id)
            self.idle_id = 0
        if self.starting:
            return False
        if self.retry_id:
            GLib.source_remove(self.retry_id)
            self.retry_id = 0
        self.start()
        return False

    def release(self, peer):
        self.viewers.discard(peer)
        self.waiting.discard(peer)
        self.kf_pending.discard(peer)
        if not self.viewers and not self.idle_id:
            self.idle_id = GLib.timeout_add_seconds(IDLE_AFTER_S, self.idle)

    def idle(self):
        self.idle_id = 0
        if self.viewers:
            return False
        self.stop()
        return False

    def start(self):
        if self.starting or not self.viewers:
            return
        self.starting = True
        try:
            if self.pipeline is None:
                self.start_capture()
            if self.enc_pipeline is None:
                self._build_shared()
            if self.enc_pipeline is None:
                raise RuntimeError("shared encoder unavailable")
            self.state, self.error = "live", None
            if self.kf_pending and not self.kf_source:
                self._flush_keyframes()
            if not self.pace_id:
                self.pace_id = GLib.timeout_add(8 if self.fps == 60 else 33, self._pace_tick)
            waiting, self.waiting = self.waiting, set()
            for peer in waiting:
                if not peer.dead:
                    peer.build()
        except Exception as exc:
            self.state, self.error = "error", str(exc)
            print(f"desktop-stream-gst: capture start failed: {exc}", flush=True)
            if self.pipeline is None:
                self.close_capture()
                PORTAL.close()
            for peer in list(self.waiting):
                peer._fail(self.error)
            if self.viewers:
                self.retry_id = GLib.timeout_add_seconds(5, self.retry)
        finally:
            self.starting = False

    def start_capture(self):
        if not PORTAL.ensure_session():
            raise RuntimeError(PORTAL.error or "portal session unavailable")
        self.capture_fd = PORTAL.open_remote_fd()
        pipeline = Gst.parse_launch(CAPTURE_DESC)
        src = pipeline.get_by_name("src")
        src.set_property("fd", self.capture_fd)
        if src.find_property("path"):
            src.set_property("path", str(PORTAL.node_id))
        elif src.find_property("target-object"):
            src.set_property("target-object", str(PORTAL.node_id))
        pipeline.get_by_name("sink").connect("new-sample", self._on_sample)
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        bus.connect("message", self._on_message)
        self.pipeline = pipeline
        if pipeline.set_state(Gst.State.PLAYING) == Gst.StateChangeReturn.FAILURE:
            self.close_capture()
            raise RuntimeError("capture pipeline failed to reach PLAYING")
        print("desktop-stream-gst: capture pipeline live", flush=True)

    @staticmethod
    def stop_pipeline(pipeline):
        if pipeline is not None:
            pipeline.get_bus().remove_signal_watch()
            pipeline.set_state(Gst.State.NULL)

    def close_capture(self):
        pipeline, self.pipeline = self.pipeline, None
        self.stop_pipeline(pipeline)
        if self.capture_fd is not None:
            os.close(self.capture_fd)
            self.capture_fd = None
        self._last_sample = None
        self._pushed_seq = self._latest_seq
        self._caps_announced = False
        self.caps = None

    def close_encoder(self):
        pipe, self.enc_pipeline = self.enc_pipeline, None
        self.enc_src = None
        self.stop_pipeline(pipe)

    def stop(self):
        for source in (self.retry_id, self.pace_id, self.kf_source):
            if source:
                GLib.source_remove(source)
        self.retry_id = self.pace_id = self.kf_source = 0
        self.kf_pending.clear()
        self.close_capture()
        self.close_encoder()
        PORTAL.close()
        self._frame_pacer = FramePacer(FPS)
        self.state, self.error = "idle", None

    def retry(self):
        self.retry_id = 0
        self.start()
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
        if self.enc_pipeline is not None:
            return
        pipe = bus = None
        try:
            pipe = Gst.parse_launch(
                SHARED_ENC_DESC.format(bitrate=BITRATE))
            src = pipe.get_by_name("shsrc")
            self.enc_size_gen = SIZE.gen
            # Portal pixel-aspect-ratio broke NVENC's buffer layout. Use fixed caps.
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
            for prop, val in (("preset", "p4"),
                              ("tune", "ultra-low-latency"),
                              ("zerolatency", True),
                              ("rc-mode", "cbr"),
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
            _bsink = pipe.get_by_name("brsink")
            if _bsink is not None:
                _bsink.connect("new-sample", self._on_branch_sample)
            watched_bus = pipe.get_bus()
            watched_bus.add_signal_watch()
            bus = watched_bus
            bus.connect("message", self._on_enc_message)
            ret = pipe.set_state(Gst.State.PLAYING)
            if ret == Gst.StateChangeReturn.FAILURE:
                raise RuntimeError("encoder pipeline failed to reach PLAYING")
            self.enc_pipeline = pipe
            self.enc_src = src
            self.media_clock.reset()
            print("desktop-stream-gst: shared encoder live "
                  "(one NVENC session for the service)", flush=True)
        except Exception as exc:
            if bus is not None:
                bus.remove_signal_watch()
            if pipe is not None:
                pipe.set_state(Gst.State.NULL)
            print(f"desktop-stream-gst: shared encoder build "
                  f"failed: {exc}", flush=True)

    def request_keyframe(self, peer):
        if not peer.dead:
            self.kf_pending.add(peer)
            if not self.kf_source:
                self._flush_keyframes()
        return False

    def _flush_keyframes(self):
        self.kf_source = 0
        if not self.kf_pending or self.enc_pipeline is None:
            return False
        now = time.monotonic()
        wait = self.kf_last + 0.4 - now
        if wait > 0:
            self.kf_source = GLib.timeout_add(math.ceil(wait * 1000), self._flush_keyframes)
            return False
        self.kf_pending.clear()
        self.kf_last = now
        enc = self.enc_pipeline.get_by_name("shenc")
        structure = Gst.Structure.new_from_string(
            "GstForceKeyUnit, all-headers=(boolean)true")
        ok = enc.send_event(Gst.Event.new_custom(Gst.EventType.CUSTOM_UPSTREAM, structure))
        self.kf_forced += 1
        print(f"desktop-stream-gst: [{_ts()}] force-key-unit "
              f"sent={ok} total={self.kf_forced}", flush=True)
        return False

    def _on_branch_sample(self, sink):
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

    def _on_enc_message(self, bus, msg):
        if (self.enc_pipeline is not None and bus == self.enc_pipeline.get_bus()
                and msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS)):
            self.close_encoder()
            self.schedule_retry(msg)

    def schedule_retry(self, msg):
        detail = msg.parse_error()[0] if msg.type == Gst.MessageType.ERROR else msg.type
        self.state, self.error = "rebuilding", str(detail)
        print(f"desktop-stream-gst: restarting shared video: {detail}", flush=True)
        if self.viewers and not self.retry_id:
            self.retry_id = GLib.timeout_add_seconds(1, self.retry)

    def _push_shared(self, sample):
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

    def _on_message(self, bus, msg):
        if (self.pipeline is not None and bus == self.pipeline.get_bus()
                and msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS)):
            self.close_capture()
            PORTAL.close()
            self.schedule_retry(msg)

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
        if self.enc_pipeline is not None and SIZE.gen != self.enc_size_gen:
            print("desktop-stream-gst: stream size changed; rebuilding shared encoder",
                  flush=True)
            self.close_encoder()
            self._build_shared()
            if self.enc_pipeline is None and not self.retry_id:
                self.retry_id = GLib.timeout_add_seconds(1, self.retry)
        # The shared writer lock serializes the sample and sequence
        # update with this read.
        seq = self._latest_seq
        sample = self._last_sample
        # Pace by elapsed slots to keep timestamps from outrunning real time.
        if sample is not None and self._frame_pacer.admit(time.monotonic_ns()):
            if seq != self._pushed_seq:
                self._pushed_seq = seq
                self._push_shared(sample)
            elif self.peers or (self.sps is None and RATES.peers):
                self.keepalive_pushes += 1
                self._push_shared(sample)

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


class Peer:
    """One WebRTC sender. Signaling and logical teardown run on GLib."""

    def __init__(self, offer_sdp_text, fut, fps=30):
        PEER_SEQ[0] += 1
        self.pid = PEER_SEQ[0]
        self.offer_text = offer_sdp_text
        self.fut = fut
        self.pipeline = None
        self.wb = None
        self._sig_regs = []
        self._probe_regs = []
        self.appsrc = None
        self.resolved = False
        self.dead = False
        self._candidates = []
        self._answer_sdp_text = None
        self._lock_held = False
        self._lock_timeout_id = 0
        self._disconnect_id = 0
        self._local_ready = False
        self._last_pli = float("-inf")
        self.created_at = time.monotonic()
        self.pushed = 0
        self.flow_bad = 0
        self.probe_counts = {"appsrc": 0, "enc": 0, "pay": 0}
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

    def _attach_branch(self):
        if self.dead or self._branch_registered:
            return False
        with CAPTURE.lock:
            CAPTURE.branch_sinks[self.pid] = self
        self._branch_registered = True
        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: "
              "registered for shared-encoder fan-out", flush=True)
        return False

    def _detach_branch(self):
        if not self._branch_registered:
            return
        self._branch_registered = False
        with CAPTURE.lock:
            CAPTURE.branch_sinks.pop(self.pid, None)

    def push_encoded(self, sample):
        appsrc = self.appsrc
        if self.dead or appsrc is None:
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
            # Every peer starts a separate CFR timestamp epoch.
            self.media_clock.stamp(b, self.fps)
            # Preserve the keyframe flag even on PyGObject copies that drop it.
            try:
                if buf.has_flags(Gst.BufferFlags.DELTA_UNIT):
                    b.set_flags(Gst.BufferFlags.DELTA_UNIT)
                else:
                    b.unset_flags(Gst.BufferFlags.DELTA_UNIT)
            except Exception:
                pass
            ret = appsrc.emit("push-buffer", b)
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

    def build(self):
        try:
            self._build()
        except Exception as exc:
            self._fail(f"send pipeline build: {exc}")

    def _build(self):
        pipeline = Gst.parse_launch(SEND_DESC)
        self.pipeline = pipeline
        self.appsrc = pipeline.get_by_name("mysrc")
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
        wb = pipeline.get_by_name("wb")
        self.wb = wb
        _disable_ice_upnp(wb)
        wb.set_property("ice-transport-policy", GstWebRTC.WebRTCICETransportPolicy.ALL)
        try:
            wb.set_property(
                "bundle-policy",
                GstWebRTC.WebRTCBundlePolicy.MAX_BUNDLE)
        except Exception as exc:
            print(f"desktop-stream-gst: bundle-policy: {exc}",
                  flush=True)
        try:
            self._sig_regs.append((wb, wb.connect(
                "on-new-transceiver", self._on_new_transceiver)))
        except Exception as exc:
            print(f"desktop-stream-gst: on-new-transceiver: {exc}",
                  flush=True)
        self._sig_regs.append((wb, wb.connect(
            "on-ice-candidate", self._on_ice_candidate)))
        self._sig_regs.append((wb, wb.connect(
            "notify::connection-state", self._on_conn_state)))
        self._sig_regs.append((wb, wb.connect(
            "notify::ice-gathering-state", self._on_ice_gathering)))
        bus = pipeline.get_bus()
        bus.add_signal_watch()
        self._bus = bus
        self._bus_handler = bus.connect("message", self._on_bus_message)
        self._wb_sink_pad = None
        ret = pipeline.set_state(Gst.State.PLAYING)
        if ret == Gst.StateChangeReturn.FAILURE:
            self._fail("send pipeline failed to reach PLAYING")
            return
        self._connect_started_at = time.monotonic()
        GLib.timeout_add_seconds(5, self._connect_watchdog)
        GLib.timeout_add_seconds(5, self._rate_watchdog_tick)
        from peer_diagnostics import PeerDiagnostics
        self.diagnostics = PeerDiagnostics(self)
        self._negotiate()

    def _connect_watchdog(self):
        if self.dead or self._connected:
            return False
        if time.monotonic() - self._connect_started_at < PEER_CONNECT_DEADLINE_S:
            return True
        print(f"desktop-stream-gst: [{_ts()}] peer {self.pid}: not "
              f"CONNECTED after {PEER_CONNECT_DEADLINE_S}s, tearing "
              "down (leakfix watchdog)", flush=True)
        self._fail("peer never connected")
        return False

    def _release_lock(self):
        if self._lock_timeout_id:
            GLib.source_remove(self._lock_timeout_id)
            self._lock_timeout_id = 0
        if self._lock_held:
            self._lock_held = False
            _GST_LOCK.release()

    def _lock_timeout(self):
        self._lock_timeout_id = 0
        self._fail("signaling timed out")
        return False

    def _promise(self, handler):
        def changed(promise, *_args):
            GLib.idle_add(self._signaling_result, handler, promise)
        return Gst.Promise.new_with_change_func(changed)

    def _signaling_result(self, handler, promise):
        if self.dead:
            return False
        try:
            if promise.wait() != Gst.PromiseResult.REPLIED:
                raise RuntimeError("GStreamer signaling task interrupted")
            reply = promise.get_reply()
            if reply is not None and reply.has_field("error"):
                raise RuntimeError(str(reply.get_value("error")))
            handler(reply)
        except Exception as exc:
            self._fail(f"{handler.__name__}: {exc}")
        return False

    def _negotiate(self):
        if self.dead:
            return False
        if not _GST_LOCK.acquire(blocking=False):
            GLib.timeout_add(20, self._negotiate)
            return False
        self._lock_held = True
        self._lock_timeout_id = GLib.timeout_add_seconds(10, self._lock_timeout)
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
        self.wb.emit("set-remote-description", offer, self._promise(self._on_remote_set))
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
        if not self.dead and candidate and candidate.strip():
            GLib.idle_add(self._record_ice_candidate, candidate)

    def _record_ice_candidate(self, candidate):
        if self.dead:
            return False
        parts = candidate.split()
        if len(parts) > 5 and ":" not in parts[4] and candidate not in self._candidates:
            self._candidates.append(candidate)
        return False

    def _on_ice_gathering(self, _wb, _pspec):
        GLib.idle_add(self._finish_gathering)

    def _finish_gathering(self):
        if (self._local_ready and not self.dead and self._candidates
                and self.wb.props.ice_gathering_state ==
                GstWebRTC.WebRTCICEGatheringState.COMPLETE):
            self._resolve()
        return False

    def _on_new_transceiver(self, _wb, transceiver):
        # Arm the remote m-line for the requested send pad and answer.
        try:
            transceiver.set_property(
                "direction",
                GstWebRTC.WebRTCRTPTransceiverDirection.SENDONLY)
            # NACK enables the RTP retransmission path.
            try:
                transceiver.set_property("do-nack", True)
            except Exception as exc:
                print(f"desktop-stream-gst: peer {self.pid}: "
                      f"do-nack set failed: {exc}", flush=True)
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

    def _keyframe_probe(self, _pad, info):
        event = info.get_event()
        if (event is None or event.type != Gst.EventType.CUSTOM_UPSTREAM
                or not event.has_name("GstForceKeyUnit")):
            return Gst.PadProbeReturn.OK
        if not self.dead:
            GLib.idle_add(self._on_keyframe_request)
        return Gst.PadProbeReturn.DROP

    def _on_keyframe_request(self):
        if not self.dead:
            CAPTURE.kf_pli_seen += 1
            counts = self.diagnostics.force_events
            counts["wb sink pad"] = counts.get("wb sink pad", 0) + 1
            now = time.monotonic()
            if now - self._last_pli >= 1:
                self._last_pli = now
                CAPTURE.request_keyframe(self)
        return False

    def _link_media(self):
        """Bind the send pad to the transceiver created by the remote offer."""
        payloader = self.pipeline.get_by_name("payloader")
        _m = re.search(r"a=rtpmap:(\d+) H264/90000", self.offer_text or "")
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
        pad = self.wb.request_pad_simple("sink_0")
        if pad is None:
            raise RuntimeError("media pad request failed")
        self._wb_sink_pad = pad
        for flags, callback in (
            (Gst.PadProbeType.BUFFER, self._count_probe("enc")),
            (Gst.PadProbeType.BUFFER | Gst.PadProbeType.BUFFER_LIST,
             self._delivered_probe("enc")),
            (Gst.PadProbeType.EVENT_UPSTREAM, self._keyframe_probe),
        ):
            self._probe_regs.append((pad, pad.add_probe(flags, callback)))
        result = srcpad.link(pad)
        if result != Gst.PadLinkReturn.OK:
            raise RuntimeError(f"media pad link failed: {result}")

    def _on_remote_set(self, _reply):
        self._link_media()
        self.wb.emit("create-answer", None, self._promise(self._on_answer_created))

    def _on_answer_created(self, reply):
        if reply is None or not reply.has_field("answer"):
            raise RuntimeError("create-answer returned no answer")
        answer = reply.get_value("answer")
        self._answer_sdp_text = answer.sdp.as_text()
        print(f"desktop-stream-gst: peer {self.pid}: answer created",
              flush=True)
        # Match the encoder's 1080p constrained-baseline output for WKWebView.
        if self.dead:
            return
        observed = CAPTURE.sps
        source = SIZE.get()
        if observed is None or observed[0] != source or CAPTURE.fps != self.fps:
            if time.monotonic() - self.created_at > 8:
                self._fail("no matching native encoder SPS")
            else:
                GLib.timeout_add(50, self._on_answer_created, reply)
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
        # Let the client bind the wire SSRC to its sole receiver.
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
        self.wb.emit("set-local-description", answer, self._promise(self._on_local_set))

    def _on_local_set(self, _reply):
        self._release_lock()
        self._local_ready = True
        CAPTURE.register(self)
        # An early caps event can leave the webrtcbin sink permanently parked.
        self._attach_branch()
        CAPTURE.request_keyframe(self)
        self._finish_gathering()
        if not self.resolved:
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
        self.fut.get_loop().call_soon_threadsafe(self._deliver, payload)

    def _deliver(self, payload):
        with PEERS_LOCK:
            if self.dead or self.fut.done():
                return
            PEERS[self.pid] = self
        self.fut.set_result(payload)

    def _fail(self, why):
        print(f"desktop-stream-gst: peer {self.pid} failed: {why}",
              flush=True)
        self.fut.get_loop().call_soon_threadsafe(self._deliver_failure, why)
        self.teardown()

    def _deliver_failure(self, why):
        if not self.fut.done():
            self.fut.set_result({"error": why})

    def add_remote_candidate(self, candidate, mlineindex):
        """Trickled browser candidate (POST /offer/candidate)."""
        if self.dead:
            return
        try:
            self.wb.emit("add-ice-candidate", int(mlineindex),
                         candidate)
        except Exception as exc:
            print(f"desktop-stream-gst: peer {self.pid}: "
                  f"add-ice-candidate: {exc}", flush=True)

    def _on_conn_state(self, wb, _pspec):
        GLib.idle_add(self._check_conn_state, wb.props.connection_state)

    def _check_conn_state(self, state):
        if self.dead:
            return False
        states = GstWebRTC.WebRTCPeerConnectionState
        if state == states.CONNECTED:
            if self._disconnect_id:
                GLib.source_remove(self._disconnect_id)
                self._disconnect_id = 0
            if not self._connected:
                self._connected = True
                elapsed = time.monotonic() - self.created_at
                print(f"desktop-stream-gst: [{_ts()}] peer {self.pid} "
                      f"CONNECTED after {elapsed:.1f}s", flush=True)
        elif state in (states.FAILED, states.CLOSED):
            self._fail(f"connection {state.value_nick}")
        elif state == states.DISCONNECTED and not self._disconnect_id:
            self._disconnect_id = GLib.timeout_add_seconds(
                PEER_DISCONNECT_GRACE_S, self._disconnect_expired)
        return False

    def _disconnect_expired(self):
        self._disconnect_id = 0
        if (not self.dead and self.wb.props.connection_state ==
                GstWebRTC.WebRTCPeerConnectionState.DISCONNECTED):
            self._fail("connection stayed disconnected")
        return False

    def _on_bus_message(self, _bus, msg):
        if msg.type == Gst.MessageType.ERROR:
            err, dbg = msg.parse_error()
            print(f"desktop-stream-gst: [{_ts()}] peer {self.pid} "
                  f"pipeline error: {err} ({dbg})", flush=True)
            self._fail(f"peer pipeline error: {err}")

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
              f"pushed={self.pushed} flow_bad={self.flow_bad}", flush=True)
        self._release_lock()
        CAPTURE.unregister(self)
        with PEERS_LOCK:
            PEERS.pop(self.pid, None)
        self._detach_branch()
        self.appsrc = None
        if self._disconnect_id:
            GLib.source_remove(self._disconnect_id)
            self._disconnect_id = 0
        if self.fut is not None:
            CAPTURE.release(self)
            release_rate(self)
            self.fut.get_loop().call_soon_threadsafe(
                self._deliver_failure, "peer closed")
        for pad, probe_id in self._probe_regs:
            pad.remove_probe(probe_id)
        self._probe_regs.clear()
        for obj, handler_id in self._sig_regs:
            obj.disconnect(handler_id)
        self._sig_regs.clear()
        bus = getattr(self, "_bus", None)
        if bus is not None:
            bus.disconnect(self._bus_handler)
            bus.remove_signal_watch()
            self._bus = None
        pipeline, self.pipeline = self.pipeline, None
        wb, self.wb = self.wb, None
        pad = getattr(self, "_wb_sink_pad", None)
        self._wb_sink_pad = None
        if pipeline is not None:
            # NULL may join native workers. The signaling loop must keep running.
            threading.Thread(target=self._dispose, args=(pipeline, wb, pad),
                             daemon=True, name=f"peer-{self.pid}-dispose").start()

    @staticmethod
    def _dispose(pipeline, wb, pad):
        if pipeline.set_state(Gst.State.NULL) == Gst.StateChangeReturn.FAILURE:
            print("desktop-stream-gst: peer pipeline failed to reach NULL", flush=True)
        if pad is not None:
            wb.release_request_pad(pad)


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
        "pending": 0,
        "idle_after_s": IDLE_AFTER_S,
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
            "probes": p.probe_counts,
            "peer_token": p.peer_token,
            "delivered_frames": dict(p.delivered_frames),
            "rate_watchdog": p.rate_stats,
            "diagnostics": p.diagnostics.snapshot if hasattr(p, "diagnostics") else {},
        } for p in peer_list],
    })


async def candidate_handler(request):
    params = await request.json()
    if not isinstance(params, dict):
        return web.json_response({"error": "candidate object is required"}, status=400)
    cand = params.get("candidate") or ""
    if cand:
        pid = params.get("pid")
        with PEERS_LOCK:
            if pid is None and len(PEERS) == 1:
                peer = next(iter(PEERS.values()))
            else:
                peer = PEERS.get(pid) if isinstance(pid, int) else None
        if peer is None:
            return web.json_response({"error": "identify an active peer by pid"}, status=400)
        GLib.idle_add(peer.add_remote_candidate, cand, params.get("sdpMLineIndex") or 0)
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
                _input_count(ev)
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
        CAPTURE.request_keyframe(old)
    elif not RATES.peers:
        CAPTURE.set_rate(FPS)
    return False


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
        CAPTURE.admit(peer)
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
    """Pump signaling, portal events and capture pacing."""

    def run(self):
        GLib.MainContext.default().push_thread_default()
        GLib.MainLoop().run()


def main():
    Gst.init(None)
    _GLibLoop(daemon=True).start()
    app = web.Application()
    app.router.add_get("/", index_handler)
    app.router.add_get("/state", state_handler)
    app.router.add_post("/offer", offer_handler)
    app.router.add_post("/offer/release", release_handler)
    app.router.add_post("/offer/candidate", candidate_handler)
    app.router.add_get("/input-ws", input_ws_handler)
    print(f"desktop-stream-gst: serving on http://{HOST}:{PORT}",
          flush=True)
    web.run_app(app, host=HOST, port=PORT, print=None, handler_cancellation=True)


if __name__ == "__main__":
    main()
