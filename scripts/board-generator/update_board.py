#!/usr/bin/env python3
"""Regenerate the marked fleet board from read-only fleet probes."""
import argparse
import ast
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import date, datetime, timedelta
import difflib
import fcntl
import hashlib
import json
import math
import os
from pathlib import Path
import re
import shlex
import stat
import subprocess
import sys
import tempfile
from zoneinfo import ZoneInfo


# VM lane-watcher watcher-config.json uses host/path/sudo and the SSH
# aliases below. hnode uses the keys in its existing client configuration.
HOME = Path.home()
BOARD = HOME / "workspace/NOW.md"
STATE = HOME / ".local/state/board-generator/last-good.json"
WATCHER_CONFIG = HOME / "workspace/lane-watcher/watcher-config.json"
WATCHER_STATE = HOME / ".local/state/lane-watcher"
HOOK_LOG = HOME / "hooks/logs/lane-watcher-dispatch.jsonl"
LANE_QUEUE = HOME / "workspace/goals/agent-web-browser-plugin-research/hidden_files/lane-queue.md"
SSH_CONFIG = "/home/hatch/.ssh/config"
REMOTE_HOME = Path("/home/bazzite")
REPOS = {"windmill": "windmill-conveyor", "house-scripts": "house-scripts",
         "project-handoff": "project-handoff", "homekey": "homekey"}
CONVEYOR_FILE = "source/conveyor/conveyor.py"
QUEUE_ROOT = Path("/srv/archive/windmill-stack/pilot/conveyor")
MANIFEST = QUEUE_ROOT.parent / "chief-ingest-operator/receipts.json"
ROUTES = {
    "PC": {"host": "pclinux-ts", "node": "pc", "primary": "hnode", "sudo": False},
    "Handheld": {"host": "handheld-ts", "node": "handheld", "primary": "hnode", "sudo": False},
    "ThinkCentre": {"host": "thinkcentre-ts", "node": "thinkcentre", "primary": "hnode", "sudo": True},
}
ROUTE_TIMEOUT = 8
POOL_ROOT = REMOTE_HOME / ".codex/sessions"
ALLOWANCES = {host: REMOTE_HOME / "chief" / name for host, name in
              (("PC", "allowance-pc.json"), ("Handheld", "allowance-handheld.json"))}
JOB_ROOTS = ("codex-jobs", *(f"codex-jobs-seat{i}" for i in range(2, 8)), "claude-jobs")
SEVEN_AGY = ("pc", "seven-gemini")
EASTERN = ZoneInfo("America/New_York")
RESET_REFERENCE = datetime(2026, 11, 20, 12, 12, tzinfo=EASTERN)
TERMINAL = ("accepted", "rejected", "cancelled", "blocked")
BEGIN = b"<!-- BEGIN GENERATED BOARD -->"
END = b"<!-- END GENERATED BOARD -->"
PREFIXES = ("- Repos (PC):", "- Conveyor (ThinkCentre):", "- Seven profile & receipts:",
            "- Watcher & lanes:", "- Pool & caps:")
SAFE_ID = re.compile(r"[A-Za-z0-9_.-]+")
JOB_ID = re.compile(r"(\d{8}-\d{6})-\d+")
JOB_STATUSES = {"OK", "FAIL", "BUSY", "BLOCKED", "LIMIT", "TIMEOUT", "DRYRUN",
                "NOCODEX", "NOCLAUDE", "NOAUTH"}
READ_ERRORS = (OSError, ValueError, TypeError, KeyError, AttributeError, OverflowError,
               RecursionError, SyntaxError, subprocess.SubprocessError)


class SourceError(ValueError):
    """A diagnostic supplied by the reader, safe to print."""


def require(condition, reason):
    if not condition:
        raise SourceError(reason)


def hex_id(value, width):
    return isinstance(value, str) and re.fullmatch(f"[0-9a-f]{{{width}}}", value) is not None


def number(value, lower=0, upper=math.inf):
    return type(value) in (int, float) and math.isfinite(value) and lower <= value <= upper


def epoch(value):
    if isinstance(value, str):
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        require(parsed.tzinfo is not None, "timestamp has no timezone")
        value = parsed.timestamp()
    require(number(value, 1, 253402214399), "invalid timestamp")
    return value


def read_json(path):
    def unique(pairs):
        result = {}
        for key, value in pairs:
            require(key not in result, "duplicate JSON field")
            result[key] = value
        return result
    return json.loads(path.read_bytes(), object_pairs_hook=unique)


def files_in(path, predicate):
    return sorted(item for item in path.iterdir() if predicate(item))


def source(path, reader):
    """Keep read failures and safe source projections in the same envelope."""
    try:
        return {"query": str(path), "value": reader()}
    except READ_ERRORS as exc:
        # Exception text from external commands or documents can contain secrets.
        detail = (str(exc) if type(exc) is SourceError else type(exc).__name__)
        return {"query": str(path), "error": detail}


def checkout_main(repo, width):
    result = subprocess.run(["git", "-C", str(repo), "rev-parse", "--verify", "refs/heads/main"],
                            capture_output=True, text=True, check=True, timeout=3)
    sha = result.stdout.strip()
    require(hex_id(sha, 40), "invalid main commit")
    return sha[:width]


