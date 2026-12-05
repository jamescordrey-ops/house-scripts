import contextlib
from datetime import datetime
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
from unittest.mock import patch


SCRIPT = Path(__file__).resolve().parents[1] / "update_board.py"
SPEC = importlib.util.spec_from_file_location("update_board", SCRIPT)
board = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(board)
NOW = datetime(2026, 11, 18, 3, 0, tzinfo=board.EASTERN)


def stamp(day, hour, minute=0, month=11):
    return datetime(2026, month, day, hour, minute, tzinfo=board.EASTERN).timestamp()


def envelope(values, route="fixture"):
    return {"route": route, "values": values}


def field(value):
    return {"query": "fixture input", "value": value}


def machine(host, used, launch, sample):
    roots = board.JOB_ROOTS + (("agy-jobs",) if host == "PC" else ())
    return {
        "jobs": {name: field({"lane": name, "state": "idle"}) for name in roots},
        "pool": field({"path": "rollout fixture", "used_percent": used, "rollout_at": launch,
                       "sample_at": sample, "resets_at": stamp(20, 12, 12)}),
        "allowance": field({"date": "2026-11-18", "global_daily_cap": 13.0}),
    }


class BoardFixture(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.path = self.root / "NOW.md"
        self.cache = self.root / "last-good.json"
        self.before = b"# Board\r\n\r\n## WHOLE BOARD\r\n\r\n" + board.BEGIN + b"\r\n"
        self.after = (board.END + b"\r\n\r\nProjects: \xff\t \r\n"
                      b"## FLEET RESTRUCTURE (archive)\r\n\x00keep\xff \r\n" + board.BEGIN + b"\n")
        self.path.write_bytes(self.before + b"old body\r\n" + self.after)
        self.path.chmod(0o640)
        self.pc = machine("PC", 70.0, stamp(18, 2), stamp(18, 2, 10))
        self.pc.update(hash=field("a" * 64), repos={
            "windmill": field("b" * 40), "house-scripts": field("c" * 8),
            "project-handoff": field("d" * 8), "homekey": field("e" * 8),
        })
        self.handheld = machine("Handheld", 71.5, stamp(18, 2, 5), stamp(18, 2, 20))
        self.tc = {
            "hash": field("a" * 64),
            "records": field([
                {"package_id": "closed", "driver": "external", "state": "accepted"},
                {"package_id": "in-flight", "driver": "chief-stream", "state": "building"},
            ]),
            "profile": field({"home": ["pc", "seven-gemini"], "generation": 7, "gen6_homes": 0,
                              "pin": "1" * 64, "expiries": [stamp(25, 0, 31), stamp(24, 21, 38)]}),
        }
        self.vm = {
            "heartbeat": field({"time": stamp(18, 2, 55)}),
            "dispatch": field({"batches": 12, "acked": 24, "receipts": 24, "pending_events": 0}),
            "queue": field({"count": 0, "mtime": stamp(18, 0)}),
        }
        for name, values in (("pc", self.pc), ("handheld", self.handheld), ("thinkcentre", self.tc), ("vm", self.vm)):
            self.save(name, envelope(values))

    def save(self, host, probe):
        (self.root / f"{host}.json").write_text(json.dumps(probe), encoding="utf-8")

    def invoke(self, *args, now=NOW):
        class Clock(datetime):
            @classmethod
            def now(cls):
                return now
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(board, "datetime", Clock), contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            code = board.main(["--source-dir", str(self.root), *args])
        return code, stdout.getvalue(), stderr.getvalue()

    def lines(self):
        data = self.path.read_bytes()
        start, end, _, _ = board.splice_bounds(data)
        return data[start:end].decode().splitlines()

    def test_content_outside_marker_bytes_and_mode(self):
        self.assertEqual(self.invoke()[0], 0)
        data = self.path.read_bytes()
        self.assertTrue(data.startswith(self.before))
        self.assertTrue(data.endswith(self.after))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o640)
        lines = self.lines()
        self.assertEqual([line.split(":", 1)[0] + ":" for line in lines], list(board.PREFIXES))
        self.assertIn("windmill `" + "b" * 40 + "`", lines[0])
        self.assertIn("ThinkCentre match", lines[0])
        self.assertIn("1 original", lines[1])
        self.assertIn("1 chief-stream", lines[1])
        self.assertIn("`in-flight` (building)", lines[1])
        self.assertIn("gen 7 (0 gen-6", lines[2])
        self.assertIn("2 active, 0 expired", lines[2])
        self.assertIn("Nov 24 21:38 EST – Nov 25 00:31 EST", lines[2])
        self.assertIn("12 batches, 24/24 dispatch-ack receipts", lines[3])
        self.assertIn("PC 7 codex + 1 claude + 1 agy idle", lines[3])
        self.assertIn("Handheld 7 codex + 1 claude idle", lines[3])
        self.assertIn("71.5% used** (as of Nov 18 02:20 EST, Handheld)", lines[4])
        self.assertIn("resets Fri Nov 20 12:12 EST", lines[4])
        self.assertIn("PC 13.0 pts, Handheld 13.0 pts", lines[4])
        self.assertNotIn("03:00", "\n".join(lines))

    def test_two_runs_no_write(self):
        self.assertEqual(self.invoke()[0], 0)
        old_bytes = self.path.read_bytes()
        old_stats = [p.stat() for p in (self.path, self.cache)]
        self.assertEqual(self.invoke(now=NOW.replace(minute=1))[0], 0)
        self.assertEqual(self.path.read_bytes(), old_bytes)
        for old, path in zip(old_stats, (self.path, self.cache)):
            self.assertEqual((path.stat().st_ino, path.stat().st_mtime_ns), (old.st_ino, old.st_mtime_ns))

    def test_handheld_unreachable_marks_partial_and_freezes_cache(self):
        self.assertEqual(self.invoke()[0], 0)
        self.save("handheld", {"kind": "UNREACHABLE", "attempts": ["hnode timeout", "ssh timeout"]})
        self.assertEqual(self.invoke(now=NOW.replace(minute=1))[0], 2)
        self.assertIn("UNREACHABLE", self.lines()[3])
        self.assertIn("last verified Nov 18 03:00 EST", self.lines()[3])
        self.assertIn("[PARTIAL: 70.0% used as of Nov 18 02:10 EST, PC", self.lines()[4])
        self.assertNotIn("GPT pool **70.0%", self.lines()[4])
        self.assertIn("last verified Nov 18 03:00 EST: 71.5%", self.lines()[4])
        previous = self.path.stat().st_mtime_ns
        self.assertEqual(self.invoke(now=NOW.replace(minute=2))[0], 2)
        self.assertEqual(self.path.stat().st_mtime_ns, previous)

    def test_heartbeat_older_than_fifteen_minutes(self):
        self.vm["heartbeat"] = field({"time": stamp(18, 2, 44)})
        self.save("vm", envelope(self.vm))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("[STALE: watcher heartbeat >15m, last Nov 18 02:44 EST]", self.lines()[3])
        self.assertNotIn("watcher LIVE", self.lines()[3])

    def test_yesterday_allowance_is_stale(self):
        self.pc["allowance"] = field({"date": "2026-11-17", "global_daily_cap": 12.0})
        self.save("pc", envelope(self.pc))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("[STALE CAP: dated Tue Nov 17 (12.0 pts), Wed Nov 18 cap pending]", self.lines()[4])

    def test_conveyor_deploy_drift(self):
        self.tc["hash"] = field("0" * 64)
        self.save("thinkcentre", envelope(self.tc))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("[DEPLOY DRIFT: PC aaaaaaaaaaaa != ThinkCentre 000000000000]", self.lines()[0])
        self.assertNotIn("ThinkCentre match", self.lines()[0])

    def test_broken_end_marker_is_fatal_and_untouched(self):
        broken = self.path.read_bytes().replace(board.END, b"<!-- BROKEN END -->")
        self.path.write_bytes(broken)
        before = self.path.stat().st_mtime_ns
        self.assertEqual(self.invoke()[0], 1)
        self.assertEqual(self.path.read_bytes(), broken)
        self.assertEqual(self.path.stat().st_mtime_ns, before)
        self.assertFalse(self.cache.exists())

    def test_other_malformed_structures_leave_fixture_untouched(self):
        original = self.path.read_bytes()
        cases = [
            original.replace(board.BEGIN, b"", 1),
            original.replace(board.END, (board.END + b"\n") * 2, 1),
            original.replace(board.BEGIN, (board.BEGIN + b"\n") * 2, 1),
            original.replace(board.BEGIN, board.END, 1).replace(b"Projects:", board.BEGIN + b"\nProjects:"),
            original.replace(b"## FLEET RESTRUCTURE", b"## OTHER"),
            original + b"\n## FLEET RESTRUCTURE (duplicate)\n",
            original.replace(board.END, b"  " + board.END, 1),
            original.replace(board.END, b"", 1) + b"\n" + board.END + b"\n",
        ]
        for index, data in enumerate(cases):
            with self.subTest(case=index):
                self.path.write_bytes(data)
                self.assertEqual(self.invoke()[0], 1)
                self.assertEqual(self.path.read_bytes(), data)
                self.assertFalse(self.cache.exists())

    def test_missing_sources_never_render_as_zero(self):
        del self.pc["pool"]
        del self.tc["records"]
        del self.tc["profile"]
        del self.vm["dispatch"]
        self.save("pc", envelope(self.pc))
        self.save("thinkcentre", envelope(self.tc))
        self.save("vm", envelope(self.vm))
        self.assertEqual(self.invoke()[0], 2)
        lines = self.lines()
        for index in (1, 2, 3, 4):
            self.assertIn("SOURCE ERROR", lines[index])
        self.assertNotIn("0 records", lines[1])
        self.assertNotIn("0 rows", lines[2])
        self.assertNotIn("0 batches", lines[3])
        self.assertNotIn("0.0%", lines[4])
        self.assertIn("PARTIAL", lines[4])

    def test_unverified_parity_and_two_missing_pool_sources(self):
        self.save("thinkcentre", {"kind": "UNREACHABLE"})
        for name, value in (("pc", self.pc), ("handheld", self.handheld)):
            del value["pool"]
            self.save(name, envelope(value))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("parity UNVERIFIED", self.lines()[0])
        self.assertNotIn("ThinkCentre match", self.lines()[0])
        self.assertNotIn("%", self.lines()[4])

    def test_expired_receipts_are_not_counted_active(self):
        self.tc["profile"]["value"]["expiries"] = [NOW.timestamp() - 1, NOW.timestamp(), NOW.timestamp() + 1]
        self.save("thinkcentre", envelope(self.tc))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("1 active, 2 expired", self.lines()[2])
        self.assertIn("EXPIRED: 2", self.lines()[2])
        self.assertIn("EXPIRING <24h: 1", self.lines()[2])

    def test_empty_profile_renders_only_a_different_seven_profile_segment(self):
        old_segment = b"`(pc, seven-gemini)` gen 7 (0 gen-6 in live profile)"
        new_segment = b"no chief homes in live profile (gen 7)"
        profile = self.tc["profile"]["value"]
        cases = [(profile["expiries"], 0),
                 ([NOW.timestamp() - 1, NOW.timestamp(), NOW.timestamp() + 1], 2)]
        for expiries, exit_code in cases:
            with self.subTest(expiries=expiries):
                profile.update(home=["pc", "seven-gemini"], expiries=expiries)
                self.save("thinkcentre", envelope(self.tc))
                self.assertEqual(self.invoke()[0], exit_code)
                with_home = self.path.read_bytes()
                self.assertEqual(with_home.count(old_segment), 1)

                profile["home"] = None
                self.save("thinkcentre", envelope(self.tc))
                self.assertEqual(self.invoke()[0], exit_code)
                self.assertEqual(self.path.read_bytes(), with_home.replace(old_segment, new_segment, 1))
                self.assertNotIn("SOURCE ERROR", self.lines()[2])

    def test_pre_reset_sample_never_current(self):
        self.assertEqual(self.invoke(now=NOW.replace(day=20, hour=12, minute=12))[0], 2)
        self.assertIn("no post-reset pool sample", self.lines()[4])
        self.assertIn("pre-reset 71.5%", self.lines()[4])
        self.assertIn("PAST DUE", self.lines()[4])
        self.assertNotIn("GPT pool **71.5%", self.lines()[4])

    def test_pool_age_over_twelve_hours(self):
        self.assertEqual(self.invoke(now=NOW.replace(hour=15))[0], 2)
        self.assertIn("SAMPLE >12h OLD", self.lines()[4])
        self.assertNotIn("GPT pool **71.5%", self.lines()[4])

    def test_newer_rollout_start_wins_over_sample_event_time(self):
        self.pc["pool"]["value"]["sample_at"] = stamp(18, 2, 40)
        self.save("pc", envelope(self.pc))
        self.assertEqual(self.invoke()[0], 0)
        self.assertIn("71.5% used", self.lines()[4])

    def test_feed_record_changes_only_conveyor_line(self):
        self.assertEqual(self.invoke()[0], 0)
        without_feed = self.path.read_bytes()
        original_line = self.lines()[1]
        self.assertNotIn(" feed (", original_line)

        self.tc["records"]["value"].append({
            "package_id": "feed-canary", "driver": "five", "state": "queued",
        })
        self.save("thinkcentre", envelope(self.tc))
        self.assertEqual(self.invoke()[0], 0)
        with_feed = self.path.read_bytes()
        feed_line = self.lines()[1]
        self.assertIn("**3 records** (1 accepted, 0 rejected, 0 cancelled, 0 blocked, 1 building, 1 queued)", feed_line)
        self.assertIn("1 feed (1 queued)", feed_line)
        self.assertIn("`feed-canary` (queued)", feed_line)
        self.assertNotIn(b"SOURCE ERROR", with_feed)
        self.assertEqual(with_feed, without_feed.replace(original_line.encode(), feed_line.encode(), 1))

    def test_split_unknown_preserves_totals(self):
        self.tc["records"]["value"][0]["driver"] = "unknown"
        self.save("thinkcentre", envelope(self.tc))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("**2 records** (1 accepted, 0 rejected, 0 cancelled, 0 blocked, 1 building)", self.lines()[1])
        self.assertIn("[SOURCE ERROR: split field unidentified]", self.lines()[1])

    def test_record_count_regression_is_frozen_and_flagged(self):
        self.assertEqual(self.invoke()[0], 0)
        self.tc["records"]["value"].pop()
        self.save("thinkcentre", envelope(self.tc))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("native record total regressed; last verified", self.lines()[1])
        self.assertIn("**2 records**", self.lines()[1])

    def test_job_flags_missing_long_running_and_blocked(self):
        jobs = self.pc["jobs"]
        jobs["codex-jobs"] = field({"state": "missing"})
        jobs["codex-jobs-seat2"] = field({"state": "running", "job": "20261117-220000-1",
                                        "start": stamp(17, 22), "status": None})
        jobs["codex-jobs-seat4"] = field({"state": "blocked", "job": "20261118-020000-1",
                                        "start": stamp(18, 2), "status": "BLOCKED"})
        self.save("pc", envelope(self.pc))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("MISSING DIR: PC codex-jobs", self.lines()[3])
        self.assertIn("LONG-RUNNING >4h: codex-jobs-seat2/", self.lines()[3])
        self.assertIn("blocked codex-jobs-seat4/", self.lines()[3])

    def test_watcher_queue_stale_with_newer_unqueued_verdict(self):
        self.vm["dispatch"]["value"].update(pending_events=1, latest_pending_verdict=stamp(18, 1))
        self.save("vm", envelope(self.vm))
        self.assertEqual(self.invoke()[0], 2)
        self.assertIn("[STALE: lane-queue pending: 0 as of", self.lines()[3])

    def test_dry_diff_source_dump_and_check_are_read_only(self):
        original = self.path.read_bytes()
        code, stdout, _ = self.invoke("--diff", "--dump-sources")
        self.assertEqual(code, 0)
        self.assertIn("-old body", stdout)
        self.assertIn('"sources"', stdout)
        self.assertIn('"query": "fixture input"', stdout)
        self.assertEqual(self.invoke("--check")[0], 2)
        self.assertEqual(self.path.read_bytes(), original)
        self.assertFalse(self.cache.exists())
        self.assertEqual(self.invoke()[0], 0)
        self.assertEqual(self.invoke("--check")[0], 0)

    def test_check_lints_only_handwritten_head(self):
        original = self.path.read_bytes().replace(b"Projects:", b"Projects: main `12345678` due 2026-11-17")
        self.path.write_bytes(original)
        self.assertEqual(self.invoke()[0], 0)
        code, _, stderr = self.invoke("--check")
        self.assertEqual(code, 0)
        self.assertIn("prose contains a main SHA", stderr)
        self.assertIn("date has passed (2026-11-17)", stderr)

    def test_cli_subprocess_end_to_end(self):
        result = subprocess.run([sys.executable, str(SCRIPT), "--source-dir", str(self.root), "--dump-sources"],
                                capture_output=True, text=True, timeout=5)
        self.assertIn(result.returncode, (0, 2))
        self.assertEqual(len(json.loads(result.stdout)["board"]), 5)
        self.assertFalse(self.cache.exists())


