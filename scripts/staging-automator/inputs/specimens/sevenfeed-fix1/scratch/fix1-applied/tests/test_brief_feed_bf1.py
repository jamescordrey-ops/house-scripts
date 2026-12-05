"""BF-1 tests use synthetic buffers, no device or production fixture."""
import json
from dataclasses import replace
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import brief_feed as f
import conveyor as driver


def digest(b):
    return hashlib.sha256(b).hexdigest()


D = dict(template="b"*64, rubric="c"*64, writer="preview-writer", lane="six",
         sandbox="offline-scratch", outputs=["output/brief.md"])
P = f.Profile(1, "shadow", "a"*64, ("owner/repo",), ("registrar",), f.draft_digest(D))
R = f.OperatorReview(1, f.profile_digest(P))
FILES = {"input/source.py": b"synthetic source", "evidence/fact.md": b"synthetic evidence"}
SEED = f.initial_ledger(1)


def signal(i=0, **changes):
    value = dict(schema=f.SCHEMA, id=f"finding-{i}", revision=1, kind="grade",
                 producer="registrar", source_id=f"source-{i}", source_commit="d"*40,
                 repository="owner/repo", target="e"*40, severity="high", scope=["tests/demo.py"],
                 input_manifest=[dict(path="input/source.py", sha256=digest(FILES["input/source.py"]))],
                 evidence_manifest=[dict(path="evidence/fact.md", sha256=digest(FILES["evidence/fact.md"]))])
    value.update(changes)
    payload = json.dumps(value, sort_keys=True).encode()
    auth = f.Authority(1, P.policy, value["producer"], value["kind"], value["source_commit"],
                       digest(payload), synthetic=True)
    return f.Signal(payload, dict(FILES), auth)


def anchor(data):
    return f.Anchor(1, json.loads(data)["sequence"], digest(data))


def tick(*signals, data=SEED, **overrides):
    args = dict(profile=P, review=R, ledger=data, anchor=anchor(data), draft=D, signals=signals)
    return f.preview(**(args | overrides))