def file_sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def newest_pool(root):
    # The watcher chooses newest by mtime, then uses the last primary event
    # in that rollout. Use the rollout's embedded start time across hosts.
    candidates = []
    def fail(exc):
        raise exc
    for base, _, names in os.walk(root, onerror=fail):
        for name in names:
            if name.startswith("rollout-") and name.endswith(".jsonl"):
                path = Path(base) / name
                if not path.is_symlink():
                    candidates.append((path.stat().st_mtime_ns, path))
    require(bool(candidates), "pool readout missing (no rollouts)")
    _, latest = max(candidates)
    start = datetime.strptime(latest.name[8:27], "%Y-%m-%dT%H-%M-%S").replace(tzinfo=EASTERN).timestamp()
    sample = None
    with latest.open(encoding="utf-8") as stream:
        for line in stream:
            # A writer may still be appending the final record.
            if not line.endswith("\n"):
                break
            row = json.loads(line)
            if row.get("type") == "session_meta":
                start = epoch(row.get("payload", {}).get("timestamp") or row["timestamp"])
            primary = ((row.get("payload") or {}).get("rate_limits") or {}).get("primary")
            if primary and "used_percent" in primary:
                sample = {"used_percent": primary["used_percent"], "sample_at": epoch(row["timestamp"]),
                          "resets_at": primary.get("resets_at")}
    require(sample is not None and number(sample["used_percent"], 0, 100),
            "pool readout missing (no valid primary sample in newest rollout)")
    if sample["resets_at"] is not None:
        sample["resets_at"] = epoch(sample["resets_at"])
    return {"path": str(latest), "rollout_at": start, **sample}


def allowance(path):
    doc = read_json(path)
    required = {"date", "day_start_used", "global_daily_cap", "max_concurrent",
                "points_sub_budget", "seats", "written_by"}
    require(isinstance(doc, dict) and required <= doc.keys(), "missing allowance fields")
    require(date.fromisoformat(doc["date"]).isoformat() == doc["date"], "invalid allowance date")
    require(number(doc["day_start_used"], 0, 100) and number(doc["global_daily_cap"], 0, 100)
            and type(doc["max_concurrent"]) is int and doc["max_concurrent"] >= 0
            and number(doc["points_sub_budget"], 0, 100)
            and isinstance(doc["seats"], list) and isinstance(doc["written_by"], str),
            "invalid allowance values")
    result = {key: doc[key] for key in ("date", "global_daily_cap")}
    if doc.get("resets_at") is not None:
        result["resets_at"] = epoch(doc["resets_at"])
    return result


def job_lane(root):
    try:
        jobs = files_in(root, lambda path: JOB_ID.fullmatch(path.name)
                        and not path.is_symlink() and path.is_dir())
    except FileNotFoundError:
        return {"lane": root.name, "state": "missing"}
    for job in reversed(jobs):
        stamp = JOB_ID.fullmatch(job.name)[1]
        start = datetime.strptime(stamp, "%Y%m%d-%H%M%S").replace(tzinfo=EASTERN).timestamp()
        status_file = job / "status.txt"
        try:
            with status_file.open(encoding="utf-8") as stream:
                fields = stream.readline().split(maxsplit=2)
        except FileNotFoundError:
            return {"lane": root.name, "job": job.name, "start": start, "state": "running", "status": None}
        require(len(fields) >= 2 and fields[0] == "STATUS" and
                fields[1] in JOB_STATUSES, "invalid job status.txt")
        # A refused launch can be newer than the job that still holds the seat.
        if fields[1] not in ("BUSY", "DRYRUN"):
            state = "blocked" if fields[1] == "BLOCKED" else "idle"
            return {"lane": root.name, "job": job.name, "start": start, "state": state, "status": fields[1]}
    return {"lane": root.name, "state": "idle"}


def conveyor_records(directory):
    paths = files_in(directory, lambda path: path.suffix == ".json")
    require(bool(paths), "no native package records")
    records = []
    for path in paths:
        row = read_json(path)
        pid, state = row["package_id"], row["state"]
        require(isinstance(pid, str) and SAFE_ID.fullmatch(pid) and pid == path.stem
                and isinstance(state, str) and SAFE_ID.fullmatch(state), "invalid native package record")
        driver = row.get("driver")
        records.append({"package_id": pid, "state": state,
                        "driver": driver if driver in ("chief-stream", "windmill", "external", "sweep", "five") else None})
    return records


def assigned_value(tree, name):
    values = [node.value for node in tree.body
              if isinstance(node, ast.Assign) and any(isinstance(target, ast.Name)
                                                      and target.id == name for target in node.targets)]
    require(len(values) == 1, f"ambiguous {name} assignment")
    return values[0]


def profile_manifest(code, manifest):
    # Read literals and the named AGY_HOME constant. Never import conveyor.py.
    tree = ast.parse(code)
    profile = assigned_value(tree, "CHIEF_ROLLOUT_PROFILE")
    require(isinstance(profile, ast.Dict), "invalid live rollout profile")
    fields = {ast.literal_eval(key): value for key, value in zip(profile.keys, profile.values)}
    homes = []
    require(isinstance(fields["homes"], (ast.Tuple, ast.List)), "invalid live home list")
    for node in fields["homes"].elts:
        if ast.unparse(node) == "chief_ingest.AGY_HOME":
            # The deployed source contains the constant in its embedded module.
            # Inspect the string literal's assignment without evaluating it.
            embedded = []
            for statement in tree.body:
                if (isinstance(statement, ast.AugAssign) and
                        isinstance(statement.target, ast.Name) and statement.target.id == "CHIEF_INGEST_CODE"):
                    embedded.extend(n.value for n in ast.parse(ast.literal_eval(statement.value)).body
                                    if isinstance(n, ast.Assign) and any(isinstance(t, ast.Name)
                                    and t.id == "AGY_HOME" for t in n.targets))
            require(len(embedded) == 1, "ambiguous AGY_HOME assignment")
            node = embedded[0]
        home = ast.literal_eval(node)
        require(isinstance(home, tuple) and len(home) == 2
                and all(isinstance(item, str) and SAFE_ID.fullmatch(item) for item in home), "invalid live home")
        homes.append(home)
    retired = ast.literal_eval(assigned_value(tree, "CHIEF_GEN6_HOMES"))
    generation = ast.literal_eval(fields["generation"])
    pin = ast.literal_eval(fields["policy"])
    require((not homes or SEVEN_AGY in homes) and len(homes) == len(set(homes))
            and type(generation) is int and generation > 0 and hex_id(pin, 64),
            "invalid Seven home, generation or manifest pin")
    raw = manifest.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == pin, "manifest bytes disagree with profile pin")
    doc = json.loads(raw)
    require(doc["schema"] == 1 and isinstance(doc["receipts"], list), "invalid receipt manifest")
    expiries = [epoch(row["expires_at"]) for row in doc["receipts"]]
    return {"home": SEVEN_AGY if homes else None, "generation": generation,
            "gen6_homes": len(set(homes) & set(retired)), "pin": pin, "expiries": sorted(expiries)}


