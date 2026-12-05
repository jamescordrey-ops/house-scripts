#!/usr/bin/env python3
"""Claim a grade launch before its RC driver creates a job directory."""

import argparse
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import socket
import sys
import stat
import subprocess
import tempfile
import time


FRESH_CLAIM = 180
MAX_JOB_AGE = 7500
FRESH_TRANSCRIPT = 900
FRESH_JOB_DIR = 300
JOB_NAME = re.compile(r"\d{8}-\d{6}-\d+")


def canonical(path):
    path = os.path.abspath(path)
    if path == "/var/home" or path.startswith("/var/home/"):
        path = path.removeprefix("/var")
    return Path(path)


def package_name(grade_dir):
    return grade_dir.name.removesuffix("-grade")


def grade_destination_evidence(directory, brief):
    """Send only identity hints. The controller compares them to registered builds."""
    root = Path(directory)
    evidence = {}

    def open_evidence(path, flags):
        return os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK)

    receipt = "EVIDENCE-build-staging-pass.json"
    try:
        with open(root / receipt, "rb", opener=open_evidence) as stream:
            if stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                digest = hashlib.file_digest(stream, "sha256").hexdigest()
                with open(root / "GRADE-INPUTS.sha256", "rb", opener=open_evidence) as manifest:
                    if stat.S_ISREG(os.fstat(manifest.fileno()).st_mode):
                        for line in manifest:
                            pin, separator, name = line.removesuffix(b"\n").partition(b"  ")
                            if (separator and name.removeprefix(b"./") == receipt.encode("ascii")
                                    and pin.lower() == digest.encode("ascii")):
                                evidence["build_staging_sha256"] = digest
                                break
    except OSError:
        pass  # Missing or unreadable optional inputs leave the legacy fallback in force.

    # A covered build receipt takes precedence over the grade's own root receipt.
    inputs = {(root / "build-brief.md", "build_brief_sha256"),
              (root / "grade-brief.md", "title"), (root / ".conveyor-grade-brief.md", "title")}
    if "build_staging_sha256" not in evidence:
        inputs.add((root / "STAGING-PASS.json", "build_staging_sha256"))
    if brief:
        inputs.add((Path(brief), "title"))
    packages = set()
    for path, field in inputs:
        try:
            with open(path, "rb", opener=open_evidence) as stream:
                if not stat.S_ISREG(os.fstat(stream.fileno()).st_mode):
                    continue
                if field == "title":
                    match = re.match(rb"^#[ \t]+Grade[ \t]+([A-Za-z0-9][A-Za-z0-9_.-]{0,127})(?=\s|$)",
                                     stream.readline(512))
                    if match:
                        packages.add(match[1].decode("ascii"))
                else:
                    evidence[field] = hashlib.file_digest(stream, "sha256").hexdigest()
        except OSError:
            continue  # Missing or unreadable optional evidence leaves the canonical root check in force.
    if packages:
        evidence["grade_brief_packages"] = sorted(packages)
    return evidence


def stat_if_present(path, *, follow_symlinks=True):
    try:
        return os.stat(path, follow_symlinks=follow_symlinks)
    except FileNotFoundError:
        return None


def finished(job):
    return any(stat_if_present(job / name) is not None
               for name in ("result.txt", "status.txt"))


def session_active(job):
    try:
        session = (job / "tmux-session.txt").read_text(encoding="utf-8").strip()
        if not session:
            return False
        return subprocess.run(
            ["tmux", "-L", "lanes", "has-session", "-t", session],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=False,
        ).returncode == 0
    except (OSError, ValueError):
        return False


def active_job(job, now, claimed_at=None):
    job_stat = stat_if_present(job)
    if job_stat is None or not stat.S_ISDIR(job_stat.st_mode) or finished(job):
        return False
    anchor = job_stat.st_mtime if claimed_at is None else claimed_at
    if now - anchor > MAX_JOB_AGE:
        return False
    transcript = stat_if_present(job / "transcript.txt")
    return (
        (transcript is not None and now - transcript.st_mtime <= FRESH_TRANSCRIPT)
        or now - job_stat.st_mtime <= FRESH_JOB_DIR
        or session_active(job)
    )


