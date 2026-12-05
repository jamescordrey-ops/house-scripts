#!/usr/bin/env bash
# chief-launcher.sh: the wake-router's launcher shim (deployed at
# ~/wake-router/chief-launcher.sh on the handheld; the router's
# WAKE_ROUTER_CHIEF_LAUNCHER points here for chief-continue routes).
# A router-launched chief must write its own ~/chief state and launch
# workers, which the driver's default workspace-write sandbox forbids,
# so chief-continue launches get the full-access sandbox appended.
# Worker launches never pass through this shim and keep the default.
exec "$HOME/house-scripts/scripts/chief-launch.sh" "$@" --sandbox danger-full-access