def probe_host(host, paths):
    if host == "ThinkCentre":
        deployed = QUEUE_ROOT / CONVEYOR_FILE
        packages = Path(paths["packages"])
        raw = source(deployed, deployed.read_bytes)
        if "error" in raw:
            digest = raw
            profile = {"query": f"{deployed}#CHIEF_ROLLOUT_PROFILE + {MANIFEST}", "error": raw["error"]}
        else:
            code = raw["value"]
            digest = source(deployed, lambda: hashlib.sha256(code).hexdigest())
            profile = source(f"{deployed}#CHIEF_ROLLOUT_PROFILE + {MANIFEST}",
                             lambda: profile_manifest(code, MANIFEST))
        return {"hash": digest, "records": source(packages / "*.json", lambda: conveyor_records(packages)),
                "profile": profile}
    names = JOB_ROOTS + (("agy-jobs",) if host == "PC" else ())
    jobs = {name: source(REMOTE_HOME / name, lambda: job_lane(REMOTE_HOME / name)) for name in names}
    pool_path, cap_path = Path(paths["pool"]), Path(paths["allowance"])
    values = {"pool": source(pool_path, lambda: newest_pool(pool_path)),
              "allowance": source(cap_path, lambda: allowance(cap_path)), "jobs": jobs}
    if host == "PC":
        values["repos"] = {
            label: source(f"{REMOTE_HOME / repo} refs/heads/main",
                          lambda: checkout_main(REMOTE_HOME / repo, 40 if label == "windmill" else 8))
            for label, repo in REPOS.items()
        }
        path = REMOTE_HOME / REPOS["windmill"] / CONVEYOR_FILE
        values["hash"] = source(path, lambda: file_sha(path))
    return values


# The remote program ends above this line. Ship only its read-only code.
def watcher_paths(config):
    paths = {host: {"pool": str(POOL_ROOT), "allowance": str(path)} for host, path in ALLOWANCES.items()}
    paths["ThinkCentre"] = {"packages": str(QUEUE_ROOT / "packages")}
    for host, route in ROUTES.items():
        require(set(route) == {"host", "node", "primary", "sudo"}
                and all(SAFE_ID.fullmatch(route[key]) for key in ("host", "node"))
                and not any(route[key].startswith("-") for key in ("host", "node"))
                and route["primary"] in ("hnode", "ssh") and type(route["sudo"]) is bool,
                f"invalid route for {host}")
    for host in ALLOWANCES:
        pool = [spec for spec in config["pools"] if spec.get("host") == ROUTES[host]["host"]]
        require(len(pool) == 1 and pool[0].get("kind") == "pool" and pool[0].get("path") == str(POOL_ROOT),
                f"watcher pool route changed for {host}")
    cap = config["allowance"]
    require(cap.get("kind") == "json" and cap.get("host") == ROUTES["Handheld"]["host"]
            and cap.get("path") == str(ALLOWANCES["Handheld"]),
            "watcher allowance route changed")
    conveyor = [spec for spec in config["sources"] if spec.get("kind") == "conveyor"]
    require(len(conveyor) == 1 and conveyor[0].get("host") == ROUTES["ThinkCentre"]["host"]
            and conveyor[0].get("sudo") is ROUTES["ThinkCentre"]["sudo"]
            and conveyor[0].get("path") == paths["ThinkCentre"]["packages"], "watcher conveyor route changed")
    return paths


def route_probe(host, paths, program):
    settings = ROUTES[host]
    code = program + "\nprint(json.dumps(probe_host(" + repr(host) + ", " + repr(paths) + ")))"
    primary = settings["primary"]
    attempts = []
    invalid = False
    for route in (primary, "ssh" if primary == "hnode" else "hnode"):
        argv = (["sudo", "-n"] if settings["sudo"] else []) + ["python3", "-c", code]
        if route == "hnode":
            command = ["hnode", "run", settings["node"], "--", *argv]
        else:
            command = ["ssh", "-F", SSH_CONFIG, "-o", "BatchMode=yes", "-o", "ConnectTimeout=8",
                       "-o", "StrictHostKeyChecking=yes", "-o", "UpdateHostKeys=no",
                       settings["host"], shlex.join(argv)]
        try:
            result = subprocess.run(command, capture_output=True, timeout=ROUTE_TIMEOUT, check=True)
        except (OSError, subprocess.SubprocessError) as exc:
            attempts.append(f"{route} {type(exc).__name__}")
            continue
        try:
            values = json.loads(result.stdout)
            require(isinstance(values, dict) and bool(values), "invalid probe envelope")
        except (ValueError, RecursionError):
            attempts.append(f"{route} invalid probe envelope")
            invalid = True
            continue
        return {"route": route, "attempts": attempts, "values": values}
    return {"kind": "SOURCE ERROR" if invalid else "UNREACHABLE", "attempts": attempts}


