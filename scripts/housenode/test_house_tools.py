"""Offline tests: no login, search, SSH, or ADB command is executed."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

import house_tools as ht


HERE = Path(__file__).resolve().parent
REQUESTS = {
    "house_doctor": {},
    "site_login": {"url": "https://example.com", "account": "James",
                   "submit": True, "map_only": False, "keep_tab": True},
    "site_note": {"host": "example.com", "text": "A note; $(never execute)"},
    "close_tabs": {},
    "card_get": {"kind": "site", "name": "example.com"},
    "apps_open": {},
    "shield_search": {"kind": "series", "id": "tt123:1:2", "no_pick": True},
    "shield_fire": {},
    "shield_playlist": {"total": "3"},
    "shield_verify": {},
}


class ValidationTests(unittest.TestCase):
    def setUp(self):
        self.spec = ht.ToolSpec("test", "house", "Test types", [
            ht.ArgSpec("text", str, True), ht.ArgSpec("count", int),
            ht.ArgSpec("ratio", float), ht.ArgSpec("flag", bool),
            ht.ArgSpec("choice", str, enum=["a", "b"], default="a"),
        ], True, False, lambda args, ctx: {})

    def test_coercion_and_default(self):
        self.assertEqual(ht.validate_args(self.spec, {
            "text": "hello", "count": "12", "ratio": "1.25", "flag": "false",
        }), {"text": "hello", "count": 12, "ratio": 1.25,
             "flag": False, "choice": "a"})
        self.assertIs(ht.validate_args(self.spec, {
            "text": "x", "flag": "true"})["flag"], True)

    def test_invalid_requests(self):
        cases = [({}, "Missing required"), ({"text": "x", "extra": 1}, "Unknown"),
                 ({"text": 3}, "must be str"),
                 ({"text": "x", "choice": "c"}, "one of"),
                 ([], "JSON object")]
        for raw, message in cases:
            with self.subTest(raw=raw), self.assertRaisesRegex(ht.ToolError, message):
                ht.validate_args(self.spec, raw)

    def test_wrong_types_are_not_silently_converted(self):
        for key, values in {
            "text": [None, True, 1, []],
            "count": [True, 1.5, 1.0, "1.5", "false", None, []],
            "ratio": [True, "nan", "inf", float("inf"), None, {}],
            "flag": [1, 0, "yes", "no", "", None, []],
        }.items():
            for value in values:
                with self.subTest(key=key, value=value), self.assertRaises(ht.ToolError):
                    ht.validate_args(self.spec, {"text": "x", key: value})


class DispatchTests(unittest.TestCase):
    def test_every_dry_run_has_no_process_or_card_read(self):
        self.assertEqual(set(REQUESTS), set(ht.REGISTRY))
        with patch.object(ht.subprocess, "run", side_effect=AssertionError("process")), \
                patch.object(Path, "read_text", side_effect=AssertionError("card read")):
            for name, args in REQUESTS.items():
                with self.subTest(name=name):
                    verdict = ht.dispatch(name, args, dry_run=True)
                    self.assertTrue(verdict["ok"], verdict)
                    self.assertTrue(verdict["dry_run"])
                    self.assertTrue(verdict["result"]["would_run"])
                    json.dumps(verdict)

    def test_exact_command_plans(self):
        def argv(name):
            return ht.dispatch(name, REQUESTS[name], True)["result"]["would_run"][0]
        house = [sys.executable, str(HERE / "house.py")]
        self.assertEqual(argv("house_doctor"), house + ["doctor", "--json"])
        self.assertEqual(argv("site_login"), house + [
            "login", "--url", "https://example.com", "--account", "James",
            "--submit", "--keep-tab"])
        self.assertEqual(argv("site_note"), house + [
            "note", "--", "example.com", REQUESTS["site_note"]["text"]])
        self.assertEqual(argv("close_tabs"), house + ["closetabs"])
        self.assertEqual(argv("apps_open"), [
            sys.executable, str(Path.home() / "bin/open-trio.py")])
        self.assertEqual(argv("shield_search"), [
            sys.executable, str(Path.home() / "shield/multi_search.py"),
            "series", "tt123:1:2", "--no-pick"])
        self.assertEqual(argv("shield_fire"), [
            "ssh", ht.THINKCENTRE, "/srv/shield-cue/fire_first.sh jp"])
        self.assertEqual(argv("shield_verify"), [
            "ssh", ht.THINKCENTRE, "timeout 20 /home/server/platform-tools/adb "
            "-s 192.168.1.10:5555 shell dumpsys media_session"])

    def test_playlist_procedure(self):
        steps = ht.dispatch("shield_playlist", {"total": 4}, True)["result"]["would_run"]
        self.assertEqual(steps[0]["path"], "/srv/shield-cue/mix.m3u")
        self.assertEqual([step[-1] for step in steps[1:]], [
            "printf 'TOTAL=4\\n' > /srv/shield-cue/run.conf",
            "printf '1\\n' > /srv/shield-cue/state",
            "/srv/shield-cue/fire_first.sh jp", "sudo -n systemctl start shield-cue"])

    def test_live_playback_always_refuses(self):
        with patch.object(ht.subprocess, "run", side_effect=AssertionError("process")), \
                patch.object(Path, "write_text", side_effect=AssertionError("write")):
            for name in ("shield_fire", "shield_playlist"):
                for confirm in (None, "fire", "FIRE"):
                    for live in ("", "0", "1"):
                        args = dict(REQUESTS[name])
                        if confirm is not None:
                            args["confirm"] = confirm
                        with self.subTest(name=name, confirm=confirm, live=live), \
                                patch.dict(os.environ, {"HOUSE_LIVE": live}):
                            result = ht.dispatch(name, args)
                            self.assertFalse(result["ok"])
                            self.assertTrue(result["refused"])
                            self.assertIn("disabled" if confirm == "FIRE" and live == "1"
                                          else "requires", result["reason"])
            # Even invoking the handlers directly cannot enable playback.
            for name in ("shield_fire", "shield_playlist"):
                args = ht.validate_args(ht.REGISTRY[name], REQUESTS[name])
                self.assertTrue(ht.REGISTRY[name].handler(args, {"dry_run": False})["refused"])

    def test_unknown_tool_and_invalid_args(self):
        with self.assertRaisesRegex(ht.ToolError, "Unknown tool"):
            ht.dispatch("missing", {})
        verdict = ht.dispatch("site_login", {})
        self.assertFalse(verdict["ok"])
        self.assertIn("url", verdict["error"])

    def test_execution_results_with_mocked_processes(self):
        # Verify wrapper error propagation without running an actual house action.
        for returncode, stdout, expected in [(0, '{"ok": true}', True),
                                            (2, '{"ok": false}', False),
                                            (0, '{"ok": false}', False)]:
            proc = subprocess.CompletedProcess([], returncode, stdout, "")
            with patch.object(ht.subprocess, "run", return_value=proc) as run:
                verdict = ht.dispatch("house_doctor", {})
                self.assertEqual(verdict["ok"], expected)
                run.assert_called_once_with(
                    [sys.executable, str(HERE / "house.py"), "doctor", "--json"],
                    capture_output=True, text=True, check=False)
        with patch.object(ht.subprocess, "run", side_effect=FileNotFoundError("missing")):
            self.assertIn("missing", ht.dispatch("apps_open", {})["error"])


class CardTests(unittest.TestCase):
    def test_cards_and_errors(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            root = Path(folder)
            for kind, directory in ht.CARD_DIRS.items():
                (root / directory).mkdir()
                path = root / directory / "example.yaml"
                path.write_text("name: Example\nreviewed: 2026-11-09\n")
                expected = {"name": "Example", "reviewed": "2026-11-09"}
                self.assertEqual(ht.load_card(kind, "example", root), expected)
                with patch.object(ht, "BOOK_DIR", root):
                    self.assertEqual(ht.dispatch("card_get", {
                        "kind": kind, "name": "example"})["result"]["card"], expected)
            for kind, name in [("bad", "example"), ("site", "../example"),
                               ("site", "/example"), ("site", "missing")]:
                with self.subTest(kind=kind, name=name), self.assertRaises(ht.ToolError):
                    ht.load_card(kind, name, root)
            path = root / "sites/bad.yaml"
            for content in ("[", "- list", "", "!!python/object:danger {}"):
                path.write_text(content)
                with self.assertRaises(ht.ToolError):
                    ht.load_card("site", "bad", root)
            (root / "sites/link.yaml").symlink_to(root / "shield/example.yaml")
            with self.assertRaises(ht.ToolError):
                ht.load_card("site", "link", root)


class CLITests(unittest.TestCase):
    def call_cli(self, *args, env=None):
        proc = subprocess.run([sys.executable, str(HERE / "house.py"), *args],
                              capture_output=True, text=True, env=env)
        self.assertEqual(len(proc.stdout.splitlines()), 1, proc)
        return proc.returncode, json.loads(proc.stdout)

    def test_listing(self):
        code, listing = self.call_cli("tools", "--json")
        self.assertEqual(code, 0)
        self.assertEqual({tool["name"] for tool in listing}, set(ht.REGISTRY))

    def test_calls_are_one_json_line_and_set_exit_status(self):
        for args, expected in [
            (["call", "site_login", "--args", '{"url":"https://example.com"}',
              "--dry-run", "--json"], 0),
            (["call", "missing", "--args", "{}"], 1),
            (["call", "site_login", "--args", "{"], 1),
            (["call", "site_login", "--args", "[]"], 1),
            (["call", "shield_fire", "--args", "{}"], 1),
        ]:
            code, verdict = self.call_cli(*args)
            self.assertEqual(code, expected, verdict)
            self.assertEqual(verdict["ok"], expected == 0)

    def test_house_home_override(self):
        with tempfile.TemporaryDirectory(dir=HERE) as folder:
            site_dir = Path(folder) / "book/sites"
            site_dir.mkdir(parents=True)
            (site_dir / "example.yaml").write_text("name: Override\n")
            code, verdict = self.call_cli("call", "card_get", "--args",
                                          '{"kind":"site","name":"example"}',
                                          env={**os.environ, "HOUSE_HOME": folder})
            self.assertEqual(code, 0, verdict)
            self.assertEqual(verdict["result"]["card"], {"name": "Override"})


if __name__ == "__main__":
    unittest.main()