def scan_claims(claims_dir, grade_dir, package, now):
    for path in sorted(claims_dir.iterdir()):
        if not path.name.endswith(".json"):
            continue
        try:
            claim = json.loads(path.read_text(encoding="utf-8"))
            for key in ("grade_dir", "job"):
                value = claim[key]
                if not isinstance(value, str) or not value or "\0" in value:
                    raise ValueError("invalid claim path")
            claimed_dir = canonical(claim["grade_dir"])
            job = canonical(claim["job"])
            claimed_at = float(claim["claimed_at"])
            if not math.isfinite(claimed_at) or not isinstance(claim["package"], str):
                raise ValueError("invalid claim fields")
        except (OSError, KeyError, TypeError, ValueError, OverflowError):
            if now - path.lstat().st_mtime <= FRESH_CLAIM:
                return f"grade-claimed {path}"
            continue

        if claim["package"] != package and claimed_dir != grade_dir:
            continue
        if now - claimed_at < FRESH_CLAIM:
            if not finished(job):
                return f"grade-claimed {path}"
        elif active_job(job, now, claimed_at):
            return f"grade-running {job}"
    return None


def scan_jobs(jobroots, grade_dir, package, current_job, now):
    for root in jobroots:
        if stat_if_present(root, follow_symlinks=False) is None:
            continue
        for entry in sorted(root.iterdir()):
            if not JOB_NAME.fullmatch(entry.name):
                continue
            job = canonical(entry)
            if job == current_job:
                continue
            job_stat = stat_if_present(job)
            if job_stat is None or not stat.S_ISDIR(job_stat.st_mode):
                continue
            stage_file = job / "stage-dir.txt"
            if stat_if_present(stage_file, follow_symlinks=False) is None:
                continue
            stage = stage_file.read_text(encoding="utf-8").strip()
            if not stage:
                continue
            stage_parent = canonical(stage).parent
            belongs = stage_parent == grade_dir or (
                stage_parent.parent == grade_dir.parent
                and package_name(stage_parent) == package
            )
            if belongs and active_job(job, now):
                return f"grade-running {job}"
    return None