def probe_all(config):
    paths = watcher_paths(config)
    code = Path(__file__).read_text(encoding="utf-8").split(
        "\n# The remote program ends above this line.", 1)[0]
    with ThreadPoolExecutor(max_workers=len(ROUTES)) as executor:
        pending = {host: executor.submit(route_probe, host, paths[host], code) for host in ROUTES}
        local = probe_local(config)
        return {**{host: future.result() for host, future in pending.items()}, "VM": local}


def heartbeat_stamp(directory):
    path = directory / "heartbeat.json"
    try:
        return {"path": str(path), "time": epoch(read_json(path)["time"])}
    except FileNotFoundError:
        path = directory / "heartbeat"
        info = path.stat()
        require(stat.S_ISREG(info.st_mode), "invalid heartbeat file")
        return {"path": str(path), "time": epoch(info.st_mtime)}


def watcher_dispatch(directory, hook_log, state):
    pending = state["pending"]
    require(isinstance(pending, dict) and all(isinstance(row, dict) for row in pending.values()),
            "invalid watcher pending events")
    receipts = {}
    groups = set()
    for path in files_in(directory / "receipts", lambda item: item.suffix == ".json"):
        row = read_json(path)
        require(row["status"] in ("claimed", "delivered"), "invalid watcher receipt status")
        ids = row.get("batch_ids")
        if ids is not None:
            require(isinstance(ids, list) and path.stem in ids
                    and all(isinstance(item, str) and SAFE_ID.fullmatch(item) for item in ids),
                    "invalid receipt batch IDs")
            groups.add(tuple(sorted(set(ids))))
        receipts[path.stem] = row["status"]
    # The original ack writer drops batch_ids from delivered receipts.
    # Recover the grouping from the hook's wake records for those receipts.
    ungrouped = receipts.keys() - {ident for group in groups for ident in group}
    if ungrouped:
        with hook_log.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.endswith("\n"):
                    break
                row = json.loads(line)
                if row.get("outcome") != "wake":
                    continue
                payload = row.get("payload")
                require(isinstance(payload, dict), "invalid hook wake payload")
                batch = payload.get("lane_batch", payload)
                require(isinstance(batch, dict), "invalid hook lane batch")
                if "batch_ids" not in batch and "lane_batch" not in payload:
                    continue  # A standalone block or grade wake has no lane batch.
                ids = batch.get("batch_ids")
                require(isinstance(ids, list) and all(isinstance(item, str) and SAFE_ID.fullmatch(item)
                                                     for item in ids),
                        "invalid hook wake batch IDs")
                if ungrouped.intersection(ids):
                    groups.add(tuple(sorted(set(ids))))
        require(receipts.keys() <= {ident for group in groups for ident in group},
                "dispatch batch grouping missing")
    expected = {ident for group in groups for ident in group}
    verdict_times = []
    for row in pending.values():
        if row.get("kind") == "grade-file":
            require(type(row["version"]) is int and row["version"] > 0, "invalid pending grade stamp")
            verdict_times.append(epoch(row["version"] / 1e9))
        elif row.get("kind") == "grade-complete":
            verdict_times.append(epoch(row["version"]))
    return {"batches": len(groups), "acked": sum(value == "delivered" for value in receipts.values()),
            "receipts": len(expected), "pending_events": len(pending),
            "latest_pending_verdict": max(verdict_times, default=None)}


def queue_pending(path):
    """Read the pending section or pending count in the newest sweep entry."""
    with path.open(encoding="utf-8") as stream:
        lines = stream.read().splitlines()
        stamp = os.fstat(stream.fileno()).st_mtime
    pending_heading = re.compile(r"^#{2,6}\s+(?:pending(?:\s+(?:judgments?|items|entries))*|"
                                 r"(?:items\s+)?(?:awaiting|need(?:ing)?)(?:\s+Five.s)?\s+judgment)\s*$", re.I)
    queue_count = re.compile(r"^(?:[-*]\s+)?(?:lane-queue\s+)?pending(?:\s+(?:judgments?|items|entries))*"
                             r"\s*:\s*(\d+|none)\s*\.?$", re.I)
    no_pending = re.compile(r"^(?:[-*]\s+)?(?:no pending (?:judgment|items|entries)|"
                            r"nothing (?:pending|needs judgment))\s*\.?$", re.I)
    headings = [index for index, line in enumerate(lines) if line.startswith("## ")]
    end = headings[1] if len(headings) > 1 else len(lines)
    for index, line in enumerate(lines[:end]):
        plain = line.strip().replace("**", "")
        matched = queue_count.fullmatch(plain)
        if matched or no_pending.fullmatch(plain):
            count = matched[1] if matched else "none"
            return {"count": 0 if count.lower() == "none" else int(count), "mtime": stamp}
        if pending_heading.fullmatch(plain):
            level = len(plain.split()[0])
            items = []
            for entry in lines[index + 1:]:
                if re.match(r"^#{1," + str(level) + r"}\s", entry):
                    break
                if entry.strip():
                    items.append(entry)
            if len(items) == 1 and (items[0].lower().strip("-*. ") == "none" or no_pending.fullmatch(items[0])):
                return {"count": 0, "mtime": stamp}
            bullets = [match for item in items if (match := re.match(r"^( *)(?:[-*]|\d+\.)\s+(.*)", item))]
            require(bool(bullets), "pending section has no recognizable entries")
            indent = min(len(match[1]) for match in bullets)
            top = [match[2] for match in bullets if len(match[1]) == indent]
            ids = sorted({ident for item in top for ident in re.findall(r"`([A-Za-z0-9_.-]+)`", item)})
            return {"count": len(top), "items": ids, "mtime": stamp}
    raise SourceError("newest lane-queue entry has no recognizable pending summary")


