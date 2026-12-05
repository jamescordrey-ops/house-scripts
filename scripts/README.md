# Shared scripts

Working scripts for the home stack, written by whichever agent solved the job.
Served from the ThinkCentre clone of this repo (/srv/golden/repo/scripts) and
readable by server, altagent, and Five over SSH. GitHub (via James's PC) is the
master copy: edits flow PC, push, then the ThinkCentre clone pulls.

Rules:
- Every script carries a header: what it does, which machine, when to use it,
  the date added, and which agent wrote it.
- Anything that restarts or stops something has a --dry-run mode.
- No secrets in scripts. Load them from the existing .env or vault spots.
- Scripts in this folder are NOT in the golden watchdog manifest; the watchdog
  never reverts them (they change too often). Only the golden files listed in
  watchdog/manifest.tsv are auto-restored.
- One exception to the ThinkCentre home: stack-reset.sh is hosted and run on
  James's PC, because it reboots the ThinkCentre mid-sequence. Its copy here is
  the reference; the live one is ~/stack-map/stack-reset.sh on the PC.