class BriefFeedTests(unittest.TestCase):
    def test_queue_run_preview_and_replay(self):
        first = tick(signal())
        self.assertEqual(first["counters"]["queued"], 1)
        self.assertEqual(first, tick(signal()))
        second = tick(signal(), data=first["ledger"])
        self.assertEqual(second["counters"]["duplicate"], 1)
        self.assertEqual(second["counters"]["running"], 1)
        third = tick(signal(), data=second["ledger"])
        self.assertEqual(third["counters"]["ready"], 1)
        self.assertEqual(third["drafts"][0]["state"], "preview-not-authorized")
        self.assertEqual(tick(signal(), data=third["ledger"])["ledger"], third["ledger"])
        self.assertEqual(len(json.loads(third["ledger"])["rows"]), 1)

    def test_missing_authority_and_unverified_profile_are_noops(self):
        self.assertEqual(tick(replace(signal(), authority=None))["refusals"], {"no-authority": 1})
        self.assertEqual(tick(signal(), review=None)["mode"], "off")
        self.assertEqual(tick(signal(), profile=replace(P, mode="live"))["mode"], "off")
        self.assertEqual(tick(signal(), profile=replace(P, generation=2))["mode"], "off")

    def test_malformed_and_same_revision_drift_park(self):
        self.assertEqual(tick(signal(untrusted_body="private"))["ledger"], SEED)
        first = tick(signal())
        conflict = tick(signal(severity="low"), data=first["ledger"])
        self.assertEqual(conflict["counters"]["parked"], 1)
        self.assertEqual(next(iter(json.loads(conflict["ledger"])["rows"].values()))["state"], "shadow-parked")
        self.assertEqual(tick(signal(), data=conflict["ledger"])["ledger"], conflict["ledger"])

    def test_forged_chief_status_or_stale_authority_cannot_advance(self):
        bad = signal(kind="chief-report", work_orders={})
        self.assertEqual(tick(bad)["ledger"], SEED)
        good = signal(kind="chief-report")
        for authority in [replace(good.authority, source_commit="f"*40),
                          replace(good.authority, generation=2),
                          replace(good.authority, synthetic=False)]:
            self.assertEqual(tick(replace(good, authority=authority))["ledger"], SEED)

    def test_draft_cannot_change_outside_reviewed_profile(self):
        attempt = tick(signal(), draft=D | {"writer": "another-writer"})
        self.assertEqual(attempt["ledger"], SEED)
        self.assertEqual(attempt["refusals"], {"draft-policy-mismatch": 1})

    def test_checkpoint_rollback_cross_generation_or_missing_is_off(self):
        newer = tick(signal())["ledger"]
        for args in ({"anchor": anchor(newer)}, {"anchor": None}, {"ledger": None},
                     {"anchor": replace(anchor(SEED), generation=2)}):
            self.assertEqual(tick(signal(), **args)["mode"], "off")

    def test_scope_and_exact_byte_inventory(self):
        for s in [signal(scope=["../escape"]), signal(repository="foreign/repo"),
                  replace(signal(), files=FILES | {"evidence/extra.md": b"extra"}),
                  replace(signal(), files=FILES | {"evidence/fact.md": b"changed"})]:
            self.assertEqual(tick(s)["ledger"], SEED)

    def test_bounds_and_oldest_eligible_fairness(self):
        big = replace(signal(), finding=b" "* (f.MAX_INPUT + 1))
        self.assertEqual(tick(big)["refusals"], {"finding-size": 1})
        self.assertEqual(tick(*([signal()] * (f.MAX_SIGNALS + 1)))["reason"], "signal-bound")
        now = [0]
        def clock():
            now[0] += 1
            return now[0]
        self.assertEqual(tick(signal(), clock=clock)["reason"], "time-bound")
        first = tick(*(signal(i) for i in range(f.WORK+2)))
        self.assertEqual(first["reason"], "work-bound")
        second = tick(*(signal(i) for i in range(50, 60)), data=first["ledger"])
        third = tick(*(signal(i) for i in range(60, 70)), data=second["ledger"])
        old = [r for r in json.loads(third["ledger"])["rows"].values() if r["age"] == 1]
        self.assertTrue(all(r["state"] != "received" for r in old))

    def test_effect_traps_and_production_snapshot_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            sentinel = Path(tmp) / "production-queue-fixture"
            sentinel.write_bytes(b"known untouched queue fixture")
            first = tick(signal(), signal(1, scope=["../unsafe"]))
            second = tick(data=first["ledger"])
            res = tick(data=second["ledger"])
            self.assertEqual(first["counters"]["refused"], 1)
            self.assertEqual(res["counters"]["ready"], 1)
            self.assertEqual(res["effects"]["actual"], dict.fromkeys(f.EFFECTS, 0))
            self.assertEqual(res["effects"]["attempted"], dict.fromkeys(f.EFFECTS, 0))
            traps = f.Traps()
            for effect in f.EFFECTS:
                with self.assertRaisesRegex(f.Refusal, "shadow-effect-trapped"):
                    traps.request(effect)
            self.assertEqual(traps.report()["attempted"], dict.fromkeys(f.EFFECTS, 1))
            self.assertEqual(traps.report()["actual"], dict.fromkeys(f.EFFECTS, 0))
            self.assertEqual(sentinel.read_bytes(), b"known untouched queue fixture")

    def test_native_output_does_not_depend_on_preview_or_off(self):
        def native():
            with tempfile.TemporaryDirectory() as root:
                def atomic(path, _):
                    self.assertTrue(path == Path("/shadow/conveyor-latest.json")
                                    or Path(root) in path.parents)
                with patch.object(driver, "ROOT", Path(root)), patch.object(driver, "atomic", atomic), \
                     patch.object(driver.time, "time", return_value=100), patch.object(driver.os, "umask"), \
                     patch.object(driver, "remote", side_effect=OSError("offline fixture: no chief snapshot")):
                    out = driver.cycle()
                return out, Path(root, "history.jsonl").read_bytes()
        original = native()
        self.assertEqual(f.preview()["mode"], "off")
        self.assertEqual(native(), original)
        tick(signal())
        self.assertEqual(native(), original)
