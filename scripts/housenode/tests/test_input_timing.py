import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import hnode
import housenode


class InputTimingTests(unittest.TestCase):
    def test_fast_click_and_chord_keep_event_order(self):
        click = {"do": "click", "button": "right"}
        self.assertEqual(housenode.input_command(click), ["ydotool", "click", "0xC1"])
        self.assertEqual(housenode.input_command(click, True), ["ydotool", "click", "-D", "4", "0xC1"])
        events = ["42:1", "36:1", "36:0", "42:0"]
        action = {"do": "key", "keys": events}
        self.assertEqual(housenode.input_command(action), ["ydotool", "key", *events])
        self.assertEqual(housenode.input_command(action, True), ["ydotool", "key", "-d", "4", *events])

    def test_fast_leaves_literal_text_and_motion_alone(self):
        for action in ({"do": "type", "literal": True, "text": "hello"},
                       {"do": "move", "x": 53, "y": 26}, {"do": "move_rel", "dx": 4, "dy": 6}):
            with self.subTest(action=action):
                self.assertEqual(housenode.input_command(action, True), housenode.input_command(action))

    def test_invalid_timing_rejected_before_click(self):
        with patch.object(housenode.subprocess, "run") as run:
            with self.assertRaisesRegex(ValueError, "fast must be true or false"):
                housenode.run_input({"fast": "false", "actions": [{"do": "click"}]})
            run.assert_not_called()

    def test_cli_only_opts_in_on_request_and_never_replays_input(self):
        actions = [{"do": "click"}]
        for flags in ([], ["--fast"]):
            with self.subTest(flags=flags), patch.object(sys, "argv", [
                "hnode", "input", "pc", json.dumps(actions), *flags
            ]), patch.object(hnode, "CONFIG", {}), patch.object(hnode, "load_config", return_value={}), \
                    patch.object(hnode, "request", side_effect=SystemExit(1)) as request:
                with self.assertRaises(SystemExit):
                    hnode.main()
                spec = {"actions": actions}
                if flags:
                    spec["fast"] = True
                request.assert_called_once_with("pc", "POST", "/input", spec, timeout=70, retries=0)
