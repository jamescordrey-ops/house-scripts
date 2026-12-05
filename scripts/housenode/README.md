# House node network

Direct agent access to James's machines, built 2026-11-08 (pilot:
ThinkCentre + PC). One small stdlib-only Python service per box;
Five, Hermes, and dsh call it over Tailscale/LAN with per-agent
tokens instead of chaining SSH sessions.

## Pieces

- `housenode.py` — the service. Port 8910. State and audit log in
  `~/.local/share/housenode/`; jobs run detached there and survive
  client disconnects and service restarts (KillMode=process).
- `hnode.py` — the client CLI. Config at `~/.housenode/client.json`
  (that agent's own token + node URLs). Never commit a real config.
- `housenode.service` — systemd user unit. Enable linger so it runs
  without an interactive login.
- Tokens live in `~/.config/housenode/agents.json` (mode 600) on each
  node: {"agents": {"five|hermes|dsh|node|...": "<token>"}}. Tokens
  are the VALUES, so listing the file's keys shows names only. The
  "node" token is shared by the boxes for box-to-box file fetch. The
  old shape ({"tokens": {"<token>": "<name>"}}) is still read, with a
  warning, until `install.py` migrates the file (v0.4.1).
- `house.py` — the front door (PC only), installed as `house` on
  PATH. See "The front door" below.
- `install.py` — deploys all of the above from this folder. See
  "Install".

`hnode view pc frame` fetches the latest frame. With liveview running,
the PC serves JPEG at up to 30 fps. With liveview stopped, it serves a
Spectacle PNG and may reuse that shot for one second. After a node input
action the next fallback view takes a new shot. The response header
`X-Frame-Source` identifies the path. The filename does not select the format.

For short taps, `hnode input pc '[{"do":"click","button":"left"}]' --fast`
uses 4 ms between button or key events. The HTTP equivalent is
`{"actions":[{"do":"click","button":"left"}],"fast":true}` on `POST /input`.
Omit `--fast` for the usual ydotool timing. Input requests are sent once.

## Rules baked in

- Deletes move files to `~/.local/share/housenode/quarantine/`.
  Nothing is unlinked by the node.
- Every run, job, file write/fetch/delete, and service action is
  appended to `~/.local/share/housenode/audit.log` (no file contents,
  no tokens).
- Service actions go through systemctl (user scope direct, system
  scope via sudo -n).
- No internet exposure: the service is reached over Tailscale/LAN
  only; host firewalls limit sources to the home LAN + tailnet.

## The front door: `house` (Phase 1, PC only)

One command, on PATH on the PC, that checks its own preconditions and
says in plain words why it stopped. From another machine:
`hnode run pc -- house ...`.

    house doctor [--json]
    house login <url>                      map the saved logins, pick nothing
    house login <url> --account NAME       fill and verify, no submit
    house login <url> --account NAME --submit
        options: --raise   bring Chrome to the front if minimized/covered
                 --wait S  wait up to S s for the lease and a quiet desk
                 --timeout S  driver time budget (default 100)

- `house doctor` checks the node, this client's token, Chrome's debug
  port, the display, the live view, the input daemon, and whether
  James is at the PC (plus the Chrome window, the lease, and the
  install). Exit 0 unless something is broken.
- `house login` wraps `site_login.py` (every site). `login_pick.py` is
  the FSSA fallback only, and runs only when the general driver
  stopped BEFORE submitting; a failed submit is never retried.
- Preflight runs before any click and refuses, naming the reason, when
  the environment is wrong: node, token, Chrome, a locked or
  wrong-sized screen, a stale live view, the input daemon, real
  keyboard or mouse input (James is using the PC), or Chrome not being
  the front, maximized, uncovered window.
- The lease is a file lock (`~/.local/share/house/desktop.lease`): one
  driver of the desktop at a time. It frees itself if the holder dies.
- One verdict line (JSON) on stdout, a plain sentence on stderr.
  Fields: `ok`, `outcome` (mapped, ready, signed_in,
  submitted_unconfirmed, stopped, preflight_failed, lease_busy,
  error), `reason`, `stage`, `site`, `account`, `mode`, `driver`,
  `fallback_used`, `accounts_seen`, `submitted`, `login_confirmed`,
  `preflight`, `steps`, `driver_verdict`, `journal`.
  Exit codes: 0 done, 1 the driver stopped, 2 refused before any
  click, 3 usage error.
- Every run is written to `~/.local/share/house/journal/<month>/`
  (mode 600, never in this repo): the verdict plus per-step timings,
  including every sleep, pointer job, input call, and page call the
  driver made. Password lengths are reduced to filled / not filled
  before anything is printed or journaled.
- "Is James at the PC" reads only counters (USB keyboard/mouse traffic
  counts and built-in keyboard/touchpad interrupt counts) over a 1.5 s
  sample. It reads no keys and needs no privilege. Input sent through
  ydotool does not count. Bluetooth devices are not seen.

## Install

    python3 install.py            install or update, then verify
    python3 install.py --check    change nothing; exit 1 on drift
    python3 install.py --role vm  credential checks on the tunnel units

Roles: `pc` (node, live view, drive runner, hnode, login drivers,
`house`), `node` (the node only), `vm` (check only). Installed files
live in `~/.local/lib/housenode/`; `INSTALLED.json` there records the
source commit and file hashes, and `house doctor` reports hand edits.

Credentials: the installer checks that the token file, the client
config, and every `EnvironmentFile=` a unit names exist and are
owner-only, refuses any unit with a credential inline, and writes no
credential into a unit or into this repo. It migrates the token file
to the names-as-keys shape and keeps a mode-600 backup beside it.

First install on a new box (the installer does not create secrets):

    mkdir -p ~/.config/housenode
    # write agents.json (mode 600): {"agents": {"<name>": "<token>"}}
    python3 install.py --role node
    systemctl --user enable --now housenode.service
    sudo loginctl enable-linger "$USER"
