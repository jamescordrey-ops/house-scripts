"""Exercise the seven shell entry points with a fixture-only SSH route."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import redirect_stdout
import hashlib
import io
import json
import os
from pathlib import Path
import shutil
import socket
import subprocess
import sys
import tempfile
from types import ModuleType
import unittest
from unittest.mock import patch


TREE = Path(__file__).resolve().parents[1]
BASELINE = os.environ.get("DRIVER_GUARD_BASELINE")
DRIVERS = Path(BASELINE).resolve() if BASELINE else TREE
CONVEYOR = TREE.parent / "conveyor"
sys.path.insert(0, str(CONVEYOR))
import build_dispatch_admission
import conveyor
from conveyor import work_order_pin
import triggers_dispatch

ADMISSION_COMMAND = (
    "python3 /srv/archive/windmill-stack/pilot/conveyor/source/conveyor/"
    "triggers_dispatch.py admission"
)
TOKEN = "8" * 32
UNIT = "windmill-conveyor-fixture.service"
ATTEMPT = "20261121-123456-4321"


class DriverGuardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="driver-guard-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.home = self.root / "home"
        self.commands = self.home / ".local" / "bin"
        self.commands.mkdir(parents=True)
        self.grade = self.home / "grades" / "fixture-grade"
        self.grade.mkdir(parents=True)
        self.brief = self.grade / "grade-brief.md"
        self.brief.write_text("# Fixture grade\n")
        self.pointer = self.grade / "follow-on.json"
        self.pointer.write_text(json.dumps({
            "package": "fixture", "grade_staging_dir": str(self.grade)
        }))
        self.store = self.root / "canonical"
        self.packages = self.store / "packages"
        self.packages.mkdir(parents=True)
        self.audit = self.root / "admission.ndjson"
        self.launch_audit = self.root / "launcher.log"
        self.fixture_record()

        # Substitute only the kernel inputs unavailable outside a real seat
        # service. Execute the driver's own Python guard verbatim.
        self.command("python3", f"""#!{sys.executable}
from pathlib import Path
import os
import runpy
import socket
import sys

sys.argv.pop(0)
if sys.argv[0] == "-" or "build-admission" in sys.argv:
    socket.gethostname = lambda: os.environ["FIXTURE_HOSTNAME"]
    original = Path.read_text
    def read_text(path, *args, **kwargs):
        if path == Path("/proc/self/cgroup"):
            return "0::/user.slice/user@1000.service/app.slice/" + os.environ["FIXTURE_UNIT"] + "\\n"
        return original(path, *args, **kwargs)
    Path.read_text = read_text
if sys.argv[0] == "-":
    exec(compile(sys.stdin.read(), "<driver admission>", "exec"), {{"__name__": "__main__"}})
else:
    runpy.run_path(sys.argv[0], run_name="__main__")
""")
        # Replace SSH transport and destination filesystem with fixture data.
        # The responder uses the same decision code as the canonical server.
        self.command("ssh", f"""#!{sys.executable}
import json
import os
from pathlib import Path
import sys

assert sys.argv[-2:] == ["thinkcentre-ts", {ADMISSION_COMMAND!r}]
request = json.load(sys.stdin)
with open(os.environ["FIXTURE_AUDIT"], "a") as audit:
    audit.write(json.dumps(request) + "\\n")
if os.environ.get("FIXTURE_BAD_REPLY"):
    print("malformed response")
    sys.exit(0)
sys.path.insert(0, {str(CONVEYOR)!r})
from triggers_dispatch import resolve_admission

print(json.dumps(resolve_admission(Path(os.environ["FIXTURE_STORE"]), request)))
""")
        self.command("codex", """#!/usr/bin/env bash
