"""Fixture checks for the house state directory and the unchanged capture guard."""
import contextlib
import importlib.util
import io
import json
import os
from pathlib import Path
import shutil
import socket
import stat
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import uuid

from PIL import Image

SOURCE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SOURCE))
import hnode
import housenode
import install


def load_file(path, name):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


class StateDirTests(unittest.TestCase):
    def assert_private_at_entry(self, action):
        for existing_mode in (None, 0o755, 0o700):
            with self.subTest(existing_mode=existing_mode), tempfile.TemporaryDirectory() as tmp:
                state = Path(tmp) / "share" / "housenode"
                if existing_mode is not None:
                    state.mkdir(parents=True)
                    state.chmod(existing_mode)
                with patch.dict(os.environ, {"HOUSENODE_HOME": str(state)}), patch.multiple(
                    housenode, HOME_DIR=state, JOBS_DIR=state / "jobs",
                    QUARANTINE_DIR=state / "quarantine",
                ):
                    action(state)
                    self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)

    def test_node_service_startup(self):
        def startup(state):
            with patch.object(housenode, "load_tokens", return_value={}), patch.object(
                housenode, "DualStackServer"
            ) as server, contextlib.redirect_stderr(io.StringIO()):
                self.assertEqual(housenode.main(), 0)
            server.return_value.serve_forever.assert_called_once()
            self.assertTrue((state / "jobs").is_dir())
            self.assertTrue((state / "quarantine").is_dir())

        self.assert_private_at_entry(startup)

    def test_node_job_start(self):
        def start(state):
            with patch.object(housenode.subprocess, "Popen") as spawn, patch.object(
                housenode.threading, "Thread"
            ), contextlib.ExitStack() as files:
                def fake_spawn(*args, stdout, stderr, **kwargs):
                    files.enter_context(stdout)
                    files.enter_context(stderr)
                    return SimpleNamespace(pid=123)

                spawn.side_effect = fake_spawn
                job = housenode.start_job({"argv": ["fixture-only"]})
            self.assertTrue((state / "jobs" / job["id"] / "status.json").is_file())

        self.assert_private_at_entry(start)

    def test_node_write_destination(self):
        def write(state):
            dest = state / "data" / "write.txt"
            housenode.write_chunk({"path": str(dest), "content_b64": "eA=="})
            self.assertEqual(dest.read_bytes(), b"x")

        self.assert_private_at_entry(write)

    def test_node_peer_destination(self):
        def fetch(state):
            dest = state / "data" / "peer.txt"
            response = io.BytesIO(b"peer")
            response.headers = {"X-Eof": "1"}
            with patch.object(housenode, "node_token", return_value=""), patch.object(
                housenode.urllib.request, "urlopen", return_value=response
            ):
                housenode.fetch_from_peer({"source_base": "http://localhost",
                                           "path": "fixture", "dest": str(dest)})
            self.assertEqual(dest.read_bytes(), b"peer")

        self.assert_private_at_entry(fetch)

    def test_abs_pointer_binds_private_socket(self):
        def bind(state):
            module = load_file(SOURCE / "abs_pointerd.py", "fixture_abs_pointerd")
            test = self

            class FixtureSocket(socket.socket):
                def accept(self):
                    info = (state / "abs.sock").stat()
                    test.assertTrue(stat.S_ISSOCK(info.st_mode))
                    test.assertEqual(stat.S_IMODE(info.st_mode), 0o600)
                    raise KeyboardInterrupt

            with patch.object(module, "AbsPointer"), patch.object(
                module.signal, "signal"
            ), patch.object(module.socket, "socket", FixtureSocket):
                with self.assertRaises(KeyboardInterrupt):
                    module.main()

        self.assert_private_at_entry(bind)

    def test_drive_initialization_and_pointer_save(self):
        def use_pointer(state):
            module = load_file(SOURCE / "drive.py", "fixture_drive")
            driver = module.Drive()
            self.assertEqual(stat.S_IMODE(state.stat().st_mode), 0o700)
            driver.save_pointer()
            self.assertEqual(json.loads((state / "pointer.json").read_text())["abs_off"],
                             driver.abs_off)

        self.assert_private_at_entry(use_pointer)

    def test_drive_pointer_save_recreates_state(self):
        def save(state):
            # A running job may reach the save after its state directory is removed
            # or widened. Construct it against a separate fixture first.
            with tempfile.TemporaryDirectory() as initial:
                with patch.dict(os.environ, {"HOUSENODE_HOME": initial}):
                    module = load_file(SOURCE / "drive.py", "fixture_drive")
                    driver = module.Drive()
                with patch.multiple(module, STATE=state, POINTER_FILE=state / "pointer.json"):
                    driver.save_pointer()
            self.assertTrue((state / "pointer.json").is_file())

        self.assert_private_at_entry(save)

    def test_drive_frame_fallback(self):
        def capture(state):
            module = load_file(SOURCE / "drive.py", "fixture_drive")

            def spectacle(argv, **kwargs):
                Image.new("L", (8, 4)).save(argv[-1])

            with patch.object(module.subprocess, "run", side_effect=spectacle) as run:
                self.assertEqual(module.load_frame().size, (8, 4))
                self.assertEqual(module.load_frame().size, (8, 4))
                self.assertEqual(run.call_count, 2)

        self.assert_private_at_entry(capture)

    def test_liveview_service_writes_metadata(self):
        def start(state):
            from gi.repository import Gio

            with patch.object(Gio, "bus_get_sync") as bus:
                bus.return_value.get_unique_name.return_value = ":1.0"
                module = load_file(SOURCE / "liveview.py", "fixture_liveview")

            def run_timer(seconds, callback):
                self.assertTrue(callback())

            with patch.object(module.Capture, "start"), patch.object(
                module.loop, "run"
            ), patch.object(module.GLib, "timeout_add_seconds", side_effect=run_timer):
                module.main()
            meta = json.loads((state / "liveview.json").read_text())
            self.assertEqual(meta["frames"], 0)
            self.assertEqual(meta["state"], "stopped")

        self.assert_private_at_entry(start)

    def test_node_install_provisions_without_service_restart(self):
        def install_node(state):
            root = state.parent.parent
            lib = root / "lib"
            with patch.multiple(install, LIB=lib, BIN=root / "bin",
                                UNIT_DIR=root / "units", problems=[]), patch.object(
                sys, "argv", ["install.py", "--role", "node", "--no-restart"]
            ), patch.object(install, "check_credentials"), patch.object(
                install, "token_shape", return_value="agents"
            ), patch.object(install, "systemctl"), patch.object(
                install, "node_health", return_value={"version": housenode.VERSION}
            ), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(install.main(), 0)
            self.assertTrue((lib / "housenode.py").is_file())

        self.assert_private_at_entry(install_node)

    def test_keep_private_refuses_a_state_symlink(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp) / "target"
            target.mkdir()
            target.chmod(0o755)
            state = Path(tmp) / "state"
            state.symlink_to(target, target_is_directory=True)
            with self.assertRaises(OSError):
                housenode.ensure_state_dir(state)
            self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)


class StateDirOutputTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.root / "share" / "housenode"
        self.addCleanup(os.umask, os.umask(0o022))
        self.enterContext(patch.dict(os.environ, {"HOUSENODE_HOME": str(self.state)}))

    def quarantine_source(self):
        source = self.root / "source"
        source.mkdir()
        (source / "fixture.txt").write_bytes(b"quarantine fixture")
        self.enterContext(patch.multiple(
            housenode, HOME_DIR=self.state, QUARANTINE_DIR=self.state / "quarantine",
        ))
        return source

    def assert_quarantine(self):
        source = self.quarantine_source()
        target = Path(housenode.quarantine({"path": str(source)})["quarantined"])
        self.assertEqual(target.parent, self.state / "quarantine")
        self.assertEqual((target / "fixture.txt").read_bytes(), b"quarantine fixture")
        self.assertFalse(source.exists())
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)

    def make_wide_state(self):
        self.state.mkdir(mode=0o755, parents=True)

    def make_symlinked_state(self):
        target = self.root / "target"
        target.mkdir(mode=0o755)
        self.state.parent.mkdir()
        self.state.symlink_to(target, target_is_directory=True)
        return target

    def assert_symlink_untouched(self, target):
        self.assertTrue(self.state.is_symlink())
        self.assertEqual(stat.S_IMODE(target.stat().st_mode), 0o755)
        self.assertEqual(list(target.iterdir()), [])

    def test_quarantine_creates_private_root(self):
        self.assert_quarantine()

    def test_quarantine_tightens_wide_root(self):
        self.make_wide_state()
        self.assert_quarantine()

    def test_quarantine_refuses_symlinked_root(self):
        target = self.make_symlinked_state()
        source = self.quarantine_source()
        with self.assertRaises(OSError):
            housenode.quarantine({"path": str(source)})
        self.assertEqual((source / "fixture.txt").read_bytes(), b"quarantine fixture")
        self.assert_symlink_untouched(target)

    def run_hnode(self, command, output):
        node = self.root / "node"
        node.mkdir(mode=0o700)
        remote = node / "fixture.jpg"
        payload = b"loopback fixture bytes"
        remote.write_bytes(payload)
        meta = node / "liveview.json"
        meta.write_text(json.dumps({"state": "live", "ts": time.time()}))
        token = uuid.uuid4().hex
        server = self.enterContext(housenode.ThreadingHTTPServer(
            ("127.0.0.1", 0), housenode.Handler,
        ))
        self.enterContext(patch.multiple(
            housenode, TOKENS={token: "fixture"}, LIVE_FRAME_FILE=remote,
            LIVE_META_FILE=meta, AUDIT_LOG=node / "audit.log",
        ))
        config = {"nodes": {"fixture": f"http://127.0.0.1:{server.server_port}"},
                  "token": token}
        argv = ["hnode", command, "fixture"]
        if command == "get":
            argv.append(str(remote))
        argv.append(str(output))

        thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()
        try:
            with patch.object(hnode, "load_config", return_value=config), patch.object(
                hnode, "CONFIG", {}
            ), patch.object(sys, "argv", argv), contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(hnode.main(), 0)
        finally:
            server.shutdown()
            thread.join()
        self.assertEqual(output.resolve().read_bytes(), payload)

    def assert_private_output(self, command, output):
        self.run_hnode(command, output)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o700)

    def assert_private_symlink_output(self, command, *, chain=False):
        self.make_wide_state()
        target = self.state / "output.jpg"
        alias = self.root / "output-alias.jpg"
        if chain:
            intermediate = self.root / "intermediate.jpg"
            intermediate.symlink_to(target)
            alias.symlink_to(intermediate)
        else:
            alias.symlink_to(target)
        self.assert_private_output(command, alias)

    def assert_outside_output(self, command):
        self.make_wide_state()
        sibling = self.state.with_name("housenode-other")
        sibling.mkdir(mode=0o751)
        output = sibling / "nested" / "output.jpg"
        self.run_hnode(command, output)
        self.assertEqual(stat.S_IMODE(output.parent.stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(sibling.stat().st_mode), 0o751)
        self.assertEqual(stat.S_IMODE(self.state.stat().st_mode), 0o755)

    def assert_refuses_symlinked_output(self, command):
        target = self.make_symlinked_state()
        with self.assertRaises(OSError):
            self.run_hnode(command, self.state / "nested" / "output.jpg")
        self.assert_symlink_untouched(target)

    def assert_traversal_out(self, command):
        external = self.state.with_name("external")
        external.mkdir(mode=0o751, parents=True)
        self.assertFalse(self.state.exists())
        self.run_hnode(command, self.state / ".." / "external" / "nested" / "result")
        self.assertEqual(stat.S_IMODE((external / "nested").stat().st_mode), 0o755)
        self.assertEqual(stat.S_IMODE(external.stat().st_mode), 0o751)
        self.assertFalse(self.state.exists())

    def assert_refuses_state_root_destination(self, command):
        output = self.state / ".." / "housenode"
        with self.assertRaisesRegex(SystemExit, "refusing to write to the house state root"):
            self.run_hnode(command, output)

    def test_get_refuses_state_root_destination_when_absent(self):
        self.assert_refuses_state_root_destination("get")
        self.assertFalse(self.state.exists())
        self.assertFalse(self.state.parent.exists())

    def test_view_refuses_state_root_destination_when_absent(self):
        self.assert_refuses_state_root_destination("view")
        self.assertFalse(self.state.exists())
        self.assertFalse(self.state.parent.exists())

    def test_get_refuses_state_root_destination_when_present(self):
        self.state.mkdir(mode=0o700, parents=True)
        sentinel = self.state / "sentinel"
        sentinel.write_bytes(b"keep this")
        before = self.state.stat()
        self.assert_refuses_state_root_destination("get")
        self.assertTrue(self.state.is_dir())
        after = self.state.stat()
        self.assertEqual(stat.S_IMODE(after.st_mode), 0o700)
        self.assertEqual(after.st_ino, before.st_ino)
        self.assertEqual(list(self.state.iterdir()), [sentinel])
        self.assertEqual(sentinel.read_bytes(), b"keep this")

    def test_get_creates_private_root(self):
        self.assert_private_output("get", self.state / "nested" / "output.jpg")

    def test_get_tightens_wide_root(self):
        self.make_wide_state()
        self.assert_private_output("get", self.state / "output.jpg")

    def test_get_tightens_wide_root_through_output_symlink(self):
        self.assert_private_symlink_output("get")

    def test_get_tightens_wide_root_through_output_symlink_chain(self):
        self.assert_private_symlink_output("get", chain=True)

    def test_get_preserves_outside_modes(self):
        self.assert_outside_output("get")

    def test_get_refuses_symlinked_root(self):
        self.assert_refuses_symlinked_output("get")

    def test_get_traverses_out_without_creating_state_root(self):
        self.assert_traversal_out("get")

    def test_view_creates_private_root(self):
        self.assert_private_output("view", self.state / "output.jpg")

    def test_view_tightens_wide_root(self):
        self.make_wide_state()
        self.assert_private_output("view", self.state / "nested" / "output.jpg")

    def test_view_tightens_wide_root_through_output_symlink(self):
        self.assert_private_symlink_output("view")

    def test_view_tightens_wide_root_through_output_symlink_chain(self):
        self.assert_private_symlink_output("view", chain=True)

    def test_view_preserves_outside_modes(self):
        self.assert_outside_output("view")

    def test_view_refuses_symlinked_root(self):
        self.assert_refuses_symlinked_output("view")

    def test_view_traverses_out_without_creating_state_root(self):
        self.assert_traversal_out("view")


@unittest.skipUnless(os.environ.get("HOUSENODE_CAPTURE_TEST_INPUTS"),
                     "set HOUSENODE_CAPTURE_TEST_INPUTS to the capture acceptance package")
class CaptureGuardTests(unittest.TestCase):
    def setUp(self):
        package = Path(os.environ["HOUSENODE_CAPTURE_TEST_INPUTS"]).resolve()
        self.runner = load_file(package / "inputs/proof_runner.py", "fixture_proof_runner")
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.state = self.home / ".local/share/housenode"
        self.state.mkdir(parents=True)
        installed = self.home / ".local/lib/housenode/capture_hold.py"
        installed.parent.mkdir(parents=True)
        shutil.copyfile(package / "EVIDENCE-capture_hold.py", installed)
        installed.chmod(0o644)
        self.row = self.home / "evidence/row"
        self.row.parent.mkdir(mode=0o700)
        self.row.mkdir(mode=0o700)
        self.config = self.row.parent / "reviewed.py"
        self.config.touch(mode=0o600)
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.home),
                                                  "HOUSENODE_HOME": str(self.state)}))
        self.png = self.row / self.runner.SCREENSHOT_NAME

    def capture(self, mode, hold_on):
        self.state.chmod(mode)
        record = self.state / "capture-hold.json"
        record.write_text(json.dumps({"on": hold_on, "since": 1, "owner": "fixture", "pid": 1}))
        record.chmod(0o600)
        self.runner._capture_for_reviewed_config(self.config, self.row)

    def test_wide_state_refuses_before_spectacle(self):
        with patch.object(self.runner.subprocess, "run") as run:
            with self.assertRaisesRegex(PermissionError, "^capture exclusion unavailable$"):
                self.capture(0o755, False)
        run.assert_not_called()
        self.assertFalse(self.png.exists())

    def test_private_state_with_hold_active_refuses_before_spectacle(self):
        with patch.object(self.runner.subprocess, "run") as run:
            with self.assertRaisesRegex(PermissionError, "^capture excluded$"):
                self.capture(0o700, True)
        run.assert_not_called()
        self.assertFalse(self.png.exists())

    def test_private_state_with_hold_off_publishes_private_png(self):
        def spectacle(argv, **kwargs):
            self.assertEqual(argv[:5], ["spectacle", "-b", "-n", "-p", "-o"])
            Image.new("RGB", (64, 32)).save(argv[5])

        with patch.object(self.runner.subprocess, "run", side_effect=spectacle) as run:
            self.capture(0o700, False)
        run.assert_called_once()
        self.assertEqual(stat.S_IMODE(self.png.stat().st_mode), 0o600)
        self.assertGreater(self.png.stat().st_size, 8)
        with Image.open(self.png) as image:
            image.load()
            self.assertEqual(image.size, (64, 32))


