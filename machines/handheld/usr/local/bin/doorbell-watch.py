#!/usr/bin/env python3
"""doorbell-watch: event-driven finish watcher. Stdlib only, no polling loop.

Two sources, both blocking reads (zero CPU while idle):
  --root DIR --names a,b   inotify on DIR's job subfolders for a finish file
                           (close_write or moved_to of a name in --names)
  --units REGEX            follow the system journal for systemd saying a unit
                           matching REGEX ended ("Deactivated successfully" or
                           "Failed with result")
A finish (burst coalesced within --coalesce seconds) runs the kick command once.
Every ring and kick result is logged with epoch milliseconds.
"""
import argparse, ctypes, ctypes.util, json, os, re, select, stat, struct, subprocess, sys, threading, time

IN_CLOSE_WRITE, IN_MOVED_TO, IN_CREATE = 0x8, 0x80, 0x100
IN_IGNORED, IN_Q_OVERFLOW, IN_ISDIR = 0x8000, 0x4000, 0x40000000
libc = ctypes.CDLL(ctypes.util.find_library("c"), use_errno=True)

class Log:
    def __init__(self, path):
        self.path = path; self.lock = threading.Lock()
        self.fh = open(path, "a", buffering=1)
    def write(self, msg):
        with self.lock: self._write(msg)
    def _write(self, msg):
        self.fh.write(f"{time.time():.3f} {time.strftime('%H:%M:%S')} {msg}\n"); self.fh.flush()
    def heartbeat(self, label, seconds, rotate_bytes):
        while True:
            with self.lock:
                size = os.fstat(self.fh.fileno()).st_size
                if size >= rotate_bytes:
                    self.fh.close()
                    os.replace(self.path, self.path + ".1")
                    self.fh = open(self.path, "a", buffering=1)
                    self._write(f"ROTATE {label} bytes={size}")
                self._write(f"HEARTBEAT {label}")
            time.sleep(seconds)

def log(fh, msg):
    fh.write(msg)

