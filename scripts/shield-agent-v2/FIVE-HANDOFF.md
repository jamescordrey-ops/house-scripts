# Shield v2 handoff to Five

## What was built

V2 is the normal playback route. ThinkCentre entry point: `/srv/archive/shield-agent/release-v2/shield_agent.py`. Bazzite PC resolver: `~/shield-agent-v2`. No golden file or Git checkout was changed.

- The dashboard at the existing address shows v2 progress and uses `POST /watcher/stop`. The old toggle endpoint is a stop-only compatibility alias. It cannot start the legacy watcher.
- The common watcher covers a direct playlist through its final item, single direct playback, and buffered remux preparation and streaming. Stopping a direct run leaves the video alone; stopping a buffered run closes its stream. The shared lock prevents two v2 routes from owning the Shield simultaneously.
- Added `attach_playlist.py --index N` to watch an existing direct session without relaunching. It verifies the title against the private manifest and refuses mismatches. Nonfinal items still need reliable title and duration. No manual launch or unrelated Shield app is watched automatically.
- Retired `shield-cue.service` with `/etc/systemd/system/shield-cue.service.d/90-retired.conf` and a condition on absent `/run/shield-legacy-allow`. Legacy command files and golden assets were retained; agents should no longer invoke them as the default. The ADB relay and watchdog were not changed.

## Test evidence

Hermes self-check: `python3 -B -W error -m unittest discover` ran 78 tests, with 77 passes, one legacy desktop VLC skip, and no failures. Added coverage for terminal-item monitoring, direct cancel, buffered status/stop state, and cancellation before origin I/O.

- Real six-item queue: all six saved sources returned HTTP 206 with readable bytes. Just Player used the source filename as its title. The first episode, Archer S1E7, played directly and naturally advanced to Bob’s Burgers S2E2. The dashboard showed item 2 of 6.
- Live dashboard stop returned `{'active': False, 'item': 2, 'total': 6, 'phase': 'stopped'}`. The same Bob’s Burgers session still reported PLAYING. The new watcher attached without relaunching it. The dashboard then returned `{"active": true, "item": 2, "total": 6, "phase": "loaded"}`. Later episode transitions were not observed for this queue at handoff.
- A manual systemd start request for the retired cue left it `inactive` with `ConditionResult=no`. Dashboard and watchdog were active, and nothing was listening on port 8901.
- The earlier live 57.7 GB buffered test and seek passed. The new buffered stop controls were tested locally, not by interrupting the user's live queue to start another movie. Five should verify live buffered stop and port cleanup on the next approved remux. Physical passthrough remains unverified.

## Landing notes

Five owns review, the PC house-scripts commit, golden sync, and post-promotion playback checks. Use the source package. Do not import private test manifests. The dashboard updater renders from the original dashboard files; rollback originals are `server.py.original` and `index.html.original` in `/srv/archive/shield-dashboard-v2.NXCjO4hb`. The previous runner files are in `/srv/archive/shield-v2-watcher.O9hmSBN9/runner-before`. To roll back the legacy retirement, first stop any v2 run, then move the retirement drop-in aside and reload systemd. Restore the dashboard originals and restart `home-dashboard` only if rolling back the dashboard. Leave the watchdog running. No credentials, playable links, or original golden scripts are included in the handoff.
