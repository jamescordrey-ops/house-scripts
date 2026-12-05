#!/usr/bin/env python3
"""House node live view capture (PC only).

Opens a ScreenCast portal session (restoring the one-time grant via
the restore token in ~/.config/housenode/portal-restore-token, saved
when James approved the share), connects to the PipeWire stream, and
keeps the newest desktop frame in the housenode state dir as
frame-live.jpg at up to 30 fps, plus liveview.json stats. The node serves
the live frame while the heartbeat is fresh and falls back to
spectacle shots when this service is down.

WirePlumber suspends the screencast node after a few idle seconds
(static desktop = no frames), which ends the pipeline; the capture
then rebuilds itself in-process instead of exiting.

Runs as a user service (housenode-liveview.service). The restore
token never leaves the PC.
"""
import json
from capture_hold import writer, status, CONTRACT
import os
import signal
import sys
import socket
import struct
import threading
import time
from collections import deque
from contextlib import ExitStack, contextmanager
from pathlib import Path

import gi
from housenode import ensure_state_dir, state_home

gi.require_version("Gio", "2.0")
gi.require_version("Gst", "1.0")
from gi.repository import Gio, GLib, Gst

STATE = state_home()
TOKEN_FILE = Path.home() / ".config/housenode/portal-restore-token"
FRAME_FILE = STATE / "frame-live.jpg"
META_FILE = STATE / "liveview.json"
FPS = 30

DEST = "org.freedesktop.portal.Desktop"
OBJ = "/org/freedesktop/portal/desktop"
REQ = "org.freedesktop.portal.Request"
SC = "org.freedesktop.portal.ScreenCast"

bus = Gio.bus_get_sync(Gio.BusType.SESSION, None)
sender = bus.get_unique_name().replace(":", "").replace(".", "_")
counter = [0]
loop = GLib.MainLoop()
outcome = {}


def request(method, params):
    counter[0] += 1
    path = f"{OBJ}/request/{sender}/lv{counter[0]}"
    token = path.rsplit("/", 1)[1]

    timer = [0]

    def on_signal(conn, sender_name, obj, iface_name, signal, args):
        code, results = args.unpack()
        outcome["code"] = code
        outcome["results"] = results
        if timer[0]:
            GLib.source_remove(timer[0])
            timer[0] = 0
        loop.quit()

    bus.signal_subscribe(DEST, REQ, "Response", path, None,
                         Gio.DBusSignalFlags.NONE, on_signal)
    bus.call_sync(DEST, OBJ, SC, method, params(token), None,
                  Gio.DBusCallFlags.NONE, 10000, None)
    timer[0] = GLib.timeout_add_seconds(30, lambda: (loop.quit(), False)[1])
    outcome.clear()
    loop.run()
    if "code" not in outcome:
        raise RuntimeError(f"{method}: no response (dialog waiting?)")
    if outcome["code"] != 0:
        raise RuntimeError(f"{method}: portal refused, code {outcome['code']}")
    return outcome["results"]


def open_session():
    results = request("CreateSession",
                      lambda tok: GLib.Variant("(a{sv})", ({
                          "handle_token": GLib.Variant("s", tok),
                          "session_handle_token": GLib.Variant(
                              "s", "housenodeliveview"),
                      },)))
    session = results["session_handle"]
    opts = {
        "types": GLib.Variant("u", 1),
        "multiple": GLib.Variant("b", False),
        "cursor_mode": GLib.Variant("u", 2),
        "persist_mode": GLib.Variant("u", 2),
    }
    if TOKEN_FILE.exists():
        opts["restore_token"] = GLib.Variant(
            "s", TOKEN_FILE.read_text().strip())
    request("SelectSources",
            lambda tok: GLib.Variant("(oa{sv})", (session, {
                **opts, "handle_token": GLib.Variant("s", tok)})))
    results = request("Start",
                      lambda tok: GLib.Variant("(osa{sv})", (session, "", {
                          "handle_token": GLib.Variant("s", tok)})))
    streams = results.get("streams") or []
    if not streams:
        raise RuntimeError("Start returned no streams")
    node_id = streams[0][0]
    new_token = results.get("restore_token")
    if new_token:
        TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        TOKEN_FILE.write_text(new_token)
        TOKEN_FILE.chmod(0o600)
    res, fd_list = bus.call_with_unix_fd_list_sync(
        DEST, OBJ, SC, "OpenPipeWireRemote",
        GLib.Variant("(oa{sv})", (session, {})), None,
        Gio.DBusCallFlags.NONE, 10000, None, None)
    (handle,) = res.unpack()
    return node_id, fd_list.get(handle)