def write_claim(claims_dir, grade_dir, package, job, session, now):
    digest = hashlib.sha256(os.fsencode(grade_dir)).hexdigest()
    path = claims_dir / f"{digest}.json"
    claim = {
        "grade_dir": str(grade_dir),
        "package": package,
        "job": str(job),
        "session": session,
        "claimed_at": now,
        "pid": os.getpid(),
    }
    with tempfile.NamedTemporaryFile(
        mode="w", encoding="utf-8", dir=claims_dir, delete=False,
    ) as temp:
        temp_path = Path(temp.name)
        try:
            json.dump(claim, temp)
            temp.write("\n")
            temp.flush()
            os.fsync(temp.fileno())
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)

    dir_fd = os.open(claims_dir, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(dir_fd)
    finally:
        os.close(dir_fd)
    return path


def consume_build_admission(packet, dry):
    """Consume the matching host reservation once, before the shell creates a job."""
    token = packet["token"]
    if not isinstance(token, str) or not re.fullmatch(r"[a-f0-9]{32,64}", token):
        return False
    root = Path.home() / "windmill-generalize/.conveyor"
    with (root / ("build-driver-" + token + ".lock")).open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        reserved = json.loads((root / ("build-dispatch-journal-" + token + ".json")).read_bytes())
        binding = dict(reserved["binding"])
        binding["work_dir"] = str(canonical(binding["work_dir"]))
        expected = {key: packet[key] for key in ("attempt", "machine", "work_dir", "seat", "unit", "stage")}
        expected["package"] = packet["pointer"]
        if binding != expected or reserved["state"] not in ("reserved", "accepted"):
            return False
        receipt = root / ("build-driver-" + token + ".json")
        if dry:
            return not receipt.exists()
        # O_EXCL makes a second process fail even after a crash. Incomplete
        # local receipts are deliberately treated as occupied.
        with receipt.open("x", encoding="utf-8") as stream:
            json.dump({"build_driver_admission": expected}, stream)
            stream.flush()
            os.fsync(stream.fileno())
        directory = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(directory)
        finally:
            os.close(directory)
        return True


def build_admission(directory, seat, version, dry):
    """The staged receipt identifies a candidate. Only the controller admits it."""
    try:
        work = canonical(directory)
        machine = {"bazzite-hh": "handheld", "bazzite-pc": "pc"}[socket.gethostname().split(".")[0]]
        units = {line.rsplit("/", 1)[-1] for line in Path("/proc/self/cgroup").read_text().splitlines()
                 if "/" in line and line.endswith(".service")}
        unit = next(iter(units)) if len(units) == 1 else None
        expected_unit = os.environ.get("WINDMILL_DISPATCH_UNIT")
        if expected_unit and expected_unit != unit:
            return False
        packet = {"scope": "driver", "stage": "build", "machine": machine, "work_dir": str(work),
                  "seat": int(seat), "unit": unit, "version": int(version), "dry_run": dry == "1",
                  "route": os.environ.get("WINDMILL_DISPATCH_ROUTE", "manual"),
                  "token": os.environ.get("WINDMILL_DISPATCH_TOKEN")}
        if os.environ.get("WINDMILL_DISPATCH_ATTEMPT"):
            packet["attempt"] = os.environ["WINDMILL_DISPATCH_ATTEMPT"]
        marker = Path(directory) / "STAGING-PASS.json"
        try:
            if marker.is_symlink():
                return False
            raw = marker.read_bytes()
        except FileNotFoundError:
            packet["package"] = work.name
        else:
            packet["pointer"] = json.loads(raw)["package"]
            packet["pointer_sha256"] = hashlib.sha256(raw).hexdigest()
        reply = subprocess.run(
            ["ssh", "-o", "BatchMode=yes", "-o", "StrictHostKeyChecking=yes", "-o", "ConnectTimeout=10",
             "thinkcentre-ts", "python3 /srv/archive/windmill-stack/pilot/conveyor/source/conveyor/"
             "triggers_dispatch.py admission"],
            input=json.dumps(packet), text=True, capture_output=True, timeout=20, check=True)
        decision = json.loads(reply.stdout)
        allowed = (decision.get("allow") is True and decision.get("mapped") is True
                and type(decision.get("enrolled")) is bool
                and type(decision.get("version")) is int and decision["version"] >= int(version))
        return allowed and (not packet["token"] or consume_build_admission(packet, dry == "1"))
    except (KeyError, TypeError, ValueError, OSError, AttributeError, RecursionError, subprocess.SubprocessError):
        return False


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("claim", "check"))
    parser.add_argument("--dir", required=True)
    parser.add_argument("--job", required=True)
    parser.add_argument("--session")
    parser.add_argument("--jobroot", action="append")
    parser.add_argument("--now", type=float)
    args = parser.parse_args(argv)

    now = time.time() if args.now is None else args.now
    if not math.isfinite(now):
        print("ERROR --now must be finite")
        return 2
    grade_dir = canonical(args.dir)
    package = package_name(grade_dir)
    job = canonical(args.job)
    jobroots = args.jobroot
    if jobroots is None:
        home = Path.home()
        jobroots = [home / "codex-jobs"]
        jobroots.extend(home / f"codex-jobs-seat{seat}" for seat in range(1, 8))
    claims_dir = grade_dir.parent / ".launch-claims"

    try:
        claims_dir.mkdir(mode=0o700, exist_ok=True)
        with (claims_dir / ".lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            refusal = scan_claims(claims_dir, grade_dir, package, now)
            if refusal is None:
                refusal = scan_jobs(map(canonical, jobroots), grade_dir, package, job, now)
            if refusal is not None:
                print(f"REFUSED {refusal}")
                return 3
            if args.mode == "claim":
                path = write_claim(claims_dir, grade_dir, package, job, args.session, now)
                print(f"CLAIMED {path}")
            else:
                print("CLEAR")
    except (OSError, ValueError) as error:
        print("ERROR " + " ".join(str(error).splitlines()))
        return 2
    return 0


if __name__ == "__main__":
    if len(sys.argv) == 6 and sys.argv[1] == "build-admission":
        raise SystemExit(0 if build_admission(*sys.argv[2:]) else 7)
    raise SystemExit(main())