class SourceReaders(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def write(self, name, doc):
        path = self.root / name
        path.write_text(json.dumps(doc), encoding="utf-8")
        return path

    def test_pool_reader_latest_mtime_and_primary_event_only(self):
        old = self.root / "rollout-2026-11-18T02-15-00-old.jsonl"
        old.write_text('{"unrelated": {"used_percent": 99.9}}\n', encoding="utf-8")
        new = self.root / "rollout-2026-11-18T02-00-00-new.jsonl"
        entries = [
            {"type": "session_meta", "timestamp": "2026-11-18T07:00:00Z", "payload": {}},
            {"type": "event_msg", "timestamp": "2026-11-18T07:01:00Z",
             "payload": {"rate_limits": {"primary": {"used_percent": 70.0, "resets_at": stamp(20, 12, 12)},
                                         "secondary": {"used_percent": 90.0}}}},
        ]
        new.write_text("".join(json.dumps(item) + "\n" for item in entries) + '{"in_progress":', encoding="utf-8")
        os.utime(old, (1000, 1000))
        os.utime(new, (2000, 2000))
        result = board.newest_pool(self.root)
        self.assertEqual(result["path"], str(new))
        self.assertEqual(result["used_percent"], 70.0)
        self.assertEqual(result["sample_at"], stamp(18, 2, 1))

    def test_native_conveyor_uses_exact_split_field(self):
        self.write("alpha.json", {"package_id": "alpha", "state": "accepted",
                                  "driver": "external", "chief": "seven"})
        self.write("beta.json", {"package_id": "beta", "state": "built", "driver": "chief-stream"})
        self.write("gamma.json", {"package_id": "gamma", "state": "blocked", "chief": "seven"})
        rows = board.conveyor_records(self.root)
        self.assertEqual([row["driver"] for row in rows], ["external", "chief-stream", None])

    def test_native_conveyor_recognizes_feed_driver(self):
        for driver in ("chief-stream", "windmill", "external", "sweep", "five", "unknown"):
            self.write(f"{driver}.json", {"package_id": driver, "state": "queued", "driver": driver})
        self.write("missing.json", {"package_id": "missing", "state": "queued"})
        rows = board.conveyor_records(self.root)
        self.assertEqual({row["package_id"]: row["driver"] for row in rows}, {
            "chief-stream": "chief-stream", "windmill": "windmill", "external": "external",
            "sweep": "sweep", "five": "five", "unknown": None, "missing": None,
        })

    def test_profile_literal_read_checks_pin_and_avoids_import(self):
        manifest = self.write("receipts.json", {"schema": 1, "receipts": [{"expires_at": stamp(25, 1)}]})
        pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
        deploy = self.root / "conveyor.py"
        deploy.write_text(
            "raise RuntimeError('must never execute')\n"
            "CHIEF_INGEST_CODE = 'text'\n"
            'CHIEF_INGEST_CODE += r"""AGY_HOME = (\'pc\', \'seven-gemini\')"""\n'
            "CHIEF_GEN6_HOMES = (('pc', 'seven'),)\n"
            "CHIEF_ROLLOUT_PROFILE = {'homes': (chief_ingest.AGY_HOME,), 'generation': 7, "
            f"'policy': '{pin}'}}\n", encoding="utf-8")
        result = board.profile_manifest(deploy.read_bytes(), manifest)
        self.assertEqual((result["generation"], result["gen6_homes"], result["pin"]), (7, 0, pin))
        manifest.write_text("{}", encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "disagree"):
            board.profile_manifest(deploy.read_bytes(), manifest)

    def test_empty_profile_literal_preserves_verified_manifest(self):
        first, last = stamp(24, 21, 38), stamp(25, 0, 31)
        manifest = self.write("receipts.json", {"schema": 1, "receipts": [
            {"expires_at": last}, {"expires_at": first},
        ]})
        pin = hashlib.sha256(manifest.read_bytes()).hexdigest()
        original = manifest.read_bytes()
        for homes in ("()", "[]"):
            with self.subTest(homes=homes):
                code = ("CHIEF_GEN6_HOMES = (('pc', 'seven'),)\n"
                        f"CHIEF_ROLLOUT_PROFILE = {{'homes': {homes}, 'generation': 7, 'policy': '{pin}'}}\n")
                manifest.write_bytes(original)
                self.assertEqual(board.profile_manifest(code, manifest), {
                    "home": None, "generation": 7, "gen6_homes": 0, "pin": pin, "expiries": [first, last],
                })
                manifest.write_text("{}", encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "manifest bytes disagree with profile pin"):
                    board.profile_manifest(code, manifest)

    def test_legacy_watcher_ack_grouping(self):
        (self.root / "receipts").mkdir()
        self.write("receipts/one.json", {"status": "delivered"})
        self.write("receipts/two.json", {"status": "delivered"})
        log = self.root / "hook.jsonl"
        log.write_text(json.dumps({"outcome": "wake", "payload": {"batch_ids": ["one", "two"]}}) + "\n",
                       encoding="utf-8")
        counts = board.watcher_dispatch(self.root, log, {"pending": {}})
        self.assertEqual((counts["batches"], counts["acked"], counts["receipts"]), (1, 2, 2))

    def test_queue_reads_top_entry_and_ignores_history(self):
        path = self.root / "lane-queue.md"
        path.write_text("# Queue\n\n## New sweep\n### Pending judgment\n- `one` needs a verdict\n"
                        "  - evidence\n- `two` ready\n## Old sweep\nPending: 99\n", encoding="utf-8")
        parsed = board.queue_pending(path)
        self.assertEqual((parsed["count"], parsed["items"]), (2, ["one", "two"]))
        path.write_text("# Queue\n\n## New sweep\nNo recognizable summary\n## Old sweep\nPending: 99\n",
                        encoding="utf-8")
        with self.assertRaisesRegex(ValueError, "newest"):
            board.queue_pending(path)

    def test_job_reader_skips_refused_busy_launch(self):
        running = self.root / "20261118-010000-1"
        running.mkdir()
        refused = self.root / "20261118-010100-2"
        refused.mkdir()
        (refused / "status.txt").write_text("STATUS BUSY\n", encoding="utf-8")
        self.assertEqual(board.job_lane(self.root)["job"], running.name)
        (running / "status.txt").write_text("STATUS BLOCKED\n", encoding="utf-8")
        self.assertEqual(board.job_lane(self.root)["state"], "blocked")

    def test_dst_labels_and_weekly_fallback(self):
        self.assertEqual(board.clock_text(stamp(1, 13, month=7)), "Jul 01 13:00 EDT")
        reset = board.latest_reset(stamp(3, 13, month=7), None)
        self.assertEqual(board.clock_text(reset), "Jul 03 12:12 EDT")

    def test_route_fallback_timeout_and_existing_alias(self):
        with patch.object(board.subprocess, "run", side_effect=[
            subprocess.TimeoutExpired(["hnode"], 8),
            subprocess.CompletedProcess(["ssh"], 0, b'{"pool":{"value": 70}}', b""),
        ]) as run:
            result = board.route_probe("Handheld", {}, "# probe")
        self.assertEqual(result["route"], "ssh")
        first, second = run.call_args_list
        self.assertEqual(first.args[0][:4], ["hnode", "run", "handheld", "--"])
        self.assertIn("handheld-ts", second.args[0])
        self.assertEqual([first.kwargs["timeout"], second.kwargs["timeout"]], [8, 8])

    def test_route_reports_malformed_reply_after_fallback(self):
        with patch.object(board.subprocess, "run", side_effect=[
            subprocess.CompletedProcess(["hnode"], 0, b"invalid", b""),
            subprocess.CalledProcessError(255, ["ssh"]),
        ]):
            result = board.route_probe("PC", {}, "# probe")
        self.assertEqual(result["kind"], "SOURCE ERROR")
        self.assertEqual(len(result["attempts"]), 2)


if __name__ == "__main__":
    unittest.main()
