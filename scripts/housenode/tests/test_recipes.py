"""Exercise recipe files and replay without importing the live house stack."""
import copy
import importlib.util
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import recipes


def sample_recipe():
    return {
        "host": "example.test", "name": "Example account", "status": "draft",
        "created": "2026-11-09", "source": "checked journal steps",
        "steps": [
            {"id": "open", "action": {"verb": "open", "args": {
                "url": "https://example.test"}},
             "check": {"kind": "url_contains", "text": "example.test"}},
            {"id": "login", "action": {"login": True},
             "check": {"kind": "landed_signals", "signals": ["account"]}},
            {"id": "read", "action": {"verb": "read", "args": {}},
             "check": {"kind": "readback", "text": "account"}},
        ],
    }


class FakeRunner:
    def __init__(self, fail_at=None):
        self.calls = []
        self.fail_at = fail_at

    def do_action(self, step):
        self.calls.append(("action", step["id"]))
        return {"step": step["id"]}

    def do_check(self, step, result):
        self.calls.append(("check", step["id"], result))
        return step["id"] != self.fail_at


def expected_calls(*step_ids):
    calls = []
    for step_id in step_ids:
        calls.extend([("action", step_id),
                      ("check", step_id, {"step": step_id})])
    return calls


class RecipeTests(unittest.TestCase):
    def setUp(self):
        # Stay in this worktree even when the host's default temp dir is elsewhere.
        self.temp = tempfile.TemporaryDirectory(dir=Path(__file__).parent)
        self.addCleanup(self.temp.cleanup)
        self.path = Path(self.temp.name) / "recipes" / "example.test.yaml"
        self.recipe = sample_recipe()

    def test_paths_follow_house_home_override(self):
        home = Path(self.temp.name) / "house"
        spec = importlib.util.spec_from_file_location(
            "isolated_recipes", recipes.__file__)
        module = importlib.util.module_from_spec(spec)
        with patch.dict(os.environ, {"HOUSE_HOME": str(home)}):
            spec.loader.exec_module(module)
        self.assertEqual(module.HOUSE_HOME, home)
        self.assertEqual(module.RECIPES_DIR, home / "book" / "recipes")

    def test_valid_recipe_loads_with_defaults(self):
        recipes.save_recipe(self.recipe, self.path)
        loaded = recipes.load_recipe(self.path)
        self.assertEqual(recipes.validate_recipe(loaded), [])
        self.assertEqual(loaded["host"], "example.test")
        self.assertEqual(loaded["patches"], [])
        self.assertTrue(all(step["commit"] is False for step in loaded["steps"]))

    def test_invalid_recipe_lists_all_problems(self):
        del self.recipe["steps"][0]["check"]
        self.recipe["steps"][1]["id"] = "open"
        self.recipe["steps"][1]["commit"] = True
        del self.recipe["steps"][1]["check"]
        self.recipe["steps"][2]["check"]["kind"] = "unknown"
        problems = ("missing check", "duplicate step id",
                    "commit step requires check", "unknown check kind")
        errors = recipes.validate_recipe(self.recipe)
        recipes.save_recipe(self.recipe, self.path)
        with self.assertRaises(ValueError) as caught:
            recipes.load_recipe(self.path)
        for problem in problems:
            with self.subTest(problem=problem):
                self.assertIn(problem, "\n".join(errors))
                self.assertIn(problem, str(caught.exception))

    def test_validation_rejects_bad_shapes_and_actions(self):
        cases = [
            (None, "mapping"),
            ({}, "host"),
            (dict(self.recipe, name=""), "name"),
            (dict(self.recipe, status="unknown"), "status"),
            (dict(self.recipe, steps=[]), "non-empty list"),
            (dict(self.recipe, steps=[None]), "mapping"),
        ]
        for action in ({}, {"verb": "open", "login": True}, {"login": False}):
            recipe = copy.deepcopy(self.recipe)
            recipe["steps"][0]["action"] = action
            cases.append((recipe, "action"))
        for recipe, problem in cases:
            with self.subTest(recipe=recipe):
                self.assertIn(problem, "\n".join(recipes.validate_recipe(recipe)))

    def test_all_known_check_kinds_are_accepted(self):
        for kind in recipes.CHECK_KINDS:
            with self.subTest(kind=kind):
                self.recipe["steps"][0]["check"]["kind"] = kind
                self.assertEqual(recipes.validate_recipe(self.recipe), [])

    def test_all_pass_promotes_and_writes_back(self):
        recipes.save_recipe(self.recipe, self.path)
        recipe = recipes.load_recipe(self.path)
        runner = FakeRunner()
        report = recipes.replay(recipe, runner, path=self.path)
        self.assertEqual(report, {
            "host": "example.test", "ok": True,
            "completed_steps": ["open", "login", "read"],
            "stopped_at": None, "agent_needed": None, "reason": None,
            "promoted": True,
        })
        self.assertEqual(runner.calls, expected_calls("open", "login", "read"))
        self.assertEqual(recipe["status"], "kept")
        self.assertEqual(recipes.load_recipe(self.path)["status"], "kept")

    def test_all_pass_without_path_promotes_without_writing(self):
        with patch.object(recipes, "save_recipe") as save:
            report = recipes.replay(self.recipe, FakeRunner())
        self.assertTrue(report["promoted"])
        self.assertEqual(self.recipe["status"], "kept")
        save.assert_not_called()

    def test_kept_recipe_is_not_promoted_or_written_again(self):
        self.recipe["status"] = "kept"
        with patch.object(recipes, "save_recipe") as save:
            report = recipes.replay(self.recipe, FakeRunner(), path=self.path)
        self.assertTrue(report["ok"])
        self.assertFalse(report["promoted"])
        save.assert_not_called()

    def test_failed_check_stops_at_second_step(self):
        recipes.save_recipe(self.recipe, self.path)
        before = self.path.read_bytes()
        runner = FakeRunner(fail_at="login")
        report = recipes.replay(self.recipe, runner, path=self.path)
        self.assertFalse(report["ok"])
        self.assertEqual(report["completed_steps"], ["open"])
        self.assertEqual(report["stopped_at"], "login")
        self.assertEqual(report["agent_needed"], "login")
        self.assertEqual(report["reason"], "check failed")
        self.assertEqual(runner.calls, expected_calls("open", "login"))
        self.assertFalse(report["promoted"])
        self.assertEqual(self.recipe["status"], "draft")
        self.assertEqual(self.path.read_bytes(), before)

    def test_commit_gate_never_calls_action_or_check(self):
        # Exercise the gate at every position, including before any action.
        for index in range(3):
            with self.subTest(index=index):
                recipe = copy.deepcopy(self.recipe)
                recipe["steps"][index]["commit"] = True
                recipes.save_recipe(recipe, self.path)
                before = self.path.read_bytes()
                runner = FakeRunner()
                report = recipes.replay(recipe, runner, path=self.path)
                preceding = [s["id"] for s in recipe["steps"][:index]]
                self.assertFalse(report["ok"])
                self.assertEqual(report["completed_steps"], preceding)
                self.assertEqual(report["stopped_at"], recipe["steps"][index]["id"])
                self.assertEqual(report["agent_needed"], report["stopped_at"])
                self.assertEqual(report["reason"], "commit gate: ticket required")
                self.assertEqual(runner.calls, expected_calls(*preceding))
                self.assertFalse(report["promoted"])
                self.assertEqual(recipe["status"], "draft")
                self.assertEqual(self.path.read_bytes(), before)

    def test_patch_records_repair_and_round_trips(self):
        record = {"at": "2026-11-09T20:00:00Z", "step": "login",
                  "note": "Use two independent signed-in signals"}
        check = {"kind": "two_signal_state", "signals": ["account", "logout"]}
        updated = recipes.apply_patch(
            self.recipe, "login", {"check": check}, record["note"], record["at"])
        self.assertIs(updated, self.recipe)
        self.assertEqual(updated["steps"][1]["check"], check)
        self.assertEqual(updated["steps"][1]["action"], {"login": True})
        self.assertEqual(updated["patches"], [record])
        recipes.apply_patch(updated, "read", {"commit": True},
                            "Require a ticket", "2026-11-09T20:01:00Z")
        self.assertEqual(updated["patches"][0], record)
        self.assertEqual(updated["patches"][1], {
            "at": "2026-11-09T20:01:00Z", "step": "read",
            "note": "Require a ticket"})
        recipes.save_recipe(updated, self.path)
        loaded = recipes.load_recipe(self.path)
        self.assertEqual(loaded["steps"][1], dict(updated["steps"][1], commit=False))
        self.assertEqual(loaded["patches"], updated["patches"])

    def test_unknown_patch_step_raises_without_changing_recipe(self):
        before = copy.deepcopy(self.recipe)
        with self.assertRaises(KeyError):
            recipes.apply_patch(self.recipe, "absent", {"commit": True},
                                "No such step", "2026-11-09")
        self.assertEqual(self.recipe, before)

    def test_malformed_yaml_is_rejected(self):
        self.path.parent.mkdir()
        self.path.write_text("steps: [")
        with self.assertRaisesRegex(ValueError, "invalid YAML"):
            recipes.load_recipe(self.path)

    def test_invalid_recipe_never_reaches_runner(self):
        del self.recipe["steps"][0]["check"]
        runner = FakeRunner()
        with self.assertRaises(ValueError):
            recipes.replay(self.recipe, runner)
        self.assertEqual(runner.calls, [])


if __name__ == "__main__":
    unittest.main()
