#!/usr/bin/python3
"""install.py: deploy the house node and the `house` front door from
this repo folder onto this machine, so the live copy and the repo
cannot drift apart.

    python3 install.py            install (or update) and verify
    python3 install.py --check    change nothing; report what differs
    python3 install.py --role vm  check the VM tunnel units only

Roles (auto-detected; override with --role):
  pc    the node, live view, drive runner, hnode, the login drivers
        (cdp.py, site_login.py, login_pick.py) beside the node, the
        canary and its service and timer units (copied, never enabled
        or started here), and `house` on PATH. The machine that owns
        Chrome and the screen.
  node  the node only (ThinkCentre, handheld).
  vm    Five's VM. Nothing is copied: this role only runs the
        credential checks on the tunnel units, which are system units
        Five installs there.

Credentials (plan point D). This script never writes a credential into
a unit file or into anything the repo tracks, and it refuses to run
when a credential file is missing or readable by anyone but its owner:
  - the node's token file      ~/.config/housenode/agents.json
  - the hnode client config    ~/.housenode/client.json        (pc)
  - every EnvironmentFile= a unit in this role names
It also refuses to install any unit that carries a credential inline.
The token file is migrated in place to the names-as-keys shape
({"agents": {"<name>": "<token>"}}); a backup stays beside it, mode
600. No token is ever printed.

What it writes:
  ~/.local/lib/housenode/     node files, drivers, house.py, manifest
  ~/.local/bin/hnode          the client
  ~/.local/bin/house          a link to house.py                  (pc)
  ~/.config/systemd/user/     the user units, if they changed
A file that is replaced is first copied to
~/.local/lib/housenode/.backup/<time>/.
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path

from housenode import ensure_state_dir, state_home

REPO_DIR = Path(__file__).resolve().parent
LIB = Path.home() / ".local/lib/housenode"
BIN = Path.home() / ".local/bin"
UNIT_DIR = Path.home() / ".config/systemd/user"
AGENTS_FILE = Path(os.environ.get(
    "HOUSENODE_AGENTS", Path.home() / ".config/housenode/agents.json"))
CLIENT_FILE = Path(os.environ.get(
    "HOUSENODE_CLIENT", Path.home() / ".housenode/client.json"))

ROLES = {
    "node": {
        "lib": ["housenode.py", "capture_hold.py"],
        "units": ["housenode.service"],
        "creds": [AGENTS_FILE],
    },
    "pc": {
        "lib": ["housenode.py", "capture_hold.py", "drive.py", "liveview.py", "cdp.py",
                "site_login.py", "login_pick.py", "house.py", "abs_pointerd.py",
                "pageops.py", "canary.py", "recipes.py", "retirement.py",
                "tickets.py", "house_tools.py"],
        "units": ["housenode.service", "housenode-liveview.service",
                  "abs-pointerd.service", "house-canary.service",
                  "house-canary.timer"],
        "creds": [AGENTS_FILE, CLIENT_FILE],
    },
    "vm": {
        "lib": [],
        "units": ["housenode-tunnel-pc.service",
                  "housenode-tunnel-tc.service",
                  "housenode-tunnel-hh.service"],
        "creds": [],
    },
}
EXECUTABLE = {"house.py", "site_login.py"}
SECRET_NAME = re.compile(
    r"(TOKEN|SECRET|PASSW|PASSWORD|CREDENTIAL|API_?KEY|PROXY)", re.I)
URL_WITH_LOGIN = re.compile(r"[a-z][a-z0-9+.-]*://[^/\s:@]+:[^/\s@]+@", re.I)

problems = []
notes = []


def say(text):
    print(text)


def problem(text):
    problems.append(text)
    print(f"  PROBLEM  {text}")


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def owner_only(path: Path) -> bool:
    st = path.stat()
    return st.st_uid == os.getuid() and not (st.st_mode & 0o077)


def detect_role() -> str:
    if (LIB / "drive.py").exists() or (LIB / "house.py").exists():
        return "pc"
    if Path("/home/hatch").exists() and not (LIB / "housenode.py").exists():
        return "vm"
    return "node"


# ------------------------------------------------------ credentials


def check_credential_file(path: Path, why: str) -> None:
    if not path.exists():
        problem(f"{why}: {path} does not exist")
    elif not path.is_file():
        problem(f"{why}: {path} is not a regular file")
    elif not owner_only(path):
        problem(f"{why}: {path} must be owned by you and mode 600 "
                f"(it is {oct(path.stat().st_mode & 0o777)[2:]})")
    else:
        say(f"  ok       {why}: {path} exists, owner-only")


def unit_env_files(unit: Path) -> list:
    """Paths named by EnvironmentFile= lines (a leading '-' means
    optional to systemd; here every named file is required)."""
    home = None
    found = []
    for line in unit.read_text().splitlines():
        line = line.strip()
        if line.startswith("Environment=HOME="):
            home = line.split("HOME=", 1)[1].strip().strip('"')
        if line.startswith("EnvironmentFile="):
            found.append(line.split("=", 1)[1].strip().lstrip("-"))
    base = home or str(Path.home())
    return [Path(p.replace("%h", base)) for p in found]


def lint_unit(unit: Path) -> None:
    """Refuse a unit that carries a credential inline."""
    for number, line in enumerate(unit.read_text().splitlines(), 1):
        stripped = line.strip()
        if stripped.startswith("#"):
            continue
        if URL_WITH_LOGIN.search(stripped):
            problem(f"{unit.name} line {number} has a login inside a URL; "
                    f"move it to an EnvironmentFile")
        if stripped.startswith("Environment="):
            for pair in re.findall(r'(\w+)=("[^"]*"|\S*)',
                                   stripped.split("=", 1)[1]):
                if SECRET_NAME.search(pair[0]) and pair[1].strip('"'):
                    problem(f"{unit.name} line {number} sets {pair[0]} "
                            f"inline; move it to an EnvironmentFile")


def check_credentials(role: str) -> None:
    say("Credentials")
    spec = ROLES[role]
    for path in spec["creds"]:
        label = ("node token file" if path == AGENTS_FILE
                 else "hnode client config")
        check_credential_file(path, label)
    env_seen = False
    for name in spec["units"]:
        unit = REPO_DIR / name
        if not unit.exists():
            problem(f"unit {name} is missing from the repo folder")
            continue
        lint_unit(unit)
        for env_file in unit_env_files(unit):
            env_seen = True
            check_credential_file(env_file, f"env file for {name}")
    if not env_seen:
        say("  ok       no unit in this role names an EnvironmentFile")
    # Repo guard: no unit in the folder may carry a credential, whether
    # or not this role installs it.
    for unit in sorted(REPO_DIR.glob("*.service")):
        if unit.name not in spec["units"]:
            lint_unit(unit)
    if not any("inline" in p or "URL" in p for p in problems):
        say("  ok       no unit file carries a credential inline")


def token_shape() -> str:
    try:
        data = json.loads(AGENTS_FILE.read_text())
    except (OSError, ValueError):
        return "unreadable"
    if isinstance(data.get("agents"), dict) and data["agents"]:
        return "agents"
    if isinstance(data.get("tokens"), dict) and data["tokens"]:
        return "tokens"
    return "empty"


def migrate_tokens() -> bool:
    """Rewrite {"tokens": {token: name}} as {"agents": {name: token}}.
    Returns True when the file changed. Prints names only."""
    data = json.loads(AGENTS_FILE.read_text())
    old = data["tokens"]
    names = list(old.values())
    if len(set(names)) != len(names):
        problem("token file: one agent name has two tokens; fix it by "
                "hand before migrating (the new shape holds one each)")
        return False
    backup = AGENTS_FILE.with_name(
        AGENTS_FILE.name + ".bak-" + datetime.now().strftime("%Y%m%d-%H%M%S")
        + "-keyshape")
    fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as fh:
        fh.write(AGENTS_FILE.read_bytes())
    new = {k: v for k, v in data.items() if k != "tokens"}
    new["agents"] = {name: token for token, name in old.items()}
    tmp = AGENTS_FILE.with_name(AGENTS_FILE.name + ".install-tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as fh:
        json.dump(new, fh, indent=1)
        fh.write("\n")
    os.replace(tmp, AGENTS_FILE)
    say(f"  migrated token file: {len(names)} agents "
        f"({', '.join(sorted(names))}) now stored name -> token; "
        f"backup at {backup}")
    return True


# ------------------------------------------------------ files


def plan_copies(role: str) -> list:
    """[(source, destination, mode)] for this role."""
    copies = [(REPO_DIR / name, LIB / name,
               0o755 if name in EXECUTABLE else 0o644)
              for name in ROLES[role]["lib"]]
    if role == "pc" or (BIN / "hnode").exists():
        copies.append((REPO_DIR / "hnode.py", BIN / "hnode", 0o755))
    if role == "pc":
        cards_root = REPO_DIR / "book-cards"
        if cards_root.exists():
            for src in sorted(cards_root.rglob("*")):
                if src.is_file():
                    copies.append((src, LIB / "book-cards"
                                   / src.relative_to(cards_root), 0o644))
    return copies


def differs(src: Path, dst: Path, mode: int) -> bool:
    return (not dst.exists() or digest(src) != digest(dst)
            or (dst.stat().st_mode & 0o777) != mode)


def copy_file(src: Path, dst: Path, mode: int, backup_dir: Path) -> None:
    dst.parent.mkdir(parents=True, exist_ok=True)
    if dst.exists() and digest(src) != digest(dst):
        backup_dir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(dst, backup_dir / dst.name)
    tmp = dst.with_name(dst.name + ".install-tmp")
    shutil.copyfile(src, tmp)
    os.chmod(tmp, mode)
    os.replace(tmp, dst)


def repo_commit():
    try:
        head = subprocess.run(
            ["git", "-C", str(REPO_DIR), "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, timeout=10).stdout.strip()
        dirty = bool(subprocess.run(
            ["git", "-C", str(REPO_DIR), "status", "--porcelain", "--", "."],
            capture_output=True, text=True, timeout=10).stdout.strip())
        return head or "unknown", dirty
    except (OSError, subprocess.SubprocessError):
        return "unknown", False


def systemctl(*args) -> int:
    return subprocess.run(["systemctl", "--user", *args],
                          capture_output=True, text=True).returncode


def node_health(timeout_s: float = 12.0):
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(
                    "http://127.0.0.1:8910/health", timeout=2) as resp:
                return json.loads(resp.read())
        except (OSError, ValueError):
            time.sleep(0.5)
    return None


def client_token_accepted() -> bool:
    try:
        cfg = json.loads(CLIENT_FILE.read_text())
        req = urllib.request.Request(
            "http://127.0.0.1:8910/info",
            headers={"X-House-Token": cfg["token"]})
        with urllib.request.urlopen(req, timeout=5) as resp:
            return resp.status == 200
    except (OSError, ValueError, KeyError):
        return False


def repo_version() -> str:
    found = re.search(r'^VERSION = "([^"]+)"',
                      (REPO_DIR / "housenode.py").read_text(), re.M)
    return found.group(1) if found else "?"


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--role", choices=sorted(ROLES))
    parser.add_argument("--check", action="store_true",
                        help="change nothing; report what differs")
    parser.add_argument("--no-restart", action="store_true",
                        help="copy files but leave running services alone")
    args = parser.parse_args()
    role = args.role or detect_role()
    say(f"house install: role {role}, from {REPO_DIR}"
        + ("  (check only)" if args.check else ""))

    check_credentials(role)
    if role == "vm":
        say("Role vm: nothing is copied here. Five installs the tunnel "
            "units as system units on the VM.")
        if problems:
            say(f"\nNOT OK: {len(problems)} problem(s) above.")
            return 1
        say("\nOK: the tunnel units pass the credential checks.")
        return 0
    if problems:
        say(f"\nSTOPPED before copying anything: {len(problems)} "
            f"problem(s) above.")
        return 1

    say("Files")
    copies = plan_copies(role)
    changed = [(s, d, m) for s, d, m in copies if differs(s, d, m)]
    for src, dst, mode in copies:
        state = "update" if (src, dst, mode) in changed else "same  "
        say(f"  {state}   {dst}")
    link = BIN / "house"
    link_target = LIB / "house.py"
    link_ok = link.is_symlink() and Path(os.readlink(link)) == link_target
    if role == "pc":
        say(f"  {'same  ' if link_ok else 'update'}   {link} -> "
            f"{link_target}")
        if link.exists() and not link.is_symlink():
            problem(f"{link} exists and is not a link; move it aside")
    units = [(REPO_DIR / n, UNIT_DIR / n, 0o644)
             for n in ROLES[role]["units"]]
    units_changed = [(s, d, m) for s, d, m in units
                     if not d.exists() or digest(s) != digest(d)]
    for src, dst, _ in units:
        state = "update" if (src, dst, 0o644) in units_changed else "same  "
        say(f"  {state}   {dst}")
    shape = token_shape()
    say(f"Token file shape: "
        + {"agents": "tokens stored as values (current)",
           "tokens": "tokens stored as KEYS (legacy; will be migrated)",
           }.get(shape, shape))
    if shape in ("unreadable", "empty"):
        problem(f"token file {AGENTS_FILE} is {shape}")

    if args.check:
        drift = bool(changed or units_changed or shape != "agents"
                     or (role == "pc" and not link_ok))
        if problems:
            say(f"\nNOT OK: {len(problems)} problem(s) above.")
            return 1
        say("\nDRIFT: the installed copy differs from the repo."
            if drift else "\nOK: installed copy matches the repo.")
        return 1 if drift else 0
    if problems:
        say(f"\nSTOPPED before copying anything: {len(problems)} "
            f"problem(s) above.")
        return 1

    ensure_state_dir(state_home())
    backup_dir = LIB / ".backup" / datetime.now().strftime("%Y%m%d-%H%M%S")
    for src, dst, mode in changed:
        copy_file(src, dst, mode, backup_dir)
    if role == "pc" and not link_ok:
        if link.is_symlink():
            link.unlink()
        link.symlink_to(link_target)
    for src, dst, mode in units_changed:
        copy_file(src, dst, mode, backup_dir)
    if units_changed:
        systemctl("daemon-reload")
    commit, dirty = repo_commit()
    manifest = {
        "installed_at": datetime.now().astimezone().isoformat(
            timespec="seconds"),
        "role": role, "source": str(REPO_DIR), "commit": commit,
        "dirty": dirty,
        "files": {dst.name: digest(dst) for _, dst, _ in copies
                  if dst.parent == LIB},
    }
    (LIB / "INSTALLED.json").write_text(json.dumps(manifest, indent=1) + "\n")

    migrated = False
    if shape == "tokens":
        # Only after the node code that reads the new shape is in place.
        say("Token file")
        migrated = migrate_tokens()
        if problems:
            say("\nSTOPPED: token file not migrated; the node still "
                "reads the old shape.")
            return 1

    names = {dst.name for _, dst, _ in changed + units_changed}
    node_touched = (migrated or "capture_hold.py" in names or "housenode.py" in names
                    or "housenode.service" in names)
    live_touched = ("capture_hold.py" in names or "liveview.py" in names
                    or "housenode-liveview.service" in names)
    abs_touched = ("abs_pointerd.py" in names
                   or "abs-pointerd.service" in names)
    say("Services")
    if args.no_restart:
        if node_touched or live_touched or abs_touched:
            say("  --no-restart: the running services still use the old "
                "code until restarted")
    else:
        if node_touched:
            say("  restarting housenode.service (running jobs survive: "
                "KillMode=process)")
            systemctl("restart", "housenode.service")
        if live_touched:
            say("  restarting housenode-liveview.service")
            systemctl("restart", "housenode-liveview.service")
        if role == "pc":
            systemctl("daemon-reload")
            if abs_touched:
                systemctl("restart", "abs-pointerd.service")
            say("  enabling and starting abs-pointerd.service")
            if systemctl("enable", "--now", "abs-pointerd.service"):
                problem("could not enable/start abs-pointerd.service")
        if not (node_touched or live_touched or abs_touched):
            say("  nothing to restart")

    say("Verify")
    health = node_health()
    if not health:
        problem("the node does not answer on 127.0.0.1:8910 after install")
    else:
        want = repo_version()
        if health.get("version") != want and not args.no_restart:
            problem(f"the node reports v{health.get('version')}, the "
                    f"repo is v{want}")
        else:
            say(f"  ok       node answers (v{health.get('version')})")
        if role == "pc":
            if client_token_accepted():
                say("  ok       the node accepts this machine's client "
                    "token")
            else:
                problem("the node rejects this machine's client token")
    if role == "pc":
        found = shutil.which("house")
        if found and Path(found).resolve() == link_target.resolve():
            say(f"  ok       `house` is on PATH ({found})")
        else:
            problem(f"`house` is not on PATH (looked up: {found}); add "
                    f"{BIN} to PATH")
        for module in ("websocket", "numpy", "PIL", "gi"):
            ok = subprocess.run(
                ["/usr/bin/python3", "-c", f"import {module}"],
                capture_output=True).returncode == 0
            if not ok:
                problem(f"/usr/bin/python3 cannot import {module} "
                        f"(the drivers or house need it)")
    if problems:
        say(f"\nINSTALLED WITH PROBLEMS: {len(problems)} above.")
        return 1
    say(f"\nINSTALLED: {len(changed) + len(units_changed)} file(s) "
        f"updated, commit {commit}{' + uncommitted edits' if dirty else ''}."
        + (f" Replaced files were kept in {backup_dir}."
           if backup_dir.exists() else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
