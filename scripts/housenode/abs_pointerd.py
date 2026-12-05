#!/usr/bin/python3
"""Persistent absolute uinput pointer for the 1920x1080 live frame."""
import math
import signal
import socket

from evdev import AbsInfo, UInput, ecodes as e
from housenode import ensure_state_dir, state_home

SOCKET = state_home() / "abs.sock"
ABS_MAX = 32767
FRAME_MAX = (1919, 1079)


class AbsPointer:
    def __init__(self):
        self.ui = self.create()
        self.last_raw = [0, 0]

    @staticmethod
    def create():
        info = AbsInfo(value=0, min=0, max=ABS_MAX, fuzz=0, flat=0,
                       resolution=85)
        caps = {e.EV_KEY: [e.BTN_LEFT, e.BTN_TOOL_MOUSE],
                e.EV_ABS: [(e.ABS_X, info), (e.ABS_Y, info)]}
        return UInput(caps, name="house-abs-pointer", vendor=0x4653,
                      product=0x0001)

    def move(self, x, y):
        raw = [round(max(0.0, min(1.0, v / limit)) * ABS_MAX)
               for v, limit in zip((x, y), FRAME_MAX)]
        for attempt in range(2):
            try:
                if raw == self.last_raw:
                    # uinput suppresses unchanged axes, including an initial
                    # MOVE 0 0. Reassert with a subpixel absolute nudge so
                    # libinput receives the requested position even then.
                    self.ui.write(e.EV_ABS, e.ABS_X,
                                  raw[0] + (1 if raw[0] < ABS_MAX else -1))
                    self.ui.write(e.EV_ABS, e.ABS_Y,
                                  raw[1] + (1 if raw[1] < ABS_MAX else -1))
                    self.ui.syn()
                self.ui.write(e.EV_ABS, e.ABS_X, raw[0])
                self.ui.write(e.EV_ABS, e.ABS_Y, raw[1])
                self.ui.syn()
                self.last_raw = raw
                return
            except OSError:
                if attempt:
                    raise
                self.ui.close()
                self.ui = self.create()
                self.last_raw = [0, 0]


def main():
    def stop(signum, frame):
        raise SystemExit(0)

    signal.signal(signal.SIGTERM, stop)
    ensure_state_dir(SOCKET.parent)
    pointer = AbsPointer()
    try:
        SOCKET.unlink(missing_ok=True)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as server:
            server.bind(str(SOCKET))
            SOCKET.chmod(0o600)
            server.listen(4)
            while True:
                conn, _ = server.accept()
                with conn:
                    try:
                        with conn.makefile("rwb") as stream:
                            while line := stream.readline(1024):
                                parts = line.decode("ascii").split()
                                if parts == ["PING"]:
                                    reply = b"PONG\n"
                                elif len(parts) == 3 and parts[0] == "MOVE":
                                    x, y = map(float, parts[1:])
                                    if not (math.isfinite(x) and math.isfinite(y)):
                                        raise ValueError("non-finite coordinates")
                                    pointer.move(x, y)
                                    reply = b"OK\n"
                                else:
                                    reply = b"ERR command\n"
                                stream.write(reply)
                                stream.flush()
                    except (OSError, ValueError):
                        # A bad/disconnected client must not kill the device.
                        pass
    finally:
        pointer.ui.close()
        SOCKET.unlink(missing_ok=True)


if __name__ == "__main__":
    main()
