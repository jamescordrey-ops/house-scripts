#!/usr/bin/env bash
# Restore official ChatGPT 26.1111.21308 in James's PC distrobox.
# Host/user: Bazzite PC, bazzite. Requires network, podman, distrobox.
# Approval: James requested reverting native installation in chat.
# Preserve ~/.config/Codex. Close native app before using this script.
# Native launcher/install must be disabled separately to avoid two copies.
# Does not reboot, delete profile data, or alter system deployments.
# After running, verify the GUI with hnode view and process root/exe.
set -euo pipefail
mkdir -p "$HOME/Downloads/chatgpt-container"
package="$HOME/Downloads/chatgpt-container/chatgpt.deb"
url='https://persistent.oaistatic.com/codex-app-prod/linux/deb/pool/main/c/chatgpt/chatgpt_26.1111.21308_amd64.deb'
curl --proto '=https' --tlsv1.2 -fL -C - --retry 4 --retry-all-errors -o "$package" "$url"
python3 - "$package" <<'PY'
import hashlib, sys
with open(sys.argv[1], 'rb') as stream:
    digest = hashlib.file_digest(stream, 'sha256').hexdigest()
assert digest == '4b443bc557350a1b193bc2f1bae207c9ea3c9fb5d94f7c94a5d3dbaa8b552352', digest
print('Official repository SHA256 matches')
PY
if ! podman container exists chatgpt-deb; then
    distrobox create --yes --name chatgpt-deb --image docker.io/library/debian:stable-slim --no-entry
fi
distrobox enter --name chatgpt-deb -- true
podman exec --user root chatgpt-deb sh -lc "apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y '$package'"
distrobox enter --name chatgpt-deb -- distrobox-export --app chatgpt
export XDG_RUNTIME_DIR=/run/user/1000 DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus
kbuildsycoca6 --noincremental
python3 <<'PY'
import subprocess
env = subprocess.check_output(['systemctl', '--user', 'show-environment'], text=True)
args = ['systemd-run', '--user', '--collect', '--setenv=XDG_RUNTIME_DIR=/run/user/1000', '--setenv=DBUS_SESSION_BUS_ADDRESS=unix:path=/run/user/1000/bus']
args += ['--setenv=' + line for line in env.splitlines() if line.split('=', 1)[0] in {'DISPLAY', 'WAYLAND_DISPLAY', 'XAUTHORITY'}]
subprocess.run(args + ['/usr/bin/distrobox-enter', '--name', 'chatgpt-deb', '--', 'chatgpt'], check=True)
PY
podman exec chatgpt-deb dpkg-query -W chatgpt
