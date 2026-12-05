"""BF-1: offline, controller-only brief-feed/v1 shadow transitions.

Not imported by the native driver. Inputs are bounded synthetic snapshots;
outputs are candidate scratch state, never authority to execute a draft.
The caller owns separately protected operator/authority/anchor inputs.
There is no production reader, writer, process or network adapter here.
"""
from dataclasses import dataclass
import hashlib
import json
from pathlib import PurePosixPath
import re
import time


SCHEMA = "brief-feed/v1"
KINDS = frozenset(("grade", "triage", "chief-report", "five-note", "eligible-queue"))
STATES = frozenset(("received", "draft-queued", "draft-running", "shadow-ready",
                    "shadow-parked"))
EFFECTS = ("seat_dispatch", "relay_send", "production_store_write",
           "audit_notification", "follow_on")
FINDING = frozenset(("schema", "id", "revision", "kind", "producer",
                     "source_id", "source_commit", "repository", "target",
                     "severity", "scope", "input_manifest", "evidence_manifest"))
DRAFT = frozenset(("template", "rubric", "writer", "lane", "sandbox", "outputs"))
MAX_INPUT = 64 * 1024
MAX_TREE_BYTES = 128 * 1024
MAX_FILES = 24
MAX_ROWS = 256
MAX_SIGNALS = 16
MAX_TICK_MS = 250
MAX_LEDGER = 2 * 1024 * 1024
WORK = 8


class Refusal(ValueError):
    """Only static redacted reason codes go to preview output."""


def _require(ok, reason):
    if not ok:
        raise Refusal(reason)


def _shape(obj, keys, reason):
    _require(type(obj) is dict and set(obj) == keys, reason)


def _token(x):
    return type(x) is str and re.fullmatch(r"[a-z0-9][a-z0-9_.-]{0,63}", x) is not None


def _hex(x, width=64):
    return type(x) is str and re.fullmatch(r"[0-9a-f]{%d}" % width, x) is not None


def _int(x, lo, hi):
    return type(x) is int and lo <= x <= hi


def _path(x):
    return (type(x) is str and 0 < len(x) <= 128
            and all(_token(p) and p not in {".", ".."} for p in x.split("/"))
            and len(PurePosixPath(x).parts) <= 4)


def _bytes(x):
    return json.dumps(x, ensure_ascii=True, sort_keys=True, separators=(",", ":"),
                      allow_nan=False).encode("ascii")


def _hash(x):
    return hashlib.sha256(x).hexdigest()


def _unique_pairs(pairs):
    result = {}
    for key, value in pairs:
        _require(key not in result, "duplicate-json-key")
        result[key] = value
    return result


def _manifest(rows, root):
    _require(type(rows) is list and 0 < len(rows) <= MAX_FILES, "manifest-size")
    manifest = {}
    for row in rows:
        _shape(row, {"path", "sha256"}, "manifest-entry")
        path, digest = row["path"], row["sha256"]
        _require(_path(path) and path.startswith(root + "/") and _hex(digest),
                 "manifest-path-or-digest")
        _require(path not in manifest, "manifest-duplicate")
        manifest[path] = digest
    return manifest


@dataclass(frozen=True)
class Profile:
    """Passed via protected configuration, not parsed from a finding."""
    generation: int
    mode: str
    policy: str
    repositories: tuple
    producers: tuple
    draft_digest: str


@dataclass(frozen=True)
class OperatorReview:
    """Protected review of this exact profile generation and bytes."""
    generation: int
    profile_digest: str


@dataclass(frozen=True)
class Authority:
    """Protected allow receipt for one exact, synthetic committed finding."""
    generation: int
    policy: str
    producer: str
    kind: str
    source_commit: str
    finding_digest: str
    synthetic: bool = False


@dataclass(frozen=True)
class Anchor:
    """Independent protected checkpoint; not loaded from ledger bytes."""
    generation: int
    sequence: int
    ledger_digest: str


@dataclass(frozen=True)
class Signal:
    finding: bytes
    files: dict  # regular relative names to already-captured scratch bytes
    authority: Authority | None


class Traps:
    """No success path: even an attempted effect is only recorded and denied."""

    def __init__(self):
        self._attempted = dict.fromkeys(EFFECTS, 0)

    def request(self, name):
        _require(name in EFFECTS, "unknown-effect")
        self._attempted[name] += 1
        raise Refusal("shadow-effect-trapped")

    def report(self):
        return {"attempted": dict(self._attempted), "actual": dict.fromkeys(EFFECTS, 0)}


def profile_digest(p):
    return _hash(_bytes([SCHEMA, p.generation, p.mode, p.policy,
                         p.repositories, p.producers, p.draft_digest]))


def draft_digest(draft):
    return _hash(_bytes(draft))