def probe_local(config):
    directory = WATCHER_STATE
    state_file = directory / "state.json"
    log = Path(config.get("dispatch_hook_log") or HOOK_LOG).expanduser()
    return {"route": "local", "values": {
        "heartbeat": source(directory / "heartbeat.json (or heartbeat)", lambda: heartbeat_stamp(directory)),
        "dispatch": source(f"{state_file} + {directory / 'receipts'} + {log}",
                           lambda: watcher_dispatch(directory, log, read_json(state_file))),
        "queue": source(LANE_QUEUE, lambda: queue_pending(LANE_QUEUE)),
    }}


def clock_text(value, fmt="%b %d %H:%M %Z"):
    return datetime.fromtimestamp(value, EASTERN).strftime(fmt)


def banner(kind, detail):
    return f"**[{kind}: {detail}]**"


def load_cache(path):
    try:
        cache = read_json(path)
        require(isinstance(cache, dict) and cache["version"] == 1 and isinstance(cache["entries"], dict),
                "invalid last-good schema")
        for value in cache["entries"].values():
            require(isinstance(value["summary"], str) and bool(value["summary"])
                    and len(value["summary"].splitlines()) == 1, "invalid last-good summary")
            require(number(value["verified_at"], 1, 253402214399), "invalid last-good timestamp")
            require(value.get("total") is None or (type(value["total"]) is int and value["total"] > 0),
                    "invalid last-good total")
        return cache["entries"], False
    except FileNotFoundError:
        return {}, False
    except READ_ERRORS:
        return {}, True