def status_is_busy(path):
    try:
        with open(path, encoding="utf-8",
                  opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as stamp:
            if stat.S_ISREG(os.fstat(stamp.fileno()).st_mode):
                return stamp.read().split(maxsplit=2)[:2] == ["STATUS", "BUSY"]
    except (OSError, UnicodeError):
        pass
    return False

def already_finished(job_dir, names):
    for name in names:
        path = os.path.join(job_dir, name)
        if os.path.isfile(path) and (name != "status.txt" or not status_is_busy(path)):
            return True
    return False


class Kicker:
    def __init__(self, cmd, label, fh, coalesce):
        self.cmd, self.label, self.fh, self.coalesce = cmd, label, fh, coalesce
        self.lock = threading.Lock(); self.pending = False
    def ring(self, why):
        log(self.fh, f"RING {self.label} {why}")
        with self.lock:
            if self.pending: return
            self.pending = True
        threading.Thread(target=self._kick, args=(why,), daemon=True).start()
    def finish_file(self, path, suffix=""):
        why = f"file {path}{suffix}"
        if os.path.basename(path) == "status.txt" and status_is_busy(path):
            log(self.fh, f"REFUSED {self.label} {why}")
        else:
            self.ring(why)
    def _kick(self, why):
        time.sleep(self.coalesce)
        with self.lock: self.pending = False
        t0 = time.time()
        try:
            r = subprocess.run(self.cmd, shell=True, capture_output=True, text=True, timeout=30)
            out = (r.stdout + r.stderr).strip().replace("\n", " | ")[:200]
            log(self.fh, f"KICK {self.label} rc={r.returncode} secs={time.time()-t0:.2f} {out}")
        except Exception as e:
            log(self.fh, f"KICK {self.label} error {e!r}")

class Inotify:
    def __init__(self):
        self.fd = libc.inotify_init1(os.O_CLOEXEC)
        if self.fd < 0: raise OSError(ctypes.get_errno(), "inotify_init1")
        self.wd = {}
    def add(self, path, mask):
        w = libc.inotify_add_watch(self.fd, path.encode(), mask)
        if w >= 0: self.wd[w] = path
        return w
    def read(self):
        buf = os.read(self.fd, 65536); i = 0
        while i < len(buf):
            wd, mask, _, ln = struct.unpack_from("iIII", buf, i); i += 16
            name = buf[i:i+ln].split(b"\0", 1)[0].decode(errors="replace"); i += ln
            yield wd, mask, name

def run_files(args, kicker, fh):
    names = set(args.names.split(","))
    ino = Inotify(); roots = []
    JOBMASK = IN_CLOSE_WRITE | IN_MOVED_TO | IN_CREATE
    for root in args.root:
        root = os.path.abspath(root)
        if ino.add(root, IN_CREATE | IN_MOVED_TO) < 0:
            log(fh, f"WARN cannot watch root {root} errno={ctypes.get_errno()}"); continue
        roots.append(root); n = 0
        for d in os.scandir(root):
            if d.is_dir(follow_symlinks=False) and not already_finished(d.path, names):
                if ino.add(d.path, JOBMASK) >= 0: n += 1
        log(fh, f"WATCH root={root} names={sorted(names)} open_job_dirs={n}")
    if not roots: sys.exit(2)
    while True:
        for wd, mask, name in ino.read():
            if mask & IN_Q_OVERFLOW: kicker.ring("inotify-overflow"); continue
            if mask & IN_IGNORED: ino.wd.pop(wd, None); continue
            base = ino.wd.get(wd)
            if base is None: continue
            if base in roots:
                p = os.path.join(base, name)
                if os.path.isdir(p):
                    ino.add(p, JOBMASK)
                    for x in names:  # close the create-then-write race
                        path = os.path.join(p, x)
                        if os.path.exists(path):
                            kicker.finish_file(path, " (found on add)")
                continue
            if name in names and mask & (IN_CLOSE_WRITE | IN_MOVED_TO):
                kicker.finish_file(os.path.join(base, name))

def run_units(args, kicker, fh):
    rx = re.compile(args.units); endrx = re.compile(r"^(\S+\.service): (Deactivated successfully|Failed with result)")
    with subprocess.Popen(
        ["journalctl", "-f", "-n", "0", "-o", "json", "_PID=1"],
        stdout=subprocess.PIPE, text=True,
    ) as journal:
        log(fh, f"WATCH units~{args.units} via journal pid={journal.pid}")
        for line in journal.stdout:
            try:
                record = json.loads(line)
            except ValueError:
                continue
            msg = record.get("MESSAGE") if isinstance(record, dict) else None
            match = endrx.match(msg) if isinstance(msg, str) else None
            if match and rx.search(match.group(1)):
                kicker.ring(f"unit-end {match.group(1)}")
    log(fh, f"WARN journal watcher exited rc={journal.returncode}")
    return 3

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True); ap.add_argument("--kick", required=True)
    ap.add_argument("--root", action="append", default=[]); ap.add_argument("--names", default="status.txt")
    ap.add_argument("--units"); ap.add_argument("--log", required=True)
    ap.add_argument("--coalesce", type=float, default=1.0)
    ap.add_argument("--heartbeat-seconds", type=float, default=300)
    ap.add_argument("--rotate-bytes", type=int, default=5000000)
    a = ap.parse_args()
    if not (a.root or a.units):
        ap.error("at least one --root or --units is required")
    os.makedirs(os.path.dirname(os.path.abspath(a.log)), exist_ok=True)
    fh = Log(a.log)
    threading.Thread(target=fh.heartbeat, args=(a.label, a.heartbeat_seconds, a.rotate_bytes), daemon=True).start()
    k = Kicker(a.kick, a.label, fh, a.coalesce)
    if not a.root:
        sys.exit(run_units(a, k, fh))
    if a.units:
        threading.Thread(target=run_units, args=(a, k, fh), daemon=True).start()
    run_files(a, k, fh)
main()