def _profile(p, review):
    return (type(p) is Profile and p.mode == "shadow"
            and _int(p.generation, 1, 2**63 - 1) and _hex(p.policy) and _hex(p.draft_digest)
            and type(p.repositories) is tuple and 0 < len(p.repositories) <= 16
            and all(_path(x) and x.count("/") == 1 for x in p.repositories)
            and type(p.producers) is tuple and 0 < len(p.producers) <= 16
            and all(_token(x) for x in p.producers)
            and type(review) is OperatorReview and _int(review.generation, 1, 2**63 - 1)
            and review.generation == p.generation
            and review.profile_digest == profile_digest(p))


def initial_ledger(generation):
    """Explicit scratch setup only. A missing anchor never calls this."""
    _require(_int(generation, 1, 2**63 - 1), "bad-generation")
    return _bytes({"schema": SCHEMA, "generation": generation, "sequence": 0,
                   "last": None, "rows": {}})


def _checked_ledger(data, anchor, profile):
    _require(type(data) is bytes and len(data) <= MAX_LEDGER
             and type(anchor) is Anchor and _int(anchor.generation, 1, 2**63 - 1)
             and anchor.generation == profile.generation
             and _int(anchor.sequence, 0, 2**63 - 1) and anchor.ledger_digest == _hash(data),
             "checkpoint-missing-or-rollback")
    obj = json.loads(data, object_pairs_hook=_unique_pairs)
    _shape(obj, {"schema", "generation", "sequence", "last", "rows"}, "checkpoint-shape")
    _require(obj["schema"] == SCHEMA and obj["generation"] == profile.generation
             and obj["sequence"] == anchor.sequence and type(obj["rows"]) is dict
             and len(obj["rows"]) <= MAX_ROWS
             and (obj["last"] is None or obj["last"] in obj["rows"]),
             "checkpoint-invalid")
    for row in obj["rows"].values():
        _shape(row, {"digest", "state", "age", "finding", "draft"}, "checkpoint-row")
        _require(type(row["state"]) is str and row["state"] in STATES
                 and _int(row["age"], 1, anchor.sequence) and _hex(row["digest"]),
                 "checkpoint-row")
    return obj


def _validate(signal, p, draft, check):
    _require(type(signal) is Signal and type(signal.finding) is bytes
             and 0 < len(signal.finding) <= MAX_INPUT, "finding-size")
    auth = signal.authority
    _require(type(auth) is Authority, "no-authority")
    digest = _hash(signal.finding)
    _require(auth.generation == p.generation and auth.policy == p.policy
             and auth.finding_digest == digest and auth.synthetic is True, "authority-mismatch")
    try:
        f = json.loads(signal.finding, object_pairs_hook=_unique_pairs)
    except (UnicodeError, ValueError, RecursionError) as exc:
        raise Refusal("invalid-finding-json") from exc
    _shape(f, FINDING, "finding-shape")
    _require(f["schema"] == SCHEMA and all(_token(f[k]) for k in
             ("id", "source_id", "producer")) and _int(f["revision"], 1, 2**31 - 1)
             and type(f["kind"]) is str and f["kind"] in KINDS
             and f["severity"] in ("critical", "high", "medium", "low")
             and _hex(f["source_commit"], 40) and _hex(f["target"], 40),
             "finding-fields")
    _require((f["producer"], f["kind"], f["source_commit"])
             == (auth.producer, auth.kind, auth.source_commit)
             and f["producer"] in p.producers, "authority-mismatch")
    _require(f["repository"] in p.repositories and type(f["scope"]) is list
             and 0 < len(f["scope"]) <= 8 and all(_path(path) for path in f["scope"])
             and len(set(f["scope"])) == len(f["scope"]), "scope-refused")
    manifests = _manifest(f["input_manifest"], "input")
    manifests.update(_manifest(f["evidence_manifest"], "evidence"))
    _require(type(signal.files) is dict and len(signal.files) <= MAX_FILES
             and set(signal.files) == set(manifests), "file-inventory-mismatch")
    total = 0
    for name, expected in manifests.items():
        check()
        data = signal.files[name]
        _require(type(data) is bytes, "not-snapshot-bytes")
        total += len(data)
        _require(total <= MAX_TREE_BYTES, "snapshot-too-large")
        _require(_hash(data) == expected, "snapshot-hash-mismatch")
    _shape(draft, DRAFT, "draft-shape")
    _require(all(_hex(draft[k]) for k in ("template", "rubric"))
             and _token(draft["writer"]) and draft["lane"] in ("six", "astra")
             and draft["sandbox"] == "offline-scratch"
             and type(draft["outputs"]) is list and 0 < len(draft["outputs"]) <= 4
             and all(_path(x) and x.startswith("output/") for x in draft["outputs"])
             and len(set(draft["outputs"])) == len(draft["outputs"]), "draft-fields")
    _require(draft_digest(draft) == p.draft_digest, "draft-policy-mismatch")
    # Source identity refuses a changed finding ID on replay for that revision.
    key = _hash(_bytes([f["producer"], f["kind"], f["source_id"], f["revision"], "draft"]))
    order = {"schema": SCHEMA, "stage": "draft", "target": f["target"],
             "scope": f["scope"], "find_sha256": digest, "policy": p.policy,
             "authority_digest": _hash(_bytes([auth.generation, auth.policy, auth.producer,
                                                auth.kind, auth.source_commit, digest])),
             "inputs": manifests, **draft}
    order["attempt_id"] = _hash(_bytes([p.generation, key, order]))
    return key, digest, f, order


