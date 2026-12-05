#!/usr/bin/env python3
"""Compare local finish files with the retained doorbell ring logs."""
import argparse, math, os, re, stat, sys, tempfile, time


def status_is_busy(path):
    try:
        with open(path, encoding="utf-8",
                  opener=lambda name, flags: os.open(name, flags | os.O_NONBLOCK)) as stamp:
            if stat.S_ISREG(os.fstat(stamp.fileno()).st_mode):
                return stamp.read().split(maxsplit=2)[:2] == ["STATUS", "BUSY"]
    except (OSError, UnicodeError):
        pass
    return False


def save_state(path, watermark):
    directory = os.path.dirname(os.path.abspath(path))
    fd, temporary = tempfile.mkstemp(prefix=".doorbell-state-", dir=directory)
    try:
        with os.fdopen(fd, "w") as fh:
            fh.write(f"{watermark:.9f}\n")
        os.replace(temporary, path)
    finally:
        if os.path.exists(temporary): os.unlink(temporary)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--label", required=True)
    ap.add_argument("--root", action="append", required=True)
    ap.add_argument("--names", required=True)
    ap.add_argument("--log", required=True)
    ap.add_argument("--state", required=True)
    ap.add_argument("--grace-seconds", type=float, default=120)
    a = ap.parse_args()
    now = time.time()
    try:
        if not math.isfinite(a.grace_seconds) or a.grace_seconds < 0:
            raise ValueError("grace must be finite and nonnegative")
        try:
            with open(a.state) as fh: watermark = float(fh.read().strip())
        except FileNotFoundError:
            save_state(a.state, now)
            print("CHECKED 0 MISSES 0 SEEDED")
            return 0
        if not math.isfinite(watermark): raise ValueError("invalid watermark")
        cutoff = now - a.grace_seconds
        rings = set()
        pattern = re.compile(r"^\d+\.\d{3} \d{2}:\d{2}:\d{2} RING " + re.escape(a.label) + r" file (.*)$")
        for path in (a.log + ".1", a.log):
            try:
                with open(path) as fh:
                    for line in fh:
                        match = pattern.match(line.rstrip("\n"))
                        if match:
                            value = match.group(1)
                            rings.add(value)
                            if value.endswith(" (found on add)"):
                                rings.add(value[:-15])
            except FileNotFoundError:
                if path == a.log: raise
        finishes = set()
        names = set(a.names.split(","))
        for root in a.root:
            with os.scandir(os.path.abspath(root)) as jobs:
                for job in jobs:
                    if not job.is_dir(follow_symlinks=False): continue
                    with os.scandir(job.path) as files:
                        for finish in files:
                            if finish.name in names and finish.is_file(follow_symlinks=False):
                                if watermark < finish.stat().st_mtime <= cutoff:
                                    if finish.name == "status.txt" and status_is_busy(finish.path):
                                        continue
                                    finishes.add(finish.path)
        misses = sorted(finishes - rings)
        save_state(a.state, max(watermark, cutoff))
        for path in misses:
            print(f"MISS {a.label} {os.path.basename(os.path.dirname(path))} {path}")
        print(f"CHECKED {len(finishes)} MISSES {len(misses)}")
        return 0
    except (OSError, ValueError) as e:
        print(f"ERROR {e}", file=sys.stderr)
        return 1


if __name__ == "__main__": sys.exit(main())
