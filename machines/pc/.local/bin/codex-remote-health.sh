#!/bin/bash
# codex-remote-health: keep the Codex remote-control daemon up.
# The unit is a oneshot with RemainAfterExit, so systemd cannot see the
# daemon die. This check runs every 5 minutes from a user timer:
# - failed unit  -> reset and start it
# - active unit but no daemon process -> restart it
export XDG_RUNTIME_DIR=/run/user/1000
state=$(systemctl --user is-active codex-remote-control.service 2>/dev/null)
case "$state" in
  failed)
    systemctl --user reset-failed codex-remote-control.service || exit $?
    exec systemctl --user start codex-remote-control.service
    ;;
  active)
    pgrep -f "codex app-server --remote-control" >/dev/null \
      || exec systemctl --user restart codex-remote-control.service
    ;;
esac
exit 0