def preview(profile=None, *, review=None, ledger=None, anchor=None, signals=(), draft=None,
            clock=time.monotonic):
    """Return proposed scratch ledger + report; never persist or invoke adapters.

    Scratch coordinator must compare-and-set the prior anchor and retain the
    candidate bytes with its own separate checkpoint authority before replay.
    Lost/mismatched state turns preview off; do not recreate either checkpoint.
    """
    traps = Traps()
    count = dict.fromkeys(("received", "duplicate", "refused", "parked", "queued",
                           "running", "ready"), 0)

    drafts = []
    refusals = {}

    def result(mode, reason, staged=None):
        return {"mode": mode, "reason": reason, "ledger": staged,
                "counters": count, "refusals": refusals, "drafts": drafts,
                "effects": traps.report()}

    if profile is None or (type(profile) is Profile and profile.mode == "off"):
        return result("off", "off")
    if not _profile(profile, review):
        return result("off", "unverified-profile")
    # Clock is a controller-owned monotonic clock; tests inject deterministic time.
    until = clock() + MAX_TICK_MS / 1000
    try:
        obj = _checked_ledger(ledger, anchor, profile)
    except (Refusal, UnicodeError, ValueError, TypeError, RecursionError):
        return result("off", "checkpoint-missing-or-rollback")
    if type(signals) not in (tuple, list) or len(signals) > MAX_SIGNALS:
        return result("shadow", "signal-bound", ledger)

    def check():
        _require(clock() < until, "time-bound")

    rows = obj["rows"]
    try:
        for signal in signals:
            check()
            try:
                key, digest, f, order = _validate(signal, profile, draft, check)
                if key in rows:
                    if rows[key]["digest"] == digest:
                        count["duplicate"] += 1
                    elif rows[key]["state"] != "shadow-parked":
                        rows[key]["state"] = "shadow-parked"
                        count["parked"] += 1
                    continue
                _require(len(rows) < MAX_ROWS, "ledger-capacity")
                rows[key] = {"digest": digest, "state": "received", "age": anchor.sequence + 1,
                             "finding": f, "draft": order}
                count["received"] += 1
            except Refusal as exc:
                if str(exc) == "time-bound":
                    raise
                count["refused"] += 1
                refusals[str(exc)] = refusals.get(str(exc), 0) + 1
        order = sorted((row["age"], key) for key, row in rows.items()
                       if row["state"] in ("received", "draft-queued", "draft-running"))
        last = obj["last"]
        # Oldest eligible first. Rotate ties strictly after the last visited ID.
        order.sort(key=lambda pair: (pair[0], last is not None and pair[1] <= last, pair[1]))
        transitions = {"received": ("draft-queued", "queued"),
                       "draft-queued": ("draft-running", "running"),
                       "draft-running": ("shadow-ready", "ready")}
        for _, key in order[:WORK]:
            check()
            row = rows[key]
            row["state"], label = transitions[row["state"]]
            count[label] += 1
            if label == "ready":
                # Synthetic, deterministic inventory, not an executable brief.
                draft_order = row["draft"]
                drafts.append({"attempt_id": draft_order["attempt_id"],
                               "state": "preview-not-authorized", "digest": _hash(_bytes(draft_order)),
                               "outputs": list(draft_order["outputs"])})
            obj["last"] = key
        if sum(count[k] for k in ("received", "parked", "queued", "running", "ready")):
            _require(anchor.sequence < 2**63 - 1, "sequence-bound")
            obj["sequence"] += 1
            candidate = _bytes(obj)
            _require(len(candidate) <= MAX_LEDGER, "ledger-capacity")
            check()
        else:
            check()
            candidate = ledger
    except Refusal as exc:
        count = dict.fromkeys(count, 0)
        drafts.clear()
        refusals.clear()
        return result("shadow", str(exc), ledger)
    return result("shadow", "work-bound" if len(order) > WORK else "preview-only", candidate)
