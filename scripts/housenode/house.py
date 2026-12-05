#!/usr/bin/python3
"""house: the one front door to James's PC desktop (Phase 1).

Runs ON the PC, the machine that owns the screen. From anywhere else:
    hnode run pc -- house <verb> ...

Verbs
  house doctor [--json]
      Checks the node, this client's token, Chrome's debug port, the
      display, the live view, the input daemon, and whether James is
      at the PC. One plain verdict per line, then an overall verdict.

  house login <url> [--account NAME] [--submit] [--raise] [--wait S]
      Saved-login sign-in through the existing drivers:
        site_login.py   every site (the general driver)
        login_pick.py   FSSA fallback only, and only when the general
                        driver stopped BEFORE submitting
      Without --account it only maps which saved logins Chrome offers
      (nothing is picked or submitted). With --account it fills and
      verifies that account. It submits only with --submit.

      Before any click it holds the desktop lease (one driver at a
      time) and runs a preflight. If the environment is wrong it
      refuses and names the reason; nothing is clicked. --raise lets
      it bring Chrome to the front itself. --wait S waits up to S
      seconds for the lease and for the keyboard and mouse to go quiet.

      Prints one JSON verdict line on stdout (a plain sentence goes to
      stderr) and writes the run, with per-step timings, to the
      journal under ~/.local/share/house/journal/<month>/.

  house closetabs
      Closes tabs the tools opened and kept (--keep-tab), from the tab
      ledger. James's own tabs are never in the ledger.

  house note <host> <text>
      Adds a dated note to a site card in the book.

  Page verbs (Phase 4). CDP only: no pointer, no keyboard, no lease.
  Each takes --from-capture FILE to run offline on a saved capture
  (no browser at all); the pure logic lives in pageops.py.

  house recon <url> [--from-capture FILE] [--keep-tab]
      Opens the URL in a fresh background tab, captures frames, the
      accessibility outline, form fields (descriptions, never values),
      text, data calls and sign-in markers, saves the capture under
      book/captures/, and returns the recon map. Writes a draft card
      when the host has none (never overwrites). Closes its own tab.

  house read [--url URL] [--from-capture FILE] [--pixels]
      Text-first read of an open tab (URL fragment match; else the
      newest saved capture): title, final URL, text, data calls, and a
      conservative bill read (amount, due, account ending; null when
      unsure). --pixels only records the screenshot escalation.

  house click --role R --name N [--url URL] [--from-capture FILE]
      Clicks one control by role and name (exact, then case-blind,
      then unique prefix; no coordinates). The commit gate runs before
      any click; a commit control (Pay, Buy, Send, ...) is refused
      with exit 2 and journaled. Offline it only reports would_click.

  house fill --label L --value V [--url URL] [--from-capture FILE]
      Sets one form field found by label, then name. Never a commit.
      The value is never printed or journaled, only its length.
      --value - reads the value from stdin (keeps it out of argv).

  Page verbs print the same verdict envelope as login, with
  tool_calls (CDP operations, or 1 for a capture file read) and
  screenshots (0 unless read --pixels).

Exit codes: 0 done, 1 the driver or page verb stopped, 2 refused
before any click (preflight, lease, Chrome unreachable, or the commit
gate), 3 usage or internal error.
  house ticket new --host HOST --amount 57.00 --yes-text "..."
                   [--by NAME]
  house ticket list
  house ticket show ID
      Approval tickets (Phase 6, tickets.py). A ticket is minted
      from James's yes (by convention only Five runs ticket new),
      names one biller host and one exact amount, expires after
      60 minutes, and is single-use. The ticket stores the time
      and the exact text of the yes.

  house pay --host HOST --ticket ID [--dry-run] [--account NAME]
            [--page-fixture FILE]
      The guarded pay path. The amount is re-read at pay time and
      the ticket check refuses if it differs by a cent. This build
      is offline: without --page-fixture (a mock page as JSON:
      host, amount, the commit control's role and name) the run
      refuses, because the live page reader and executor arrive
      with Phase 4's pageops at merge time. --dry-run validates
      the ticket and the amount and clicks nothing, ever. Live pay
      grading is a separate step, with James, later.

Exit codes: 0 done, 1 the driver stopped, 2 refused before any click
(preflight or lease), 3 usage or internal error.

No password is read anywhere in this file; the drivers read password
LENGTHS for their mixed-pair guard, and those are reduced to
filled / not filled before anything is printed or journaled here.
house fill passes its value to the page and records only its length.
"""
import argparse
import fcntl
import hashlib
import json
import os
import re
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlparse

try:
    import yaml
except ImportError:  # book cards unreadable; logins degrade to Phase 1
    yaml = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import pageops  # the pure Phase 4 core: no I/O, no browser
except ImportError:  # page verbs refuse; doctor and login still work
    pageops = None

HOUSE_VERSION = "0.4.0"
try:
    import tickets as _tickets
except ImportError:            # house.py run without its sibling modules
    _tickets = None

HOUSE_VERSION = "0.4.0"


VERDICT_FORMAT = 1
HERE = Path(__file__).resolve().parent
NODE_STATE = Path(os.environ.get(
    "HOUSENODE_HOME", Path.home() / ".local/share/housenode"))
HOUSE_HOME = Path(os.environ.get(
    "HOUSE_HOME", Path.home() / ".local/share/house"))
JOURNAL_DIR = HOUSE_HOME / "journal"
BOOK_DIR = HOUSE_HOME / "book"
SITES_DIR = BOOK_DIR / "sites"
BOOK_STATE = BOOK_DIR / "state.json"
CAPTURES_DIR = BOOK_DIR / "captures"
TAB_LEDGER = Path.home() / ".cache" / "login-tools-tabs.json"
TAB_TOOL = "house"               # this file's key in the tab ledger
BOOK_MIRROR = os.environ.get(
    "HOUSE_BOOK_MIRROR", "server@100.64.0.1:/srv/house-book/")
LEASE_FILE = HOUSE_HOME / "desktop.lease"
CLIENT_FILE = Path(os.environ.get(
    "HOUSENODE_CLIENT", Path.home() / ".housenode/client.json"))
AGENTS_FILE = Path(os.environ.get(
    "HOUSENODE_AGENTS", Path.home() / ".config/housenode/agents.json"))
MANIFEST = HERE / "INSTALLED.json"
CDP_BASE = "http://127.0.0.1:9222"
NODE_NAME = "pc"                 # the drivers call `hnode drive pc`
SCREEN = (1920, 1080)            # the drivers' geometry assumes this
QUIET_SAMPLE_S = 1.5             # physical-input sample length
FSSA_HOST = "fssabenefits.in.gov"
DRIVERS = {"site_login": "site_login.py", "login_pick": "login_pick.py"}
CHROME_CLASS = re.compile(r"chrome|chromium", re.I)


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def ensure_session_env() -> None:
    """Fill in the session variables a node-started command may lack."""
    runtime = os.environ.setdefault(
        "XDG_RUNTIME_DIR", f"/run/user/{os.getuid()}")
    os.environ.setdefault(
        "DBUS_SESSION_BUS_ADDRESS", f"unix:path={runtime}/bus")


def owner_only(path: Path) -> bool:
    st = path.stat()
    return st.st_uid == os.getuid() and not (st.st_mode & 0o077)


