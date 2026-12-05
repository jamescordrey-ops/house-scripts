# Shield playback v2

V2 is the active playback workflow. The legacy watcher is retired by a reversible systemd condition, and its files and goldens are retained. Authorized agents use the existing Bazzite PC resolver and ThinkCentre playback account. Keep playable URLs in a pipe and out of chat and logs. Leave the watchdog and audio settings unchanged. V2 refuses to start while the legacy cue or another Shield media session is active.

## Run from a shell with both SSH aliases

```bash
set -o pipefail
ssh bazzite-pc 'cd ~/shield-agent-v2 && python3 -B agent_resolve.py direct tt1486217:1:8' |
  ssh thinkcentre '/srv/archive/shield-agent/release-v2/shield_agent.py playlist'
```

For a multiple-item playlist, pass a JSON array to the resolver on stdin instead of positional IDs. Include `media_id` on every item and the exact Just Player session `title` and measured `duration_ms` on each item with a successor. If metadata is missing, the runner holds that item. A title mismatch fails closed. The release does not infer this metadata automatically.

Launch through `shield_agent.py` to watch every v2 run, including a single direct video and the final playlist item. Use `shield_agent.py status` or the dashboard to see progress. **Stop Watcher** and `shield_agent.py stop` cancel direct handoffs without stopping the current video. On a buffered remux they stop the buffer and close the stream. An already playing, exactly matched direct item can be watched without relaunching it using `attach_playlist.py --index N` with its original manifest on stdin. Run the commands from the same ThinkCentre account. Use `--dry-run` after `playlist` or `remux` to validate the manifest and print the selected route without touching the Shield.

For remux, use `agent_resolve.py remux ID` on the PC and `shield_agent.py remux` on the ThinkCentre. Sources go direct unless bitrate is over 40 Mbps, or size is over 20 GB when bitrate is unknown. A buffered run requires the real duration (in the manifest or `--duration-seconds`) and explicit `--allow-lan` approval for the Shield-only listener on port 8901. The runner reserves archive space, fills its startup buffer before starting playback, and fetches missing ranges on demand. If partial ranges cannot be verified or bitrate is unknown, it stages the whole file first. It leaves the source tracks unchanged. Keep the runner in the foreground or in a managed job. After a buffered stop, wait for `stopped` and check that port 8901 is closed.

## Verify and roll back

Run `python3 -B -W error -m unittest discover` from the source package. Use `STATUS.txt` and `FIVE-HANDOFF.md` for live evidence, scope, and rollback. Five owns Git, golden promotion, and the final post-promotion checks.
