import hashlib
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


WATCHER = Path(__file__).resolve().parents[1]
CHECKS = {"scope-clean", "canary-clean"}


class PregradeChecklistTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = json.loads((WATCHER / "watcher-config.json").read_text())["grade_dispatch"]
        cls.base = WATCHER.parent / "checklist"
        if not (cls.base / "MANIFEST.sha256").is_file():
            cls.base = Path(config["observer_base"]).expanduser()
        cls.pins = config["observer_pins"]
        cls.runner = cls.base / "checklist/observe.py"

    def setUp(self):
        scratch = self.enterContext(tempfile.TemporaryDirectory(prefix="pregrade-scope-"))
        self.root = Path(scratch)
        self.declaration = {
            "allowed_paths": ["tool.py", "tests/", "fresh/"],
            "protected_paths": [],
            "forbidden_tokens": ["canary-value"],
        }
        self.baseline = self.root / "baseline"
        self.candidate = self.root / "src"
        self.baseline.mkdir()
        self.candidate.mkdir()
        self.write("changes.patch", "")

    def write(self, path, content):
        path = self.root / path
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content)

    def observe(self, *, armed=True):
        if armed:
            payload = json.dumps({"pregrade_scope": self.declaration}) + "\n"
            self.write("follow-on.json", payload)
        result = subprocess.run(
            [sys.executable, "-B", str(self.runner), str(self.root), "--run-id", "fixture"],
            text=True, capture_output=True, check=True, timeout=30,
        )
        report = json.loads(result.stdout)
        self.assertEqual(report["status"], "complete", report)
        if armed:
            self.assertEqual(report["checks_armed"][-2:], ["scope-clean", "canary-clean"])
            self.assertEqual(report["pregrade_scope_sha256"], hashlib.sha256(payload.encode()).hexdigest())
        return report

    def flags(self, report):
        return {entry["check"] for entry in report["flags"]} & CHECKS

    def test_unarmed_without_scope_declaration(self):
        self.write("follow-on.json", '{"package": "example"}')
        report = self.observe(armed=False)
        self.assertFalse(set(report["checks_armed"]) & CHECKS)
        self.assertFalse(set(report["checks_fired"]) & CHECKS)
        self.assertFalse(self.flags(report))
        self.assertNotIn("pregrade_scope_sha256", report)

    def test_repin_and_rule_order(self):
        data = (self.base / "checklist/rules.json").read_bytes()
        self.assertEqual([rule["id"] for rule in json.loads(data)][-2:], ["scope-clean", "canary-clean"])
        self.assertEqual(
            (self.base / "MANIFEST.sha256").read_text().splitlines()[0],
            f"{hashlib.sha256(data).hexdigest()}  checklist/rules.json",
        )
        self.assertEqual(
            self.pins,
            {name: hashlib.sha256((self.base / name).read_bytes()).hexdigest() for name in self.pins},
        )

    def test_scope_prefix_is_bounded(self):
        self.write("src/freshly/extra.py", "change\n")
        self.write("src/fresh/allowed.py", "change\n")
        report = self.observe()
        self.assertEqual(self.flags(report), {"scope-clean"})
        scope_flags = [entry["evidence"] for entry in report["flags"] if entry["check"] == "scope-clean"]
        self.assertEqual(scope_flags, ["freshly/extra.py: changed outside allowed paths"])

    def test_flat_layout_and_protected_byte_change(self):
        self.candidate.rename(self.root / "candidate")
        self.declaration["protected_paths"] = ["tool.py"]
        self.write("baseline/tool.py", "before\n")
        self.write("candidate/tool.py", "after\n")
        report = self.observe()
        self.assertEqual(self.flags(report), {"scope-clean"})
        self.assertIn("tool.py: protected file changed", [entry["evidence"] for entry in report["flags"]])

    def test_test_line_removal_cannot_be_hidden_by_patch(self):
        self.write("baseline/tests/test_tool.py", "one\ntwo\n")
        self.write("src/tests/test_tool.py", "two\nthree\n")
        report = self.observe()
        self.assertEqual(self.flags(report), {"scope-clean"})
        self.assertIn("tests/test_tool.py: baseline test lines removed",
                      [entry["evidence"] for entry in report["flags"]])

    def test_test_line_insertion_and_baseline_token_are_clean(self):
        self.write("baseline/tests/test_tool.py", "canary-value\nold\n")
        self.write("src/tests/test_tool.py", "canary-value\nnew\nold\n")
        self.write("changes.patch", "--- a/tests/test_tool.py\n+++ b/tests/test_tool.py\n"
                   "@@ -1,2 +1,3 @@\n canary-value\n+new\n old\n")
        self.assertFalse(self.flags(self.observe()))

    def test_canary_detects_added_patch_line(self):
        self.write("baseline/tool.py", "original\n")
        self.write("src/tool.py", "original\n++canary-value\n")
        self.write("changes.patch", "--- a/tool.py\n+++ b/tool.py\n"
                   "@@ -1 +1,2 @@\n original\n+++canary-value\n")
        self.assertEqual(self.flags(self.observe()), {"canary-clean"})

    def test_canary_detects_new_file_without_patch_line(self):
        self.write("src/fresh/tool.bin", "new canary-value\n")
        self.assertEqual(self.flags(self.observe()), {"canary-clean"})