printf '%s\n' "$*" >> "$FIXTURE_LAUNCH_AUDIT"
[ "$*" = "login status" ]
""")
        self.command("tmux", "#!/usr/bin/env bash\nexit 1\n")
        old_guard = self.home / "house-scripts" / "scripts" / "grade_launch_guard.py"
        old_guard.parent.mkdir(parents=True)
        old_guard.write_text(
            "import sys\n"
            "assert sys.argv[1] == 'check'  # comparison exercises dry-run only\n"
        )
        self.env = {
            "HOME": str(self.home),
            "PATH": str(self.commands) + os.pathsep + os.defpath,
            "PYTHONDONTWRITEBYTECODE": "1",
            "FIXTURE_AUDIT": str(self.audit),
            "FIXTURE_LAUNCH_AUDIT": str(self.launch_audit),
            "FIXTURE_STORE": str(self.store),
            "FIXTURE_HOSTNAME": "bazzite-hh",
            "FIXTURE_UNIT": UNIT,
        }

    def fixture_record(self, *, enrolled=True, active=True, returning=False, accepted=False):
        generation = 2 if returning else 1
        config = {
            "triggers_dispatch_mode": "off" if returning else "live",
            "generation": generation, "owners": {"1": "windmill-flow", "2": "manual"},
            "enrolled": ["fixture"] if enrolled else [], "enrollment_epoch": 0,
        }
        self.store.joinpath("triggers_dispatch.json").write_text(json.dumps(config))
        work = self.home / "packages" / "fixture"
        build_job = self.home / "codex-jobs-seat2" / ATTEMPT
        follow_sha = hashlib.sha256(self.pointer.read_bytes()).hexdigest()
        claim = {
            "attempt": ATTEMPT, "stage": "grade",
            "follow_on_sha256": follow_sha,
            "generation": 1, "owner": "windmill-flow",
            "token": TOKEN, "state": "launch-pending",
            "host": "handheld", "seat": 6, "unit": UNIT,
        }
        history = []
        if returning:
            history.append({
                "kind": "eligibility", "attempt": ATTEMPT,
                "generation": generation, "eligible": True,
            })
        if accepted:
            history.append({"kind": "claim", **claim, "state": "done"})
        elif returning:
            history.append({"kind": "claim", **claim, "state": "cancelled-pre-send"})
        record = {
            "package_id": "fixture", "driver": "external", "machine": "handheld",
            "work_dir": str(work), "grade_folder": str(self.grade), "grade_follows": True,
            "seat_pool": [2, 6], "registered_at": 1,
            "work_orders": {
                "build": {"work_dir": str(work), "job_root": str(build_job), "job_started_at": 2,
                          "brief_path": "build-brief.md", "brief_sha256": "a" * 64,
                          "result_paths": ["RESULTS.md"], "dependencies": []},
                "grade": {"work_dir": str(self.grade), "brief_path": "grade-brief.md",
                          "brief_sha256": "b" * 64, "result_paths": ["GRADE-VERDICT.md"], "dependencies": [
                    {"path": "follow-on.json", "sha256": follow_sha}
                ]},
            },
            "grade_dispatch": {"claim": claim if active else None, "history": history},
        }
        record["work_order_pin"] = work_order_pin(record)
        self.packages.joinpath("fixture.json").write_text(json.dumps(record))

    def command(self, name, source):
        target = self.commands / name
        target.write_text(source)
        target.chmod(0o700)

    def run_driver(self, seat=6, *, work=None, brief=None, options=None, **environment):
        suffix = f"-seat{seat}" if seat != 1 else ""
        executable = DRIVERS / f"codex-rc-job{suffix}.sh"
        options = options if options is not None else [
            "--dir", str(work or self.grade), "--brief", str(brief or self.brief), "--dry-run"
        ]
        return subprocess.run(
            [str(executable), *options], env={**self.env, **environment},
            check=False, timeout=10, text=True, capture_output=True,
        )

    def requests(self):
        return [json.loads(line) for line in self.audit.read_text().splitlines()] if self.audit.exists() else []

    def expect_dry_run(self, process):
        self.assertEqual(process.returncode, 0, (process.stdout, process.stderr))
        self.assertIn("DRY: stage the brief", process.stdout)
        self.assertEqual(self.launch_audit.read_text().splitlines(), ["login status"])

    def expect_denial(self, process, *, contacted=True):
        if BASELINE:
            self.expect_dry_run(process)
            self.assertEqual(self.requests(), [])
        else:
            self.assertEqual(process.returncode, 7, (process.stdout, process.stderr))
            self.assertIn("conveyor admission refused or unavailable", process.stdout)
            self.assertNotIn("DRY:", process.stdout)
            self.assertFalse(self.launch_audit.exists())
            self.assertFalse(any(self.home.glob("codex-jobs*")))
            self.assertEqual(len(self.requests()), int(contacted))

    def send_flow(self, **env):
        options = {
            "WINDMILL_DISPATCH_ROUTE": "windmill-flow",
            "WINDMILL_DISPATCH_TOKEN": TOKEN,
            "WINDMILL_DISPATCH_UNIT": UNIT,
        }
        return self.run_driver(**(options | env))

    def test_version_has_no_launch_side_effect(self):
        for seat in range(1, 8):
            with self.subTest(seat=seat):
                result = self.run_driver(seat, options=["--triggers-admission-version"])
                if BASELINE:
                    self.assertEqual(result.returncode, 6)
                else:
                    self.assertEqual((result.returncode, result.stdout.strip()), (0, "3"))
        self.assertFalse(self.audit.exists())
        self.assertFalse(self.launch_audit.exists())

    def test_same_guard_and_seat_job_root_on_all_drivers(self):
        self.fixture_record(enrolled=False, active=False)
        for seat in range(1, 8):
            with self.subTest(seat=seat):
                self.launch_audit.unlink(missing_ok=True)
                self.expect_dry_run(self.run_driver(seat))
                roots = ["codex-jobs"] + [f"codex-jobs-seat{index}" for index in range(2, 8)]
                self.assertTrue(self.home.joinpath(roots[seat - 1]).is_dir())
                if not BASELINE:
                    self.assertEqual(self.requests()[-1]["seat"], seat)

    def test_confirmed_unregistered_grade_uses_legacy_driver(self):
        self.fixture_record(enrolled=False, active=False)
        self.packages.joinpath("fixture.json").unlink()
        self.pointer.unlink()
        self.expect_dry_run(self.run_driver())
        if not BASELINE:
            request, = self.requests()
            self.assertNotIn("pointer", request)

    def completed_build_only(self, *, registered_grade=None):
        # Keep the build enrolled even in the unrelated legacy control.
        self.fixture_record(enrolled=False, active=False)
        work, brief, _ = self.build_record(state="done")
        path = self.packages / "fixture.json"
        row = json.loads(path.read_bytes())
        row.update(state="built", grade_follows=False)
        row.pop("grade_folder")
        del row["work_orders"]["grade"]
        if registered_grade is not None:
            row["grade_folder"] = str(registered_grade)
        order = row["work_orders"]["build"]
        order["brief_sha256"] = hashlib.sha256(brief.read_bytes()).hexdigest()
        row["work_order_pin"] = work_order_pin(row)
        row["build_dispatch"]["claim"].update(work_order_pin=row["work_order_pin"], receipt={
            "job_dir": order["job_root"], "job_id": ATTEMPT, "launched_at": order["job_started_at"],
        })
        path.write_text(json.dumps(row))
        return work, brief

    def independent_grade(self, name, *, grade_text="Independent grade\n", build_brief=None):
        # Same input names and manifest rows as grade_host.stage/manifest.
        directory = self.grade.parent / name
        directory.mkdir(parents=True)
        brief = directory / "instructions.md"
        brief.write_text(grade_text)
        (directory / "candidate").mkdir()
        (directory / "candidate/module.py").write_text("value = 1\n")
        (directory / "RESULTS.md").write_text("Fixture build results\n")
        if build_brief is not None:
            shutil.copyfile(build_brief, directory / "build-brief.md")
        manifest = "".join(
            f"{hashlib.sha256(path.read_bytes()).hexdigest()}  ./{path.relative_to(directory)}\n"
            for path in sorted(directory.rglob("*")) if path.is_file()
        )
        (directory / "GRADE-INPUTS.sha256").write_text(manifest)
        return directory, brief

    def test_f3a_attributed_completed_build_only_refuses_watcher_intake_and_host(self):
        work, _ = self.completed_build_only(registered_grade=self.grade)
        build_job = self.home / "codex-jobs-seat2" / ATTEMPT
        request = {"route": "watcher", "version": 1, "machine": "handheld",
                   "package": "fixture", "attempt": ATTEMPT, "job_dir": str(build_job)}
        targets = [{"scope": "watcher", "work_dir": str(work)},
                   {"scope": "host", "work_dir": str(self.grade),
                    "host": "handheld", "seat": 5, "unit": UNIT}]
        for target in targets:
            with self.subTest(scope=target["scope"]):
                reply = triggers_dispatch.resolve_admission(self.store, {**request, **target})
                self.assertTrue(reply["mapped"])
                self.assertFalse(reply["allow"])
                self.assertEqual(reply["reason"], "claimed-build-only")

    def test_f3b_unmapped_staged_build_only_refuses_before_worker(self):
        _, build_brief = self.completed_build_only()
        directory, brief = self.independent_grade("independent-review", build_brief=build_brief)
        self.assertFalse((directory / "follow-on.json").exists())
        self.expect_denial(self.run_driver(5, work=directory, brief=brief))
        request, = self.requests()
        self.assertNotIn("pointer", request)
        self.assertEqual(request["work_dir"], triggers_dispatch.canonical(str(directory)))
        reply = triggers_dispatch.resolve_admission(self.store, request)
        self.assertEqual((reply["allow"], reply["reason"]), (False, "build-only-grade-destination"))

    def test_f3b_completed_build_only_still_refuses_after_handback(self):
        _, build_brief = self.completed_build_only()
        # A real ownership transfer persists live authority across the close.
        config_path = self.store / "triggers_dispatch.json"
        config = json.loads(config_path.read_bytes())
        config["build_authority"] = {"live": ["fixture"], "fenced": []}
        config_path.write_text(json.dumps(config))
        triggers_dispatch.write_config(self.store, "builddispatch", {"triggers_build_dispatch_mode": "off"})
        config = build_dispatch_admission.switch_ownership(self.store, ["fixture"], owner="manual")
        self.assertEqual(config["build_enrolled"], ["fixture"])
        self.assertEqual(config["build_authority"]["live"], [])
        directory, brief = self.independent_grade("independent-review", build_brief=build_brief)
        self.expect_denial(self.run_driver(5, work=directory, brief=brief))
        request, = self.requests()
        reply = triggers_dispatch.resolve_admission(self.store, request)
        self.assertEqual(reply["reason"], "build-only-grade-destination")

    def test_f3c_unrelated_legacy_grade_admitted_alongside_enrolled_build_only(self):
        self.completed_build_only(registered_grade=self.grade)
        directory, brief = self.independent_grade(self.grade.name + "-other")
        self.assertFalse((directory / "follow-on.json").exists())
        self.expect_dry_run(self.run_driver(5, work=directory, brief=brief))
        request, = self.requests()
        self.assertNotIn("pointer", request)
        reply = triggers_dispatch.resolve_admission(self.store, request)
        self.assertEqual((reply["allow"], reply["mapped"], reply["reason"]),
                         (True, False, "not-registered"))

    def test_f3c_shared_build_brief_keeps_unrelated_legacy_grade(self):
        _, build_brief = self.completed_build_only()
        # Two registered packages reused the same build brief on the same host.
        work = self.home / "packages" / "other"
        work.mkdir()
        source = work / "build-brief.md"
        shutil.copyfile(build_brief, source)
        other = {"package_id": "other", "machine": "handheld", "driver": "external",
                 "grade_follows": False, "state": "queued", "work_dir": str(work),
                 "work_orders": {"build": {
                     "work_dir": str(work), "attempt_id": "other-attempt", "brief_path": source.name,
                     "brief_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
                     "dependencies": [], "result_paths": ["RESULTS.md"],
                 }}}
        other["work_order_pin"] = work_order_pin(other)
        (self.packages / "other.json").write_text(json.dumps(other))
        directory, brief = self.independent_grade("independent-review", build_brief=source,
                                                  grade_text="# Grade other\n")
        self.expect_dry_run(self.run_driver(5, work=directory, brief=brief))
        request, = self.requests()
        self.assertNotIn("pointer", request)
        self.assertTrue(triggers_dispatch.resolve_admission(self.store, request)["allow"])

    def test_f3b_grade_brief_names_enrolled_build_only_in_renamed_file(self):
        self.completed_build_only()
        directory, brief = self.independent_grade("independent-review", grade_text="# Grade fixture\n")
        self.expect_denial(self.run_driver(5, work=directory, brief=brief))
        self.assertNotIn("pointer", self.requests()[0])

    def test_f3b_anonymous_stage_under_registered_canary_grade_root_refuses(self):
        self.completed_build_only(registered_grade=self.grade)
        directory, brief = self.independent_grade(self.grade.name + "/anonymous")
        self.expect_denial(self.run_driver(5, work=directory, brief=brief))
        self.assertNotIn("pointer", self.requests()[0])

    def test_f3b_default_grade_root_uses_package_directory_with_separate_build_work(self):
        self.completed_build_only()
        path = self.packages / "fixture.json"
        record = json.loads(path.read_bytes())
        record["work_dir"] = str(self.home / "packages" / "separate-package-root")
        record["work_order_pin"] = work_order_pin(record)
        record["build_dispatch"]["claim"]["work_order_pin"] = record["work_order_pin"]
        path.write_text(json.dumps(record))

        root = Path(record["work_dir"] + "-grade-" + record["package_id"])
        directory, brief = self.independent_grade(root / "anonymous")
        self.expect_denial(self.run_driver(5, work=directory, brief=brief))
        request, = self.requests()
        reply = triggers_dispatch.resolve_admission(self.store, request)
        self.assertEqual(reply["reason"], "build-only-grade-destination")

    def test_enrolled_with_current_token_and_unit(self):
        self.expect_dry_run(self.send_flow())
        if not BASELINE:
            request, = self.requests()
            self.assertEqual(
                (request["machine"], request["seat"], request["unit"], request["pointer"]),
                ("handheld", 6, UNIT, "fixture"),
            )
            self.assertEqual(request["pointer_sha256"], hashlib.sha256(self.pointer.read_bytes()).hexdigest())

    def test_enrolled_manual_without_active_claim(self):
        self.fixture_record(active=False)
        self.expect_denial(self.run_driver())

    def test_enrolled_manual_without_matching_claim_token(self):
        self.expect_denial(self.run_driver())

    def test_stale_watcher_without_matching_claim_token(self):
        self.expect_denial(self.run_driver(WINDMILL_DISPATCH_ROUTE="watcher"))

    def test_returning_owner_after_handback_needs_no_flow_token(self):
        self.fixture_record(active=False, returning=True)
        self.expect_dry_run(self.run_driver())
        if not BASELINE:
            request, = self.requests()
            self.assertIsNone(request["token"])
            self.assertEqual(request["route"], "manual")

    def test_returning_owner_cannot_repeat_accepted_attempt(self):
        self.fixture_record(active=False, returning=True, accepted=True)
        self.expect_denial(self.run_driver())

    def test_missing_marker_queries_canonical_grade(self):
        self.pointer.unlink()
        self.expect_denial(self.run_driver())
        if not BASELINE:
            self.assertNotIn("pointer", self.requests()[0])

    def test_missing_marker_even_with_valid_token(self):
        self.pointer.unlink()
        self.expect_denial(self.send_flow())

    def test_missing_local_grade_signals_still_resolves_grades_root(self):
        self.pointer.unlink()
        self.brief.rename(self.grade / "renamed.md")
        self.expect_denial(self.run_driver(brief=self.grade / "renamed.md"))

    def test_unreadable_record_denies(self):
        self.packages.joinpath("fixture.json").write_text("invalid json")
        self.expect_denial(self.send_flow())

    def test_malformed_authority_response_denies(self):
        self.expect_denial(self.send_flow(FIXTURE_BAD_REPLY="1"))

    def test_pointer_package_mismatch_denies(self):
        self.pointer.write_text(json.dumps({
            "package": "other", "grade_staging_dir": str(self.grade)
        }))
        self.expect_denial(self.send_flow())

    def test_same_pointer_with_unpinned_bytes_denies(self):
        self.pointer.write_bytes(self.pointer.read_bytes() + b"\n")
        self.expect_denial(self.send_flow())

    def test_token_at_wrong_host_denies(self):
        self.expect_denial(self.send_flow(FIXTURE_HOSTNAME="bazzite-pc"))

    def test_wrong_token_denies(self):
        self.expect_denial(self.send_flow(WINDMILL_DISPATCH_TOKEN="7" * 32))

    def test_token_at_wrong_seat_denies(self):
        self.expect_denial(self.send_flow(seat=5))

    def test_token_at_wrong_unit_denies(self):
        other = "windmill-conveyor-unrelated.service"
        self.expect_denial(self.send_flow(FIXTURE_UNIT=other, WINDMILL_DISPATCH_UNIT=other))

    def test_claim_unit_environment_cannot_override_actual_unit(self):
        self.expect_denial(self.send_flow(FIXTURE_UNIT="unrelated.service"), contacted=False)

    def build_record(self, *, mode="live", state="launch-pending", legacy=False):
        path = self.packages / "fixture.json"
        row = json.loads(path.read_bytes())
        order = row["work_orders"]["build"]
        work = Path(order["work_dir"])
        work.mkdir(parents=True, exist_ok=True)
        brief = work / "build-brief.md"
        brief.write_text("# Fixture build\n")
        marker = work / "STAGING-PASS.json"
        marker.write_text(json.dumps({"package": "fixture", "tool": "staging-automator"}))
        seal = {"sha256": hashlib.sha256(marker.read_bytes()).hexdigest()}
        if not legacy:
            order.update(attempt_id="build-id", staging_seal=seal)
        row["state"] = "queued"
        row["work_order_pin"] = work_order_pin(row)
        if state is not None:
            row["build_dispatch"] = {"claim": {
                "attempt": "build-id", "stage": "build", "work_order_pin": row["work_order_pin"],
                "generation": 1, "owner": "windmill-flow", "token": TOKEN, "state": state,
                "host": "handheld", "seat": 6, "unit": UNIT, "staging_seal": seal
            }, "history": []}
        path.write_text(json.dumps(row))
        cfg = self.store / "triggers_dispatch.json"
        config = json.loads(cfg.read_text())
        cfg.write_text(json.dumps({**config, "triggers_build_dispatch_mode": mode,
                                   "build_enrolled": ["fixture"]}))
        if state is not None:
            root = self.home / "windmill-generalize/.conveyor"
            root.mkdir(parents=True, exist_ok=True)
            reservation = {"state": "reserved", "binding": {
                "package": "fixture", "attempt": "build-id", "stage": "build", "machine": "handheld",
                "seat": 6, "unit": UNIT, "work_dir": str(work)}, "outcome": None}
            (root / ("build-dispatch-journal-" + TOKEN + ".json")).write_text(json.dumps(reservation))
        return work, brief, marker

    def test_same_token_driver_cannot_create_two_jobs_while_claim_stays_pending(self):
        work, brief, marker = self.build_record()
        env = {"WINDMILL_DISPATCH_STAGE": "build", "WINDMILL_DISPATCH_ROUTE": "windmill-flow",
               "WINDMILL_DISPATCH_ATTEMPT": "build-id", "WINDMILL_DISPATCH_TOKEN": TOKEN,
               "WINDMILL_DISPATCH_UNIT": UNIT}
        # End the winning fixture process at its auth preflight. Both calls
        # reach the real dry_run=False driver admission and the real job mkdir.
        self.command("codex", "#!/bin/sh\nexit 1\n")
        launch = lambda _: self.run_driver(options=["--dir", str(work), "--brief", str(brief)], **env)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(launch, range(2)))
        self.assertEqual(sorted(r.returncode for r in results), [2, 7])
        self.assertEqual(len(self.requests()), 2)
        self.assertEqual(len(list((self.home / "codex-jobs-seat6").glob("*/stage-dir.txt"))), 1)
        self.assertEqual(launch(None).returncode, 7)

    def test_uploaded_lane_launch_runs_the_bound_driver_once(self):
        work, brief, marker = self.build_record()
        key = "build-dispatch-" + TOKEN
        unit = "windmill-conveyor-" + key + ".service"
        root = self.home / "windmill-generalize/.conveyor"
        (root / ("build-dispatch-journal-" + TOKEN + ".json")).unlink()
        record_path = self.packages / "fixture.json"
        record = json.loads(record_path.read_bytes())
        record["build_dispatch"]["claim"]["unit"] = unit
        record_path.write_text(json.dumps(record))
        scripts = self.home / "house-scripts/scripts"
        driver = scripts / "codex-rc-job-seat6.sh"
        for source in (DRIVERS / driver.name, DRIVERS / "grade_launch_guard.py"):
            shutil.copy(source, scripts / source.name)
        # The fixture exits at Codex preflight after the shell publishes its
        # job. No daemon, TUI, or actual service can be started.
        self.command("codex", "#!/bin/sh\nexit 1\n")
        real_run = subprocess.run
        submissions = []
        scopes = []

        def command(argv, **kwargs):
            output = ""
            if argv[0] == "ssh":
                req = json.loads(kwargs["input"])
                scopes.append(req["scope"])
                output = json.dumps(triggers_dispatch.resolve_admission(self.store, req))
            elif argv[0] == "systemd-run":
                submissions.append(argv)
                environment = dict(item.removeprefix("--setenv=").split("=", 1)
                                   for item in argv if item.startswith("--setenv="))
                proc = real_run(argv[argv.index(str(driver)):], check=False, text=True, capture_output=True,
                                timeout=10, env={**self.env, **environment, "FIXTURE_UNIT": unit})
                self.assertEqual(proc.returncode, 2, (proc.stdout, proc.stderr))
            elif argv[:3] == ["systemctl", "--user", "show"]:
                output = "LoadState=not-found\nActiveState=inactive\n"
            elif argv[:3] == ["systemctl", "--user", "is-system-running"]:
                output = "running\n"
            elif argv[:3] != ["systemctl", "--user", "list-units"] and argv != ["codex", "login", "status"]:
                self.fail("unexpected host command " + repr(argv))
            return subprocess.CompletedProcess(argv, 0, output, "")

        def run_upload(program, machine, *, single_send):
            self.assertTrue(single_send)
            self.assertEqual(machine, "handheld")
            shell = ModuleType("__main__")
            output = io.StringIO()
            with patch.dict(sys.modules, {"__main__": shell}), redirect_stdout(output):
                exec(compile(program, "<uploaded lane>", "exec"), shell.__dict__)
            return json.loads(output.getvalue())

        req = {"op": "launch", "machine": "handheld", "dispatch_stage": "build", "seat": 6,
               "dispatch_attempt": "build-id", "dispatch_package": "fixture", "dispatch_token": TOKEN,
               "dispatch_unit": unit, "attempt_id": key, "brief_path": str(brief),
               "brief_sha256": hashlib.sha256(brief.read_bytes()).hexdigest(), "dependencies": [],
               "result_paths": ["RESULTS.md"], "work_order_id": "fixture:build", "model": "gpt-6.2-sol",
               "effort": "medium", "timeout_s": 60, "work_dir": str(work)}
        with (patch.object(socket, "gethostname", return_value="bazzite-hh"),
              patch.object(Path, "home", return_value=self.home),
              patch.object(subprocess, "run", side_effect=command),
              patch.object(conveyor, "run_program", side_effect=run_upload)):
            first = conveyor.remote(req)
            self.assertEqual(first.get("dispatch_state"), "accepted", first)
            self.assertEqual(first, conveyor.remote(req))
        self.assertEqual(scopes, ["host", "reconcile"])
        self.assertEqual(len(submissions), 1)
        self.assertEqual(len(self.requests()), 1)
        self.assertEqual(self.requests()[0]["scope"], "driver")
        self.assertTrue(Path(first["receipt"]["job_dir"]).joinpath("stage-dir.txt").is_file())

    def test_build_bad_authority_response_denies_before_worker(self):
        work, brief, marker = self.build_record()
        self.expect_denial(self.run_driver(work=work, brief=brief, FIXTURE_BAD_REPLY="1"))
        self.assertIn("stage", self.requests()[0])

    def test_manual_driver_without_token_or_claim_is_denied_on_every_seat(self):
        work, brief, marker = self.build_record(state=None)
        for seat in range(1, 8):
            with self.subTest(seat=seat):
                self.audit.unlink(missing_ok=True)
                self.expect_denial(self.run_driver(seat, work=work, brief=brief))
                self.assertEqual(self.requests()[0]["seat"], seat)

    def test_live_token_must_match_current_attempt_and_seat(self):
        work, brief, marker = self.build_record()
        env = {"WINDMILL_DISPATCH_STAGE": "build", "WINDMILL_DISPATCH_ROUTE": "windmill-flow",
               "WINDMILL_DISPATCH_ATTEMPT": "build-id", "WINDMILL_DISPATCH_TOKEN": TOKEN,
               "WINDMILL_DISPATCH_UNIT": UNIT}
        for update in ({"WINDMILL_DISPATCH_ATTEMPT": "old-id"}, {"WINDMILL_DISPATCH_TOKEN": "stale"},
                       {"FIXTURE_HOSTNAME": "bazzite-pc"}):
            with self.subTest(property=next(iter(update))):
                self.audit.unlink(missing_ok=True)
                self.expect_denial(self.run_driver(work=work, brief=brief, **{**env, **update}))
        self.expect_dry_run(self.run_driver(work=work, brief=brief, **env))

    def test_shadow_comparator_uses_manual_ownership_and_current_receipt(self):
        work, brief, marker = self.build_record(mode="shadow", state=None)
        self.expect_dry_run(self.run_driver(work=work, brief=brief))
        sent, = self.requests()
        self.assertEqual((sent["stage"], sent["pointer"], sent["token"]), ("build", "fixture", None))
        marker.unlink()
        denied = self.run_driver(work=work, brief=brief)
        self.assertEqual(denied.returncode, 7)

    def test_removed_markers_and_renamed_brief_still_query_trusted_record(self):
        work, brief, marker = self.build_record()
        marker.unlink()
        renamed = work / "work.md"
        brief.rename(renamed)
        self.expect_denial(self.run_driver(work=work, brief=renamed))
        request, = self.requests()
        self.assertEqual(request["package"], "fixture")
        self.assertNotIn("pointer", request)

    def test_pre_attempt_manual_record_gets_positive_registered_lookup(self):
        work, brief, marker = self.build_record(mode="off", state=None, legacy=True)
        marker.unlink()
        self.expect_dry_run(self.run_driver(work=work, brief=brief))
        self.assertEqual(self.requests()[0]["package"], "fixture")

    def test_unreadable_build_record_denies_driver(self):
        work, brief, marker = self.build_record(mode="shadow", state=None)
        (self.packages / "fixture.json").write_text("{")
        self.expect_denial(self.run_driver(work=work, brief=brief))


if __name__ == "__main__":
    unittest.main()