if __name__ == "__main__":
    unittest.main()


class GetFailureTests(unittest.TestCase):
    """A get that fails partway must leave the existing file untouched."""

    def run_get(self, tmp, request_raw):
        dest = Path(tmp) / "downloads" / "frame.jpg"
        dest.parent.mkdir(parents=True)
        dest.write_bytes(b"previous good copy")
        args = SimpleNamespace(node="fixture", remote="/frame.jpg", local=str(dest))
        env = dict(os.environ, HOUSENODE_HOME=str(Path(tmp) / "state"))
        with patch.dict(os.environ, env), patch.object(
            hnode, "request_raw", side_effect=request_raw
        ), contextlib.redirect_stdout(io.StringIO()):
            with self.assertRaises(BaseException):
                hnode.cmd_get(args)
        return dest

    def test_get_failure_keeps_existing_file(self):
        def flaky(node, route, timeout=120):
            if "offset=0&" in route:
                return b"partial", {}
            raise ConnectionError("node went away")

        with tempfile.TemporaryDirectory() as tmp:
            dest = self.run_get(tmp, flaky)
            self.assertEqual(dest.read_bytes(), b"previous good copy")
            self.assertEqual(list(dest.parent.glob("*.part")), [])

    def test_get_empty_chunk_keeps_existing_file(self):
        def empty(node, route, timeout=120):
            return b"", {}

        with tempfile.TemporaryDirectory() as tmp:
            dest = self.run_get(tmp, empty)
            self.assertEqual(dest.read_bytes(), b"previous good copy")
            self.assertEqual(list(dest.parent.glob("*.part")), [])