def http_json(url: str, headers=None, timeout: float = 3.0):
    """GET a JSON document. Returns (status, payload, error_text)."""
    req = urllib.request.Request(url, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, json.loads(resp.read()), ""
    except urllib.error.HTTPError as exc:
        return exc.code, None, f"HTTP {exc.code}"
    except (OSError, ValueError) as exc:
        return 0, None, str(getattr(exc, "reason", exc))[:120]


def load_client():
    """This machine's hnode client config, or (None, reason)."""
    if not CLIENT_FILE.exists():
        return None, f"no client config at {CLIENT_FILE}"
    try:
        cfg = json.loads(CLIENT_FILE.read_text())
    except (OSError, ValueError) as exc:
        return None, f"client config unreadable: {exc}"
    if not cfg.get("token") or NODE_NAME not in cfg.get("nodes", {}):
        return None, (f"client config has no token or no '{NODE_NAME}' "
                      f"node entry")
    return cfg, ""


def caller_name() -> str:
    """Who asked: an explicit name, the agent the node passed along,
    or this machine's own client (a local session)."""
    for var in ("HOUSE_AGENT", "HOUSENODE_AGENT"):
        if os.environ.get(var):
            return os.environ[var]
    cfg, _ = load_client()
    return f"{cfg['agent']} (local)" if cfg and cfg.get("agent") else "local"


# ------------------------------------------------------------ checks
#
# Every check returns {"check", "status": ok|warn|fail, "say", "ms"}.
# "say" is one plain sentence. Nothing here moves the pointer, types,
# or changes a window, except chrome_window(raise_it=True).


def _result(name, status, say, t0, **extra):
    out = {"check": name, "status": status, "say": say,
           "ms": int((time.time() - t0) * 1000)}
    out.update(extra)
    return out


def check_node():
    t0 = time.time()
    cfg, why = load_client()
    base = (cfg["nodes"][NODE_NAME] if cfg else
            "http://127.0.0.1:8910").rstrip("/")
    status, body, err = http_json(base + "/health")
    if status == 200 and body and body.get("ok"):
        return _result("node", "ok",
                       f"the node is up ({body.get('node')}, "
                       f"v{body.get('version')})", t0,
                       version=body.get("version"))
    return _result("node", "fail",
                   f"the node does not answer at {base} ({err}); "
                   f"try: systemctl --user status housenode", t0)


def check_token():
    t0 = time.time()
    cfg, why = load_client()
    if not cfg:
        return _result("token", "fail", why, t0)
    if not owner_only(CLIENT_FILE):
        return _result("token", "fail",
                       f"{CLIENT_FILE} is readable by other users; "
                       f"chmod 600 it", t0)
    base = cfg["nodes"][NODE_NAME].rstrip("/")
    status, _, err = http_json(base + "/info",
                               {"X-House-Token": cfg["token"]})
    if status == 401:
        return _result("token", "fail",
                       f"the node rejected this client's token "
                       f"(agent {cfg.get('agent')})", t0)
    if status != 200:
        return _result("token", "fail",
                       f"could not test the token: {err}", t0)
    say = f"the node accepts this client's token (agent {cfg.get('agent')})"
    level = "ok"
    # The node's own token file, when it is on this machine: owner-only
    # and in the names-as-keys shape. Only key names are looked at.
    if AGENTS_FILE.exists():
        if not owner_only(AGENTS_FILE):
            return _result("token", "fail",
                           f"{AGENTS_FILE} is readable by other users; "
                           f"chmod 600 it", t0)
        try:
            shape = json.loads(AGENTS_FILE.read_text())
        except (OSError, ValueError):
            shape = {}
        if isinstance(shape.get("agents"), dict):
            say += "; the token file stores tokens as values"
        else:
            level = "warn"
            say += ("; the token file still stores tokens as KEYS "
                    "(run install.py to migrate it)")
    return _result("token", level, say, t0)


def check_chrome():
    t0 = time.time()
    status, body, err = http_json(CDP_BASE + "/json/version")
    if status != 200 or not body:
        return _result("chrome", "fail",
                       f"Chrome's debug port (9222) does not answer "
                       f"({err}); Chrome is closed or was started "
                       f"without James's launcher", t0)
    try:
        import websocket  # noqa: F401  (the drivers need it)
    except ImportError:
        return _result("chrome", "fail",
                       "Chrome answers, but the Python 'websocket' "
                       "module the drivers need is not installed "
                       "(pip install --user websocket-client)", t0)
    _, tabs, _ = http_json(CDP_BASE + "/json/list")
    pages = len([t for t in (tabs or []) if t.get("type") == "page"])
    return _result("chrome", "ok",
                   f"Chrome answers on the debug port "
                   f"({body.get('Browser')}, {pages} tabs)", t0)


def _session_bus():
    from gi.repository import Gio
    return Gio.bus_get_sync(Gio.BusType.SESSION)


def screen_locked():
    """True / False, or None when the session cannot be asked."""
    try:
        from gi.repository import Gio  # noqa: F401
        bus = _session_bus()
        reply = bus.call_sync(
            "org.freedesktop.ScreenSaver", "/ScreenSaver",
            "org.freedesktop.ScreenSaver", "GetActive", None, None,
            0, 2000, None)
        return bool(reply.unpack()[0])
    except Exception:
        return None


def frame_size():
    """(width, height) of the newest live-view frame, or None."""
    try:
        from PIL import Image
        with Image.open(NODE_STATE / "frame-live.jpg") as img:
            return img.size
    except Exception:
        return None


def check_display():
    t0 = time.time()
    runtime = Path(os.environ["XDG_RUNTIME_DIR"])
    wayland = os.environ.get("WAYLAND_DISPLAY", "wayland-0")
    if not (runtime / wayland).exists():
        return _result("display", "fail",
                       f"no desktop session: {runtime / wayland} is "
                       f"missing (nobody is logged in at the screen)", t0)
    locked = screen_locked()
    if locked is None:
        return _result("display", "fail",
                       "the desktop session does not answer on D-Bus", t0)
    if locked:
        return _result("display", "fail",
                       "the screen is locked", t0, locked=True)
    size = frame_size()
    if size and tuple(size) != SCREEN:
        return _result("display", "fail",
                       f"the screen is {size[0]}x{size[1]}; the drivers "
                       f"assume {SCREEN[0]}x{SCREEN[1]}", t0)
    shown = f"{size[0]}x{size[1]}" if size else "size unknown"
    return _result("display", "ok",
                   f"the desktop session is up and unlocked ({shown})", t0)


def check_liveview():
    t0 = time.time()
    meta_file = NODE_STATE / "liveview.json"
    try:
        meta = json.loads(meta_file.read_text())
    except (OSError, ValueError):
        return _result("live view", "fail",
                       "the live view has never reported (try: systemctl "
                       "--user status housenode-liveview)", t0)
    age = time.time() - meta.get("ts", 0)
    state = meta.get("state", "live")
    if age >= 3.0 or state != "live":
        return _result("live view", "fail",
                       f"the live view is stale (state {state}, last "
                       f"heartbeat {age:.0f} s ago); the click checks "
                       f"would read an old picture", t0)
    return _result("live view", "ok",
                   f"the live view is fresh (heartbeat {age:.1f} s ago)",
                   t0)


def check_input():
    t0 = time.time()
    if not shutil.which("ydotool"):
        return _result("input daemon", "fail",
                       "ydotool is not installed", t0)
    sock = Path(os.environ.get(
        "YDOTOOL_SOCKET",
        Path(os.environ["XDG_RUNTIME_DIR"]) / ".ydotool_socket"))
    running = subprocess.run(["pgrep", "-x", "ydotoold"],
                             capture_output=True).returncode == 0
    if not running:
        return _result("input daemon", "fail",
                       "the input daemon (ydotoold) is not running", t0)
    try:
        usable = (stat.S_ISSOCK(sock.stat().st_mode)
                  and os.access(sock, os.W_OK))
    except OSError:
        usable = False
    if not usable:
        return _result("input daemon", "fail",
                       f"ydotoold runs but its socket {sock} is not "
                       f"usable by this user", t0)
    return _result("input daemon", "ok",
                   "the input daemon is running (ydotoold, socket ok)", t0)


# -- is James at the PC -------------------------------------------------
#
# No privilege is needed for this and no key or movement is read:
# only COUNTERS that tick when a real device reports. USB keyboards and
# mice bump their device's urbnum; the built-in keyboard and touchpad
# bump their interrupt counts. ydotool's virtual device touches none of
# them, so agent-driven input does not look like James.


def input_counters() -> dict:
    counts = {}
    for event in Path("/sys/class/input").glob("event*"):
        try:
            node = (event / "device").resolve()
        except OSError:
            continue
        while node != node.parent:
            if (node / "urbnum").exists():
                classes = set()
                for iface in node.glob(node.name + ":*"):
                    try:
                        classes.add((iface / "bInterfaceClass")
                                    .read_text().strip())
                    except OSError:
                        pass
                # HID-only devices: a headset with buttons would count
                # its audio traffic as input, so it is left out.
                if classes == {"03"}:
                    try:
                        label = (node / "product").read_text().strip()
                        counts[f"{label} (usb {node.name})"] = int(
                            (node / "urbnum").read_text())
                    except (OSError, ValueError):
                        pass
                break
            node = node.parent
    builtin = set()
    try:
        for line in Path("/proc/bus/input/devices").read_text().splitlines():
            if line.startswith("P: Phys=i2c-"):
                builtin.add(line.split("i2c-", 1)[1].strip())
        for line in Path("/proc/interrupts").read_text().splitlines():
            parts = line.split()
            if len(parts) < 3 or not parts[0].rstrip(":").isdigit():
                continue
            source = parts[-1]
            if source == "i8042":
                label = "built-in keyboard"
            elif source in builtin:
                label = "touchpad"
            else:
                continue
            counts[f"{label} (irq {parts[0].rstrip(':')})"] = sum(
                int(p) for p in parts[1:] if p.isdigit())
    except OSError:
        pass
    return counts


def moved_devices(before: dict, after: dict) -> list:
    return sorted(k.split(" (")[0] for k in after
                  if after[k] != before.get(k, after[k]))


def check_james(before: dict, t_before: float, level_if_active="fail"):
    """Compare a counter snapshot taken at least QUIET_SAMPLE_S ago."""
    t0 = time.time()
    remaining = QUIET_SAMPLE_S - (time.time() - t_before)
    if remaining > 0:
        time.sleep(remaining)
    window = time.time() - t_before
    if screen_locked():
        return _result("james", "ok",
                       "James is away (the screen is locked)", t0,
                       active=False)
    if not before:
        return _result("james", "warn",
                       "cannot tell whether James is at the PC (no "
                       "keyboard or mouse counters found)", t0,
                       active=None)
    moved = moved_devices(before, input_counters())
    if moved:
        return _result("james", level_if_active,
                       f"James is using the PC (real input on "
                       f"{', '.join(moved)} in the last {window:.1f} s)",
                       t0, active=True)
    return _result("james", "ok",
                   f"James is not using the PC right now (no real "
                   f"keyboard or mouse input in a {window:.1f} s "
                   f"sample; he may still be watching)", t0, active=False)


# -- which window is in front -------------------------------------------

KWIN_JS = """(function () {
  var re = /chrome|chromium/i;
  var list = workspace.stackingOrder;
  var top = null;
  for (var i = 0; i < list.length; i++) {
    if (list[i].normalWindow && re.test(String(list[i].resourceClass)))
      top = list[i];
  }
  if (%(raise)s && top) {
    top.minimized = false;
    workspace.activeWindow = top;
  }
  var cur = workspace.currentDesktop;
  var out = [];
  for (var j = 0; j < list.length; j++) {
    var w = list[j];
    var g = w.frameGeometry;
    var here = w.onAllDesktops;
    for (var k = 0; !here && k < w.desktops.length; k++)
      here = (w.desktops[k] === cur);
    out.push({cls: String(w.resourceClass),
              cap: String(w.caption).slice(0, 40),
              x: g.x, y: g.y, w: g.width, h: g.height,
              min: w.minimized, active: w.active, full: w.fullScreen,
              normal: w.normalWindow, dock: w.dock,
              desktop: w.desktopWindow, here: here, pid: w.pid,
              max: w.maximizeMode});
  }
  callDBus("%(bus)s", "/house", "org.house.Reply", "Windows",
           JSON.stringify(out));
})();
"""


def kwin_windows(raise_chrome=False):
    """The window stack, bottom to top, straight from KWin. With
    raise_chrome it first un-minimizes and activates the top Chrome
    window. Returns (windows, error_text)."""
    try:
        import warnings
        from gi.repository import Gio, GLib
    except ImportError as exc:
        return None, f"PyGObject is not available ({exc})"
    script = None
    plugin = f"house{os.getpid()}{uuid.uuid4().hex[:6]}"
    try:
        bus = _session_bus()
        loop = GLib.MainLoop()
        got = {}

        def on_call(_conn, _sender, _path, _iface, _method, params,
                    invocation):
            got["json"] = params.unpack()[0]
            invocation.return_value(None)
            loop.quit()

        info = Gio.DBusNodeInfo.new_for_xml(
            "<node><interface name='org.house.Reply'>"
            "<method name='Windows'><arg type='s' direction='in'/>"
            "</method></interface></node>")
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            reg = bus.register_object("/house", info.interfaces[0],
                                      on_call, None, None)
        with tempfile.NamedTemporaryFile(
                "w", suffix=".js", delete=False,
                dir=os.environ["XDG_RUNTIME_DIR"]) as fh:
            fh.write(KWIN_JS % {"bus": bus.get_unique_name(),
                                "raise": "true" if raise_chrome
                                else "false"})
            script = fh.name
        reply = bus.call_sync(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
            "loadScript", GLib.Variant("(ss)", (script, plugin)), None,
            0, 2000, None)
        bus.call_sync(
            "org.kde.KWin", f"/Scripting/Script{reply.unpack()[0]}",
            "org.kde.kwin.Script", "run", None, None, 0, 2000, None)
        GLib.timeout_add(2000, loop.quit)
        loop.run()
        bus.call_sync(
            "org.kde.KWin", "/Scripting", "org.kde.kwin.Scripting",
            "unloadScript", GLib.Variant("(s)", (plugin,)), None,
            0, 2000, None)
        bus.unregister_object(reg)
        if "json" not in got:
            return None, "KWin did not answer the window query"
        return json.loads(got["json"]), ""
    except Exception as exc:
        return None, f"KWin window query failed: {str(exc)[:120]}"
    finally:
        if script:
            try:
                os.unlink(script)
            except OSError:
                pass


def debug_port_pid():
    """PID of the Chrome that owns the debug port, when it can be read."""
    try:
        out = subprocess.run(["ss", "-Hltnp", "sport = :9222"],
                             capture_output=True, text=True, timeout=5)
        found = re.search(r"pid=(\d+)", out.stdout)
        return int(found.group(1)) if found else None
    except (OSError, subprocess.SubprocessError):
        return None


def judge_chrome_window(windows):
    """Is Chrome the frontmost, maximized, uncovered window? Returns
    (ok, sentence, fixable_by_raise)."""
    chrome_at = [i for i, w in enumerate(windows)
                 if w["normal"] and CHROME_CLASS.search(w["cls"])]
    if not chrome_at:
        return False, "no Chrome window is open on the desktop", False
    idx = chrome_at[-1]
    win = windows[idx]
    port_pid = debug_port_pid()
    if port_pid and win.get("pid") and port_pid != win["pid"]:
        return False, ("the Chrome window in front is not the Chrome "
                       "that owns the debug port (two Chromes running)"), \
            False
    if not win["here"]:
        return False, "Chrome is on another virtual desktop", False
    if win["full"]:
        return False, "Chrome is in full-screen mode", False
    if win["max"] != 3 and not win["min"]:
        return False, ("Chrome is not maximized (the drivers assume a "
                       "maximized window)"), False
    if win["min"]:
        return False, "Chrome is minimized", True

    def covers(other):
        return (other["w"] > 0 and other["h"] > 0
                and other["x"] < win["x"] + win["w"]
                and win["x"] < other["x"] + other["w"]
                and other["y"] < win["y"] + win["h"]
                and win["y"] < other["y"] + other["h"])

    for other in windows[idx + 1:]:
        if (other["min"] or other["dock"] or other["desktop"]
                or not other["here"] or not covers(other)):
            continue
        name = other["cls"].split(".")[-1] or "a window"
        return False, (f"another window is on top of Chrome: {name} "
                       f"(\"{other['cap']}\")"), True
    if not win["active"]:
        active = next((w for w in windows if w["active"]), None)
        who = active["cls"].split(".")[-1] if active else "none"
        return False, (f"Chrome is not the active window "
                       f"(active: {who})"), True
    return True, "Chrome is the front window, maximized and uncovered", \
        False


def check_chrome_window(raise_it=False, level="fail"):
    t0 = time.time()
    windows, err = kwin_windows()
    if windows is None:
        return _result("chrome window", "fail", err, t0)
    ok, say, fixable = judge_chrome_window(windows)
    raised = False
    if not ok and fixable and raise_it:
        kwin_windows(raise_chrome=True)
        time.sleep(0.7)          # un-minimize animation and repaint
        windows, err = kwin_windows()
        if windows is None:
            return _result("chrome window", "fail", err, t0)
        before = say
        ok, say, fixable = judge_chrome_window(windows)
        raised = True
        if ok:
            say += f" (house raised it: {before})"
    if ok:
        return _result("chrome window", "ok", say, t0, raised=raised)
    if fixable and not raise_it:
        say += "; pass --raise to let house bring Chrome to the front"
    return _result("chrome window", level, say, t0, raised=raised)


def check_install():
    t0 = time.time()
    missing = [f for f in list(DRIVERS.values()) + ["cdp.py"]
               if not (HERE / f).exists()]
    if missing:
        return _result("install", "fail",
                       f"missing beside house: {', '.join(missing)} "
                       f"(run install.py from the repo)", t0)
    if not MANIFEST.exists():
        return _result("install", "warn",
                       f"house is running from {HERE}, which install.py "
                       f"did not write (no manifest)", t0)
    try:
        manifest = json.loads(MANIFEST.read_text())
    except (OSError, ValueError):
        return _result("install", "warn", "the install manifest is "
                       "unreadable", t0)
    changed = []
    for name, digest in manifest.get("files", {}).items():
        path = HERE / name
        if (not path.exists() or hashlib.sha256(
                path.read_bytes()).hexdigest() != digest):
            changed.append(name)
    if changed:
        return _result("install", "warn",
                       f"installed files were changed by hand since the "
                       f"last install: {', '.join(changed)}", t0)
    return _result("install", "ok",
                   f"installed files match the last install (commit "
                   f"{manifest.get('commit', '?')}"
                   f"{', uncommitted edits' if manifest.get('dirty') else ''}"
                   f")", t0)


def check_lease():
    t0 = time.time()
    holder = Lease().holder()
    if holder:
        return _result("lease", "warn",
                       f"the desktop is in use: {describe_holder(holder)}",
                       t0)
    return _result("lease", "ok", "the desktop lease is free", t0)


# ------------------------------------------------------------ lease


def describe_holder(holder: dict) -> str:
    return (f"{holder.get('agent', 'someone')} is running "
            f"{holder.get('what', 'a job')} (pid {holder.get('pid')}, "
            f"since {holder.get('since')})")


class Lease:
    """The desktop lease: one driver of the screen at a time. A plain
    file lock, so it frees itself if the holder dies."""

    def __init__(self):
        self.fd = None

    def _open(self):
        HOUSE_HOME.mkdir(parents=True, exist_ok=True)
        return os.open(LEASE_FILE, os.O_RDWR | os.O_CREAT, 0o600)

    def holder(self):
        """Who holds it right now, or None when it is free."""
        fd = self._open()
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError:
                try:
                    return json.loads(os.pread(fd, 2000, 0) or b"{}") \
                        or {"agent": "someone"}
                except ValueError:
                    return {"agent": "someone"}
            fcntl.flock(fd, fcntl.LOCK_UN)
            return None
        finally:
            os.close(fd)

    def acquire(self, info: dict, wait_s: float = 0):
        """Returns None when taken, or the current holder's record."""
        fd = self._open()
        deadline = time.time() + wait_s
        while True:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.time() >= deadline:
                    try:
                        held = json.loads(os.pread(fd, 2000, 0) or b"{}")
                    except ValueError:
                        held = {}
                    os.close(fd)
                    return held or {"agent": "someone"}
                time.sleep(0.5)
        os.ftruncate(fd, 0)
        os.pwrite(fd, json.dumps(info).encode(), 0)
        self.fd = fd
        return None

    def release(self):
        if self.fd is not None:
            try:
                os.ftruncate(self.fd, 0)
                fcntl.flock(self.fd, fcntl.LOCK_UN)
            finally:
                os.close(self.fd)
                self.fd = None


# ------------------------------------------------------------ doctor


def cmd_doctor(args) -> int:
    before, t_before = input_counters(), time.time()
    checks = [check_node(), check_token(), check_chrome(), check_display(),
              check_liveview(), check_input(),
              check_james(before, t_before, level_if_active="warn"),
              check_chrome_window(level="warn"), check_lease(),
              check_install()]
    fails = [c for c in checks if c["status"] == "fail"]
    warns = [c for c in checks if c["status"] == "warn"]
    if fails:
        verdict = "not_ready"
        line = ("NOT READY. " + "; ".join(c["say"] for c in fails) + ".")
    elif warns:
        verdict = "ready_with_conditions"
        line = ("The stack is healthy, but note: "
                + "; ".join(c["say"] for c in warns) + ".")
    else:
        verdict = "ready"
        line = "READY. house login can run now."
    if args.json:
        print(json.dumps({"house": VERDICT_FORMAT, "command": "doctor",
                          "ok": not fails, "verdict": verdict,
                          "say": line, "ts": now_iso(),
                          "checks": checks}))
    else:
        print(f"house doctor  (house {HOUSE_VERSION}, "
              f"{datetime.now().strftime('%Y-%m-%d %H:%M:%S')})")
        tag = {"ok": " ok  ", "warn": " WARN", "fail": " FAIL"}
        for c in checks:
            print(f"{tag[c['status']]}  {c['check']:<14} {c['say']}")
        print(f"verdict: {line}")
    return 2 if fails else 0


# ------------------------------------------------------------ login


def preflight(raise_it: bool, wait_s: float):
    """Everything that must be true before a hardware click. Returns
    (ok, checks). Order matters: nothing is raised while James types."""
    before, t_before = input_counters(), time.time()
    checks = [check_node(), check_token(), check_chrome(), check_display(),
              check_liveview(), check_input()]
    deadline = time.time() + wait_s
    james = check_james(before, t_before)
    while james["status"] == "fail" and time.time() < deadline:
        before, t_before = input_counters(), time.time()
        james = check_james(before, t_before)
    checks.append(james)
    if all(c["status"] != "fail" for c in checks):
        checks.append(check_chrome_window(raise_it=raise_it))
    return all(c["status"] != "fail" for c in checks), checks


def redact(verdict: dict) -> dict:
    """Driver verdicts carry password LENGTHS. Keep only filled / not
    filled; a length has no business in a journal."""
    out = dict(verdict)
    if "lengths" in out:
        out["fills"] = {u: bool(n) for u, n in out.pop("lengths").items()}
    if "pwlen" in out:
        out["password_filled"] = bool(out.pop("pwlen"))
    return out


def run_driver(name: str, driver_args: list, timeout_s: float) -> dict:
    """Run one driver in a child process with timing hooks. Returns
    {"verdict", "rc", "ms", "events", "timed_out", "stderr"}."""
    HOUSE_HOME.mkdir(parents=True, exist_ok=True)
    fd, trace = tempfile.mkstemp(prefix="trace-", suffix=".jsonl",
                                 dir=HOUSE_HOME)
    os.close(fd)
    t0 = time.time()
    proc = subprocess.Popen(
        [sys.executable, str(HERE / "house.py"), "_driver", name, trace,
         "--", *driver_args],
        stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
        errors="replace", start_new_session=True)
    timed_out = False
    try:
        out, err = proc.communicate(timeout=timeout_s)
    except subprocess.TimeoutExpired:
        timed_out = True
        os.killpg(proc.pid, signal.SIGKILL)
        out, err = proc.communicate()
    except BaseException:
        os.killpg(proc.pid, signal.SIGKILL)
        raise
    events = []
    try:
        for line in Path(trace).read_text().splitlines():
            try:
                events.append(json.loads(line))
            except ValueError:
                pass
    finally:
        os.unlink(trace)
    verdict = None
    for line in reversed(out.splitlines()):
        try:
            parsed = json.loads(line)
        except ValueError:
            continue
        if isinstance(parsed, dict):
            verdict = parsed
            break
    return {"verdict": verdict, "rc": proc.returncode,
            "ms": int((time.time() - t0) * 1000), "events": events,
            "timed_out": timed_out, "stderr": err[-400:]}


def totals(events: list, run_ms: int) -> dict:
    """Where the time went, by kind of work."""
    kinds = {"sleep": 0, "pointer": 0, "input": 0, "page": 0, "tab": 0}
    for ev in events:
        if ev.get("kind") in kinds:
            kinds[ev["kind"]] += ev.get("ms", 0)
    out = {f"{k}_ms": v for k, v in kinds.items()}
    out["other_ms"] = max(0, run_ms - sum(kinds.values()))
    return out


def judge(mode: str, run: dict) -> tuple:
    """Turn one driver run into (ok, outcome, reason)."""
    dv = run["verdict"]
    if run["timed_out"]:
        return False, "error", ("the driver ran out of time and was "
                                "stopped; its tab may still be open")
    if dv is None:
        return False, "error", ("the driver printed no verdict: "
                                + (run["stderr"].strip()[-200:] or
                                   f"exit code {run['rc']}"))
    if dv.get("error"):
        if dv.get("submitted"):
            return False, "submitted_unconfirmed", (
                f"submit was pressed, then: {dv['error']}. Do not retry; "
                f"this goes to James")
        return False, "stopped", dv["error"]
    seen = dv.get("seen") or []
    if mode == "map-only":
        if seen:
            return True, "mapped", (
                f"Chrome offers {len(seen)} saved login"
                f"{'s' if len(seen) != 1 else ''} here: "
                f"{', '.join(seen)}; nothing was picked or submitted")
        return False, "stopped", ("the login form was found but Chrome "
                                  "offered no saved login on it")
    if dv.get("submitted"):
        if dv.get("login_confirmed"):
            return True, "signed_in", (
                f"signed in as {dv.get('account_filled') or dv.get('account_wanted')}"
                f" (landed on: {dv.get('landed_title')})")
        return False, "submitted_unconfirmed", (
            "submit was pressed but the sign-in is not confirmed (the "
            "confirmation never saw the password box gone with "
            "sign-out or dashboard evidence holding steady). "
            "Do not retry; read the page or hand it to James")
    if dv.get("ready"):
        if mode == "submit":
            return False, "stopped", ("the account was filled and "
                                      "verified, but no submit happened")
        return True, "ready", (
            f"{dv.get('account_filled') or dv.get('account_wanted')} is "
            f"filled and verified; not submitted (no --submit)")
    return False, "stopped", ("the driver ended without filling the "
                              "wanted account")


def write_journal(record: dict) -> str:
    month = JOURNAL_DIR / datetime.now().strftime("%Y-%m")
    month.mkdir(parents=True, exist_ok=True)
    for folder in (HOUSE_HOME, JOURNAL_DIR, month):
        os.chmod(folder, 0o700)
    path = month / f"{record['run_id']}-{record['command']}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(record, fh, indent=1)
        fh.write("\n")
    return str(path)


# ------------------------------------------------------------ the book


def find_card(host: str):
    """The site card for a host: the exact file first, then the
    parent domain (login.xfinity.com reads xfinity.com's card).
    Returns (card, path) or (None, None)."""
    if yaml is None:
        return None, None
    candidates = [host]
    labels = host.split(".")
    if len(labels) > 2:
        candidates.append(".".join(labels[1:]))
    for cand in candidates:
        path = SITES_DIR / f"{cand}.yaml"
        if not path.exists():
            continue
        try:
            card = yaml.safe_load(path.read_text()) or {}
        except (OSError, yaml.YAMLError):
            return None, None
        if isinstance(card, dict):
            return card, path
    return None, None


def card_digest(card: dict) -> str:
    bits = [str(card.get("name") or card.get("site") or "site")]
    if card.get("account_user"):
        bits.append(f"account {card['account_user']}")
    if card.get("signed_in"):
        bits.append("signed-in check on file")
    return ", ".join(bits)


def load_book_state() -> dict:
    try:
        state = json.loads(BOOK_STATE.read_text())
        return state if isinstance(state, dict) else {}
    except (OSError, ValueError):
        return {}


def save_book_state(state: dict) -> None:
    BOOK_DIR.mkdir(parents=True, exist_ok=True)
    fd = os.open(BOOK_STATE, os.O_WRONLY | os.O_CREAT | os.O_TRUNC,
                 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(state, fh, indent=1)
        fh.write("\n")


def set_hint(host: str, status: str, signals=None) -> None:
    state = load_book_state()
    entry = state.get(host) or {}
    entry.update(status=status, at=now_iso())
    if signals is not None:
        entry["signals"] = signals
    state[host] = entry
    try:
        save_book_state(state)
    except OSError:
        pass


def demote_hint(host: str) -> bool:
    """A hint that claimed signed-in while the live page disagreed
    is demoted to stale. Returns True when a demotion happened."""
    state = load_book_state()
    entry = state.get(host) or {}
    if entry.get("status") != "signed_in":
        return False
    entry.update(status="stale", at=now_iso(),
                 demotions=int(entry.get("demotions", 0)) + 1)
    state[host] = entry
    try:
        save_book_state(state)
    except OSError:
        pass
    return True


def mirror_book() -> str:
    """Best-effort copy of the book to its mirror. Never fails the
    run; the outcome is reported, not hidden."""
    if not BOOK_MIRROR:
        return "not configured"
    try:
        proc = subprocess.run(
            ["rsync", "-a", "-e",
             "ssh -o BatchMode=yes -o ConnectTimeout=5",
             str(BOOK_DIR) + "/", BOOK_MIRROR],
            capture_output=True, text=True, timeout=20)
        return "ok" if proc.returncode == 0 else (
            "failed: " + (proc.stderr.strip()[-120:] or
                          f"rc {proc.returncode}"))
    except (OSError, subprocess.TimeoutExpired) as exc:
        return f"failed: {exc}"


def cmd_note(args) -> int:
    if yaml is None:
        print("house note: PyYAML is missing, cards are unreadable",
              file=sys.stderr)
        return 3
    card, path = find_card(args.host)
    if card is None:
        print(f"house note: no card on file for {args.host}",
              file=sys.stderr)
        return 3
    notes = card.get("notes") or []
    notes.append(f"{datetime.now().strftime('%Y-%m-%d')}: {args.text}")
    card["notes"] = notes
    with open(path, "w") as fh:
        yaml.safe_dump(card, fh, sort_keys=False)
    print(f"noted on {card.get('name') or args.host}: {args.text}")
    print(f"book mirror: {mirror_book()}")
    return 0


CARD_SOURCE_DIR = Path(__file__).resolve().parent / "book-cards"
CARD_KINDS = ("shield", "desktop")


def sync_cards(source_dir=None, book_dir=None) -> list:
    """Copy the shipped cards into the book; return one line per card.

    book-cards/<kind>/*.yaml is copied to <book>/<kind>/ for each kind in
    CARD_KINDS, creating the folders. An existing card of the same name is
    overwritten, so notes added in the book to a shipped card are replaced;
    keep book-only notes in a differently named card. Raises OSError if
    the source folder is missing.
    """
    source = Path(source_dir) if source_dir is not None else CARD_SOURCE_DIR
    book = Path(book_dir) if book_dir is not None else BOOK_DIR
    if not source.is_dir():
        raise OSError(f"no card source folder: {source}")
    lines = []
    for kind in CARD_KINDS:
        cards = sorted((source / kind).glob("*.yaml"))
        if not cards:
            continue
        (book / kind).mkdir(parents=True, exist_ok=True)
        for card in cards:
            shutil.copyfile(card, book / kind / card.name)
            lines.append(f"copied {kind}/{card.name}")
    return lines


def cmd_cards(args) -> int:
    """house cards sync: put the shipped Shield and desktop cards in the book."""
    try:
        lines = sync_cards(args.source)
    except OSError as exc:
        print(f"house cards: {exc}", file=sys.stderr)
        return 3
    for line in lines:
        print(line)
    print(f"{len(lines)} cards copied to {BOOK_DIR}")
    return 0


def close_tool_tabs():
    """Close every tab the login tools opened and kept (the
    --keep-tab ones), using the drivers' own ledger. James's tabs
    are never in the ledger, so they are never closed."""
    ledger_path = Path.home() / ".cache" / "login-tools-tabs.json"
    try:
        ledger = json.loads(ledger_path.read_text())
    except (OSError, ValueError):
        ledger = {}
    try:
        _, tabs, _ = http_json(f"{CDP_BASE}/json/list", timeout=5)
        live = {t["id"] for t in tabs or []}
    except Exception as exc:
        raise RuntimeError(f"cannot reach Chrome: {exc}") from exc
    closed = 0
    for tool, hosts in ledger.items():
        for host, ids in hosts.items():
            for tid in list(ids):
                if tid in live:
                    try:
                        urllib.request.urlopen(
                            f"{CDP_BASE}/json/close/{tid}",
                            timeout=5).read()
                        closed += 1
                    except Exception:
                        continue
                ids.remove(tid)
    try:
        ledger_path.write_text(json.dumps(ledger))
    except OSError:
        pass
    return closed


def cmd_closetabs(args) -> int:
    try:
        closed = close_tool_tabs()
    except RuntimeError as exc:
        print(f"house closetabs: {exc}", file=sys.stderr)
        return 3
    print(f"closed {closed} tool tab{'s' if closed != 1 else ''}; "
          f"your own tabs were not touched")
    return 0



# Fresh start (2026-11-09): report the same desktop assumptions as
# preflight; fixing closes only covering windows and ledger-owned tabs.
# Desktop shell surfaces (the Plasma shell, KWin itself, the runner,
# the lock screen) sit over everything by design and must never be
# closed by the fix path; closing plasmashell would kill the desktop.
_NEVER_CLOSE_TOKENS = ("plasmashell", "kwin", "krunner",
                       "kscreenlocker", "xdg-desktop-portal", "polkit")


def _never_close(win):
    cls = (win.get("cls") or "").lower()
    return any(token in cls for token in _NEVER_CLOSE_TOKENS)


def freshstart_report(windows, tabs, ledger, error=""):
    above, obstructing = [], []
    ok, say = False, error
    if windows is not None:
        ok, say, _ = judge_chrome_window(windows)
        chrome = [i for i, w in enumerate(windows)
                  if w["normal"] and CHROME_CLASS.search(w["cls"])]
        if chrome:
            idx = chrome[-1]
            win = windows[idx]
            for other in windows[idx + 1:]:
                if (other["min"] or other["dock"] or other["desktop"]
                        or not other["here"]):
                    continue
                item = {"title": other["cap"], "class": other["cls"]}
                above.append(item)
                if (not CHROME_CLASS.search(other["cls"])
                        and not _never_close(other)
                        and other["w"] > 0 and other["h"] > 0
                        and other["x"] < win["x"] + win["w"]
                        and win["x"] < other["x"] + other["w"]
                        and other["y"] < win["y"] + win["h"]
                        and win["y"] < other["y"] + other["h"]):
                    obstructing.append(item)
    live = {t["id"] for t in tabs or []}
    leftovers = [{"tool": tool, "host": host, "id": tid}
                 for tool, hosts in ledger.items()
                 for host, ids in hosts.items() for tid in ids if tid in live]
    return {"command": "freshstart", "windows_above_chrome": above,
            "obstructing_windows": obstructing, "chrome_window": say,
            "leftover_tool_tabs": leftovers,
            "clean": bool(ok and not leftovers and not error),
            **({"error": error} if error else {})}


def read_freshstart():
    windows, error = kwin_windows()
    try:
        ledger = json.loads((Path.home() / ".cache" /
                             "login-tools-tabs.json").read_text())
    except FileNotFoundError:
        ledger = {}
    except (OSError, ValueError) as exc:
        ledger = {}
        error = error or f"cannot read tool tab ledger: {exc}"
    try:
        _, tabs, _ = http_json(f"{CDP_BASE}/json/list", timeout=5)
    except Exception as exc:
        tabs = []
        error = error or f"cannot reach Chrome: {exc}"
    return freshstart_report(windows, tabs, ledger, error)


def cmd_freshstart(args) -> int:
    report = read_freshstart()
    closed = {"windows": [], "tabs": 0}
    if args.fix:
        windows, _ = kwin_windows()
        chrome_titles = {w["cap"] for w in windows or []
                         if CHROME_CLASS.search(w["cls"])}
        for win in report["obstructing_windows"]:
            # wmctrl matches substrings by default. Exact title matching
            # avoids closing a different window with a similar caption.
            if not windows or not win["title"] or win["title"] in chrome_titles:
                continue
            if _never_close({"cls": win["class"]}):
                continue
            try:
                out = subprocess.run(["/usr/bin/wmctrl", "-F", "-c", win["title"]],
                                     capture_output=True, text=True, timeout=5)
                if out.returncode == 0:
                    closed["windows"].append(win)
            except (OSError, subprocess.SubprocessError):
                pass             # the post-fix report keeps it obstructed
        try:
            closed["tabs"] = close_tool_tabs()
        except RuntimeError:
            pass                 # the post-fix read reports Chrome's error
        time.sleep(0.4)           # let KWin finish the close animation
        report = read_freshstart()
        report["closed"] = closed
    print(json.dumps(report))
    print("house freshstart: " + ("clean" if report["clean"] else
                                  "desktop or tool tabs need attention"),
          file=sys.stderr)
    return 0 if report["clean"] else 2

def cmd_login(args) -> int:
    url = args.url_flag or args.url
    if not url or not re.match(r"https?://", url):
        print("house login: give the sign-in page as a full "
              "https:// address", file=sys.stderr)
        return 3
    if args.submit and not args.account:
        print("house login: --submit needs --account", file=sys.stderr)
        return 3
    if args.submit and args.map_only:
        print("house login: --submit and --map-only do not go together",
              file=sys.stderr)
        return 3
    mode = ("map-only" if (args.map_only or not args.account)
            else "submit" if args.submit else "fill")
    host = urlparse(url).hostname or ""
    t_start = time.time()
    record = {
        "house": VERDICT_FORMAT, "command": "login",
        "run_id": (datetime.now().strftime("%Y%m%d-%H%M%S") + "-"
                   + uuid.uuid4().hex[:6]),
        "ts": now_iso(), "agent": caller_name(), "site": host, "url": url,
        "account": args.account, "mode": mode,
        "ok": False, "outcome": "error", "reason": "", "stage": "lease",
        "driver": None, "fallback_used": False,
        "accounts_seen": [], "submitted": False, "login_confirmed": None,
    }
    steps = []
    journal_extra = {}
    card, card_path = find_card(host)
    hint = load_book_state().get(host) or {}
    if card:
        record["card"] = card_digest(card)
        record["card_file"] = str(card_path)
    if hint:
        record["hint"] = hint

    def step(name, t0, **extra):
        steps.append(dict({"step": name,
                           "ms": int((time.time() - t0) * 1000)}, **extra))

    def finish(code):
        record["elapsed_ms"] = int((time.time() - t_start) * 1000)
        record["steps"] = steps
        record["book_mirror"] = mirror_book()
        try:
            path = write_journal(dict(record, **journal_extra))
            record["journal"] = path
        except OSError as exc:
            record["journal"] = None
            record["journal_error"] = str(exc)
        print(f"house login: {record['outcome']}: {record['reason']}",
              file=sys.stderr)
        print(json.dumps(record))
        return code

    lease = Lease()
    t0 = time.time()
    held = lease.acquire(
        {"agent": record["agent"], "what": f"house login {host} ({mode})",
         "pid": os.getpid(), "since": now_iso(),
         "run_id": record["run_id"]}, wait_s=args.wait)
    step("lease", t0)
    if held:
        record.update(outcome="lease_busy", reason=(
            f"the desktop is in use: {describe_holder(held)}; nothing "
            f"was clicked"))
        return finish(2)
    try:
        def gate(label):
            t = time.time()
            ok, checks = preflight(args.raise_chrome, args.wait)
            step(label, t, checks=[
                {"check": c["check"], "status": c["status"], "ms": c["ms"]}
                for c in checks])
            record["preflight"] = [
                {"check": c["check"], "status": c["status"],
                 "say": c["say"]} for c in checks]
            if not ok:
                bad = [c["say"] for c in checks if c["status"] == "fail"]
                record.update(outcome="preflight_failed", reason=(
                    "; ".join(bad) + ". Nothing was clicked"))
            return ok

        record["stage"] = "preflight"
        if not gate("preflight"):
            return finish(2)

        deadline = time.time() + args.timeout
        signed_in_test = (card or {}).get("signed_in") or {}
        driver_args = ["--url", url]
        if mode == "map-only":
            driver_args.append("--map-only")
        else:
            driver_args += ["--account", args.account]
            if (card or {}).get("family") == "google-sso":
                driver_args.append("--google-sso")
            if args.submit:
                driver_args.append("--submit")
            if args.keep_tab:
                driver_args.append("--keep-tab")
                record["keep_tab"] = True
            if signed_in_test:
                # Phase 3a follow-up: the submit path confirms
                # against the same card expectations the probe
                # uses, so a portal that hides its sign-out
                # control can still confirm on the validated
                # signed-in URL + dashboard marker.
                driver_args += [
                    "--expect-url",
                    str(signed_in_test.get("url_contains", "")),
                    "--expect-markers",
                    ",".join(signed_in_test.get("markers")
                             or [])]
        # Phase 2: the signed-in check. When the site's card
        # carries a test, probe the live page first. A site counts
        # as signed in only on the probe's two independent signals
        # (see site_login --probe-only); the hint never decides on
        # its own, it only records what the page last proved.
        if mode != "map-only" and signed_in_test:
            probe_args = ["--url",
                          signed_in_test.get("probe_url")
                          or (card or {}).get("entry_url") or url,
                          "--probe-only",
                          "--expect-url",
                          str(signed_in_test.get("url_contains", "")),
                          "--expect-markers",
                          ",".join(signed_in_test.get("markers")
                                   or [])]
            record["stage"] = "probe"
            prun = run_driver("site_login", probe_args,
                              min(45.0, args.timeout))
            pv = prun["verdict"] or {}
            step("probe", time.time() - prun["ms"] / 1000,
                 state=pv.get("state"))
            journal_extra["probe"] = pv
            if pv.get("state") == "signed_in":
                record["hint_hit"] = bool(
                    hint.get("status") == "signed_in")
                set_hint(host, "signed_in", pv.get("signals"))
                record.update(
                    ok=True, outcome="signed_in", driver="probe",
                    login_confirmed=True,
                    reason=(f"already signed in "
                            f"({(card or {}).get('name') or host}); "
                            f"the signed-in check passed in "
                            f"{prun['ms'] / 1000:.1f} s and no login "
                            f"was needed"))
                return finish(0)
            if pv.get("state") == "signed_out" and \
                    hint.get("status") == "signed_in":
                if demote_hint(host):
                    record["hint_demoted"] = True
            if pv.get("state") == "timed_out":
                record["probe_timed_out"] = True

        record.update(stage="driver", driver="site_login")
        run = run_driver("site_login", driver_args, args.timeout)
        # Google SSO (2026-11-09) completes the sign-in without a
        # password-form submit. Adapt only the local judge input so
        # the driver's own verdict keeps its original evidence shape.
        dv = run["verdict"] or {}
        sso_confirmed = (dv.get("via") == "google-sso" and
                         dv.get("login_confirmed") is True)
        judged_run = dict(run, verdict=dict(dv, submitted=True)) if sso_confirmed else run
        ok, outcome, reason = judge(mode, judged_run)
        step("driver:site_login", time.time() - run["ms"] / 1000,
             **totals(run["events"], run["ms"]))
        journal_extra["driver_steps"] = {"site_login": run["events"]}
        dv = run["verdict"] or {}

        # Point A: login_pick.py is the FSSA fallback, and only when
        # the general driver certainly stopped BEFORE submitting. A
        # submit that failed is never retried by anything.
        fssa = host == FSSA_HOST or host.endswith("." + FSSA_HOST)
        if (not ok and fssa and mode != "map-only"
                and run["verdict"] is not None and not run["timed_out"]
                and not dv.get("submitted")):
            left = deadline - time.time()
            if left < 30:
                reason += (" (FSSA fallback skipped: under 30 s of the "
                           "time budget left)")
            else:
                record["first_attempt"] = {
                    "driver": "site_login", "outcome": outcome,
                    "reason": reason, "verdict": redact(dv)}
                record["stage"] = "fallback-preflight"
                if not gate("preflight:fallback"):
                    record["reason"] = (
                        "site_login stopped (" + reason + "), and the "
                        "FSSA fallback was refused: " + record["reason"])
                    return finish(2)
                record.update(stage="fallback", driver="login_pick",
                              fallback_used=True)
                pick_args = ["--account", args.account]
                if args.submit:
                    pick_args.append("--submit")
                if args.keep_tab:
                    pick_args.append("--keep-tab")
                run = run_driver("login_pick", pick_args, left)
                ok, outcome, reason = judge(mode, run)
                if (outcome == "submitted_unconfirmed" and
                        "landed_title" in (run["verdict"] or {})):
                    # login_pick has no confirmation probe of its own.
                    reason = ("login_pick pressed submit; it cannot "
                              "confirm the sign-in itself (landed on: "
                              f"{run['verdict'].get('landed_title')}). "
                              "Read the page; do not retry")
                step("driver:login_pick", time.time() - run["ms"] / 1000,
                     **totals(run["events"], run["ms"]))
                journal_extra["driver_steps"]["login_pick"] = run["events"]
                dv = run["verdict"] or {}

        record.update(
            ok=ok, outcome=outcome, reason=reason,
            accounts_seen=dv.get("seen") or [],
            submitted=bool(dv.get("submitted") or sso_confirmed),
            login_confirmed=dv.get("login_confirmed"),
            driver_verdict=redact(dv) if dv else None)
        if ok and outcome == "signed_in":
            set_hint(host, "signed_in")
        return finish(0 if ok else 1)
    except KeyboardInterrupt:
        record.update(outcome="error", reason="interrupted")
        return finish(3)
    finally:
        lease.release()


# ------------------------------------------------------- page verbs
#
# Phase 4: recon, read, click, fill. CDP only (no pointer, no
# keyboard, so no desktop lease). Every verb also runs offline on a
# saved capture (--from-capture), which touches no browser at all.
# Captures follow the schema in pageops' docstring; they carry field
# DESCRIPTIONS, never field values, and editable accessibility nodes
# have their values blanked before anything is kept.

READ_TEXT_MAX = 4000
AX_NODE_CAP = 1500
SETTLE_S = 1.0                   # quiet time after load before capture
CLICK_SETTLE_S = 5.0             # longest wait for a click's effect
EDITABLE_ROLES = {"textbox", "searchbox", "combobox", "spinbutton",
                  "textarea", "TextField"}
FILLABLE_TYPES = {"", "text", "email", "password", "tel", "search",
                  "url", "number", "textarea"}


class PageStop(Exception):
    """A named stop: the run ends with this outcome and exit code."""

    def __init__(self, outcome, reason, code=1):
        super().__init__(reason)
        self.outcome, self.reason, self.code = outcome, reason, code


def new_run_id() -> str:
    return (datetime.now().strftime("%Y%m%d-%H%M%S") + "-"
            + uuid.uuid4().hex[:6])


def bare_url(url: str) -> str:
    """scheme://host/path: query strings can carry tokens, so they
    stay out of captures, verdicts and cards."""
    parts = urlparse(url or "")
    if not parts.scheme or not parts.netloc:
        return (url or "").split("?", 1)[0].split("#", 1)[0]
    return f"{parts.scheme}://{parts.netloc}{parts.path}"


def _cdp_module():
    """cdp.py needs the websocket module; only the live path loads it."""
    try:
        import cdp
    except ImportError as exc:
        raise PageStop("chrome_unreachable",
                       f"the CDP client cannot load ({exc}); nothing was "
                       f"touched", 2)
    cdp.BASE = CDP_BASE
    return cdp


def cdp_http(cdp, path, record):
    record["tool_calls"] += 1
    try:
        return cdp.http(path)
    except (OSError, ValueError) as exc:
        raise PageStop("chrome_unreachable",
                       f"Chrome's debug port does not answer ({exc}); "
                       f"nothing was touched", 2)


class CdpLink:
    """One websocket to a browser or page target. Unlike cdp.call it
    keeps the events that arrive while waiting for a reply (recon
    needs Page.frameNavigated). Every command counts as one tool call.
    Parameters are never logged, so a fill value never leaves here."""

    def __init__(self, cdp, ws_url, record):
        self.cdp, self.record = cdp, record
        self.seq, self.events = 0, []
        try:
            self.ws = cdp.connect(ws_url)
        except Exception as exc:
            raise PageStop("chrome_unreachable",
                           f"cannot attach to {ws_url} ({exc}); nothing "
                           f"was touched", 2)

    def _recv(self, wait_s):
        self.ws.settimeout(max(0.05, wait_s))
        try:
            return json.loads(self.ws.recv())
        except self.cdp.websocket.WebSocketTimeoutException:
            return None
        except (self.cdp.websocket.WebSocketException, OSError) as exc:
            raise PageStop("cdp_disconnected",
                           f"the page connection dropped ({exc})")

    def call(self, method, params=None, timeout=30):
        self.record["tool_calls"] += 1
        self.seq += 1
        mid = self.seq
        try:
            self.ws.send(json.dumps({"id": mid, "method": method,
                                     "params": params or {}}))
        except (self.cdp.websocket.WebSocketException, OSError) as exc:
            raise PageStop("cdp_disconnected",
                           f"the page connection dropped ({exc})")
        deadline = time.time() + timeout
        while time.time() < deadline:
            msg = self._recv(deadline - time.time())
            if msg is None:
                continue
            if msg.get("id") == mid:
                if "error" in msg:
                    raise PageStop("cdp_error", (
                        f"{method} failed: "
                        f"{str(msg['error'].get('message'))[:160]}"))
                return msg.get("result") or {}
            if "method" in msg:
                self.events.append(msg)
        raise PageStop("cdp_timeout", f"{method} got no answer in "
                                      f"{timeout:.0f} s")

    def pump(self, seconds):
        """Collect events for up to `seconds` (no command is sent)."""
        end = time.time() + seconds
        while time.time() < end:
            msg = self._recv(end - time.time())
            if msg and "method" in msg:
                self.events.append(msg)

    def take_events(self):
        out, self.events = self.events, []
        return out

    def eval(self, expression):
        res = self.call("Runtime.evaluate", {
            "expression": expression, "returnByValue": True,
            "awaitPromise": True})
        if "exceptionDetails" in res:
            raise PageStop("page_script_failed", (
                "a page read failed: "
                + str(res["exceptionDetails"].get("text"))[:160]))
        return (res.get("result") or {}).get("value")

    def call_on(self, object_id, fn, by_value=True):
        res = self.call("Runtime.callFunctionOn", {
            "objectId": object_id, "functionDeclaration": fn,
            "returnByValue": by_value, "awaitPromise": True})
        if "exceptionDetails" in res:
            raise PageStop("page_script_failed", (
                "a page call failed: "
                + str(res["exceptionDetails"].get("text"))[:160]))
        return (res.get("result") or {}).get("value")

    def close(self):
        try:
            self.ws.close()
        except Exception:
            pass


# -- tab ledger (shared with the drivers; house closetabs sweeps it) ----


def ledger_update(host, tab_id, add):
    try:
        ledger = json.loads(TAB_LEDGER.read_text())
    except (OSError, ValueError):
        ledger = {}
    ids = ledger.setdefault(TAB_TOOL, {}).setdefault(host, [])
    if add and tab_id not in ids:
        ids.append(tab_id)
    if not add and tab_id in ids:
        ids.remove(tab_id)
    try:
        TAB_LEDGER.parent.mkdir(parents=True, exist_ok=True)
        TAB_LEDGER.write_text(json.dumps(ledger))
    except OSError:
        pass


# -- live capture ---------------------------------------------------------

# One walk over form fields, shared by the capture and by fill's
# element lookup, so a field's (form, field) index means the same
# element in both. Inputs outside any <form> form one extra group.
FIELD_WALK_JS = r"""function () {
  var keep = function (el) {
    return /^(INPUT|SELECT|TEXTAREA)$/.test(el.tagName) &&
      String(el.type || "").toLowerCase() !== "hidden";
  };
  var groups = [];
  Array.prototype.forEach.call(document.forms, function (f) {
    groups.push([f, Array.prototype.filter.call(f.elements, keep)]);
  });
  var loose = Array.prototype.filter.call(
    document.querySelectorAll("input, select, textarea"),
    function (el) { return !el.form && keep(el); });
  if (loose.length) groups.push([null, loose]);
  return groups;
}"""

FORMS_JS = r"""(function () {
  var label = function (el) {
    var t = "";
    if (el.labels && el.labels.length)
      t = el.labels[0].innerText || el.labels[0].textContent || "";
    t = t.trim();
    if (!t) t = (el.getAttribute("aria-label") || "").trim();
    if (!t) t = (el.getAttribute("placeholder") || "").trim();
    return t.replace(/\s+/g, " ").slice(0, 120);
  };
  return (WALK)().map(function (g) {
    return {action: g[0] ? (g[0].action || "") : "",
            inputs: g[1].map(function (el) {
              return {name: el.name || el.id || "",
                      type: String(el.type || "").toLowerCase(),
                      autocomplete: el.getAttribute("autocomplete") || "",
                      label: label(el)};
            })};
  });
})()""".replace("WALK", FIELD_WALK_JS)

NETWORK_JS = r"""(function () {
  var out = [];
  performance.getEntriesByType("navigation").forEach(function (e) {
    out.push({url: e.name, status: e.responseStatus || null, mime: "",
              kind: "document"});
  });
  performance.getEntriesByType("resource").forEach(function (e) {
    if (e.initiatorType === "fetch" || e.initiatorType === "xmlhttprequest")
      out.push({url: e.name, status: e.responseStatus || null, mime: "",
                kind: "xhr"});
  });
  return out.slice(0, 200);
})()"""

MARKERS_JS = r"""(function () {
  var clean = function (t) { return (t || "").trim().replace(/\s+/g, " "); };
  var flutter = !!(window.flutter || window._flutter ||
    document.querySelector("flutter-view, flt-glass-pane, flt-scene-host"));
  if (!flutter) {
    var all = document.getElementsByTagName("*");
    for (var i = 0; i < all.length && i < 5000; i++)
      if (all[i].tagName.indexOf("FLT-") === 0) { flutter = true; break; }
  }
  var out_re = /\b(sign|log)[\s-]*out\b/i, signout = null;
  var ctl = document.querySelectorAll(
    "a, button, [role=button], [role=menuitem]");
  for (var j = 0; j < ctl.length; j++) {
    var t = clean(ctl[j].innerText || ctl[j].getAttribute("aria-label"));
    if (t && t.length <= 40 && out_re.test(t)) { signout = t; break; }
  }
  var account = null;
  var who = document.querySelectorAll(
    '[data-testid*="account-name" i], [class*="account-name" i], ' +
    '[class*="user-name" i], [class*="username" i], ' +
    '[id*="account-name" i], [id*="user-name" i], ' +
    '[aria-label*="account menu" i]');
  for (var k = 0; k < who.length; k++) {
    var n = clean(who[k].innerText);
    if (n && n.length >= 2 && n.length <= 40 && !/\d{4,}/.test(n) &&
        !/sign|log|account|menu|profile|settings/i.test(n)) {
      account = n; break;
    }
  }
  return {has_canvas: !!document.querySelector("canvas"),
          flutter: flutter, signout_text: signout, account_name: account};
})()"""


def _frames(tree, main_host):
    out = []

    def walk(node):
        for child in node.get("childFrames") or []:
            frame = child.get("frame") or {}
            origin = frame.get("securityOrigin") or ""
            host = urlparse(origin).hostname or urlparse(
                frame.get("url") or "").hostname or ""
            out.append({"url": bare_url(frame.get("url") or ""),
                        "name": frame.get("name") or "",
                        "cross_origin": bool(host) and host != main_host})
            walk(child)
    walk(tree)
    return out


def _flatten_ax(nodes):
    """[{role, name, value}] for the capture, plus (role, name) ->
    [backendDOMNodeId] for a live click. Editable values are blanked."""
    flat, index = [], {}
    for node in nodes or []:
        if node.get("ignored"):
            continue
        role = str((node.get("role") or {}).get("value") or "")
        if role in ("InlineTextBox", ""):
            continue
        name = str((node.get("name") or {}).get("value") or "")
        value = (node.get("value") or {}).get("value")
        if role in EDITABLE_ROLES or value is None:
            value = ""
        flat.append({"role": role, "name": name[:200],
                     "value": str(value)[:200]})
        index.setdefault((role.lower(), name[:200]), []).append(
            node.get("backendDOMNodeId"))
        if len(flat) >= AX_NODE_CAP:
            break
    return flat, index


def gather_capture(page, requested_url, redirects=()):
    """Read the attached page into a pageops capture. Returns
    (capture, ax_index); the index stays in memory, never on disk."""
    loc = page.eval("({url: location.href, title: document.title})") or {}
    final_url = bare_url(loc.get("url") or requested_url)
    main_host = urlparse(final_url).hostname or ""
    tree = page.call("Page.getFrameTree").get("frameTree") or {}
    page.call("Accessibility.enable")
    ax_nodes = page.call("Accessibility.getFullAXTree").get("nodes") or []
    ax_tree, ax_index = _flatten_ax(ax_nodes)
    text = page.eval("document.body ? document.body.innerText.slice(0, "
                     f"{READ_TEXT_MAX}) : ''") or ""
    network = [dict(entry, url=bare_url(entry.get("url") or ""))
               for entry in (page.eval(NETWORK_JS) or [])]
    capture = {
        "url": bare_url(requested_url) or final_url,
        "final_url": final_url,
        "redirects": [bare_url(u) for u in redirects],
        "title": loc.get("title") or "",
        "captured_at": now_iso(),
        "frames": _frames(tree, main_host),
        "ax_tree": ax_tree,
        "forms": page.eval(FORMS_JS) or [],
        "text_sample": text[:READ_TEXT_MAX],
        "network": network,
        "markers": page.eval(MARKERS_JS) or {},
        "screenshot_taken": False,
    }
    return capture, ax_index


def navigate_and_settle(page, url, deadline):
    """Navigate the attached blank tab and wait for load plus a quiet
    SETTLE_S with no main-frame navigation (client-side redirects).
    Returns (main-frame URLs in commit order, loaded)."""
    page.call("Page.enable")
    main_id = ((page.call("Page.getFrameTree").get("frameTree") or {})
               .get("frame") or {}).get("id")
    page.take_events()
    nav = page.call("Page.navigate", {"url": url})
    if nav.get("errorText"):
        raise PageStop("navigation_failed",
                       f"the page did not load: {nav['errorText']}")
    seen, loaded, last_change = [], False, time.time()
    while time.time() < deadline:
        for event in page.take_events():
            method, params = event.get("method"), event.get("params") or {}
            if method == "Page.frameNavigated":
                frame = params.get("frame") or {}
                if frame.get("id") == main_id and not frame.get("parentId"):
                    if not seen or seen[-1] != frame.get("url"):
                        seen.append(frame.get("url") or "")
                        last_change = time.time()
            elif (method == "Page.navigatedWithinDocument"
                  and params.get("frameId") == main_id):
                seen.append(params.get("url") or "")
                last_change = time.time()
            elif method == "Page.loadEventFired":
                loaded = True
                last_change = max(last_change, time.time() - SETTLE_S / 2)
        if loaded and time.time() - last_change >= SETTLE_S:
            break
        page.pump(0.25)
    return seen, loaded


def find_tab(cdp, fragment, record):
    tabs = cdp_http(cdp, "/json/list", record) or []
    pages = [t for t in tabs if t.get("type") == "page"
             and fragment in (t.get("url") or "")]
    return pages[0] if pages else None


def attach_tab(cdp, tab, record):
    ws_url = tab.get("webSocketDebuggerUrl") or (
        CDP_BASE.replace("http://", "ws://") + "/devtools/page/"
        + tab["id"])
    return CdpLink(cdp, ws_url, record)


def live_tab_capture(fragment, record):
    """Attach to James's open tab whose URL contains `fragment` and
    capture it in place (no navigation, the tab is not closed).
    Returns (capture, ax_index, page link) or None when no tab matches."""
    cdp = _cdp_module()
    tab = find_tab(cdp, fragment, record)
    if tab is None:
        return None
    page = attach_tab(cdp, tab, record)
    try:
        capture, ax_index = gather_capture(page, tab.get("url") or "")
    except BaseException:
        page.close()
        raise
    record["tab"] = {"id": tab.get("id"), "opened_by_house": False}
    return capture, ax_index, page


def save_capture(capture, host, run_id) -> str:
    CAPTURES_DIR.mkdir(parents=True, exist_ok=True)
    os.chmod(CAPTURES_DIR, 0o700)
    safe = re.sub(r"[^A-Za-z0-9.-]", "_", host or "unknown")
    path = CAPTURES_DIR / f"{safe}-{run_id}.json"
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(capture, fh, indent=1)
        fh.write("\n")
    return str(path)


def read_capture_file(path, record) -> dict:
    record["tool_calls"] += 1
    try:
        capture = json.loads(Path(path).read_text())
    except (OSError, ValueError) as exc:
        raise PageStop("capture_unreadable",
                       f"cannot read the capture {path}: {exc}", 3)
    if not isinstance(capture, dict):
        raise PageStop("capture_unreadable",
                       f"{path} is not a capture (not a JSON object)", 3)
    return capture


def newest_capture(fragment, record):
    """The most recent saved capture whose URL contains `fragment`
    (any capture when no fragment). Returns (capture, path) or None."""
    files = sorted(CAPTURES_DIR.glob("*.json"),
                   key=lambda p: p.stat().st_mtime, reverse=True)
    for path in files:
        try:
            capture = json.loads(path.read_text())
        except (OSError, ValueError):
            continue
        if not isinstance(capture, dict):
            continue
        urls = (capture.get("url") or "") + " " + (
            capture.get("final_url") or "")
        if not fragment or fragment in urls:
            record["tool_calls"] += 1
            return capture, str(path)
    return None


# -- the book: draft cards -------------------------------------------------


def card_candidates(host):
    """The files find_card would read for this host, in its order."""
    names = [host]
    labels = host.split(".")
    if len(labels) > 2:
        names.append(".".join(labels[1:]))
    return [SITES_DIR / f"{name}.yaml" for name in names]


def recon_notes(rmap) -> list:
    walls = rmap.get("wall_signals") or {}
    notes = []
    if walls.get("challenge"):
        notes.append("Recon met a bot-check page.")
    if walls.get("captcha_frame"):
        notes.append("Recon saw a captcha frame.")
    if walls.get("login_wall"):
        notes.append("Recon was sent to a sign-in wall.")
    if rmap.get("app_kind") == "canvas":
        notes.append("Canvas app: the accessibility outline is thin.")
    return notes


def write_draft_card(host, rmap, capture) -> dict:
    """A draft card for a host with none. Never overwrites: any card
    file find_card could read (readable or not) blocks the draft."""
    card, path = find_card(host)
    if card is not None:
        return {"written": False, "path": str(path),
                "why": "a card is already on file"}
    for cand in card_candidates(host):
        if cand.exists():
            return {"written": False, "path": str(cand),
                    "why": "a card file exists (not readable here)"}
    text = pageops.draft_card_yaml(
        host, dict(rmap, captured_at=capture.get("captured_at"),
                   final_url=bare_url(rmap.get("final_url") or "")),
        recon_notes(rmap))
    target = SITES_DIR / f"{host}.yaml"
    SITES_DIR.mkdir(parents=True, exist_ok=True)
    try:
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return {"written": False, "path": str(target),
                "why": "a card appeared while recon ran"}
    with os.fdopen(fd, "w") as fh:
        fh.write(text)
    return {"written": True, "path": str(target), "why": "draft from recon"}


# -- matching and reading ----------------------------------------------------


def pick_unique(items, wanted, key):
    """Exact, then case-blind exact, then unique prefix. Returns
    (item, tier, ambiguous_matches)."""
    low = wanted.casefold()
    tiers = (("exact", lambda v: v == wanted),
             ("case-insensitive", lambda v: v.casefold() == low),
             ("prefix", lambda v: v.casefold().startswith(low)))
    for tier, test in tiers:
        hits = [item for item in items if test(key(item) or "")]
        if len(hits) == 1:
            return hits[0], tier, []
        if hits:
            return None, tier, hits
    return None, None, []


_MONEY = r"\$?\s?((?:\d{1,3}(?:,\d{3})+|\d+)\.\d{2})\b"
_DATE = (r"(\d{1,2}/\d{1,2}/\d{2,4}|\d{4}-\d{2}-\d{2}|"
         r"(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Sept|Oct|Nov|Dec)"
         r"[a-z]*\.?\s+\d{1,2},?\s+\d{4})")
_BILL_AMOUNT = re.compile(
    r"(?:amount\s+due|total\s+due|balance(?:\s+due)?|current\s+balance)"
    r"[^\n$\d]{0,30}" + _MONEY, re.I)
_BILL_DUE = re.compile(r"\bdue(?:\s+(?:date|on|by))?\b[^\n\d]{0,25}?" + _DATE,
                       re.I)
_BILL_ENDING = re.compile(r"\bending(?:\s+in)?\s*[:#]?\s*[*xX•.\s]*(\d{4})\b",
                          re.I)
_BILL_MASKED = re.compile(
    r"\baccount(?:\s+(?:number|no\.?|#))?\s*[:#]?\s*[*xX•.]{2,}\s?(\d{4})\b",
    re.I)


def bill_from_text(text):
    """Best-effort bill read. A piece the text does not plainly state
    is None; nothing is guessed. None when no piece is found."""
    text = text or ""
    amount = _BILL_AMOUNT.search(text)
    due = _BILL_DUE.search(text)
    ending = _BILL_ENDING.search(text) or _BILL_MASKED.search(text)
    bill = {"amount": float(amount.group(1).replace(",", ""))
            if amount else None,
            "due": due.group(1) if due else None,
            "account_ending": ending.group(1) if ending else None}
    return bill if any(v is not None for v in bill.values()) else None


def text_diff_summary(before, after) -> str:
    if before == after:
        return "no text change"
    a, b = (before or "").splitlines(), (after or "").splitlines()
    for i in range(max(len(a), len(b))):
        x = a[i] if i < len(a) else None
        y = b[i] if i < len(b) else None
        if x != y:
            short = (lambda s: "(none)" if s is None else s.strip()[:80])
            return f"line {i + 1}: {short(x)!r} -> {short(y)!r}"
    return "whitespace-only change"


# -- the envelope ------------------------------------------------------------


def page_record(verb, url) -> dict:
    return {"house": VERDICT_FORMAT, "command": verb,
            "run_id": new_run_id(), "ts": now_iso(),
            "agent": caller_name(),
            "site": urlparse(url or "").hostname or "", "url": url,
            "ok": False, "outcome": "error", "reason": "",
            "tool_calls": 0, "screenshots": 0}


def set_page(record, capture):
    """Fill url and site from the capture when the caller gave none."""
    if not record.get("url"):
        record["url"] = capture.get("url") or capture.get("final_url")
    if not record.get("site"):
        record["site"] = urlparse(record["url"] or "").hostname or ""


def run_page_verb(record, body) -> int:
    """Run one page verb body, then journal and print the verdict.
    The journal record and the printed verdict are the same dict."""
    t_start = time.time()
    try:
        code = body(record)
    except PageStop as stop:
        record.update(ok=False, outcome=stop.outcome, reason=stop.reason)
        code = stop.code
    except KeyboardInterrupt:
        record.update(ok=False, outcome="error", reason="interrupted")
        code = 3
    except Exception as exc:
        record.update(ok=False, outcome="error",
                      reason=f"internal error: {type(exc).__name__}: "
                             f"{exc}"[:300])
        code = 3
    record["elapsed_ms"] = int((time.time() - t_start) * 1000)
    try:
        record["journal"] = write_journal(dict(record))
    except OSError as exc:
        record["journal"] = None
        record["journal_error"] = str(exc)
    print(f"house {record['command']}: {record['outcome']}: "
          f"{record['reason']}", file=sys.stderr)
    print(json.dumps(record))
    return code


def _need_pageops(verb) -> bool:
    if pageops is None:
        print(f"house {verb}: pageops.py is missing beside house.py "
              f"(run install.py)", file=sys.stderr)
        return False
    return True


# -- recon ---------------------------------------------------------------------


def recon_live(url, keep_tab, timeout_s, record) -> dict:
    """Open `url` in a fresh background tab this run owns, capture it,
    and close exactly that tab (unless keep_tab; then the ledger keeps
    it for house closetabs). Saves the capture to the book."""
    cdp = _cdp_module()
    version = cdp_http(cdp, "/json/version", record)
    browser = CdpLink(cdp, version["webSocketDebuggerUrl"], record)
    host = record["site"]
    tab_id, page = None, None
    try:
        tab_id = browser.call("Target.createTarget", {
            "url": "about:blank", "background": True}).get("targetId")
        if not tab_id:
            raise PageStop("tab_failed", "Chrome did not open a tab")
        ledger_update(host, tab_id, add=True)
        record["tab"] = {"id": tab_id, "opened_by_house": True}
        page = attach_tab(cdp, {"id": tab_id}, record)
        redirects, loaded = navigate_and_settle(
            page, url, time.time() + timeout_s)
        record["load_complete"] = loaded
        capture, _ = gather_capture(page, url, redirects[:-1])
    finally:
        if page:
            page.close()
        if tab_id and not keep_tab:
            try:
                browser.call("Target.closeTarget", {"targetId": tab_id})
                ledger_update(host, tab_id, add=False)
                record["tab"]["closed"] = True
            except Exception:
                record["tab"]["closed"] = False   # closetabs sweeps it
        elif tab_id:
            record["tab"]["closed"] = False
            record["tab"]["kept"] = True
        browser.close()
    record["capture_file"] = save_capture(capture, host, record["run_id"])
    return capture


def cmd_recon(args) -> int:
    if not _need_pageops("recon"):
        return 3
    if not args.from_capture and not (
            args.url and re.match(r"https?://", args.url)):
        print("house recon: give the page as a full https:// address "
              "(or --from-capture FILE)", file=sys.stderr)
        return 3
    record = page_record("recon", args.url)

    def body(record):
        book_changed = False
        if args.from_capture:
            capture = read_capture_file(args.from_capture, record)
            record.update(source="capture_file",
                          capture_file=str(Path(args.from_capture)))
        else:
            capture = recon_live(args.url, args.keep_tab, args.timeout,
                                 record)
            record["source"] = "live_tab"
            book_changed = True
        set_page(record, capture)
        host = record["site"]
        if not host:
            raise PageStop("no_host", "the page has no host name", 3)
        rmap = pageops.build_recon_map(capture)
        record["map"] = rmap
        record["card"] = write_draft_card(host, rmap, capture)
        book_changed = book_changed or record["card"]["written"]
        record["book_mirror"] = mirror_book() if book_changed else "unchanged"
        walls = [k for k, v in (rmap.get("wall_signals") or {}).items() if v]
        record.update(ok=True, outcome="mapped", reason=(
            f"mapped {host}: family {rmap['family']}, "
            f"{len(rmap['interactive'])} controls, "
            f"{len(rmap['forms'])} forms, {len(rmap['data_calls'])} data "
            f"calls, probe possible: {rmap['probe_possible']}"
            + (f", walls: {', '.join(walls)}" if walls else "")
            + ("; draft card written" if record["card"]["written"]
               else f"; card kept ({record['card']['why']})")))
        return 0

    return run_page_verb(record, body)


# -- read ------------------------------------------------------------------------


def cmd_read(args) -> int:
    if not _need_pageops("read"):
        return 3
    record = page_record("read", args.url)

    def body(record):
        if args.pixels:
            # The screenshot itself is the live view's business; this
            # phase records the escalation and still reads the text.
            record["pixels_requested"] = True
            record["screenshots"] = 1
        if args.from_capture:
            capture = read_capture_file(args.from_capture, record)
            record.update(source="capture_file",
                          capture_file=str(Path(args.from_capture)))
        else:
            live = live_tab_capture(args.url, record) if args.url else None
            if live:
                capture, _, page = live
                page.close()
                record["source"] = "live_tab"
            else:
                saved = newest_capture(args.url, record)
                if saved is None:
                    raise PageStop("no_page", (
                        "no open tab matches " + repr(args.url)
                        if args.url else "no --url was given")
                        + " and no saved capture matches; nothing to read")
                capture, path = saved
                record.update(source="saved_capture", capture_file=path)
        set_page(record, capture)
        rmap = pageops.build_recon_map(capture)
        text = (capture.get("text_sample") or "")[:READ_TEXT_MAX]
        bill = bill_from_text(text)
        record.update(title=rmap["title"], final_url=rmap["final_url"],
                      text=text, text_sample=text,
                      data_calls=rmap["data_calls"], bill=bill)
        record.update(ok=True, outcome="read", reason=(
            f"read {record['site'] or 'the page'} ({len(text)} chars of "
            f"text, {len(rmap['data_calls'])} data calls"
            + (", bill: " + ", ".join(
                f"{k} {'?' if v is None else v}" for k, v in bill.items())
               if bill else ", no bill seen")
            + (") from " + record["source"].replace("_", " "))))
        return 0

    return run_page_verb(record, body)


# -- click -----------------------------------------------------------------------


def click_backend_node(page, backend_id, record):
    """Accessibility node -> DOM node -> scroll into view -> mouse at
    the box center. A box that cannot be resolved is a named stop:
    pixel escalation belongs to read/recon, never a silent fallback."""
    try:
        if not backend_id:
            raise PageStop("box_unresolved",
                           "the control has no DOM node behind it")
        page.call("DOM.enable")
        page.call("DOM.resolveNode", {"backendNodeId": backend_id})
        page.call("DOM.scrollIntoViewIfNeeded",
                  {"backendNodeId": backend_id})
        quad = (page.call("DOM.getBoxModel", {"backendNodeId": backend_id})
                .get("model") or {}).get("content") or []
        if len(quad) != 8:
            raise PageStop("box_unresolved", "the control has no box")
        xs, ys = quad[0::2], quad[1::2]
        if max(xs) - min(xs) < 1 or max(ys) - min(ys) < 1:
            raise PageStop("box_unresolved", "the control's box is empty")
    except PageStop as stop:
        raise PageStop("box_unresolved",
                       f"could not place the click ({stop.reason}); "
                       f"nothing was clicked")
    x, y = sum(xs) / 4, sum(ys) / 4
    record["click_dispatched"] = True     # from here a click may land
    page.call("Input.dispatchMouseEvent",
              {"type": "mouseMoved", "x": x, "y": y})
    for kind in ("mousePressed", "mouseReleased"):
        page.call("Input.dispatchMouseEvent",
                  {"type": kind, "x": x, "y": y, "button": "left",
                   "clickCount": 1})


def wait_after_click(page, before):
    """Wait until the URL or title moved and the page is ready, or
    1.5 s of nothing, capped at CLICK_SETTLE_S."""
    start = time.time()
    while time.time() - start < CLICK_SETTLE_S:
        state = page.eval("({url: location.href, title: document.title, "
                          "ready: document.readyState})") or {}
        moved = (state.get("url"), state.get("title")) != before
        if moved and state.get("ready") == "complete":
            return
        if not moved and time.time() - start >= 1.5:
            return
        page.pump(0.25)


def cmd_click(args) -> int:
    if not _need_pageops("click"):
        return 3
    if not args.name.strip() or not args.role.strip():
        print("house click: --role and --name must not be empty",
              file=sys.stderr)
        return 3
    if not args.from_capture and not args.url:
        print("house click: give --url (a fragment of the open tab's "
              "address) or --from-capture FILE", file=sys.stderr)
        return 3
    record = page_record("click", args.url)
    record["target"] = {"role": args.role, "name": args.name}

    def body(record):
        page, ax_index = None, {}
        if args.from_capture:
            capture = read_capture_file(args.from_capture, record)
            record.update(source="capture_file",
                          capture_file=str(Path(args.from_capture)))
        else:
            live = live_tab_capture(args.url, record)
            if live is None:
                raise PageStop("no_page",
                               f"no open tab matches {args.url!r}; "
                               f"nothing was clicked")
            capture, ax_index, page = live
            record["source"] = "live_tab"
        try:
            return click_flow(record, capture, page, ax_index)
        finally:
            if page:
                page.close()

    def click_flow(record, capture, page, ax_index):
        set_page(record, capture)
        rmap = pageops.build_recon_map(capture)
        page_url = rmap["final_url"]
        role = args.role.strip().lower()
        same_role = [c for c in rmap["interactive"] if c["role"] == role]
        control, tier, many = pick_unique(same_role, args.name,
                                          lambda c: c["name"])
        if control is None:
            if many:
                raise PageStop("ambiguous_control", (
                    f"{len(many)} {role} controls match {args.name!r} "
                    f"({tier}): "
                    + ", ".join(repr(c["name"]) for c in many[:6])
                    + "; nothing was clicked"))
            raise PageStop("control_not_found", (
                f"no {role} control named {args.name!r} on {page_url}; "
                f"nothing was clicked"))
        record["control"] = {"role": control["role"],
                             "name": control["name"], "page": page_url}
        record["match"] = tier
        decision = pageops.gate_decide(control["role"], control["name"],
                                       page_url, ticket=None)
        record["gate"] = decision
        if not decision["allow"]:
            record.update(ok=False, outcome="refused_commit_gate", reason=(
                f"{control['role']} {control['name']!r} on {page_url} is a "
                f"commit control: {decision['reason']}; nothing was "
                f"clicked"))
            return 2
        if page is None:
            record.update(
                url_before=None, url_after=None, title_before=None,
                title_after=None, text_diff_summary=None, clicked=False,
                ok=True, outcome="would_click", reason=(
                    f"{control['role']} {control['name']!r} resolved "
                    f"({tier} match) and passed the gate; offline run, "
                    f"nothing was clicked"))
            return 0
        nodes = ax_index.get((control["role"], control["name"])) or []
        if len(nodes) != 1:
            raise PageStop("ambiguous_control", (
                f"the page has {len(nodes)} {control['role']} nodes named "
                f"{control['name']!r}; nothing was clicked"))
        before = (capture.get("final_url"), capture.get("title"))
        record.update(url_before=before[0], title_before=before[1],
                      clicked=False)
        click_backend_node(page, nodes[0], record)
        record["clicked"] = True
        wait_after_click(page, before)
        after, _ = gather_capture(page, capture.get("url") or "")
        record.update(
            url_after=after.get("final_url"),
            title_after=after.get("title"),
            text_diff_summary=text_diff_summary(
                capture.get("text_sample"), after.get("text_sample")),
            ok=True, outcome="clicked", reason=(
                f"clicked {control['role']} {control['name']!r}; "
                + ("the page moved to " + str(after.get("final_url"))
                   if after.get("final_url") != before[0]
                   else "same address")))
        return 0

    return run_page_verb(record, body)


# -- fill --------------------------------------------------------------------------


LOCATE_FIELD_JS = ("(function () { var g = (WALK)()[%d]; "
                   "return g ? (g[1][%d] || null) : null; })()")


def fill_live(page, field, fi, ii, value, record):
    """Focus the field, select what is there, insert the value as
    typed text (input events fire), then change. Verified by length;
    the value itself is never read back."""
    res = page.call("Runtime.evaluate", {
        "expression": LOCATE_FIELD_JS.replace("WALK", FIELD_WALK_JS)
        % (fi, ii), "returnByValue": False})
    oid = (res.get("result") or {}).get("objectId")
    if not oid:
        raise PageStop("field_not_found",
                       "the field is gone from the page; nothing was filled")
    seen = page.call_on(oid, "function () { return {name: this.name || "
                             "this.id || '', type: String(this.type || "
                             "'').toLowerCase()}; }") or {}
    if (seen.get("name"), seen.get("type")) != (field["name"],
                                                 field["type"]):
        raise PageStop("page_changed",
                       "the page changed since it was read; nothing was "
                       "filled")
    page.call("DOM.enable")
    page.call("DOM.focus", {"objectId": oid})
    page.call_on(oid, "function () { try { this.select(); } catch (e) {} }")
    page.call("Input.insertText", {"text": value})
    got = page.call_on(oid, "function () { this.dispatchEvent(new Event("
                            "'change', {bubbles: true})); "
                            "return String(this.value || '').length; }")
    record["filled_length"] = got
    if got != len(value):
        raise PageStop("fill_unverified", (
            f"the field holds {got} characters after the fill, not "
            f"{len(value)}; check the page"))


def cmd_fill(args) -> int:
    if not _need_pageops("fill"):
        return 3
    if not args.label.strip():
        print("house fill: --label must not be empty", file=sys.stderr)
        return 3
    if not args.from_capture and not args.url:
        print("house fill: give --url (a fragment of the open tab's "
              "address) or --from-capture FILE", file=sys.stderr)
        return 3
    value = args.value
    if value == "-":
        value = sys.stdin.readline().rstrip("\n")
    record = page_record("fill", args.url)
    record.update(target={"label": args.label}, value_length=len(value))

    def body(record):
        page = None
        if args.from_capture:
            capture = read_capture_file(args.from_capture, record)
            record.update(source="capture_file",
                          capture_file=str(Path(args.from_capture)))
        else:
            live = live_tab_capture(args.url, record)
            if live is None:
                raise PageStop("no_page",
                               f"no open tab matches {args.url!r}; "
                               f"nothing was filled")
            capture, _, page = live
            record["source"] = "live_tab"
        try:
            return fill_flow(record, capture, page)
        finally:
            if page:
                page.close()

    def fill_flow(record, capture, page):
        set_page(record, capture)
        fields = [(fi, ii, field)
                  for fi, form in enumerate(capture.get("forms") or [])
                  for ii, field in enumerate(form.get("inputs") or [])]
        hit, tier, many, via = None, None, [], None
        for key in ("label", "name"):
            hit, tier, many = pick_unique(
                fields, args.label, lambda f, key=key: f[2].get(key) or "")
            if hit or many:
                via = key
                break
        if hit is None:
            if many:
                raise PageStop("ambiguous_field", (
                    f"{len(many)} fields match {args.label!r} by {via} "
                    f"({tier}); nothing was filled"))
            raise PageStop("field_not_found", (
                f"no field labeled or named {args.label!r}; nothing was "
                f"filled"))
        fi, ii, field = hit
        field = {k: field.get(k) or "" for k in
                 ("name", "type", "label", "autocomplete")}
        password = field["type"].lower() == "password"
        record.update(field=dict(field, form_index=fi, field_index=ii),
                      match=f"{via} {tier}", password_field=password,
                      gate={"allow": True,
                            "reason": "a fill is never a commit"})
        if field["type"].lower() not in FILLABLE_TYPES:
            raise PageStop("not_text_field", (
                f"the field {args.label!r} is a {field['type']} field, "
                f"not one that takes typed text; nothing was filled"))
        what = ("password field" if password
                else f"{field['type'] or 'text'} field")
        if page is None:
            record.update(filled=False, ok=True, outcome="would_fill",
                          reason=(f"{what} {args.label!r} resolved "
                                  f"({via} {tier} match); offline run, "
                                  f"nothing was filled ({len(value)} "
                                  f"characters would go in)"))
            return 0
        record["filled"] = False
        fill_live(page, field, fi, ii, value, record)
        record.update(filled=True, ok=True, outcome="filled", reason=(
            f"filled the {what} {args.label!r} with {len(value)} "
            f"characters (verified by length)"))
        return 0

    return run_page_verb(record, body)


# ------------------------------------------------- driver child process


def driver_child(name: str, trace_path: str, driver_args: list) -> int:
    """Run a driver in this process with timing hooks around its own
    helpers. The driver files are not modified; only the names they
    look up (sleep, drive, inp, ev, fresh_tab) are wrapped."""
    try:
        import ctypes
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)   # die with house
    except Exception:
        pass
    if name not in DRIVERS:
        print(json.dumps({"error": f"unknown driver {name}"}))
        return 3
    trace = open(trace_path, "a", buffering=1)
    t_zero = time.time()

    def emit(kind, started, **detail):
        trace.write(json.dumps(dict(
            {"at_ms": int((started - t_zero) * 1000), "kind": kind,
             "ms": int((time.time() - started) * 1000)}, **detail)) + "\n")

    sys.path.insert(0, str(HERE))
    sys.argv = [DRIVERS[name]] + list(driver_args)
    try:
        import importlib
        mod = importlib.import_module(name)

        class TimedTime:
            def __getattr__(self, attr):
                return getattr(time, attr)

            @staticmethod
            def sleep(seconds):
                started = time.time()
                time.sleep(seconds)
                emit("sleep", started)

        mod.time = TimedTime()
        real_drive, real_inp = mod.drive, mod.inp
        real_ev, real_tab = mod.ev, mod.fresh_tab
        real_connect = mod.cdp.connect

        def drive(steps):
            started = time.time()
            result = real_drive(steps)
            done = result.get("steps") or []
            emit("pointer", started, ok=bool(result.get("ok")),
                 steps=[{"do": s.get("do"), "ms": s.get("ms"),
                         "ok": s.get("ok"),
                         "note": str(s.get("note", ""))[:80]}
                        for s in done] or [s.get("do") for s in steps],
                 error=result.get("error"))
            return result

        def inp(actions):
            started = time.time()
            result = real_inp(actions)
            emit("input", started, actions=[a.get("do") for a in actions])
            return result

        def ev(ws, expr):
            started = time.time()
            try:
                return real_ev(ws, expr)
            finally:
                emit("page", started)

        def fresh_tab(*a, **kw):
            started = time.time()
            try:
                return real_tab(*a, **kw)
            finally:
                emit("tab", started)

        def connect(ws_url):
            started = time.time()
            try:
                return real_connect(ws_url)
            finally:
                emit("page", started, what="connect")

        mod.drive, mod.inp, mod.ev, mod.fresh_tab = drive, inp, ev, fresh_tab
        mod.cdp.connect = connect
        return int(mod.main() or 0)
    except SystemExit as exc:
        return exc.code if isinstance(exc.code, int) else 1
    except Exception as exc:
        # Same promise the drivers make when run directly: a crash
        # still yields a verdict line, never a bare traceback.
        print(json.dumps({"found": False, "ready": False,
                          "submitted": False,
                          "error": f"unhandled {type(exc).__name__}: "
                                   f"{exc}"[:300]}))
        return 1


# ------------------------------------------------------------ main


# ------------------------------------------------------------ tickets
#
# Phase 6: approval tickets and the guarded pay verb. The rules live
# in tickets.py; these commands are the front door only. A ticket is
# minted from James's yes, names one biller and one exact amount,
# expires in 60 minutes, and is single-use. The pay verb re-reads
# the amount at pay time and refuses on a one-cent difference.


def cmd_ticket(args) -> int:
    if _tickets is None:
        print("house ticket: tickets.py is not beside house.py",
              file=sys.stderr)
        return 3
    if args.ticket_command == "new":
        try:
            cents = _tickets.parse_amount(args.amount)
        except (TypeError, ValueError) as exc:
            print(f"house ticket new: bad amount: {exc}",
                  file=sys.stderr)
            return 3
        ticket = _tickets.create_ticket(
            args.host, cents, args.yes_text,
            created_by=args.by or caller_name())
        print(f"ticket {ticket['id']}: {ticket['host']} "
              f"${_tickets.format_amount(ticket['amount_cents'])}, "
              f"expires {ticket['expires_at']}")
        return 0
    if args.ticket_command == "list":
        rows = _tickets.list_tickets()
        if not rows:
            print("no tickets")
            return 0
        for t in rows:
            print(f"{t['id']}  {t['host']}  "
                  f"${_tickets.format_amount(t['amount_cents'])}  "
                  f"{t['status']}  expires {t['expires_at']}")
        return 0
    ticket = _tickets.load_ticket(args.id)
    if ticket is None:
        print(f"house ticket show: no such ticket: {args.id}",
              file=sys.stderr)
        return 2
    print(json.dumps(ticket, indent=1))
    return 0


def _pay_commit(host, ticket_id=None, page_url=None, control=None,
                amount_cents=None):
    """The live pay executor: the commit click.

    The gate decision is made ONCE, in cmd_pay (via guarded_pay's
    gate argument), while the ticket is still open and before it is
    spent. By the time this runs the ticket is spent and the decision
    is already made and journaled, so the executor click never
    re-validates the ticket: it must not call gate_decide or
    gate_check (they would refuse the spent ticket). While pageops
    (Phase 4) is absent it can only refuse.

    NOTE: live pay grading happens later, with Five and a real
    ticket from James. Nothing in the build lane runs this path.
    """
    try:
        import pageops  # noqa: F401  (Phase 4 module, not yet merged)
    except ImportError:
        raise _tickets.Refused(
            "live pay executor unavailable: pageops not present")
    raise _tickets.Refused(
        "live pay executor unavailable: click not wired until live "
        "grading")


def _pay_sign_in(args, record):
    """Ensure the host is signed in by reusing cmd_login (probe first,
    login only if needed). Returns None when signed in, else a reason."""
    card, _ = find_card(args.host)
    url = ((card or {}).get("entry_url")
           or (card or {}).get("signed_in", {}).get("probe_url"))
    account = args.account or (card or {}).get("account")
    if not url or not account:
        return ("cannot sign in: the card for "
                f"{args.host} has no entry_url or --account was not given")
    login_args = argparse.Namespace(
        url=url, url_flag=None, account=account, submit=True,
        map_only=False, keep_tab=True, raise_chrome=args.raise_chrome,
        wait=args.wait, timeout=args.timeout, json=False)
    code = cmd_login(login_args)
    record["sign_in_exit"] = code
    return None if code == 0 else f"sign-in did not complete (exit {code})"


def _live_amount_cents(host):
    """Exact integer cents of the amount due on James's open tab for
    `host`. Reads in place (no navigation), never closes the tab, and
    uses no float arithmetic. Raises tickets.Refused when it cannot read."""
    scratch = {"tool_calls": 0}
    live = live_tab_capture(host, scratch)
    if live is None:
        raise _tickets.Refused(
            f"amount not read from the page: no open tab for {host}")
    capture, _, page = live
    try:
        text = (capture or {}).get("text_sample") or ""
        match = _BILL_AMOUNT.search(text)
        if match is None:
            raise _tickets.Refused(
                "amount not read from the page: no amount due found on "
                "the page")
        try:
            return _tickets.parse_amount(match.group(1))
        except (TypeError, ValueError):
            raise _tickets.Refused(
                "amount not read from the page: "
                f"{match.group(1)!r} is not an amount")
    finally:
        page.close()


def cmd_pay(args) -> int:
    if _tickets is None:
        print("house pay: tickets.py is not beside house.py",
              file=sys.stderr)
        return 3
    t_start = time.time()
    record = {
        "house": VERDICT_FORMAT, "command": "pay",
        "run_id": (datetime.now().strftime("%Y%m%d-%H%M%S") + "-"
                   + uuid.uuid4().hex[:6]),
        "ts": now_iso(), "agent": caller_name(), "site": args.host,
        "ticket": args.ticket, "dry_run": bool(args.dry_run),
        "ok": False, "outcome": "error", "reason": "",
    }

    def finish(code):
        record["elapsed_ms"] = int((time.time() - t_start) * 1000)
        try:
            record["journal"] = write_journal(record)
        except OSError as exc:
            record["journal"] = None
            record["journal_error"] = str(exc)
        print(f"house pay: {record['outcome']}: {record['reason']}",
              file=sys.stderr)
        print(json.dumps(record))
        return code

    page = None
    if args.page_fixture:
        try:
            page = json.loads(Path(args.page_fixture).read_text())
        except (OSError, ValueError) as exc:
            record.update(outcome="refused",
                          reason=f"page fixture unreadable: {exc}")
            return finish(2)
        if str(page.get("host") or "").lower() != args.host.lower():
            record.update(
                outcome="refused",
                reason=(f"page fixture is for {page.get('host')}, "
                        f"not {args.host}"))
            return finish(2)

    page_url = (page or {}).get("url") or f"https://{args.host}/"
    read_cents = [None]

    def read_amount():
        cents = _read_amount()
        read_cents[0] = cents
        return cents

    def _read_amount():
        if page is None:
            return _live_amount_cents(args.host)
        raw = page.get("amount")
        if raw is None:
            raise _tickets.Refused(
                "amount not read from the page: the fixture has none")
        try:
            return _tickets.parse_amount(str(raw))
        except (TypeError, ValueError):
            raise _tickets.Refused(
                f"amount not read from the page: {raw!r} is not an "
                f"amount")

    def commit():
        return _pay_commit(
            args.host, ticket_id=args.ticket,
            page_url=page_url,
            control=(page or {}).get("control"),
            amount_cents=read_cents[0])

    if not args.dry_run:
        # A real pay: the executor must exist BEFORE the ticket is
        # spent (guarded_pay spends before the click), and nothing may be
        # clicked, not even a login, without it.
        try:
            import pageops  # noqa: F401
        except ImportError:
            record.update(
                outcome="refused",
                reason="live pay executor unavailable: pageops not "
                       "present")
            return finish(2)
        if page is None:
            why = _pay_sign_in(args, record)
            if why:
                record.update(outcome="refused", reason=why)
                return finish(1)

    def gate(amount_cents):
        # The one gate decision, made while the ticket is still open.
        check = _tickets.gate_check(args.ticket, page_url, amount_cents)
        return None if check["allow"] else check["reason"]

    try:
        result = _tickets.guarded_pay(
            args.ticket, args.host, read_amount, commit,
            dry_run=bool(args.dry_run), gate=gate)
    except _tickets.Refused as exc:
        record.update(outcome="refused", reason=exc.reason)
        return finish(2)
    record["pay_result"] = result
    if result.get("ok") and result.get("dry_run"):
        record.update(
            ok=True, outcome="dry_run_ok",
            reason=("ticket valid and the page amount matches to "
                    "the cent; dry run, nothing was clicked and "
                    "the ticket is unspent"))
        return finish(0)
    if result.get("ok"):
        record.update(
            ok=True, outcome="paid",
            reason=(f"paid "
                    f"${_tickets.format_amount(result['amount_cents'])} "
                    f"on {args.host}; ticket spent"))
        return finish(0)
    if "refused" in result:
        record.update(outcome="refused", reason=result["refused"])
        return finish(2)
    record.update(outcome="error",
                  reason=result.get("error", "the pay step failed"))
    return finish(1)


def main() -> int:
    if len(sys.argv) >= 4 and sys.argv[1] == "_driver":
        rest = sys.argv[4:]
        if rest[:1] == ["--"]:
            rest = rest[1:]
        return driver_child(sys.argv[2], sys.argv[3], rest)
    ensure_session_env()
    parser = argparse.ArgumentParser(
        prog="house",
        description="The front door to James's PC desktop. Runs on the "
                    "PC; from elsewhere use: hnode run pc -- house ...")
    parser.add_argument("--version", action="version",
                        version=f"house {HOUSE_VERSION}")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("doctor", help="is the stack ready, and if not, why")
    p.add_argument("--json", action="store_true",
                   help="one JSON line instead of the plain report")

    p = sub.add_parser(
        "login", help="saved-login sign-in (maps only, unless --account)")
    p.add_argument("url", nargs="?", help="the site's sign-in page")
    p.add_argument("--url", dest="url_flag", help=argparse.SUPPRESS)
    p.add_argument("--account",
                   help="the saved login to fill; without it the run "
                        "only maps what Chrome offers")
    p.add_argument("--submit", action="store_true",
                   help="press the site's submit button after a "
                        "verified fill")
    p.add_argument("--map-only", action="store_true",
                   help="list the saved logins, pick nothing")
    p.add_argument("--keep-tab", action="store_true",
                   help="leave the signed-in tab open so the caller "
                        "can read the page; close it afterwards with "
                        "house closetabs")
    p.add_argument("--raise", dest="raise_chrome", action="store_true",
                   help="let house bring Chrome to the front if it is "
                        "minimized or covered")
    p.add_argument("--wait", type=float, default=0, metavar="S",
                   help="wait up to S seconds for the desktop lease and "
                        "for the keyboard and mouse to go quiet")
    p.add_argument("--timeout", type=float, default=100, metavar="S",
                   help="time budget for the drivers (default 100; "
                        "hnode run cuts a command off at 120)")

    sub.add_parser("closetabs",
                   help="close tabs the login tools kept open "
                        "(--keep-tab); never your own tabs")

    p = sub.add_parser("freshstart", help="report desktop obstructions and tool tabs")
    p.add_argument("--fix", action="store_true",
                   help="close covering non-Chrome windows and leftover tool tabs")

    p = sub.add_parser("note", help="add a dated note to a site card")
    p.add_argument("host", help="the site's host, as on its card file")
    p.add_argument("text", help="the note, in plain words")

    capture_help = ("run offline on a saved capture JSON; no browser is "
                    "touched")
    p = sub.add_parser("recon", help="map a page: frames, controls, forms, "
                                     "data calls; draft a card")
    p.add_argument("url", nargs="?", help="the page, as a full address")
    p.add_argument("--from-capture", metavar="FILE", help=capture_help)
    p.add_argument("--keep-tab", action="store_true",
                   help="leave recon's tab open (house closetabs closes "
                        "it later)")
    p.add_argument("--timeout", type=float, default=45, metavar="S",
                   help="longest wait for the page to load (default 45)")

    p = sub.add_parser("read", help="text-first read of a page (bill "
                                    "amount, due date, account ending)")
    p.add_argument("--url", help="a fragment of the open tab's address")
    p.add_argument("--from-capture", metavar="FILE", help=capture_help)
    p.add_argument("--pixels", action="store_true",
                   help="record a screenshot escalation (the only "
                        "pixel path)")

    p = sub.add_parser("click", help="click one control by role and name "
                                     "(commit gate first)")
    p.add_argument("--role", required=True, help="e.g. button, link")
    p.add_argument("--name", required=True, help="the control's name")
    p.add_argument("--url", help="a fragment of the open tab's address")
    p.add_argument("--from-capture", metavar="FILE", help=capture_help)

    p = sub.add_parser("fill", help="set one form field by label or name")
    p.add_argument("--label", required=True, help="the field's label "
                                                  "(or name)")
    p.add_argument("--value", required=True,
                   help="the text to put in; - reads one line from stdin. "
                        "Never printed or journaled, only its length")
    p.add_argument("--url", help="a fragment of the open tab's address")
    p.add_argument("--from-capture", metavar="FILE", help=capture_help)
    p = sub.add_parser(
        "ticket", help="approval tickets for paying (Phase 6)")
    tsub = p.add_subparsers(dest="ticket_command", required=True)
    tp = tsub.add_parser("new", help="mint a ticket from James's yes")
    tp.add_argument("--host", required=True,
                    help="the biller's host, as on its card file")
    tp.add_argument("--amount", required=True,
                    help="the exact amount, e.g. 57.00")
    tp.add_argument("--yes-text", required=True,
                    help="the exact text of James's yes")
    tp.add_argument("--by", help="who minted it (default: the caller)")
    tsub.add_parser("list", help="list tickets, newest state first")
    tp = tsub.add_parser("show", help="show one ticket as JSON")
    tp.add_argument("id", help="the ticket id")

    p = sub.add_parser(
        "pay", help="pay a bill under a ticket (guarded; amount read "
                    "from the open tab or a fixture)")
    p.add_argument("--host", required=True,
                   help="the biller's host, as on its card file")
    p.add_argument("--ticket", default=None, help="the ticket id")
    p.add_argument("--dry-run", action="store_true",
                   help="validate ticket and amount; click nothing")
    p.add_argument("--account",
                   help="the saved login to use if sign-in is needed")
    p.add_argument("--raise", dest="raise_chrome", action="store_true",
                   help="let house bring Chrome to the front")
    p.add_argument("--wait", type=float, default=0, metavar="S",
                   help="wait up to S seconds for the desktop lease")
    p.add_argument("--timeout", type=float, default=100, metavar="S",
                   help="time budget for the sign-in drivers")
    p.add_argument("--page-fixture",
                   help="offline mock page as JSON (host, amount, "
                        "control) to evaluate against")
    p = sub.add_parser("cards", help="manage the shipped Shield and "
                                     "desktop cards in the book")
    p.add_argument("action", choices=["sync"])
    p.add_argument("--source", metavar="DIR",
                   help="card source folder (default: book-cards next to "
                        "house.py)")

    p = sub.add_parser("tools", help="list the typed house tools")
    p.add_argument("--json", action="store_true",
                   help="one JSON line with registry metadata")

    p = sub.add_parser("call", help="call a typed house tool")
    p.add_argument("tool", help="tool name from house tools")
    p.add_argument("--args", required=True, metavar="JSON",
                   help="arguments as a JSON object")
    p.add_argument("--dry-run", action="store_true",
                   help="describe the work without executing anything")
    p.add_argument("--json", action="store_true",
                   help="print one JSON verdict line (also the default)")

    args = parser.parse_args()
    if args.command in ("tools", "call"):
        import house_tools
        if args.command == "tools":
            tools = house_tools.list_tools()
            if args.json:
                print(json.dumps(tools))
            else:
                for tool in tools:
                    print(f"{tool['name']:<18} {tool['surface']:<8} "
                          f"{tool['summary']}")
            return 0
        try:
            raw = json.loads(args.args)
            verdict = house_tools.dispatch(args.tool, raw, args.dry_run)
        except (ValueError, house_tools.ToolError) as exc:
            verdict = {"tool": args.tool, "ok": False,
                       "dry_run": args.dry_run, "error": str(exc)}
        print(json.dumps(verdict))
        return 0 if verdict["ok"] else 1
    if args.command == "cards":
        return cmd_cards(args)
    if args.command == "doctor":
        return cmd_doctor(args)
    if args.command == "note":
        return cmd_note(args)
    if args.command == "closetabs":
        return cmd_closetabs(args)
    if args.command == "freshstart":
        return cmd_freshstart(args)
    verbs = {"recon": cmd_recon, "read": cmd_read, "click": cmd_click,
             "fill": cmd_fill}
    if args.command in verbs:
        return verbs[args.command](args)
    if args.command == "ticket":
        return cmd_ticket(args)
    if args.command == "pay":
        return cmd_pay(args)
    return cmd_login(args)


if __name__ == "__main__":
    sys.exit(main())
