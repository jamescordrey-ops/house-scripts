import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
TOOL = ROOT / "tool" / "stage_package.py"
sys.path.insert(0, str(TOOL.parent))
import stage_package as staging


def digest(data):
    return hashlib.sha256(data).hexdigest()


def snapshot(root):
    return {
        path.relative_to(root).as_posix(): path.read_bytes()
        for path in root.rglob("*") if path.is_file()
    }


class StagingTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.out = self.root / "out"
        self.spec_path = self.root / "spec.json"
        self.brief_data = b"# Sample package\n\nOriginal text.\n"
        (self.root / "original.md").write_bytes(self.brief_data)
        (self.root / "input.txt").write_bytes(b"input\n")

    def spec(self, shape="seat-build"):
        brief = "grade-brief.md" if shape == "seat-grade" else "brief.md"
        spec = {
            "version": 1, "shape": shape, "package": "sample-package", "fixture": None,
            "brief": {"path": "original.md", "dest": brief, "title": "# Sample package",
                      "sha256": digest(self.brief_data)},
            "brief_path": None,
            "inputs": [{"kind": "file", "path": "input.txt", "dest": "inputs/input.txt"}],
            "inventory": {"inputs/input.txt": digest(b"input\n")},
            "follow_on": None,
            "manifest_order": ["inputs/input.txt", brief],
            "relay": None,
        }
        if shape == "relay":
            spec["manifest_order"].remove(brief)
            spec["relay"] = {"base_commit": "1234567", "branch": "six/sample-package",
                             "direct_pins": ["brief.md", "TREE-MANIFEST.sha256"]}
        return spec

    def write_spec(self, spec):
        self.spec_path.write_text(json.dumps(spec), encoding="utf-8")
        return self.spec_path

    def run_tool(self, spec_path, *args):
        return subprocess.run(
            [sys.executable, str(TOOL), str(spec_path), *map(str, args)],
            capture_output=True, text=True, check=False,
        )

    def local(self, spec):
        return self.run_tool(self.write_spec(spec), "--output", self.out)

    def success(self, result):
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stderr, "")

    def refused(self, result, reason):
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn(f"REFUSED {reason}:", result.stderr)
        self.assertEqual(result.stdout, "")
        self.assertFalse(self.out.exists())
        self.assertEqual(list(self.root.glob(".stage-*")), [])

    def compare_fixture(self, name, count):
        result = self.run_tool(ROOT / "specs" / f"{name}.json", "--output", self.out)
        self.success(result)
        frozen = snapshot(ROOT / "inputs" / "specimens" / name)
        observed = snapshot(self.out)
        self.assertEqual(len(frozen), count)
        self.assertEqual(set(observed), set(frozen))
        for path in sorted(frozen):
            with self.subTest(file=path):
                self.assertEqual(observed[path], frozen[path])

    def test_bf5_relay_full_byte_parity(self):
        self.compare_fixture("bf5-relay", 76)

    def test_bf6_seat_full_byte_parity(self):
        self.compare_fixture("bf6-seat", 76)

    def test_excluded_registration_artifact_explicitly_named(self):
        spec = self.spec()
        for name in ("build-brief.md", "grade-brief.md", "package.json"):
            with self.subTest(name=name):
                spec["inputs"][0]["path"] = name
                self.refused(self.local(spec), "EXCLUDED_INPUT")

    def test_grade_excludes_launch_files_and_pins_every_staged_input(self):
        spec = self.spec("seat-grade")
        source = self.root / "tree"
        source.mkdir()
        (source / "input.txt").write_bytes(b"input\n")
        (source / "package.json").write_bytes(b"excluded\n")
        (source / "build-brief.md").write_bytes(b"excluded\n")
        (source / "grade-brief.md").write_bytes(b"excluded\n")
        launch = source / ".codex-rc-sample"
        launch.mkdir()
        (launch / "brief.txt").write_bytes(b"excluded\n")
        spec["inputs"] = [{"kind": "tree", "path": "tree", "dest": "inputs"}]
        self.success(self.local(spec))
        observed = snapshot(self.out)
        pins = observed.pop("GRADE-INPUTS.sha256")
        observed.pop("STAGING-PASS.json")
        self.assertEqual(set(observed), {"inputs/input.txt", "grade-brief.md"})
        self.assertEqual(
            pins, b"".join(f"{digest(observed[path])}  {path}\n".encode()
                           for path in spec["manifest_order"]),
        )

    def test_grade_manifest_missing_brief_refused(self):
        spec = self.spec("seat-grade")
        spec["manifest_order"].remove("grade-brief.md")
        self.refused(self.local(spec), "GRADE_COVERAGE")

    def brief_check_text(self, spec, body):
        data = (spec["brief"]["title"] + "\n\n" + body + "\n").encode()
        (self.root / "original.md").write_bytes(data)
        spec["brief"]["sha256"] = digest(data)

    def brief_check_follow_on(self, spec, grade_inputs):
        data = json.dumps({"grade_inputs": grade_inputs}).encode()
        (self.root / "orders.json").write_bytes(data)
        spec["follow_on"] = {"path": "orders.json", "sha256": digest(data)}
        if "follow-on.json" not in spec["manifest_order"]:
            spec["manifest_order"].append("follow-on.json")

    def brief_check_receipt(self, spec, manifest):
        files = snapshot(self.out)
        receipt = json.loads(files.pop("STAGING-PASS.json"))
        self.assertEqual(receipt["tool"], "staging-automator")
        self.assertEqual(receipt["package"], spec["package"])
        self.assertEqual(receipt["brief_sha256"], digest(files[spec["brief"]["dest"]]))
        self.assertEqual(receipt["manifest"], manifest)
        manifest_data = files.pop(manifest)
        self.assertEqual(receipt["manifest_sha256"], digest(manifest_data))
        pinned = {
            path: sha256 for sha256, path in
            (line.split("  ", 1) for line in manifest_data.decode().splitlines())
        }
        self.assertEqual(pinned, {path: digest(data) for path, data in files.items()})
        checks = receipt["brief_check"]
        self.assertEqual(checks["result"], "pass")
        self.assertEqual(set(checks), {"result", "paths", "counts", "grade_inputs", "replay"})
        for name in ("paths", "counts", "grade_inputs", "replay"):
            self.assertEqual(checks[name]["result"], "pass")
            self.assertIs(type(checks[name]["checked"]), int)
            self.assertGreaterEqual(checks[name]["checked"], 0)
        return checks

    def test_brief_check_missing_staged_path_refused(self):
        spec = self.spec()
        self.brief_check_text(spec, "Inspect inputs/missing.txt.")
        result = self.local(spec)
        self.refused(result, "BRIEF_PATH_MISSING")
        self.assertIn("inputs/missing.txt", result.stderr)

    def test_brief_check_doubled_path_refused(self):
        spec = self.spec()
        self.brief_check_text(spec, "Inspect `inputs/inputs/input.txt`.")
        result = self.local(spec)
        self.refused(result, "BRIEF_PATH_PREFIX")
        self.assertIn("inputs/inputs/input.txt", result.stderr)
        self.assertIn("inputs/input.txt", result.stderr.replace("inputs/inputs/input.txt", ""))

    def test_brief_check_undoubled_path_refused(self):
        spec = self.spec()
        destination = "inputs/inputs/input.txt"
        spec["inputs"][0]["dest"] = destination
        spec["inventory"] = {destination: digest(b"input\n")}
        spec["manifest_order"] = [destination, "brief.md"]
        self.brief_check_text(spec, "Inspect `inputs/input.txt`.")
        result = self.local(spec)
        self.refused(result, "BRIEF_PATH_PREFIX")
        self.assertIn(destination, result.stderr)

    def test_brief_check_existing_paths_and_external_paths_pass(self):
        spec = self.spec()
        self.brief_check_text(
            spec, "Inspect `inputs/` and inputs/input.txt. Compare with "
            "`/some/machine/inputs/missing.txt`, `../other/inputs/missing.txt`, "
            "or https://example.invalid/?path=inputs/missing.txt."
        )
        self.success(self.local(spec))
        checks = self.brief_check_receipt(spec, "BASELINE.sha256")
        self.assertEqual(checks["paths"]["checked"], 2)

    def test_brief_check_incorrect_tree_file_count_refused(self):
        spec = self.spec()
        self.brief_check_text(spec, "There are 2 files under `inputs/`.")
        result = self.local(spec)
        self.refused(result, "BRIEF_COUNT_MISMATCH")
        self.assertIn("inputs", result.stderr)

    def test_brief_check_incorrect_manifest_pin_count_refused(self):
        spec = self.spec()
        self.brief_check_text(spec, "The `BASELINE.sha256` manifest contains 3 pins.")
        result = self.local(spec)
        self.refused(result, "BRIEF_COUNT_MISMATCH")
        self.assertIn("BASELINE.sha256", result.stderr)

    def test_brief_check_correct_counts_and_runtime_numbers_pass(self):
        spec = self.spec()
        self.brief_check_text(
            spec, "There is 1 file under `inputs/`.\n"
            "The `BASELINE.sha256` manifest contains 2 pins.\n"
            "Expect 37 tests to pass."
        )
        self.success(self.local(spec))
        checks = self.brief_check_receipt(spec, "BASELINE.sha256")
        self.assertEqual(checks["counts"]["checked"], 2)

    def test_brief_check_grade_inputs_requires_referenced_roots(self):
        spec = self.spec("seat-grade")
        for root in ("candidate", "parent-candidate", "compare-tree"):
            dest = f"{root}/input.txt"
            spec["inputs"].append({"kind": "file", "path": "input.txt", "dest": dest})
            spec["inventory"][dest] = digest(b"input\n")
            spec["manifest_order"].append(dest)
        self.brief_check_text(
            spec, "## Checks\n\nCompare `candidate/input.txt` with "
            "`parent-candidate/input.txt` and `compare-tree/input.txt`."
        )
        grade_inputs = {"candidate": "package:candidate", "compare-tree": "package:compare-tree"}
        self.brief_check_follow_on(spec, grade_inputs)
        result = self.local(spec)
        self.refused(result, "GRADE_INPUT_COVERAGE")
        self.assertIn("parent-candidate", result.stderr)
        grade_inputs["parent-candidate"] = "package:parent-candidate"
        self.brief_check_follow_on(spec, grade_inputs)
        self.success(self.local(spec))
        self.brief_check_receipt(spec, "GRADE-INPUTS.sha256")

    def test_brief_check_nonexistent_package_value_refused(self):
        spec = self.spec()
        self.brief_check_follow_on(spec, {"input": "package:inputs/missing.txt"})
        result = self.local(spec)
        self.refused(result, "GRADE_INPUT_COVERAGE")
        self.assertIn("inputs/missing.txt", result.stderr)

    def test_brief_check_replay_without_clarification_refused(self):
        spec = self.spec()
        for requirement in ("Replay the stale payment claim.",
                            "Resubmit the payment.", "Re-claim the stale claim."):
            with self.subTest(requirement=requirement):
                self.brief_check_text(spec, f"## Checks\n\n{requirement}")
                self.refused(self.local(spec), "REPLAY_UNCLARIFIED")

    def test_brief_check_replay_with_only_preamble_clarification_refused(self):
        spec = self.spec()
        self.brief_check_text(
            spec, "Run this replay only on fixture data and authorize no real payment.\n\n"
            "## Checks\n\nReplay the stale payment claim."
        )
        self.refused(self.local(spec), "REPLAY_UNCLARIFIED")

    def test_brief_check_replay_with_local_clarification_passes(self):
        spec = self.spec()
        self.brief_check_text(
            spec, "## Checks\n\nReplay the stale payment claim.\n"
            "Run this replay only on fixture data and authorize no real payment."
        )
        self.success(self.local(spec))
        checks = self.brief_check_receipt(spec, "BASELINE.sha256")
        self.assertEqual(checks["replay"]["checked"], 1)

    def test_brief_check_distinguishes_replay_directives_from_history(self):
        spec = self.spec()
        self.brief_check_text(
            spec, "## Background\n\nThe stale payment claim was replayed.\n\n"
            "## Checks\n\nAfter re-arm, replay the stale claim."
        )
        result = self.local(spec)
        self.refused(result, "REPLAY_UNCLARIFIED")
        self.assertIn("REPLAY_UNCLARIFIED: Checks:", result.stderr)

    def test_brief_check_live_receipt_and_historical_fixture_parity(self):
        spec = self.spec()
        result = self.local(spec)
        self.success(result)
        self.assertIn("Verified 3 files", result.stdout)
        self.brief_check_receipt(spec, "BASELINE.sha256")
        self.out = self.root / "fixture"
        self.compare_fixture("bf6-seat", 76)
        self.assertFalse((self.out / "STAGING-PASS.json").exists())

    def test_all_manifest_self_references_refused(self):
        for shape, manifest in (("seat-build", "BASELINE.sha256"),
                                ("seat-grade", "GRADE-INPUTS.sha256"),
                                ("relay", "TREE-MANIFEST.sha256"),
                                ("relay", "dryrun-pins.sha256")):
            with self.subTest(manifest=manifest):
                spec = self.spec(shape)
                if manifest == "dryrun-pins.sha256":
                    spec["relay"]["direct_pins"].append(manifest)
                    reason = "RELAY_PIN_SET"
                else:
                    spec["manifest_order"].append(manifest)
                    reason = "MANIFEST_REFERENCE"
                self.refused(self.local(spec), reason)

    def test_relay_cap_and_aggregate_manifest_for_large_tree(self):
        spec = self.spec("relay")
        source = self.root / "tree"
        source.mkdir()
        spec["inputs"] = [{"kind": "tree", "path": "tree", "dest": "inputs"}]
        spec["inventory"] = {}
        for number in range(40):
            name = f"{number}.txt"
            (source / name).write_bytes(b"input\n")
            spec["inventory"][f"inputs/{name}"] = digest(b"input\n")
        spec["manifest_order"] = list(spec["inventory"])
        direct = spec["relay"]["direct_pins"]
        direct.extend(spec["manifest_order"][:31])
        self.refused(self.local(spec), "RELAY_PIN_CAP")
        self.assertEqual(len(direct), 33)
        direct.pop()
        self.success(self.local(spec))
        self.assertEqual(len((self.out / "dryrun-pins.sha256").read_bytes().splitlines()), 32)
        self.assertEqual(len((self.out / "TREE-MANIFEST.sha256").read_bytes().splitlines()), 40)

    def test_brief_title_and_hash_mismatches_refused(self):
        for field, value in (("title", "# Wrong brief"), ("sha256", "0" * 64)):
            with self.subTest(field=field):
                spec = self.spec()
                spec["brief"][field] = value
                self.refused(self.local(spec), "BRIEF_IDENTITY")

    def test_brief_cannot_be_overwritten_by_a_payload_file(self):
        spec = self.spec()
        spec["inputs"][0]["dest"] = "brief.md"
        spec["inventory"] = {"brief.md": digest(b"input\n")}
        spec["manifest_order"] = ["brief.md"]
        self.refused(self.local(spec), "INVENTORY_COLLISION")

    def test_registration_relative_path_refused(self):
        spec = self.spec()
        spec["brief_path"] = "out/brief.md"
        spec["manifest_order"].insert(0, "status.txt")
        self.refused(self.local(spec), "REGISTRATION_PATH")

    def test_registration_status_written_before_payload(self):
        spec = self.spec()
        spec["brief_path"] = str(self.out / "brief.md")
        orders = json.dumps({"brief_path": spec["brief_path"]}, indent=2).encode()
        (self.root / "orders.json").write_bytes(orders)
        spec["follow_on"] = {"path": "orders.json", "sha256": digest(orders)}
        spec["manifest_order"].extend(["follow-on.json", "status.txt"])
        written = []
        original_open = Path.open

        def track(path, mode="r", *args, **kwargs):
            if mode == "xb":
                written.append(path.name)
                if path.name != "status.txt":
                    job = next(parent for parent in path.parents if parent.name == "job")
                    self.assertEqual((job / "status.txt").read_bytes(), b"RUNNING\n")
            return original_open(path, mode, *args, **kwargs)

        args = ["stage_package", str(self.write_spec(spec)), "--output", str(self.out)]
        with patch.object(sys, "argv", args), patch.object(Path, "open", track):
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(staging.main(), 0)
        self.assertEqual(written[0], "status.txt")
        self.assertEqual((self.out / "follow-on.json").read_bytes(), orders)

    def assert_evidence_provenance(self, evidence):
        receipt = json.loads((self.out / "STAGING-PASS.json").read_bytes())
        self.assertCountEqual(receipt["evidence_provenance"], [
            {"staged_path": path, "sha256": digest(data), "source": source}
            for path, data, source in evidence
        ])

    def test_evidence_wrong_name_and_duplicate_basename_refused(self):
        spec = self.spec()
        item = spec["inputs"][0]
        item["kind"] = "evidence"
        self.refused(self.local(spec), "EVIDENCE_NAME")
        names = ["EVIDENCE-prior.md", "inputs/EVIDENCE-prior.md"]
        spec["inputs"] = [dict(item, dest=dest) for dest in names]
        spec["inventory"] = {dest: digest(b"input\n") for dest in names}
        spec["manifest_order"] = names + ["brief.md"]
        self.success(self.local(spec))
        self.assert_evidence_provenance([
            (entry["dest"], b"input\n", entry) for entry in spec["inputs"]
        ])

    def test_live_evidence_json_stages_bytes_and_manifest(self):
        spec = self.spec()
        dest = "inputs/EVIDENCE-prior.json"
        data = b'{"passed": true}\n'
        (self.root / "receipt.json").write_bytes(data)
        spec["inputs"] = [{"kind": "evidence", "path": "receipt.json", "dest": dest}]
        spec["inventory"] = {dest: digest(data)}
        spec["manifest_order"] = [dest, "brief.md"]

        self.success(self.local(spec))
        self.assertEqual((self.out / dest).read_bytes(), data)
        self.assertEqual(
            (self.out / "BASELINE.sha256").read_bytes(),
            f"{digest(data)}  {dest}\n{digest(self.brief_data)}  brief.md\n".encode(),
        )

    def test_live_tree_evidence_names(self):
        spec = self.spec()
        source = self.root / "tree" / "nested"
        source.mkdir(parents=True)
        spec["inputs"] = [{"kind": "tree", "path": "tree", "dest": "inputs"}]
        data = b'{"observer": "ready"}\n'
        invalid = source / "EVIDENCE-observer.txt"
        invalid.write_bytes(data)
        dest = f"inputs/nested/{invalid.name}"
        spec["inventory"] = {dest: digest(data)}
        spec["manifest_order"] = [dest, "brief.md"]
        self.refused(self.local(spec), "EVIDENCE_NAME")

        valid = invalid.with_suffix(".json")
        invalid.rename(valid)
        dest = f"inputs/nested/{valid.name}"
        spec["inventory"] = {dest: digest(data)}
        spec["manifest_order"] = [dest, "brief.md"]
        self.success(self.local(spec))
        self.assertEqual((self.out / dest).read_bytes(), data)

    def test_live_git_tree_evidence_json_stages_bytes(self):
        clone = self.root / "repo"
        self.git(self.root, "init", "--initial-branch=main", clone)
        source = clone / "tree" / "nested"
        source.mkdir(parents=True)
        name = "EVIDENCE-observer.json"
        data = b'{"observer": "ready"}\n'
        (source / name).write_bytes(data)
        self.git(clone, "add", "tree")
        self.git(clone, "-c", "user.name=Staging Tests",
                 "-c", "user.email=staging@example.invalid", "commit", "-m", "Add evidence")
        commit = self.git(clone, "rev-parse", "HEAD")
        spec = self.spec()
        spec["inputs"] = [{"kind": "git-tree", "path": "tree", "dest": "inputs",
                           "commit": commit}]
        dest = f"inputs/nested/{name}"
        spec["inventory"] = {dest: digest(data)}
        spec["manifest_order"] = [dest, "brief.md"]

        self.success(self.run_tool(self.write_spec(spec), "--output", self.out, "--clone", clone))
        self.assertEqual((self.out / dest).read_bytes(), data)

    def test_live_duplicate_evidence_json_basename_refused(self):
        spec = self.spec()
        names = ["EVIDENCE-prior.json", "inputs/EVIDENCE-prior.json"]
        spec["inputs"] = [{"kind": "evidence", "path": "input.txt", "dest": dest}
                          for dest in names]
        spec["inventory"] = {dest: digest(b"input\n") for dest in names}
        spec["manifest_order"] = names + ["brief.md"]
        self.success(self.local(spec))
        self.assert_evidence_provenance([
            (entry["dest"], b"input\n", entry) for entry in spec["inputs"]
        ])

    def test_tree_stages_evidence_with_same_basename_at_distinct_paths(self):
        spec = self.spec()
        source = self.root / "tree"
        files = {"first/EVIDENCE-prior.md": b"first\n", "second/EVIDENCE-prior.md": b"second\n"}
        for name, data in files.items():
            path = source / name
            path.parent.mkdir(parents=True)
            path.write_bytes(data)
        entry = {"kind": "tree", "path": "tree", "dest": "inputs"}
        spec["inputs"] = [entry]
        spec["inventory"] = {f"inputs/{name}": digest(data) for name, data in files.items()}
        spec["manifest_order"] = list(spec["inventory"]) + ["brief.md"]

        self.success(self.local(spec))
        self.assertEqual(snapshot(self.out / "inputs"), files)
        self.assert_evidence_provenance([
            (f"inputs/{name}", data, entry) for name, data in files.items()
        ])

    def test_evidence_inputs_with_same_staged_path_refused(self):
        spec = self.spec()
        dest = "inputs/EVIDENCE-prior.md"
        (self.root / "second.txt").write_bytes(b"second\n")
        spec["inputs"] = [{"kind": "evidence", "path": path, "dest": dest}
                          for path in ("input.txt", "second.txt")]
        spec["inventory"] = {dest: digest(b"input\n")}
        spec["manifest_order"] = [dest, "brief.md"]

        self.refused(self.local(spec), "INVENTORY_COLLISION")

    def test_live_file_kind_evidence_names_refused(self):
        for name in ("EVIDENCE-prior.json", "EVIDENCE-prior.md"):
            (self.root / name).write_bytes(b"input\n")
            for source, dest in (("input.txt", f"inputs/{name}"), (name, "inputs/input.txt")):
                with self.subTest(source=source, dest=dest):
                    spec = self.spec()
                    spec["inputs"] = [{"kind": "file", "path": source, "dest": dest}]
                    spec["inventory"] = {dest: digest(b"input\n")}
                    spec["manifest_order"] = [dest, "brief.md"]
                    self.refused(self.local(spec), "EVIDENCE_NAME")

    def test_live_evidence_kind_invalid_names_refused(self):
        for name in ("EVIDENCE-prior.txt", "EVIDENCE-prior", "EVIDENCE-.md",
                     "EVIDENCE-.json", "prior.json"):
            with self.subTest(name=name):
                spec = self.spec()
                dest = f"inputs/{name}"
                spec["inputs"] = [{"kind": "evidence", "path": "input.txt", "dest": dest}]
                spec["inventory"] = {dest: digest(b"input\n")}
                spec["manifest_order"] = [dest, "brief.md"]
                self.refused(self.local(spec), "EVIDENCE_NAME")

    def test_inventory_extra_and_missing_refused(self):
        spec = self.spec()
        spec["inputs"] = []
        self.refused(self.local(spec), "INVENTORY_MISMATCH")
        spec["inputs"] = self.spec()["inputs"]
        spec["inventory"] = {}
        spec["manifest_order"] = ["brief.md"]
        self.refused(self.local(spec), "INVENTORY_MISMATCH")

    def baseline_tree_spec(self):
        source = self.root / "tree"
        (source / "nested").mkdir(parents=True)
        (source / "OPERATOR-NOTE.md").write_bytes(b"operator note\n")
        (source / "nested" / "input.txt").write_bytes(b"nested input\n")
        spec = self.spec()
        spec["inputs"] = [{"kind": "tree", "path": "tree", "dest": "baseline"}]
        spec["inventory"] = {
            f"baseline/{path}": digest(data) for path, data in snapshot(source).items()
        }
        spec["manifest_order"] = sorted(spec["inventory"]) + ["brief.md"]
        return spec, source

    def test_hand_listed_baseline_refuses_file_and_evidence(self):
        for kind, dest in (
            ("file", "baseline"),
            ("file", "baseline/OPERATOR-NOTE.md"),
            ("evidence", "baseline/EVIDENCE-prior.md"),
        ):
            with self.subTest(kind=kind, dest=dest):
                spec = self.spec()
                spec["inputs"] = [{"kind": kind, "path": "input.txt", "dest": dest}]
                spec["inventory"] = {dest: digest(b"input\n")}
                spec["manifest_order"] = [dest, "brief.md"]
                result = self.local(spec)
                self.refused(result, "BASELINE_SOURCE")
                self.assertIn(f"at {dest}\n", result.stderr)

    def test_baseline_inventory_omitting_walked_file_refuses(self):
        spec, _ = self.baseline_tree_spec()
        dest = "baseline/OPERATOR-NOTE.md"
        del spec["inventory"][dest]
        spec["manifest_order"].remove(dest)
        result = self.local(spec)
        self.refused(result, "INVENTORY_MISMATCH")
        self.assertIn(f"extra [{dest}]", result.stderr)

    def test_baseline_inventory_adding_absent_file_refuses(self):
        spec, _ = self.baseline_tree_spec()
        dest = "baseline/absent.md"
        spec["inventory"][dest] = digest(b"absent\n")
        spec["manifest_order"].append(dest)
        result = self.local(spec)
        self.refused(result, "INVENTORY_MISMATCH")
        self.assertIn(f"missing [{dest}]", result.stderr)

    def test_complete_baseline_tree_stages_with_verified_manifest(self):
        spec, source = self.baseline_tree_spec()
        self.success(self.local(spec))
        staged = snapshot(self.out / "baseline")
        self.assertEqual(staged, snapshot(source))
        expected_pins = {f"baseline/{path}": digest(data) for path, data in staged.items()}
        expected_pins["brief.md"] = digest(self.brief_data)
        self.assertEqual(
            (self.out / "BASELINE.sha256").read_text(encoding="utf-8"),
            "".join(f"{expected_pins[path]}  {path}\n" for path in sorted(expected_pins)),
        )

    def test_live_baseline_tree_exclusions_on_disk_and_in_git(self):
        spec, source = self.baseline_tree_spec()
        expected = snapshot(source)
        for directory in (source, source / "nested"):
            for name in ("build-brief.md", "grade-brief.md", "package.json",
                         "note.bak", "note.bak-1", "loose.pyc"):
                (directory / name).write_bytes(b"excluded\n")
            for name, filename in (("__pycache__", "cached.pyc"), ("notes.bak-old", "note.md")):
                skipped = directory / name
                skipped.mkdir()
                (skipped / filename).write_bytes(b"excluded\n")
        self.success(self.local(spec))
        self.assertEqual(snapshot(self.out / "baseline"), expected)

        self.git(source, "init", "--initial-branch=main")
        self.git(source, "add", "--force", ".")
        self.git(source, "-c", "user.name=Staging Tests",
                 "-c", "user.email=staging@example.invalid", "commit", "-m", "Add source tree")
        commit = self.git(source, "rev-parse", "HEAD")
        spec["inputs"] = [{"kind": "git-tree", "path": "", "dest": "baseline", "commit": commit}]
        git_out = self.root / "git-out"
        self.success(self.run_tool(self.write_spec(spec), "--output", git_out, "--clone", source))
        self.assertEqual(snapshot(git_out / "baseline"), expected)

    def test_one_evidence_tree_stages_identically_at_both_package_roots(self):
        spec = self.spec()
        source = self.root / "tree" / "nested"
        source.mkdir(parents=True)
        names = ("EVIDENCE-C1-SETTLEMENT.md", "EVIDENCE-C2-SETTLEMENT.md", "EVIDENCE-C3-GRADE.md")
        files = {f"nested/{name}": f"{name}\n".encode() for name in names}
        for name, data in files.items():
            (source.parent / name).write_bytes(data)
        (source / "notes.txt.bak").write_bytes(b"backup\n")
        spec["inputs"] = [{"kind": "tree", "path": "tree", "dest": root}
                          for root in ("baseline", "candidate")]
        evidence = [(f"{entry['dest']}/{name}", data, entry)
                    for entry in spec["inputs"] for name, data in files.items()]
        spec["inventory"] = {path: digest(data) for path, data, _ in evidence}
        spec["manifest_order"] = list(spec["inventory"]) + ["brief.md"]

        self.success(self.local(spec))
        for root in ("baseline", "candidate"):
            self.assertEqual(snapshot(self.out / root), files)
        self.brief_check_receipt(spec, "BASELINE.sha256")
        self.assert_evidence_provenance(evidence)

    def test_package_tree_filters_and_payload_on_disk_and_in_git(self):
        spec = self.spec()
        clone = self.root / "repo"
        self.git(self.root, "init", "--initial-branch=main", clone)
        source = clone / "tree"
        common = {"nested/input.txt": b"input\n"}
        payload = {
            **common,
            "note.bak": b"backup\n",
            "nested/note.bak-old": b"backup\n",
            "notes.bak-old/note.md": b"backup directory\n",
            "nested/__pycache__/ignore.txt": b"cache directory\n",
            "nested/loose.pyc": b"cache file\n",
        }
        for name, data in {**payload, "nested/package.json": b"registration\n"}.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
        self.git(clone, "add", "--force", "tree")
        self.git(clone, "-c", "user.name=Staging Tests", "-c", "user.email=staging@example.invalid",
                 "commit", "-m", "Add package and payload source")
        commit = self.git(clone, "rev-parse", "HEAD")
        expected = {"baseline": common, "candidate": common, "inputs": payload}
        spec["inventory"] = {
            f"{dest}/{name}": digest(data)
            for dest, files in expected.items() for name, data in files.items()
        }
        spec["manifest_order"] = list(spec["inventory"]) + ["brief.md"]

        spec["inputs"] = [{"kind": "tree", "path": "repo/tree", "dest": dest} for dest in expected]
        self.success(self.local(spec))
        spec["inputs"] = [{"kind": "git-tree", "path": "tree", "dest": dest, "commit": commit}
                          for dest in expected]
        git_out = self.root / "git-out"
        self.success(self.run_tool(self.write_spec(spec), "--output", git_out, "--clone", clone))
        for dest, files in expected.items():
            with self.subTest(dest=dest):
                self.assertEqual(snapshot(self.out / dest), files)
                self.assertEqual(snapshot(git_out / dest), files)

    def test_baseline_tree_can_stage_with_non_baseline_file(self):
        spec, source = self.baseline_tree_spec()
        individual = self.spec()
        spec["inputs"].extend(individual["inputs"])
        spec["inventory"].update(individual["inventory"])
        spec["manifest_order"].extend(individual["inventory"])
        self.success(self.local(spec))
        self.assertEqual(snapshot(self.out / "baseline"), snapshot(source))
        self.assertEqual((self.out / "inputs" / "input.txt").read_bytes(), b"input\n")

    def assert_non_baseline_tree_stages(self, spec, files):
        source = self.root / "payload"
        source.mkdir()
        (source / "package.json").write_bytes(b"excluded\n")
        for name, data in files.items():
            path = source / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(data)
            dest = f"inputs/{name}"
            spec["inventory"][dest] = digest(data)
            spec["manifest_order"].append(dest)
        spec["inputs"].append({"kind": "tree", "path": "payload", "dest": "inputs"})

        self.success(self.local(spec))
        observed = snapshot(self.out / "inputs")
        self.assertNotIn("package.json", observed)
        for name, data in files.items():
            self.assertEqual(observed[name], data, name)

    def test_live_seat_build_non_baseline_tree_keeps_backup(self):
        spec, source = self.baseline_tree_spec()
        files = {"notes.txt": b"current notes\n", "notes.txt.bak": b"previous notes\n"}
        self.assert_non_baseline_tree_stages(spec, files)
        self.assertEqual(snapshot(self.out / "baseline"), snapshot(source))

    def test_live_relay_non_baseline_tree_keeps_backup(self):
        files = {"notes.txt": b"current notes\n", "notes.txt.bak": b"previous notes\n"}
        self.assert_non_baseline_tree_stages(self.spec("relay"), files)

    def test_live_seat_grade_non_baseline_tree_keeps_backup(self):
        files = {"notes.txt": b"current notes\n", "notes.txt.bak": b"previous notes\n"}
        self.assert_non_baseline_tree_stages(self.spec("seat-grade"), files)

    def test_live_non_baseline_git_tree_keeps_backup(self):
        clone = self.root / "repo"
        self.git(self.root, "init", "--initial-branch=main", clone)
        source = clone / "payload"
        source.mkdir()
        data = b"previous notes\n"
        (source / "notes.txt.bak").write_bytes(data)
        (source / "package.json").write_bytes(b"excluded\n")
        self.git(clone, "add", "--force", "payload")
        self.git(clone, "-c", "user.name=Staging Tests",
                 "-c", "user.email=staging@example.invalid", "commit", "-m", "Add payload")
        commit = self.git(clone, "rev-parse", "HEAD")
        spec = self.spec()
        spec["inputs"] = [{"kind": "git-tree", "path": "payload", "dest": "baseline-copy",
                           "commit": commit}]
        dest = "baseline-copy/notes.txt.bak"
        spec["inventory"] = {dest: digest(data)}
        spec["manifest_order"] = [dest, "brief.md"]

        self.success(self.run_tool(self.write_spec(spec), "--output", self.out, "--clone", clone))
        self.assertEqual(snapshot(self.out / "baseline-copy"), {"notes.txt.bak": data})

    def test_live_non_baseline_tree_keeps_python_cache(self):
        files = {"__pycache__/cached.pyc": b"\x00cached", "loose.pyc": b"\x01loose"}
        self.assert_non_baseline_tree_stages(self.spec(), files)

    def test_hash_walk_refuses_a_staged_byte_mismatch(self):
        assemble = staging.assemble

        def corrupt(root, *args):
            built = assemble(root, *args)
            (root / "inputs/input.txt").write_bytes(b"changed\n")
            return built

        args = ["stage_package", str(self.write_spec(self.spec())), "--output", str(self.out)]
        with patch.object(sys, "argv", args), patch.object(staging, "assemble", corrupt):
            stdout, stderr = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = staging.main()
        self.refused(subprocess.CompletedProcess(args, code, stdout.getvalue(), stderr.getvalue()),
                     "PARITY_HASH")

    def test_missing_byte_field_and_duplicate_json_refused(self):
        spec = self.spec()
        del spec["follow_on"]
        self.refused(self.local(spec), "SPEC_FIELDS")
        self.write_spec(self.spec())
        self.spec_path.write_text('{"version": 1,' + self.spec_path.read_text()[1:])
        result = self.run_tool(self.spec_path, "--output", self.out)
        self.refused(result, "SPEC_FIELDS")

    def test_fixture_permission_requires_exact_frozen_bytes(self):
        path = ROOT / "specs" / "bf6-seat.json"
        spec = json.loads(path.read_bytes())
        for item in [spec["brief"], spec["follow_on"], *spec["inputs"]]:
            item["path"] = str((path.parent / item["path"]).resolve())
        revised = self.root / "new-orders.json"
        revised.write_bytes(b"{}\n")
        spec["follow_on"] = {"path": str(revised), "sha256": digest(revised.read_bytes())}
        self.refused(self.local(spec), "FIXTURE_SCOPE")

    def test_existing_output_is_preserved(self):
        self.out.mkdir()
        sentinel = self.out / "keep"
        sentinel.write_bytes(b"existing")
        result = self.local(self.spec())
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("REFUSED OUTPUT_EXISTS:", result.stderr)
        self.assertEqual(snapshot(self.out), {"keep": b"existing"})
        self.assertEqual(list(self.root.glob(".stage-*")), [])

    @staticmethod
    def git(cwd, *args):
        return subprocess.run(
            ["git", *map(str, args)], cwd=cwd, check=True, capture_output=True, text=True,
        ).stdout.strip()

    def relay_repo(self):
        remote = self.root / "remote.git"
        clone = self.root / "caller"
        self.git(self.root, "init", "--bare", "--initial-branch=main", remote)
        self.git(self.root, "clone", remote, clone)
        self.git(clone, "config", "user.name", "Staging Tests")
        self.git(clone, "config", "user.email", "staging@example.invalid")
        source = clone / "source"
        source.mkdir()
        (source / "input.txt").write_bytes(b"input\n")
        (source / "input.txt").chmod(0o755)
        (source / "package.json").write_bytes(b"excluded\n")
        launch = source / ".codex-rc-test"
        launch.mkdir()
        (launch / "skip.txt").write_bytes(b"excluded\n")
        self.git(clone, "add", ".")
        self.git(clone, "commit", "-m", "Base")
        self.git(clone, "push", "origin", "main")
        spec = self.spec("relay")
        base = self.git(clone, "rev-parse", "HEAD")
        spec["relay"]["base_commit"] = base
        spec["inputs"] = [{"kind": "git-tree", "path": "source", "dest": "inputs",
                           "commit": base}]
        return remote, clone, spec

    def test_relay_local_bare_remote_branch_and_fresh_clone_parity(self):
        remote, clone, spec = self.relay_repo()
        path = self.write_spec(spec)
        preview = self.run_tool(path, "--output", self.out, "--clone", clone)
        self.success(preview)
        self.assertIn("pending --execute", preview.stdout)
        clone_refs = self.git(clone, "show-ref")
        self.assertEqual(self.git(remote, "for-each-ref", "--format=%(refname)", "refs/heads"),
                         "refs/heads/main")
        result = self.run_tool(path, "--execute", "--clone", clone, "--remote", "origin")
        self.success(result)
        self.assertIn("fresh-clone parity verified", result.stdout)
        ref = "refs/heads/six/sample-package"
        commit = self.git(remote, "rev-parse", ref)
        base = spec["relay"]["base_commit"]
        self.assertIn(f"Commit: {commit}", result.stdout)
        self.assertEqual(self.git(remote, "rev-parse", f"{ref}^"), base)
        self.assertEqual(self.git(clone, "rev-parse", "HEAD"), base)
        self.assertEqual(self.git(clone, "status", "--porcelain"), "")
        self.assertEqual(self.git(clone, "show-ref"), clone_refs)
        self.assertEqual(self.git(remote, "diff-tree", "--no-commit-id", "--name-only", "-r", commit)
                         .splitlines(),
                         [f"six-jobs/sample-package/{p}" for p in sorted(snapshot(self.out))])
        tree_line = self.git(remote, "ls-tree", ref, "six-jobs/sample-package/inputs/input.txt")
        self.assertTrue(tree_line.startswith("100755 "), tree_line)

    def test_relay_post_push_parity_failure_removes_only_created_ref(self):
        remote, clone, spec = self.relay_repo()
        git_binary = shutil.which("git")
        wrapper = self.root / "git"
        wrapper.write_text(
            f"#!{sys.executable}\n"
            "import os, sys\n"
            "if 'clone' in sys.argv[1:]:\n"
            "    sys.exit(42)\n"
            f"os.execv({git_binary!r}, [{git_binary!r}, *sys.argv[1:]])\n",
            encoding="utf-8",
        )
        wrapper.chmod(0o755)
        path = self.write_spec(spec)
        with patch.dict(os.environ, {"PATH": f"{self.root}:{os.environ['PATH']}"}):
            result = self.run_tool(path, "--execute", "--clone", clone, "--remote", "origin")
        self.refused(result, "RELAY_PARITY")
        self.assertEqual(self.git(remote, "for-each-ref", "--format=%(refname)", "refs/heads"),
                         "refs/heads/main")

    def test_relay_refuses_existing_remote_branch(self):
        remote, clone, spec = self.relay_repo()
        ref = "refs/heads/six/sample-package"
        self.git(clone, "push", "origin", f"HEAD:{ref}")
        before = self.git(remote, "show-ref")
        result = self.run_tool(self.write_spec(spec), "--execute", "--clone", clone,
                               "--remote", "origin")
        self.refused(result, "RELAY_BRANCH_EXISTS")
        self.assertEqual(self.git(remote, "show-ref"), before)