class Capture:
    def __init__(self):
        self.latest_jpeg = None
        self.latest_at = 0.0
        self.pipeline = None
        self.state = "starting"
        self.frames = 0
        self.last_frame_ts = 0.0
        self.stamps = deque()

    def _clear_latest(self):
        self.latest_jpeg = None
        self.latest_at = 0.0

    @contextmanager
    def _frame_writer(self):
        gate = ExitStack()
        try:
            allowed = gate.enter_context(writer())
        except Exception:
            allowed = False
        try:
            if not allowed:
                self._clear_latest()
            yield allowed
        finally:
            # Handle gate failures without masking errors in frame processing.
            try:
                gate.close()
            except Exception:
                self._clear_latest()

    def write_meta(self):
        now = time.time()
        while self.stamps and self.stamps[0] < now - 5:
            self.stamps.popleft()
        fps = round(len(self.stamps) / 5.0, 1) if len(self.stamps) > 1 else 0.0
        tmp = META_FILE.with_suffix(".json.tmp")
        tmp.write_text(json.dumps({
            "ts": now,
            "state": self.state,
            "capture_contract": CONTRACT,
            "capture_hold": status(),
            "last_frame_ts": self.last_frame_ts,
            "frames": self.frames,
            "fps": fps,
        }))
        os.replace(tmp, META_FILE)

    def start(self):
        self.state = "starting"
        self.last_frame_ts = 0.0
        try:
            node_id, fd = open_session()
        except Exception as exc:  # portal hiccup: retry shortly
            print(f"liveview: session failed: {exc}", file=sys.stderr,
                  flush=True)
            GLib.timeout_add_seconds(5, self.start)
            return False
        pipeline = Gst.parse_launch(
            "pipewiresrc name=src ! videorate drop-only=true "
            f"! video/x-raw,framerate={FPS}/1 ! videoconvert "
            "! jpegenc quality=70 ! appsink name=sink emit-signals=true "
            "max-buffers=1 drop=true sync=false processing-deadline=0"
        )
        src = pipeline.get_by_name("src")
        src.set_property("fd", fd)
        if src.find_property("path"):
            src.set_property("path", str(node_id))
        elif src.find_property("target-object"):
            src.set_property("target-object", node_id)
        sink = pipeline.get_by_name("sink")
        sink.connect("new-sample", self.on_sample)
        watch = pipeline.get_bus()
        watch.add_signal_watch()
        watch.connect("message", self.on_message)
        self.pipeline = pipeline
        pipeline.set_state(Gst.State.PLAYING)
        self.state = "live"
        print(f"liveview: stream node {node_id}, capturing at {FPS} fps",
              file=sys.stderr, flush=True)
        return False

    def on_sample(self, s):
        sample = s.emit("pull-sample")
        with self._frame_writer() as allowed:
            if not allowed or sample is None:
                return Gst.FlowReturn.OK
            buf = sample.get_buffer()
            ok, mapinfo = buf.map(Gst.MapFlags.READ)
            if not ok:
                return Gst.FlowReturn.OK
            try:
                self.latest_jpeg = bytes(mapinfo.data)
                self.latest_at = time.time()
                tmp = FRAME_FILE.with_suffix(".jpg.tmp")
                tmp.write_bytes(self.latest_jpeg)
                os.replace(tmp, FRAME_FILE)
            finally:
                buf.unmap(mapinfo)
            now = time.time()
            self.stamps.append(now)
            self.frames += 1
            first_frame = self.last_frame_ts == 0.0
            self.last_frame_ts = now
        if first_frame:
            # Readers can use this capture immediately. Publish outside the
            # writer lock because write_meta reads the capture hold itself.
            GLib.idle_add(self.write_meta)
        return Gst.FlowReturn.OK

    def on_message(self, b, msg):
        if msg.type in (Gst.MessageType.ERROR, Gst.MessageType.EOS):
            print(f"liveview: stream ended ({msg.type}); rebuilding",
                  file=sys.stderr, flush=True)
            if self.pipeline is not None:
                self.pipeline.set_state(Gst.State.NULL)
                self.pipeline = None
            self.state = "rebuilding"
            GLib.timeout_add_seconds(1, self.start)


def memory_frames(cap):
    # Same-user, memory-only frames when the shared hold permits capture.
    path = STATE / 'frame-memory.sock'
    if path.exists():
        path.unlink()
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
        server.bind(str(path))
        path.chmod(0o600)
        server.listen(4)
        while True:
            conn, _ = server.accept()
            with conn:
                try:
                    conn.settimeout(2)
                    _, uid, _ = struct.unpack('3i', conn.getsockopt(
                        socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
                    if uid != os.getuid():
                        continue
                    with cap._frame_writer() as allowed:
                        frame = cap.latest_jpeg
                        if allowed and frame is not None and cap.pipeline is not None:
                            conn.sendall(struct.pack('!dI', cap.latest_at, len(frame)) + frame)
                except OSError:
                    pass


def main():
    ensure_state_dir(STATE)
    Gst.init(None)
    cap = Capture()
    threading.Thread(target=memory_frames,args=(cap,),daemon=True).start()
    stopping = False

    def stop():
        nonlocal stopping
        stopping = True
        loop.quit()
        return GLib.SOURCE_CONTINUE

    sig = GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, stop)
    try:
        cap.start()
        if not stopping:
            GLib.timeout_add_seconds(1, lambda: (cap.write_meta(), True)[1])
            loop.run()
    finally:
        GLib.source_remove(sig)
        cap.state = "stopped"
        cap.write_meta()


if __name__ == "__main__":
    main()