class Board:
    """Render with per-source errors and frozen last-good context."""

    def __init__(self, probes, cache, now):
        self.probes = probes
        self.previous = cache
        self.cache = dict(cache)
        self.now = now
        self.degraded = False

    def flag(self, kind, detail):
        self.degraded = True
        return banner(kind, detail)

    def issue(self, key, kind, detail):
        prior = self.previous.get(key)
        if prior:
            detail += f"; last verified {clock_text(prior['verified_at'])}: {prior['summary']}"
        return self.flag(kind, detail)

    def remember(self, key, summary, **facts):
        old = self.previous.get(key, {})
        retained = {"summary": summary, **facts}
        if {k: v for k, v in old.items() if k != "verified_at"} != retained:
            self.cache[key] = {**retained, "verified_at": self.now}

    def read(self, host, name, child=None):
        key = f"{host}.{name}" + (f".{child}" if child else "")
        probe = self.probes[host]
        if "kind" in probe:
            detail = f"{host} via hnode and ssh" if probe["kind"] == "UNREACHABLE" else f"{host} probe unavailable"
            return None, self.issue(key, probe["kind"], detail)
        try:
            entry = probe["values"][name]
            if child:
                entry = entry[child]
            if "error" in entry:
                return None, self.issue(key, "SOURCE ERROR", f"{host} {name}: {entry['error']}")
            return entry["value"], ""
        except (KeyError, TypeError):
            return None, self.issue(key, "SOURCE ERROR", f"{host} {name} missing from probe")

    def section(self, host, name, render, child=None):
        value, error = self.read(host, name, child)
        key = f"{host}.{name}" + (f".{child}" if child else "")
        if error:
            return error
        try:
            return render(value, key)
        except READ_ERRORS as exc:
            detail = str(exc) if type(exc) is SourceError else "invalid projected data"
            return self.issue(key, "SOURCE ERROR", detail)

    def repos(self):
        if "kind" in self.probes["PC"]:
            return self.issue("PC.repos", self.probes["PC"]["kind"], "PC via hnode and ssh")
        repos = []
        for label in REPOS:
            def text(sha, key):
                require(hex_id(sha, 40 if label == "windmill" else 8), "invalid commit SHA")
                summary = f"{label} `{sha}`"
                self.remember(key, summary)
                return summary
            repos.append(self.section("PC", "repos", text, label))

        def compare(digest, key):
            require(hex_id(digest, 64), "invalid PC conveyor.py hash")
            summary = f"`conveyor.py` SHA-256 `{digest}`"
            self.remember(key, summary)
            deployed, error = self.read("ThinkCentre", "hash")
            if not error and not hex_id(deployed, 64):
                error = self.issue("ThinkCentre.hash", "SOURCE ERROR", "invalid deployed hash")
            if error:
                parity = f"ThinkCentre parity UNVERIFIED {error}"
            else:
                self.remember("ThinkCentre.hash", f"deployed SHA-256 `{deployed}`")
                parity = "ThinkCentre match" if deployed == digest else self.flag(
                    "DEPLOY DRIFT", f"PC {digest[:12]} != ThinkCentre {deployed[:12]}")
            return f"{summary}, {parity}"

        hash_text = self.section("PC", "hash", compare)
        if all("**[" not in item for item in repos):
            self.remember("PC.repos", "; ".join(repos))
        return "; ".join([f"{repos[0]} ({hash_text})", *repos[1:]])

    def conveyor(self, records, key):
        require(isinstance(records, list) and records, "no native package records")
        total = len(records)
        require(total >= self.previous.get(key, {}).get("total", 0), "native record total regressed")
        identifiers = [row["package_id"] for row in records]
        require(len(set(identifiers)) == total and all(SAFE_ID.fullmatch(pid) for pid in identifiers)
                and all(SAFE_ID.fullmatch(row["state"]) for row in records), "invalid native records")
        counts = Counter(row["state"] for row in records)
        active = [f"`{row['package_id']}` ({row['state']})" for row in records if row["state"] not in TERMINAL]

        def counts_text(counter, include_empty_terminal=True):
            order = (*TERMINAL, *sorted(counter.keys() - set(TERMINAL)))
            return ", ".join(f"{counter[state]} {state}" for state in order
                             if include_empty_terminal or state in counter)

        summary = f"**{total} records** ({counts_text(counts)})"
        split = ""
        if all(row.get("driver") in ("chief-stream", "windmill", "external", "sweep", "five") for row in records):
            chief = Counter(row["state"] for row in records if row["driver"] == "chief-stream")
            feed = Counter(row["state"] for row in records if row["driver"] == "five")
            original = counts - chief - feed
            split = (f"{original.total()} original ({counts_text(original)}), "
                     f"{chief.total()} chief-stream ({counts_text(chief)})")
            if feed.total() > 0:
                split += f", {feed.total()} feed ({counts_text(feed, include_empty_terminal=False)})"
            self.remember(key, f"{summary}; {split}", total=total)
        else:
            # Preserve the append-only count watermark even if only the split fails.
            self.remember(key, summary, total=total)
            split = self.flag("SOURCE ERROR", "split field unidentified")
        return f"{summary}; {split}; non-terminal packages: {', '.join(sorted(active)) or 'none'}"

    def profile(self, row, key):
        home = row["home"]
        require((home is None or tuple(home) == SEVEN_AGY)
                and type(row["generation"]) is int and row["generation"] > 0
                and type(row["gen6_homes"]) is int and row["gen6_homes"] >= 0 and hex_id(row["pin"], 64)
                and isinstance(row["expiries"], list), "invalid Seven profile or manifest")
        expiries = sorted(epoch(value) for value in row["expiries"])
        now = self.now
        active = [value for value in expiries if value > now]
        expired = len(expiries) - len(active)
        soon = sum(value < now + 86400 for value in active)
        if home is None:
            profile = f"no chief homes in live profile (gen {row['generation']})"
        else:
            profile = f"`(pc, seven-gemini)` gen {row['generation']} ({row['gen6_homes']} gen-6 in live profile)"
        summary = f"{profile}; manifest **{len(expiries)} rows**, pin `{row['pin'][:8]}`"
        if expiries:
            summary += f", expiry range {clock_text(expiries[0])} – {clock_text(expiries[-1])}"
        self.remember(key, summary)
        detail = f"; {len(active)} active, {expired} expired"
        if expired:
            detail += " " + self.flag("STALE / EXPIRED", str(expired))
        if soon:
            detail += " " + banner("EXPIRING <24h", str(soon))
        return summary + detail

    def lanes(self, host):
        probe = self.probes[host]
        if "kind" in probe:
            return self.issue(f"{host}.jobs", probe["kind"], f"{host} job lanes")
        idle = Counter()
        visible = []
        names = JOB_ROOTS + (("agy-jobs",) if host == "PC" else ())
        for name in names:
            def job_text(row, _):
                state = row["state"]
                if state == "idle":
                    idle[name.split("-")[0]] += 1
                    return ""
                if state == "missing":
                    return self.flag("SOURCE ERROR / MISSING DIR", f"{host} {name}")
                require(state in ("running", "blocked") and JOB_ID.fullmatch(row["job"]), "invalid job state")
                start = epoch(row["start"])
                detail = f"{name}/{row['job']} since {clock_text(start)}"
                if state == "running" and row["status"] is None and self.now - start > 14400:
                    return self.flag("STALE / LONG-RUNNING >4h", detail)
                return f"{state} {detail}"

            text = self.section(host, "jobs", job_text, name)
            if text:
                visible.append(text)
        counts = " + ".join(f"{idle[kind]} {kind}" for kind in ("codex", "claude", "agy") if idle[kind])
        summary = ", ".join(([counts + " idle"] if counts else []) + visible)
        if not any("**[" in text for text in visible):
            self.remember(f"{host}.jobs", summary)
        return summary

    def watcher(self):
        def heartbeat(row, key):
            stamp = epoch(row["time"])
            require(stamp <= self.now + 60, "heartbeat is in the future")
            if self.now - stamp > 900:
                return self.flag("STALE", f"watcher heartbeat >15m, last {clock_text(stamp)}")
            self.remember(key, f"heartbeat at {clock_text(stamp)}")
            return "watcher LIVE"

        def dispatch(row, key):
            batches, acked, receipts, pending = (row[field] for field in ("batches", "acked", "receipts",
                                                                         "pending_events"))
            require(all(type(value) is int and value >= 0 for value in (batches, acked, receipts, pending))
                    and acked <= receipts, "invalid watcher dispatch counts")
            summary = f"{batches} batches, {acked}/{receipts} dispatch-ack receipts"
            self.remember(key, summary)
            return summary + (f", {pending} unqueued watcher events" if pending else "")

        def queue(row, key):
            count = row["count"]
            require(type(count) is int and count >= 0, "invalid lane-queue pending count")
            summary = f"lane-queue pending: {count}"
            items = row.get("items", [])
            require(isinstance(items, list) and all(SAFE_ID.fullmatch(item) for item in items), "invalid pending ID")
            if items:
                summary += " (" + ", ".join(f"`{item}`" for item in sorted(set(items))) + ")"
            local_dispatch = self.probes["VM"]["values"].get("dispatch", {}).get("value", {})
            verdict = local_dispatch.get("latest_pending_verdict")
            if verdict is not None and epoch(verdict) > epoch(row["mtime"]):
                return self.flag("STALE", f"{summary} as of {clock_text(row['mtime'])}; newer unqueued verdict")
            self.remember(key, summary)
            return summary

        heartbeat_text = self.section("VM", "heartbeat", heartbeat)
        dispatch_text = self.section("VM", "dispatch", dispatch)
        queue_text = self.section("VM", "queue", queue)
        return (f"{heartbeat_text}, {dispatch_text}; {queue_text}; jobs: PC {self.lanes('PC')}; "
                f"Handheld {self.lanes('Handheld')}")

    def pool(self, caps):
        samples, problems = {}, []
        for host in ALLOWANCES:
            sample, error = self.read(host, "pool")
            if not error:
                try:
                    require(number(sample["used_percent"], 0, 100)
                            and epoch(sample["rollout_at"]) <= epoch(sample["sample_at"]) + 1
                            and epoch(sample["sample_at"]) <= self.now + 60, "invalid pool readout")
                    if sample["resets_at"] is not None:
                        epoch(sample["resets_at"])
                except READ_ERRORS:
                    error = self.issue(f"{host}.pool", "SOURCE ERROR", f"{host} pool readout invalid")
            if error:
                problems.append(error)
            else:
                samples[host] = sample
        if not samples:
            return " ".join(problems)
        host = max(samples, key=lambda name: (samples[name]["rollout_at"], samples[name]["sample_at"]))
        chosen = samples[host]
        stamp, reset = chosen["sample_at"], chosen["resets_at"]
        if reset is None:
            reset = next((cap["resets_at"] for cap in caps
                          if cap and cap.get("resets_at") is not None and
                          cap["date"] == datetime.fromtimestamp(self.now, EASTERN).date().isoformat()), None)
        start = latest_reset(self.now, reset)
        pct = f"{chosen['used_percent']:.1f}%"
        sample_text = f"{pct} used as of {clock_text(stamp)}, {host}"
        if stamp < start:
            value = self.flag("STALE", f"no post-reset pool sample since {clock_text(start)}; pre-reset {sample_text}")
        elif self.now - stamp > 43200:
            value = self.flag("STALE / SAMPLE >12h OLD", sample_text)
        elif problems:
            value = sample_text
        else:
            value = f"GPT pool **{pct} used** (as of {clock_text(stamp)}, {host})"
        if problems:
            context = value if stamp >= start and self.now - stamp <= 43200 else "no current sample"
            partial = self.flag("PARTIAL", f"{context}; true pool may be higher")
            value = " ".join(([value] if context != value else []) + [partial, *problems])
        for name, sample in samples.items():
            sample_at = sample["sample_at"]
            host_start = latest_reset(self.now, sample["resets_at"] or reset)
            if host_start <= sample_at <= self.now and self.now - sample_at <= 43200:
                self.remember(f"{name}.pool", f"{sample['used_percent']:.1f}% at {clock_text(sample_at)}")
        if reset is None:
            return value
        reset_text = clock_text(reset, "%a %b %d %H:%M %Z")
        if reset <= self.now:
            return value + "; " + self.flag("STALE / PAST DUE", f"reset {reset_text}; awaiting post-reset readout")
        return value + f", resets {reset_text}"

    def pool_caps(self):
        today = datetime.fromtimestamp(self.now, EASTERN).date()
        caps, values = [], []
        for host in ALLOWANCES:
            cap, error = self.read(host, "allowance")
            if not error:
                try:
                    day = date.fromisoformat(cap["date"])
                    require(number(cap["global_daily_cap"], 0, 100), "invalid allowance cap")
                    if cap.get("resets_at") is not None:
                        epoch(cap["resets_at"])
                except READ_ERRORS:
                    error = self.issue(f"{host}.allowance", "SOURCE ERROR", f"{host} allowance invalid")
            if error:
                caps.append(None)
                values.append(f"{host} {error}")
                continue
            caps.append(cap)
            cap_text = f"{cap['global_daily_cap']:.1f} pts"
            if day != today:
                cap_text = self.flag("STALE CAP", f"dated {day:%a %b %d} ({cap_text}), {today:%a %b %d} cap pending")
            else:
                self.remember(f"{host}.allowance", f"{day:%a %b %d} cap {cap_text}")
            values.append(f"{host} {cap_text}")
        return f"{self.pool(caps)}; {today:%a %b %d} cap: " + ", ".join(values)

    def render(self, bad_cache):
        content = [self.repos(), self.section("ThinkCentre", "records", self.conveyor),
                   self.section("ThinkCentre", "profile", self.profile), self.watcher(), self.pool_caps()]
        if bad_cache:
            content[3] += " " + self.flag("SOURCE ERROR", "invalid last-good.json")
        return [f"{prefix} {value}" for prefix, value in zip(PREFIXES, content)]


