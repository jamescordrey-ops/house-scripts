import contextlib
import hashlib
import importlib.util
import io
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SCRIPT = Path(__file__).resolve().parents[1] / "grade_launch_guard.py"
SPEC = importlib.util.spec_from_file_location("grade_launch_guard", SCRIPT)
guard = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(guard)

NOW = 1_800_000_000


class GradeLaunchGuardTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.grade = self.root / "grades" / "sample-grade"
        self.grade.mkdir(parents=True)
        self.claims = self.grade.parent / ".launch-claims"
        digest = hashlib.sha256(os.fsencode(self.grade)).hexdigest()
        self.claim_file = self.claims / f"{digest}.json"
        self.roots = [self.root / "jobs", self.root / "jobs-seat2"]
        for root in self.roots:
            root.mkdir()
        self.first = self.roots[0] / "20261118-151810-100"
        self.second = self.roots[1] / "20261118-151817-200"

    def args(self, mode, job, now=NOW, grade=None):
        args = [mode, "--dir", str(grade or self.grade), "--job", str(job),
                "--now", str(now)]
        for root in self.roots:
            args.extend(["--jobroot", str(root)])
        return args

    def invoke(self, mode, job, now=NOW, grade=None, session=None):
        args = self.args(mode, job, now, grade)
        if session is not None:
            args.extend(["--session", session])
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            code = guard.main(args)
        return code, output.getvalue()

    def assert_claimed(self, result):
        self.assertEqual(result, (0, f"CLAIMED {self.claim_file}\n"))

    def assert_claim_refused(self, result, claim_file=None):
        self.assertEqual(result, (3, f"REFUSED grade-claimed {claim_file or self.claim_file}\n"))

    def assert_job_refused(self, result):
        self.assertEqual(result, (3, f"REFUSED grade-running {self.first}\n"))

    def set_age(self, path, age):
        os.utime(path, (NOW - age, NOW - age))

    def staged_job(self, grade=None, job_age=400, transcript_age=0):
        self.first.mkdir()
        stage = (grade or self.grade) / ".codex-rc-20261118-151810-100"
        (self.first / "stage-dir.txt").write_text(f"{stage}\n", encoding="utf-8")
        transcript = self.first / "transcript.txt"
        transcript.touch()
        self.set_age(transcript, transcript_age)
        self.set_age(self.first, job_age)

    def test_first_claim_writes_contract_fields(self):
        self.assert_claimed(self.invoke("claim", self.first, session="rc-test"))
        self.assertEqual(json.loads(self.claim_file.read_text(encoding="utf-8")), {
            "grade_dir": str(self.grade),
            "package": "sample",
            "job": str(self.first),
            "session": "rc-test",
            "claimed_at": NOW,
            "pid": os.getpid(),
        })
        self.assertEqual(self.claims.stat().st_mode & 0o777, 0o700)

    def test_second_claim_is_refused_while_first_is_fresh(self):
        self.assert_claimed(self.invoke("claim", self.first))
        self.assert_claim_refused(self.invoke("claim", self.second, NOW + 179))

    def test_concurrent_launches_share_one_claim(self):
        sibling = self.grade.with_name("sample")
        sibling.mkdir()
        first_args = self.args("claim", self.first)
        second_args = self.args("claim", self.second, grade=sibling)
        command = [sys.executable, "-B", str(SCRIPT)]
        with subprocess.Popen(command + first_args, stdout=subprocess.PIPE, text=True) as first, \
             subprocess.Popen(command + second_args, stdout=subprocess.PIPE, text=True) as second:
            results = sorted((proc.communicate(timeout=10)[0], proc.returncode)
                             for proc in (first, second))
        claims = list(self.claims.glob("*.json"))
        self.assertEqual(len(claims), 1)
        self.assertEqual(results, [(f"CLAIMED {claims[0]}\n", 0),
                                   (f"REFUSED grade-claimed {claims[0]}\n", 3)])

    def test_check_reports_clear_and_refusal_without_writing(self):
        self.assertEqual(self.invoke("check", self.second), (0, "CLEAR\n"))
        self.assertEqual(list(self.claims.glob("*.json")), [])
        self.assert_claimed(self.invoke("claim", self.first))
        original = self.claim_file.read_bytes()
        self.assert_claim_refused(self.invoke("check", self.second))
        self.assertEqual(list(self.claims.glob("*.json")), [self.claim_file])
        self.assertEqual(self.claim_file.read_bytes(), original)

    def test_finished_claim_does_not_block_even_when_fresh(self):
        self.assert_claimed(self.invoke("claim", self.first))
        self.first.mkdir()
        (self.first / "status.txt").touch()
        self.assert_claimed(self.invoke("claim", self.second, NOW + 1))

    def test_live_transcript_job_without_claim_blocks(self):
        self.staged_job()
        self.assert_job_refused(self.invoke("claim", self.second))
        self.assertFalse(self.claim_file.exists())

    def test_finished_job_does_not_block(self):
        self.staged_job()
        (self.first / "result.txt").touch()
        self.assert_claimed(self.invoke("claim", self.second))

    def test_sibling_grade_job_for_same_package_blocks(self):
        self.staged_job(grade=self.grade.with_name("sample"))
        self.assert_job_refused(self.invoke("claim", self.second))

    def test_job_for_different_package_does_not_block(self):
        self.staged_job(grade=self.grade.with_name("other-grade"))
        self.assert_claimed(self.invoke("claim", self.second))

    def test_stale_claim_is_replaced_when_job_signals_are_stale(self):
        self.assert_claimed(self.invoke("claim", self.first, NOW - 1000))
        self.staged_job(job_age=1000, transcript_age=901)
        self.assert_claimed(self.invoke("claim", self.second))
        claim = json.loads(self.claim_file.read_text(encoding="utf-8"))
        self.assertEqual(claim["job"], str(self.second))
        self.assertIsNone(claim["session"])

    def test_claim_past_fresh_window_uses_job_signals(self):
        self.assert_claimed(self.invoke("claim", self.first, NOW - 180))
        self.staged_job()
        (self.first / "stage-dir.txt").unlink()
        self.assert_job_refused(self.invoke("claim", self.second))

    def test_old_job_is_ignored_even_with_fresh_transcript(self):
        self.staged_job(job_age=7501)
        self.assert_claimed(self.invoke("claim", self.second))

    def test_corrupt_claim_blocks_while_fresh_and_is_ignored_once_stale(self):
        self.claims.mkdir()
        self.claim_file.write_text("{", encoding="utf-8")
        self.set_age(self.claim_file, 180)
        self.assert_claim_refused(self.invoke("claim", self.second))
        self.set_age(self.claim_file, 181)
        self.assert_claimed(self.invoke("claim", self.second))

    def test_current_job_is_skipped_in_job_root_scan(self):
        self.staged_job()
        self.assert_claimed(self.invoke("claim", self.first))

    def test_missing_job_root_is_skipped(self):
        self.roots[0].rmdir()
        self.assert_claimed(self.invoke("claim", self.second))

    def test_existing_job_root_that_cannot_be_listed_fails_closed(self):
        self.roots[0].rmdir()
        self.roots[0].touch()
        code, output = self.invoke("claim", self.second)
        self.assertEqual(code, 2)
        self.assertTrue(output.startswith("ERROR "), output)
        self.assertFalse(self.claim_file.exists())

    def test_present_stage_file_that_cannot_be_read_fails_closed(self):
        self.first.mkdir()
        (self.first / "stage-dir.txt").mkdir()
        code, output = self.invoke("claim", self.second)
        self.assertEqual(code, 2)
        self.assertTrue(output.startswith("ERROR "), output)
        self.assertFalse(self.claim_file.exists())

    def test_canonical_home_prefix_is_component_aware(self):
        self.assertEqual(guard.canonical("/var/home"), Path("/home"))
        self.assertEqual(guard.canonical("/var/home/person/grade"),
                         guard.canonical("/home/person/grade"))
        self.assertEqual(guard.canonical("/var/homes/person"), Path("/var/homes/person"))


if __name__ == "__main__":
    unittest.main()
