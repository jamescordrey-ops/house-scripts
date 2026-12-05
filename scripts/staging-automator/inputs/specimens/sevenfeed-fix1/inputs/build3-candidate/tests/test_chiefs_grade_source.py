import hashlib
import json
from pathlib import Path
import tempfile
import unittest

import lane_ctl


class GradeSourceTests(unittest.TestCase):
    def test_fixed_placement_separate_from_canonical_source(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            build, grade = root / "build", root / "grade"
            build.mkdir()
            (build / "tests").mkdir()
            (build / "tests" / "test_tree.py").write_text("""import unittest
from pathlib import Path
class LayoutTest(unittest.TestCase):
    def test_only_staged_source(self):
        source = Path(__file__).parent.parent
        self.assertFalse((source / '.conveyor-grade-brief.md').exists())
        self.assertFalse((source / '.conveyor-deliverables.json').exists())
        self.assertTrue((source / 'tests/.conveyor-deliverables.json').exists())
""")
            (build / "tests" / ".conveyor-deliverables.json").write_text("authored fixture")
            (build / "brief.md").write_text("# Grade\n")
            (build / "artifact.txt").write_text("candidate bytes")
            sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
            manifest = {"artifact.txt": sha(build / "artifact.txt")}
            cfg = dict(
                work_dir=str(grade), brief_path=str(grade / lane_ctl.GRADE_BRIEF_NAME),
                brief_sha256=sha(build / "brief.md"), dependencies=[
                    {"path": n, "source_path": str(build / n), "sha256": sha(build / n)}
                    for n in ["artifact.txt", "tests/test_tree.py", "tests/.conveyor-deliverables.json"]
                ], command=["python3", "-m", "unittest", "discover", "-s", "tests"],
                cwd=".", timeout_s=5,
                grade_context=dict(manifest=manifest, build_work_dir=str(build),
                                   brief_source=str(build / "brief.md"), sha256=hashlib.sha256(
                                       json.dumps(manifest, sort_keys=True, separators=(",", ":")).encode()
                                   ).hexdigest()),
            )
            self.assertTrue(lane_ctl.grade_files(cfg, prepare=True)["ok"])
            self.assertTrue((grade / lane_ctl.GRADE_BRIEF_NAME).is_file())
            self.assertTrue((grade / lane_ctl.GRADE_MANIFEST_NAME).is_file())
            staged = lane_ctl.preflight_suite(cfg)
            self.assertTrue(staged["ok"], staged)
            self.assertEqual((staged["tests_run"], staged["passed"]), (1, 1))
            self.assertEqual(staged["tree_sha256_before"], staged["tree_sha256_after"])
            (grade / lane_ctl.GRADE_MANIFEST_NAME).write_text("{}")
            self.assertFalse(lane_ctl.preflight_suite(cfg)["ok"])