def latest_reset(now, reset):
    # The API stamp is authoritative when provided. Weekly recurrences
    # without a stamp use the board's published New York reset calendar.
    if reset is not None:
        week = 7 * 86400
        return reset + math.floor((now - reset) / week) * week
    local = datetime.fromtimestamp(now, EASTERN)
    weeks = (local.date() - RESET_REFERENCE.date()).days // 7
    recent = RESET_REFERENCE + timedelta(weeks=weeks)
    if recent > local:
        recent -= timedelta(weeks=1)
    return recent.timestamp()


def splice_bounds(data):
    """Return body start, body end, history start, and the marker line ending."""
    heading = re.compile(rb"(?m)^## FLEET RESTRUCTURE(?=[ \t\r\n]|\Z)")
    anchors = list(heading.finditer(data))
    require(len(anchors) == 1 and anchors[0].start() > 0, "expected one FLEET RESTRUCTURE heading")
    history = anchors[0].start()
    head = data[:history]
    markers = []
    for marker in (BEGIN, END):
        matches = list(re.finditer(rb"(?m)^" + re.escape(marker) + rb"\r?\n", head))
        require(len(matches) == 1, f"expected one standalone {marker.decode()}")
        markers.append(matches[0])
    begin, end = markers
    require(begin.end() <= end.start(), "generated board markers out of order")
    return begin.end(), end.start(), history, b"\r\n" if begin[0].endswith(b"\r\n") else b"\n"


@contextmanager
def directory_lock(directory):
    # Serialize generator invocations without a separate lock file.
    fd = os.open(directory, os.O_DIRECTORY | os.O_RDONLY)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX)
        yield
    finally:
        os.close(fd)


def fingerprint(info):
    return info.st_dev, info.st_ino, info.st_mode, info.st_size, info.st_mtime_ns, info.st_ctime_ns


def atomic_replace(path, data, original=None):
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix=f".{path.name}.", delete=False) as stream:
        temporary = Path(stream.name)
        try:
            if original is not None:
                info = path.lstat()
                require(stat.S_ISREG(info.st_mode), "NOW.md must be a regular file")
                os.fchmod(stream.fileno(), stat.S_IMODE(info.st_mode))
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
            if original is not None:
                require(path.read_bytes() == original and fingerprint(path.lstat()) == fingerprint(info), "NOW.md changed during collection")
            os.replace(temporary, path)
        finally:
            temporary.unlink(missing_ok=True)


def audit_prose(prose, now):
    today = datetime.fromtimestamp(now, EASTERN).date()
    for line in prose.decode("utf-8", errors="replace").splitlines():
        if re.search(r"\bmain\s+`[0-9a-f]{7,40}`", line, re.I):
            print("warning: hand-written board prose contains a main SHA", file=sys.stderr)
        if not re.search(r"\b(?:lapses?|expires?|resets?|ends?|due|deadline)\b", line, re.I):
            continue
        candidates = re.findall(r"\b\d{4}-\d{2}-\d{2}\b|\b[A-Z][a-z]{2} \d{1,2}(?: \d{4})?\b", line)
        for item in candidates:
            try:
                if item[0].isdigit():
                    day = date.fromisoformat(item)
                else:
                    explicit = len(item.split()) == 3
                    day = datetime.strptime(item if explicit else f"{item} {today.year}", "%b %d %Y").date()
            except ValueError:
                continue
            if day < today:
                print(f"warning: hand-written board date has passed ({item})", file=sys.stderr)


def fixture_probes(directory):
    probes = {}
    for host, file in (("PC", "pc.json"), ("Handheld", "handheld.json"),
                       ("ThinkCentre", "thinkcentre.json"), ("VM", "vm.json")):
        try:
            probe = read_json(directory / file)
            require(isinstance(probe, dict) and ("values" in probe or
                    probe.get("kind") in ("UNREACHABLE", "SOURCE ERROR")), "invalid fixture probe")
        except READ_ERRORS:
            probe = {"kind": "SOURCE ERROR", "attempts": ["fixture probe unreadable"]}
        probes[host] = probe
    return probes


def run(args, path, state_path):
    require(stat.S_ISREG(path.lstat().st_mode), "NOW.md must be a regular file")
    original = path.read_bytes()
    start, end, history, line_end = splice_bounds(original)
    cache, bad_cache = load_cache(state_path)
    if args.source_dir:
        probes = fixture_probes(args.source_dir)
    else:
        try:
            config = read_json(WATCHER_CONFIG)
            probes = probe_all(config)
        except READ_ERRORS as exc:
            detail = str(exc) if type(exc) is SourceError else "watcher configuration unreadable"
            probes = {host: {"kind": "SOURCE ERROR", "attempts": [detail]} for host in ROUTES}
            probes["VM"] = probe_local({})
    now = datetime.now().timestamp()
    board = Board(probes, cache, now)
    lines = board.render(bad_cache)
    require(all(len(line.splitlines()) == 1 for line in lines), "invalid rendered board line")
    body = line_end.join(line.encode("utf-8") for line in lines) + line_end
    changed = body != original[start:end]
    replacement = original[:start] + body + original[end:]

    if args.dry_run:
        print("\n".join(lines))
        sys.stdout.writelines(difflib.unified_diff(
            original.decode("utf-8", errors="replace").splitlines(keepends=True),
            replacement.decode("utf-8", errors="replace").splitlines(keepends=True),
            fromfile=str(path), tofile=f"{path} (generated)"))
    if args.dump_sources:
        print(json.dumps({"board": lines, "sources": probes}, indent=2, ensure_ascii=False))
    if args.check:
        audit_prose(original[end:history], now)
        if changed:
            print("generated board differs from current sources", file=sys.stderr)
    if not (args.dry_run or args.dump_sources or args.check):
        if changed:
            atomic_replace(path, replacement, original)
        if bad_cache or cache != board.cache:
            try:
                state_path.parent.mkdir(parents=True, exist_ok=True)
                document = {"version": 1, "entries": board.cache}
                atomic_replace(state_path, (json.dumps(document, sort_keys=True) + "\n").encode("utf-8"))
            except OSError:
                print("board-generator: could not write last-good.json", file=sys.stderr)
                return 2
    return 2 if board.degraded or (args.check and changed) else 0


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--dry-run", "--diff", dest="dry_run", action="store_true",
                     help="print the rendered block and diff without writing")
    cli.add_argument("--dump-sources", action="store_true", help="print rendered lines and source projections")
    cli.add_argument("--check", action="store_true", help="check drift and lint prose without writing")
    cli.add_argument("--source-dir", type=Path, help="read fixture projections and fixture NOW.md in this directory")
    try:
        args = cli.parse_args(argv)
    except SystemExit as exc:
        return 1 if exc.code else 0
    fixture = args.source_dir
    path, state_path = (fixture / "NOW.md", fixture / "last-good.json") if fixture else (BOARD, STATE)
    try:
        if fixture:
            require(path.resolve() != BOARD.resolve() and state_path.resolve() != STATE.resolve(),
                    "fixture paths overlap live targets")
        if args.dry_run or args.dump_sources or args.check:
            return run(args, path, state_path)
        with directory_lock(path.parent):
            return run(args, path, state_path)
    except READ_ERRORS as exc:
        detail = str(exc) if type(exc) is SourceError else type(exc).__name__
        print(f"board-generator: {detail}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
