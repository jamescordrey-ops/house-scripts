# House scripts inventory

The status follows the repository path. Machine names identify collected hosts and documented runtime locations. Repo-native files use `repo`. The build record travels with the candidate for grading.

| Path | Status | Machine | Purpose |
| --- | --- | --- | --- |
| `INVENTORY.md` | active | repo | Index the staged files by path, placement, machine and purpose |
| `README.md` | active | repo | Golden script layout and maintenance instructions |
| `RESULTS.md` | active | repo | Record build verification and the landing packet for the independent grade |
| `archive/chief/CHIEF.md` | archive | repo | Charter for retired machine coordinators |
| `archive/chief/README.md` | archive | repo | Design and operating notes for retired machine coordinators |
| `archive/machines/handheld/hh-net-watch/hh-net-watch.sh` | archive | handheld | Retired handheld network-state logger |
| `archive/machines/handheld/house-scripts/scripts/run-harness-f1.sh` | archive | handheld | Exercise the retired chief launcher corrections |
| `archive/machines/handheld/wake-router/chief-launcher.sh` | archive | handheld | Retired wake-router shim for the machine-coordinator launcher |
| `archive/machines/thinkcentre/srv/archive/windmill-stack/handheld-watch.sh` | archive | thinkcentre | Retired ThinkCentre probe of handheld network health |
| `archive/machines/vm/hooks/scripts/book-doctor-watch.sh` | archive | vm | Legacy Book Doctor hook |
| `archive/machines/vm/hooks/scripts/chief-block-watch.sh` | archive | vm | Watch for blocked results from retired machine coordinators |
| `archive/machines/vm/hooks/scripts/cron-scripts-watch.sh` | archive | vm | Failure hook for legacy converted cron scripts |
| `archive/machines/vm/hooks/scripts/dana-sfc-email-watch.sh` | archive | vm | Legacy Dana SFC email hook |
| `archive/machines/vm/hooks/scripts/ssa-crawl-watch.sh` | archive | vm | Legacy SSA crawl hook |
| `archive/machines/vm/workspace/bin/pc-rdp.sh` | archive | vm | Open an RDP view of the PC desktop |
| `archive/machines/vm/workspace/bin/pc-scp.sh` | archive | vm | Copy files between the VM and PC through the tunnel proxy |
| `archive/machines/vm/workspace/bin/pc-ssh.sh` | archive | vm | Connect to the retired PC SSH alias through the tunnel proxy |
| `archive/machines/vm/workspace/bin/pclinux-ssh.sh` | archive | vm | Connect to the PC through the handheld and LAN |
| `archive/machines/vm/workspace/bin/pclinux-ts-ssh.sh` | archive | vm | Connect to the PC through its Tailscale SSH route |
| `archive/machines/vm/workspace/bin/steven-ssh.sh` | archive | vm | Connect to Stephen’s PC over the tailnet |
| `archive/machines/vm/workspace/bin/vm-term-server.py` | archive | vm | Serve the retired VM web terminal |
| `archive/machines/vm/workspace/bin/vm-terminal.sh` | archive | vm | Open terminal access to the VM |
| `archive/machines/vm/workspace/lane-watcher/doorbell-heartbeat-only.sh` | archive | vm | Duplicate lane-watcher copy of the VM doorbell heartbeat hook |
| `archive/project-handoff/CHECKLIST.md` | archive | repo | Handoff checklist for homekey, the conveyor and the agent framework |
| `archive/project-handoff/PROJECT-HANDOFF.md` | archive | repo | Handoff for homekey, the conveyor and the agent framework |
| `archive/scripts/backup-agent-restart.sh` | archive | thinkcentre | Restart the retired dsh backup-agent service and check its port |
| `archive/scripts/chatgpt-container-restore.sh` | archive | pc | Restore the retired ChatGPT distrobox installation |
| `archive/scripts/chatgpt-native-finalize.py` | archive | pc | Finalize the ChatGPT container-to-native migration |
| `archive/scripts/chief-launch.sh` | archive | handheld, pc | Launch Codex jobs through the retired machine-coordinator route |
| `archive/scripts/hermes-picker-refresh.sh` | archive | handheld | Refresh the retired Hermes model picker and restart its web UI |
| `audiobook-stack/rmab-autofix.py` | active | thinkcentre | Repair stuck ReadMeABook requests |
| `machines/handheld/.local/bin/codex-remote-health.sh` | active | handheld | Keep the Codex remote-control daemon healthy |
| `machines/handheld/hh-net-watch/bssid-failsafe.sh` | active | handheld | Release the handheld BSSID pin if connectivity repeatedly fails |
| `machines/handheld/usr/local/bin/doorbell-kick.sh` | active | handheld | Signal the VM doorbell for a local job finish |
| `machines/handheld/usr/local/bin/doorbell-miss-check.py` | active | handheld | Compare local job finishes with retained doorbell ring logs |
| `machines/handheld/usr/local/bin/doorbell-watch.py` | active | handheld | Watch local job finishes and ring the doorbell |
| `machines/handheld/usr/local/bin/muse-ac-awake.sh` | active | handheld | Hold a handheld idle lock while connected to AC |
| `machines/handheld/wake-router/wake-router.py` | active | handheld | Route local handheld doorbell rings |
| `machines/pc/.local/bin/codex-remote-health.sh` | active | pc | Keep the Codex remote-control daemon healthy |
| `machines/pc/.local/bin/doorbell-kick.sh` | active | pc | Signal the VM doorbell for a local job finish |
| `machines/pc/.local/bin/doorbell-miss-check.py` | active | pc | Compare local job finishes with retained doorbell ring logs |
| `machines/pc/.local/bin/doorbell-watch.py` | active | pc | Watch local job finishes and ring the doorbell |
| `machines/pc/desktop-stream-gst/page.html` | active | pc | Show the PC desktop stream and its viewer controls |
| `machines/pc/desktop-stream-gst/streamer_gst.py` | active | pc | Capture and stream the PC desktop over WebRTC |
| `machines/thinkcentre/home/server/.local/share/six-housenode/server.py` | active | thinkcentre | Run the ThinkCentre Housenode MCP stdio adapter |
| `machines/thinkcentre/srv/archive/mam-seedbox/update.sh` | active | thinkcentre | Register the home WAN address with the MaM seedbox |
| `machines/thinkcentre/srv/home-dashboard/server.py` | active | thinkcentre | Serve the ThinkCentre home dashboard |
| `machines/thinkcentre/srv/home-dashboard/update-credits.py` | active | thinkcentre | Refresh the home dashboard’s API credit balances |
| `machines/thinkcentre/srv/shield-fetch/fetch-cleanup.sh` | active | thinkcentre | Sweep old cached Shield fetches |
| `machines/thinkcentre/usr/local/bin/drop-watch.sh` | active | thinkcentre | Report new ThinkCentre relay-drop files as JSON events |
| `machines/thinkcentre/usr/local/sbin/shield-ts-relay.py` | active | thinkcentre | Relay Shield connectivity over the tailnet |
| `machines/vm/hooks/scripts/doorbell-heartbeat-only.sh` | active | vm | Record a VM doorbell heartbeat |
| `machines/vm/hooks/scripts/doorbell-supervisor-watch.sh` | active | vm | Check that the VM doorbell listener supervisor is installed |
| `machines/vm/hooks/scripts/doorbell.sh` | active | vm | Run the VM doorbell hook |
| `machines/vm/hooks/scripts/lane-block-scan.py` | active | vm | Scan for blocked builds for the VM dispatch hook |
| `machines/vm/hooks/scripts/lane-grade-scan.py` | active | vm | Scan for finished grades for the VM dispatch hook |
| `machines/vm/hooks/scripts/lane-watcher-dispatch.sh` | active | vm | Invoke the lane-watcher dispatch scans from the VM hooks |
| `machines/vm/hooks/scripts/six-drop-watch.sh` | active | vm | Read ThinkCentre relay-drop events for Six |
| `machines/vm/hooks/scripts/six-relay-watch.sh` | active | vm | Watch and relay VM events for Six |
| `machines/vm/workspace/bin/job-wait.sh` | active | vm | Wait for a remote job to finish |
| `machines/vm/workspace/bin/medicaid_section.py` | active | vm | Extract a section from the Medicaid manual |
| `machines/vm/workspace/bin/one-chrome.py` | active | vm | Drive the unified PC Chrome from the VM over CDP |
| `machines/vm/workspace/bin/pc-chrome-up.sh` | active | vm | Ensure the unified PC Chrome is ready for CDP |
| `machines/vm/workspace/bin/pc-chrome.py` | active | vm | Drive the PC debug Chrome from the VM over CDP |
| `machines/vm/workspace/bin/pc-tab.py` | active | vm | Evaluate JavaScript in an existing PC Chrome tab from the VM |
| `machines/vm/workspace/bin/ssh-proxy-connect.py` | active | vm | Implement SSH ProxyCommand through the tailnet HTTP CONNECT proxy |
| `machines/vm/workspace/doorbell-watcher/doorbell-listener.py` | active | vm | Listen for incoming doorbell signals on the VM |
| `machines/vm/workspace/doorbell-watcher/keepalive.sh` | active | vm | Keep the VM doorbell pull listener running |
| `machines/vm/workspace/doorbell-watcher/run-listener.sh` | active | vm | Launch the VM doorbell pull listener |
| `machines/vm/workspace/doorbell-watcher/start-if-down.sh` | active | vm | Keep the VM doorbell pull listener running |
| `machines/vm/workspace/lane-watcher/ack_reconcile.py` | active | vm | Reconcile claimed dispatch receipts with recorded hook wakes |
| `machines/vm/workspace/lane-watcher/dispatch-hook.sh` | active | vm | Start lane-watcher dispatch from the VM hook |
| `machines/vm/workspace/lane-watcher/dispatch.py` | active | vm | Claim and deliver queued lane-watcher hook wakes |
| `machines/vm/workspace/lane-watcher/fix_host.py` | active | vm | Provide host operations for the seat-grade fix route |
| `machines/vm/workspace/lane-watcher/fix_router.py` | active | vm | Open and track a fix build for an opted-in seat grade |
| `machines/vm/workspace/lane-watcher/follow-on.json` | active | vm | Describe the lane-watcher package follow-on |
| `machines/vm/workspace/lane-watcher/grade-inputs.json` | active | vm | List inputs for grading the lane-watcher package |
| `machines/vm/workspace/lane-watcher/grade_dispatcher.py` | active | vm | Continue completed lane jobs into the seat-grade route |
| `machines/vm/workspace/lane-watcher/grade_host.py` | active | vm | Provide host operations for the seat-grade route |
| `machines/vm/workspace/lane-watcher/input-integrity.json` | active | vm | Pin staged lane-watcher package inputs for offline verification |
| `machines/vm/workspace/lane-watcher/keepalive.sh` | active | vm | Keep the VM lane watcher running |
| `machines/vm/workspace/lane-watcher/lane-watcher-dispatch.hook.json` | active | vm | Define the lane-watcher dispatch hook |
| `machines/vm/workspace/lane-watcher/lane_watcher.py` | active | vm | Track lane status and dispatch recorded follow-on actions |
| `machines/vm/workspace/lane-watcher/process_control.py` | active | vm | Manage cron keepalive for the lane watcher |
| `machines/vm/workspace/lane-watcher/run-watcher.sh` | active | vm | Start the VM lane watcher |
| `machines/vm/workspace/lane-watcher/safety_net.py` | active | vm | Provide a read-only fallback sweep for the lane watcher |
| `machines/vm/workspace/lane-watcher/start-if-down.sh` | active | vm | Keep the VM lane watcher running |
| `machines/vm/workspace/lane-watcher/stop-watcher.sh` | active | vm | Stop the VM lane watcher |
| `machines/vm/workspace/lane-watcher/sync-mirror-to-handheld.sh` | active | vm | Publish an atomic VM lane-watcher snapshot to the handheld |
| `machines/vm/workspace/lane-watcher/syntax-checks.json` | active | vm | Declare syntax checks for the lane-watcher package |
| `machines/vm/workspace/lane-watcher/tests/test_busy_classification.py` | active | vm | Test busy classification in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_conveyor_handoff_wakes.py` | active | vm | Test conveyor handoff wakes in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_fix_router.py` | active | vm | Test fix router in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_fix_router_expansion.py` | active | vm | Test fix router expansion in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_fix_router_remainder.py` | active | vm | Test fix router remainder in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_fix_router_remainder_round2.py` | active | vm | Test fix router remainder round2 in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_dispatch_expansion.py` | active | vm | Test grade dispatch expansion in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_dispatcher.py` | active | vm | Test grade dispatcher in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_host_bound_deps.py` | active | vm | Test grade host bound deps in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_host_manifest.py` | active | vm | Test grade host manifest in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_inplace.py` | active | vm | Test grade inplace in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_inplace_failure_receipt.py` | active | vm | Test grade inplace failure receipt in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_grade_sandbox.py` | active | vm | Test grade sandbox in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_lows_watcher.py` | active | vm | Test lows watcher in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_lows_watcher_round2.py` | active | vm | Test lows watcher round2 in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_pregrade_checklist.py` | active | vm | Test pregrade checklist in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_pregrade_dispatch.py` | active | vm | Test pregrade dispatch in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_pregrade_landing.py` | active | vm | Test pregrade landing in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_pregrade_suite_host.py` | active | vm | Test pregrade suite host in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_process_control_stop.py` | active | vm | Test process control stop in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_process_dispatch_expansion.py` | active | vm | Test process dispatch expansion in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_process_remainder.py` | active | vm | Test process remainder in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_self_reconcile.py` | active | vm | Test self reconcile in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_source_fix.py` | active | vm | Test source fix in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_triggers_admission.py` | active | vm | Test triggers admission in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher.py` | active | vm | Test watcher in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher_core_expansion.py` | active | vm | Test watcher core expansion in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher_core_remainder.py` | active | vm | Test watcher core remainder in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher_core_remainder_round2.py` | active | vm | Test watcher core remainder round2 in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher_fix_router_remainder_round3.py` | active | vm | Test watcher fix router remainder round3 in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher_grade_sandbox_round2.py` | active | vm | Test watcher grade sandbox round2 in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/tests/test_watcher_record_isolation.py` | active | vm | Test watcher record isolation in the VM lane watcher |
| `machines/vm/workspace/lane-watcher/verify_inputs.py` | active | vm | Verify the staged lane-watcher input pins offline |
| `machines/vm/workspace/lane-watcher/watcher-config.json` | active | vm | Configure sources and dispatch routes used by the lane watcher |
| `pc-shield/aio_search.py` | active | pc | Search AIOStreams for Shield playback |
| `scripts/README.md` | active | repo | Shared script authoring and deployment conventions |
| `scripts/agy-rc-job.sh` | active | pc | Run an Antigravity brief and publish doorbell status |
| `scripts/audiobook-stack-restart.sh` | active | thinkcentre | Restart audiobook containers and check their web interfaces |
| `scripts/board-generator/tests/test_update_board.py` | active | repo | Test update board |
| `scripts/board-generator/update_board.py` | active | repo | Regenerate the fleet board from read-only probes |
| `scripts/claude-job.sh` | active | handheld, pc | Run a Claude Code brief and capture its result |
| `scripts/claude-rc-job.sh` | active | handheld, pc | Run a brief through the Claude Code remote-control driver |
| `scripts/codex-job.sh` | active | handheld, pc | Run a Codex CLI brief and collect its result |
| `scripts/codex-rc-job-seat2.sh` | active | handheld, pc | Run Codex remote-control jobs for seat 2 |
| `scripts/codex-rc-job-seat3.sh` | active | handheld, pc | Run Codex remote-control jobs for seat 3 |
| `scripts/codex-rc-job-seat4.sh` | active | handheld, pc | Run Codex remote-control jobs for seat 4 |
| `scripts/codex-rc-job-seat5.sh` | active | handheld, pc | Run Codex remote-control jobs for seat 5 |
| `scripts/codex-rc-job-seat6.sh` | active | handheld, pc | Run Codex remote-control jobs for seat 6 |
| `scripts/codex-rc-job-seat7.sh` | active | handheld, pc | Run Codex remote-control jobs for seat 7 |
| `scripts/codex-rc-job.sh` | active | handheld, pc | Run a brief through the Codex remote-control driver |
| `scripts/doorbell/README.md` | active | repo | Map source files to the PC and handheld doorbell installations |
| `scripts/doorbell/doorbell-kick.sh` | active | handheld, pc | Signal the VM doorbell for a local job finish |
| `scripts/doorbell/doorbell-miss-check.py` | active | handheld, pc | Compare local job finishes with retained doorbell ring logs |
| `scripts/doorbell/doorbell-watch-hh.service` | active | handheld | Run the handheld system doorbell watcher |
| `scripts/doorbell/doorbell-watch.py` | active | handheld, pc | Watch local job finishes and ring the doorbell |
| `scripts/doorbell/doorbell-watch.service` | active | pc | Run the PC user doorbell watcher |
| `scripts/fetch-cleanup.sh` | active | thinkcentre | Sweep old cached Shield fetches |
| `scripts/fetcher.py` | active | thinkcentre | Fetch and serve Shield streams |
| `scripts/fill-build-hopper.py` | active | handheld | Stage a local build, verify its receipt and register it with the queue |
| `scripts/golden-watchdog-check.sh` | active | thinkcentre | Report golden-file drift and watchdog health |
| `scripts/grade_launch_guard.py` | active | handheld, pc | Check admission for a grade launch |
| `scripts/handheld-cockpit-start.sh` | active | handheld | Start the handheld Cockpit container when it is down |
| `scripts/hold_dialog.py` | active | pc | Hold the FSSA login dialog open in its own browser tab |
| `scripts/housenode/PHASE6-GATE.md` | active | repo | Provide PHASE6 GATE for Housenode |
| `scripts/housenode/README.md` | active | repo | Provide README for Housenode |
| `scripts/housenode/abs-pointerd.service` | active | pc | Define the abs pointerd service for Housenode |
| `scripts/housenode/abs_pointerd.py` | active | pc | Provide the abs pointerd component for Housenode |
| `scripts/housenode/battery-prompt.txt` | active | repo | Provide battery prompt for Housenode |
| `scripts/housenode/book-cards/desktop/apps.yaml` | active | repo | Provide apps for Housenode |
| `scripts/housenode/book-cards/shield/fetcher.yaml` | active | repo | Provide fetcher for Housenode |
| `scripts/housenode/book-cards/shield/fire.yaml` | active | repo | Provide fire for Housenode |
| `scripts/housenode/book-cards/shield/pick-routing.yaml` | active | repo | Provide pick routing for Housenode |
| `scripts/housenode/book-cards/shield/playlist.yaml` | active | repo | Provide playlist for Housenode |
| `scripts/housenode/book-cards/shield/search.yaml` | active | repo | Provide search for Housenode |
| `scripts/housenode/book-cards/shield/verify.yaml` | active | repo | Provide verify for Housenode |
| `scripts/housenode/canary.py` | active | repo | Provide the canary component for Housenode |
| `scripts/housenode/capture_hold.py` | active | repo | Provide the capture hold component for Housenode |
| `scripts/housenode/cdp.py` | active | repo | Provide the cdp component for Housenode |
| `scripts/housenode/desktop-stream/frame_pacer.py` | active | pc | Provide the frame pacer component for Housenode |
| `scripts/housenode/desktop-stream/page.html` | active | pc | Provide page for Housenode |
| `scripts/housenode/desktop-stream/peer_diagnostics.py` | active | pc | Provide the peer diagnostics component for Housenode |
| `scripts/housenode/desktop-stream/rate_watchdog.py` | active | pc | Provide the rate watchdog component for Housenode |
| `scripts/housenode/desktop-stream/streamer_gst.py` | active | pc | Provide the streamer gst component for Housenode |
| `scripts/housenode/drive.py` | active | repo | Provide the drive component for Housenode |
| `scripts/housenode/hnode.py` | active | repo | Provide the hnode component for Housenode |
| `scripts/housenode/house-canary.service` | active | repo | Define the house canary service for Housenode |
| `scripts/housenode/house-canary.timer` | active | repo | Schedule house canary for Housenode |
| `scripts/housenode/house.py` | active | repo | Provide the house component for Housenode |
| `scripts/housenode/house_tools.py` | active | repo | Provide the house tools component for Housenode |
| `scripts/housenode/housenode-liveview.service` | active | repo | Define the housenode liveview service for Housenode |
| `scripts/housenode/housenode-tunnel-hh.service` | active | handheld | Define the housenode tunnel hh service for Housenode |
| `scripts/housenode/housenode-tunnel-pc.service` | active | pc | Define the housenode tunnel pc service for Housenode |
| `scripts/housenode/housenode-tunnel-tc.service` | active | thinkcentre | Define the housenode tunnel tc service for Housenode |
| `scripts/housenode/housenode.py` | active | handheld, pc, thinkcentre | Provide the housenode component for Housenode |
| `scripts/housenode/housenode.service` | active | handheld, pc, thinkcentre | Define the housenode service for Housenode |
| `scripts/housenode/install.py` | active | repo | Provide the install component for Housenode |
| `scripts/housenode/launch-battery.sh` | active | repo | Provide the launch battery component for Housenode |
| `scripts/housenode/liveview.py` | active | repo | Provide the liveview component for Housenode |
| `scripts/housenode/login_pick.py` | active | repo | Provide the login pick component for Housenode |
| `scripts/housenode/pageops.py` | active | repo | Provide the pageops component for Housenode |
| `scripts/housenode/recipes.py` | active | repo | Provide the recipes component for Housenode |
| `scripts/housenode/retirement.py` | active | repo | Provide the retirement component for Housenode |
| `scripts/housenode/run-drive-battery.sh` | active | repo | Provide the run drive battery component for Housenode |
| `scripts/housenode/site_login.py` | active | repo | Provide the site login component for Housenode |
| `scripts/housenode/test_house_tools.py` | active | repo | Test house tools in Housenode |
| `scripts/housenode/tests/fixtures/biller.json` | active | repo | Provide the biller fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/canvas.json` | active | repo | Provide the canvas fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/codeonly.json` | active | repo | Provide the codeonly fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/forum.json` | active | repo | Provide the forum fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/googlesso.json` | active | repo | Provide the googlesso fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/googlesso_dom.json` | active | repo | Provide the googlesso dom fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/googlesso_provider.json` | active | repo | Provide the googlesso provider fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/loginwall.json` | active | repo | Provide the loginwall fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/okta.json` | active | repo | Provide the okta fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/paypage_ovg_amount_changed.json` | active | repo | Provide the paypage ovg amount changed fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/paypage_ovg_ok.json` | active | repo | Provide the paypage ovg ok fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/paypage_xfinity.json` | active | repo | Provide the paypage xfinity fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/twostep.json` | active | repo | Provide the twostep fixture for Housenode tests |
| `scripts/housenode/tests/fixtures/wall.json` | active | repo | Provide the wall fixture for Housenode tests |
| `scripts/housenode/tests/test_canary.py` | active | repo | Test canary in Housenode |
| `scripts/housenode/tests/test_canary_live.py` | active | repo | Test canary live in Housenode |
| `scripts/housenode/tests/test_google_sso.py` | active | repo | Test google sso in Housenode |
| `scripts/housenode/tests/test_pageops.py` | active | repo | Test pageops in Housenode |
| `scripts/housenode/tests/test_pay_live.py` | active | repo | Test pay live in Housenode |
| `scripts/housenode/tests/test_phase7.py` | active | repo | Test phase7 in Housenode |
| `scripts/housenode/tests/test_recipes.py` | active | repo | Test recipes in Housenode |
| `scripts/housenode/tests/test_retirement.py` | active | repo | Test retirement in Housenode |
| `scripts/housenode/tests/test_shadow_dom.py` | active | repo | Test shadow dom in Housenode |
| `scripts/housenode/tests/test_state_dir.py` | active | repo | Test state dir in Housenode |
| `scripts/housenode/tests/test_tickets.py` | active | repo | Test tickets in Housenode |
| `scripts/housenode/tickets.py` | active | repo | Provide the tickets component for Housenode |
| `scripts/hw.sh` | active | pc | Send hardware-level input and take screenshots |
| `scripts/label-sync-run.sh` | active | vm | Refresh API balances, the dashboard tile and picker price labels |
| `scripts/lane_claim.py` | active | repo | Probe the local Linux lane claim without writing state |
| `scripts/multi_search.py` | active | repo | Merge results from the configured Stremio stream sources |
| `scripts/pc-chrome-cdp-up.sh` | active | pc | Ensure the unified PC Chrome is running with CDP |
| `scripts/rmab-autofix-run.sh` | active | thinkcentre | Run the ReadMeABook repair once by hand |
| `scripts/shield-agent-v2/AGENT-PLAYBACK.md` | active | repo | Provide AGENT PLAYBACK for Shield Agent v2 |
| `scripts/shield-agent-v2/FIVE-HANDOFF.md` | active | repo | Provide FIVE HANDOFF for Shield Agent v2 |
| `scripts/shield-agent-v2/STATUS.txt` | active | repo | Provide STATUS for Shield Agent v2 |
| `scripts/shield-agent-v2/WORK-ORDER.md` | active | repo | Provide WORK ORDER for Shield Agent v2 |
| `scripts/shield-agent-v2/agent_playlist.py` | active | repo | Provide the agent playlist component for Shield Agent v2 |
| `scripts/shield-agent-v2/agent_remux.py` | active | repo | Provide the agent remux component for Shield Agent v2 |
| `scripts/shield-agent-v2/agent_resolve.py` | active | repo | Provide the agent resolve component for Shield Agent v2 |
| `scripts/shield-agent-v2/attach_playlist.py` | active | repo | Provide the attach playlist component for Shield Agent v2 |
| `scripts/shield-agent-v2/cue.py` | active | repo | Provide the cue component for Shield Agent v2 |
| `scripts/shield-agent-v2/dashboard_v2_update.py` | active | repo | Provide the dashboard v2 update component for Shield Agent v2 |
| `scripts/shield-agent-v2/handoff_probe.py` | active | repo | Provide the handoff probe component for Shield Agent v2 |
| `scripts/shield-agent-v2/playback.py` | active | repo | Provide the playback component for Shield Agent v2 |
| `scripts/shield-agent-v2/remux.py` | active | repo | Provide the remux component for Shield Agent v2 |
| `scripts/shield-agent-v2/search.py` | active | repo | Provide the search component for Shield Agent v2 |
| `scripts/shield-agent-v2/shield_agent.py` | active | repo | Provide the shield agent component for Shield Agent v2 |
| `scripts/shield-agent-v2/test_agent_playlist.py` | active | repo | Test agent playlist in Shield Agent v2 |
| `scripts/shield-agent-v2/test_agent_remux.py` | active | repo | Test agent remux in Shield Agent v2 |
| `scripts/shield-agent-v2/test_agent_resolve.py` | active | repo | Test agent resolve in Shield Agent v2 |
| `scripts/shield-agent-v2/test_cue.py` | active | repo | Test cue in Shield Agent v2 |
| `scripts/shield-agent-v2/test_playback.py` | active | repo | Test playback in Shield Agent v2 |
| `scripts/shield-agent-v2/test_remux.py` | active | repo | Test remux in Shield Agent v2 |
| `scripts/shield-agent-v2/test_search.py` | active | repo | Test search in Shield Agent v2 |
| `scripts/shield-agent-v2/test_shield_agent.py` | active | repo | Test shield agent in Shield Agent v2 |
| `scripts/shield-agent-v2/test_watcher_coverage.py` | active | repo | Test watcher coverage in Shield Agent v2 |
| `scripts/shield-cue-start.sh` | active | thinkcentre | Load a playlist and start the Shield cue service |
| `scripts/shield-direct-lan-recover.sh` | active | thinkcentre | Recover Shield ADB over the LAN when the relay fails |
| `scripts/stack-health-sweep.sh` | active | pc, vm | Read the stack map and spot-check live service ports |
| `scripts/stack-reset.sh` | active | pc | Reboot the three computers in sequence and check their health |
| `scripts/staging-automator/DESIGN.md` | active | repo | Describe the staging automator contract and checks |
| `scripts/staging-automator/inputs/EVIDENCE-TONIGHT.md` | active | repo | Provide staged evidence used by the automator specs |
| `scripts/staging-automator/inputs/specimens/bf5-relay/TREE-MANIFEST.sha256` | active | repo | Supply TREE-MANIFEST.sha256 in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/brief.md` | active | repo | Supply brief.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/dryrun-pins.sha256` | active | repo | Supply dryrun-pins.sha256 in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/BRIEF-FEED-DESIGN.md` | active | repo | Supply inputs/BRIEF-FEED-DESIGN.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/EVIDENCE-RULING.md` | active | repo | Supply inputs/EVIDENCE-RULING.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/IMPLEMENTATION-OUTLINE.md` | active | repo | Supply inputs/IMPLEMENTATION-OUTLINE.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/INTAKE-DESIGN.md` | active | repo | Supply inputs/INTAKE-DESIGN.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/CONVEYOR-CHIEFS-RESULTS.md` | active | repo | Supply inputs/source/conveyor/CONVEYOR-CHIEFS-RESULTS.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/EVIDENCE-C1-SETTLEMENT.md` | active | repo | Supply inputs/source/conveyor/EVIDENCE-C1-SETTLEMENT.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/EVIDENCE-C2-SETTLEMENT.md` | active | repo | Supply inputs/source/conveyor/EVIDENCE-C2-SETTLEMENT.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/EVIDENCE-C3-GRADE.md` | active | repo | Supply inputs/source/conveyor/EVIDENCE-C3-GRADE.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/README.md` | active | repo | Supply inputs/source/conveyor/README.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/TEST-EVIDENCE.txt` | active | repo | Supply inputs/source/conveyor/TEST-EVIDENCE.txt in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/api_ctl.py` | active | repo | Supply inputs/source/conveyor/api_ctl.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/brief_feed.py` | active | repo | Supply inputs/source/conveyor/brief_feed.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/brief_feed_preflight.py` | active | repo | Supply inputs/source/conveyor/brief_feed_preflight.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/brief_feed_register.py` | active | repo | Supply inputs/source/conveyor/brief_feed_register.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/brief_feed_repair.py` | active | repo | Supply inputs/source/conveyor/brief_feed_repair.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/brief_preflight.py` | active | repo | Supply inputs/source/conveyor/brief_preflight.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/build-brief.md` | active | repo | Supply inputs/source/conveyor/build-brief.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/capture_drills.py` | active | repo | Supply inputs/source/conveyor/capture_drills.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/conveyor.py` | active | repo | Supply inputs/source/conveyor/conveyor.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/deploy_conveyor.py` | active | repo | Supply inputs/source/conveyor/deploy_conveyor.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/grade-brief.md` | active | repo | Supply inputs/source/conveyor/grade-brief.md in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/guard_drill.py` | active | repo | Supply inputs/source/conveyor/guard_drill.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/interrupt_drill_turns.py` | active | repo | Supply inputs/source/conveyor/interrupt_drill_turns.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/kill_drill.py` | active | repo | Supply inputs/source/conveyor/kill_drill.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/lane_ctl.py` | active | repo | Supply inputs/source/conveyor/lane_ctl.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/ops.py` | active | repo | Supply inputs/source/conveyor/ops.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/package-template.json` | active | repo | Supply inputs/source/conveyor/package-template.json in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/package.json` | active | repo | Supply inputs/source/conveyor/package.json in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/probe_live_shape.py` | active | repo | Supply inputs/source/conveyor/probe_live_shape.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/register.py` | active | repo | Supply inputs/source/conveyor/register.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/registration_validator.py` | active | repo | Supply inputs/source/conveyor/registration_validator.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/run_admission_suite.py` | active | repo | Supply inputs/source/conveyor/run_admission_suite.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/stage_drills.py` | active | repo | Supply inputs/source/conveyor/stage_drills.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/stage_files.py` | active | repo | Supply inputs/source/conveyor/stage_files.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/__init__.py` | active | repo | Supply inputs/source/conveyor/tests/__init__.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/fixtures/register.py` | active | repo | Supply inputs/source/conveyor/tests/fixtures/register.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_admission_a4.py` | active | repo | Supply inputs/source/conveyor/tests/test_admission_a4.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_brief_feed_bf1.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf1.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_brief_feed_bf2.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf2.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_brief_feed_bf3.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf3.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_brief_feed_bf4.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf4.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_brief_preflight.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_preflight.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_grade_independence_f1.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_grade_independence_f1.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_ingest.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_ingest_enablement.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest_enablement.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_ingest_legacy_tolerance.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest_legacy_tolerance.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_ingest_pin_fix.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest_pin_fix.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_offer_a123.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_offer_a123.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_offer_alias.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_offer_alias.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chief_offer_rollout.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_offer_rollout.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chiefs_grade_source.py` | active | repo | Supply inputs/source/conveyor/tests/test_chiefs_grade_source.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_chiefs_six_repair.py` | active | repo | Supply inputs/source/conveyor/tests/test_chiefs_six_repair.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_conveyor.py` | active | repo | Supply inputs/source/conveyor/tests/test_conveyor.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_conveyor_integrity.py` | active | repo | Supply inputs/source/conveyor/tests/test_conveyor_integrity.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_core_hardening.py` | active | repo | Supply inputs/source/conveyor/tests/test_core_hardening.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_grade_folder_compat.py` | active | repo | Supply inputs/source/conveyor/tests/test_grade_folder_compat.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_grade_independence.py` | active | repo | Supply inputs/source/conveyor/tests/test_grade_independence.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_history.py` | active | repo | Supply inputs/source/conveyor/tests/test_history.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_lane_families.py` | active | repo | Supply inputs/source/conveyor/tests/test_lane_families.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_lane_hardening.py` | active | repo | Supply inputs/source/conveyor/tests/test_lane_hardening.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_launch_receipt.py` | active | repo | Supply inputs/source/conveyor/tests/test_launch_receipt.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_pin_compat.py` | active | repo | Supply inputs/source/conveyor/tests/test_pin_compat.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_preflight_integrity.py` | active | repo | Supply inputs/source/conveyor/tests/test_preflight_integrity.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_probe.py` | active | repo | Supply inputs/source/conveyor/tests/test_probe.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_reconciliation.py` | active | repo | Supply inputs/source/conveyor/tests/test_reconciliation.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_registration_validator.py` | active | repo | Supply inputs/source/conveyor/tests/test_registration_validator.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_trigger_attribution.py` | active | repo | Supply inputs/source/conveyor/tests/test_trigger_attribution.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/tests/test_uploaded_driver.py` | active | repo | Supply inputs/source/conveyor/tests/test_uploaded_driver.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/verify_deployment.py` | active | repo | Supply inputs/source/conveyor/verify_deployment.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/conveyor/verify_routes.py` | active | repo | Supply inputs/source/conveyor/verify_routes.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/deploy_windmill.py` | active | repo | Supply inputs/source/deploy_windmill.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/lane_probe.py` | active | repo | Supply inputs/source/lane_probe.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf5-relay/inputs/source/shadow_reconcile.py` | active | repo | Supply inputs/source/shadow_reconcile.py in the bf5-relay staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/BASELINE.sha256` | active | repo | Supply BASELINE.sha256 in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/build-brief.md` | active | repo | Supply build-brief.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/follow-on.json` | active | repo | Supply follow-on.json in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/EVIDENCE-RULING.md` | active | repo | Supply inputs/EVIDENCE-RULING.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/design/BF6-DESIGN.md` | active | repo | Supply inputs/design/BF6-DESIGN.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/design/BF6-IMPLEMENTATION-OUTLINE.md` | active | repo | Supply inputs/design/BF6-IMPLEMENTATION-OUTLINE.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/design/RESULTS.md` | active | repo | Supply inputs/design/RESULTS.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/CONVEYOR-CHIEFS-RESULTS.md` | active | repo | Supply inputs/source/conveyor/CONVEYOR-CHIEFS-RESULTS.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/EVIDENCE-C1-SETTLEMENT.md` | active | repo | Supply inputs/source/conveyor/EVIDENCE-C1-SETTLEMENT.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/EVIDENCE-C2-SETTLEMENT.md` | active | repo | Supply inputs/source/conveyor/EVIDENCE-C2-SETTLEMENT.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/EVIDENCE-C3-GRADE.md` | active | repo | Supply inputs/source/conveyor/EVIDENCE-C3-GRADE.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/README.md` | active | repo | Supply inputs/source/conveyor/README.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/TEST-EVIDENCE.txt` | active | repo | Supply inputs/source/conveyor/TEST-EVIDENCE.txt in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/api_ctl.py` | active | repo | Supply inputs/source/conveyor/api_ctl.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/brief_feed.py` | active | repo | Supply inputs/source/conveyor/brief_feed.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/brief_feed_preflight.py` | active | repo | Supply inputs/source/conveyor/brief_feed_preflight.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/brief_feed_register.py` | active | repo | Supply inputs/source/conveyor/brief_feed_register.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/brief_feed_repair.py` | active | repo | Supply inputs/source/conveyor/brief_feed_repair.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/brief_preflight.py` | active | repo | Supply inputs/source/conveyor/brief_preflight.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/build-brief.md` | active | repo | Supply inputs/source/conveyor/build-brief.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/capture_drills.py` | active | repo | Supply inputs/source/conveyor/capture_drills.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/conveyor.py` | active | repo | Supply inputs/source/conveyor/conveyor.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/deploy_conveyor.py` | active | repo | Supply inputs/source/conveyor/deploy_conveyor.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/grade-brief.md` | active | repo | Supply inputs/source/conveyor/grade-brief.md in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/guard_drill.py` | active | repo | Supply inputs/source/conveyor/guard_drill.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/interrupt_drill_turns.py` | active | repo | Supply inputs/source/conveyor/interrupt_drill_turns.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/kill_drill.py` | active | repo | Supply inputs/source/conveyor/kill_drill.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/lane_ctl.py` | active | repo | Supply inputs/source/conveyor/lane_ctl.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/ops.py` | active | repo | Supply inputs/source/conveyor/ops.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/package-template.json` | active | repo | Supply inputs/source/conveyor/package-template.json in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/package.json` | active | repo | Supply inputs/source/conveyor/package.json in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/probe_live_shape.py` | active | repo | Supply inputs/source/conveyor/probe_live_shape.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/register.py` | active | repo | Supply inputs/source/conveyor/register.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/registration_validator.py` | active | repo | Supply inputs/source/conveyor/registration_validator.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/run_admission_suite.py` | active | repo | Supply inputs/source/conveyor/run_admission_suite.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/stage_drills.py` | active | repo | Supply inputs/source/conveyor/stage_drills.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/stage_files.py` | active | repo | Supply inputs/source/conveyor/stage_files.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/__init__.py` | active | repo | Supply inputs/source/conveyor/tests/__init__.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/fixtures/register.py` | active | repo | Supply inputs/source/conveyor/tests/fixtures/register.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_admission_a4.py` | active | repo | Supply inputs/source/conveyor/tests/test_admission_a4.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_brief_feed_bf1.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf1.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_brief_feed_bf2.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf2.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_brief_feed_bf3.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf3.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_brief_feed_bf4.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_feed_bf4.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_brief_preflight.py` | active | repo | Supply inputs/source/conveyor/tests/test_brief_preflight.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_grade_independence_f1.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_grade_independence_f1.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_ingest.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_ingest_enablement.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest_enablement.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_ingest_legacy_tolerance.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest_legacy_tolerance.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_ingest_pin_fix.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_ingest_pin_fix.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_offer_a123.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_offer_a123.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_offer_alias.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_offer_alias.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chief_offer_rollout.py` | active | repo | Supply inputs/source/conveyor/tests/test_chief_offer_rollout.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chiefs_grade_source.py` | active | repo | Supply inputs/source/conveyor/tests/test_chiefs_grade_source.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_chiefs_six_repair.py` | active | repo | Supply inputs/source/conveyor/tests/test_chiefs_six_repair.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_conveyor.py` | active | repo | Supply inputs/source/conveyor/tests/test_conveyor.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_conveyor_integrity.py` | active | repo | Supply inputs/source/conveyor/tests/test_conveyor_integrity.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_core_hardening.py` | active | repo | Supply inputs/source/conveyor/tests/test_core_hardening.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_grade_folder_compat.py` | active | repo | Supply inputs/source/conveyor/tests/test_grade_folder_compat.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_grade_independence.py` | active | repo | Supply inputs/source/conveyor/tests/test_grade_independence.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_history.py` | active | repo | Supply inputs/source/conveyor/tests/test_history.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_lane_families.py` | active | repo | Supply inputs/source/conveyor/tests/test_lane_families.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_lane_hardening.py` | active | repo | Supply inputs/source/conveyor/tests/test_lane_hardening.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_launch_receipt.py` | active | repo | Supply inputs/source/conveyor/tests/test_launch_receipt.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_pin_compat.py` | active | repo | Supply inputs/source/conveyor/tests/test_pin_compat.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_preflight_integrity.py` | active | repo | Supply inputs/source/conveyor/tests/test_preflight_integrity.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_probe.py` | active | repo | Supply inputs/source/conveyor/tests/test_probe.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_reconciliation.py` | active | repo | Supply inputs/source/conveyor/tests/test_reconciliation.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_registration_validator.py` | active | repo | Supply inputs/source/conveyor/tests/test_registration_validator.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_trigger_attribution.py` | active | repo | Supply inputs/source/conveyor/tests/test_trigger_attribution.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/tests/test_uploaded_driver.py` | active | repo | Supply inputs/source/conveyor/tests/test_uploaded_driver.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/verify_deployment.py` | active | repo | Supply inputs/source/conveyor/verify_deployment.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/conveyor/verify_routes.py` | active | repo | Supply inputs/source/conveyor/verify_routes.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/deploy_windmill.py` | active | repo | Supply inputs/source/deploy_windmill.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/lane_probe.py` | active | repo | Supply inputs/source/lane_probe.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/bf6-seat/inputs/source/shadow_reconcile.py` | active | repo | Supply inputs/source/shadow_reconcile.py in the bf6-seat staging specimen |
| `scripts/staging-automator/inputs/specimens/capture-fix4-shape/BASELINE.sha256` | active | repo | Supply BASELINE.sha256 in the capture-fix4-shape staging specimen |
| `scripts/staging-automator/inputs/specimens/capture-fix4-shape/brief.md` | active | repo | Supply brief.md in the capture-fix4-shape staging specimen |
| `scripts/staging-automator/inputs/specimens/capture-fix4-shape/follow-on.json` | active | repo | Supply follow-on.json in the capture-fix4-shape staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/BASELINE.sha256` | active | repo | Supply BASELINE.sha256 in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-GRADE-VERDICT.md` | active | repo | Supply EVIDENCE-GRADE-VERDICT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-agy-rc-job.sh` | active | repo | Supply EVIDENCE-agy-rc-job.sh in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-build3-RESULTS.md` | active | repo | Supply EVIDENCE-build3-RESULTS.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-build3-changes.patch` | active | repo | Supply EVIDENCE-build3-changes.patch in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-check-home.log` | active | repo | Supply EVIDENCE-check-home.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-check-home.py` | active | repo | Supply EVIDENCE-check-home.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-follow-on-original.json` | active | repo | Supply EVIDENCE-follow-on-original.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/EVIDENCE-gen6-receipts.json` | active | repo | Supply EVIDENCE-gen6-receipts.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/GEN7-RECEIPTS-MANIFEST.json` | active | repo | Supply GEN7-RECEIPTS-MANIFEST.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/RESULTS.md` | active | repo | Supply RESULTS.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/build-brief.md` | active | repo | Supply build-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/changes.patch` | active | repo | Supply changes.patch in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/follow-on.json` | active | repo | Supply follow-on.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/brief.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/rules.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/status.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/transcript.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/usage-after.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/usage-before.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211235-3955188/usage.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211235-3955188/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/brief.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/rules.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/status.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/transcript.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/usage-after.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/usage-before.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211258-3957420/usage.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211258-3957420/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/brief.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/inbox.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/inbox.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/result.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/rules.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/status.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/transcript.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/usage-after.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/usage-before.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-211726-3971685/usage.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-211726-3971685/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/brief.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/inbox.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/inbox.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/result.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/rules.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/status.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/transcript.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/usage-after.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/usage-before.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-212804-4004900/usage.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-212804-4004900/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/brief.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/inbox.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/inbox.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/result.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/rules.md` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/status.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/transcript.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/usage-after.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/usage-before.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/agy-jobs-sample/20261117-213817-4039868/usage.txt` | active | repo | Supply inputs/agy-jobs-sample/20261117-213817-4039868/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/CONVEYOR-CHIEFS-RESULTS.md` | active | repo | Supply inputs/build3-candidate/CONVEYOR-CHIEFS-RESULTS.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/EVIDENCE-C1-SETTLEMENT.md` | active | repo | Supply inputs/build3-candidate/EVIDENCE-C1-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/EVIDENCE-C2-SETTLEMENT.md` | active | repo | Supply inputs/build3-candidate/EVIDENCE-C2-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/EVIDENCE-C3-GRADE.md` | active | repo | Supply inputs/build3-candidate/EVIDENCE-C3-GRADE.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/README.md` | active | repo | Supply inputs/build3-candidate/README.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/TEST-EVIDENCE.txt` | active | repo | Supply inputs/build3-candidate/TEST-EVIDENCE.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/api_ctl.py` | active | repo | Supply inputs/build3-candidate/api_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/brief_feed.py` | active | repo | Supply inputs/build3-candidate/brief_feed.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/brief_feed_preflight.py` | active | repo | Supply inputs/build3-candidate/brief_feed_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/brief_feed_register.py` | active | repo | Supply inputs/build3-candidate/brief_feed_register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/brief_preflight.py` | active | repo | Supply inputs/build3-candidate/brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/build-brief.md` | active | repo | Supply inputs/build3-candidate/build-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/capture_drills.py` | active | repo | Supply inputs/build3-candidate/capture_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/conveyor.py` | active | repo | Supply inputs/build3-candidate/conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/deploy_conveyor.py` | active | repo | Supply inputs/build3-candidate/deploy_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/grade-brief.md` | active | repo | Supply inputs/build3-candidate/grade-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/guard_drill.py` | active | repo | Supply inputs/build3-candidate/guard_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/interrupt_drill_turns.py` | active | repo | Supply inputs/build3-candidate/interrupt_drill_turns.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/kill_drill.py` | active | repo | Supply inputs/build3-candidate/kill_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/lane_ctl.py` | active | repo | Supply inputs/build3-candidate/lane_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/ops.py` | active | repo | Supply inputs/build3-candidate/ops.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/package-template.json` | active | repo | Supply inputs/build3-candidate/package-template.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/package.json` | active | repo | Supply inputs/build3-candidate/package.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/probe_live_shape.py` | active | repo | Supply inputs/build3-candidate/probe_live_shape.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/register.py` | active | repo | Supply inputs/build3-candidate/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/registration_validator.py` | active | repo | Supply inputs/build3-candidate/registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/run_admission_suite.py` | active | repo | Supply inputs/build3-candidate/run_admission_suite.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/stage_drills.py` | active | repo | Supply inputs/build3-candidate/stage_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/stage_files.py` | active | repo | Supply inputs/build3-candidate/stage_files.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/__init__.py` | active | repo | Supply inputs/build3-candidate/tests/__init__.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/fixtures/register.py` | active | repo | Supply inputs/build3-candidate/tests/fixtures/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_admission_a4.py` | active | repo | Supply inputs/build3-candidate/tests/test_admission_a4.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_agy_ingest.py` | active | repo | Supply inputs/build3-candidate/tests/test_agy_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_brief_feed_bf1.py` | active | repo | Supply inputs/build3-candidate/tests/test_brief_feed_bf1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_brief_feed_bf2.py` | active | repo | Supply inputs/build3-candidate/tests/test_brief_feed_bf2.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_brief_feed_bf3.py` | active | repo | Supply inputs/build3-candidate/tests/test_brief_feed_bf3.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_brief_preflight.py` | active | repo | Supply inputs/build3-candidate/tests/test_brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_grade_independence_f1.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_grade_independence_f1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_ingest.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_ingest_enablement.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_ingest_enablement.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_ingest_legacy_tolerance.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_ingest_legacy_tolerance.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_ingest_pin_fix.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_ingest_pin_fix.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_offer_a123.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_offer_a123.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_offer_alias.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_offer_alias.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chief_offer_rollout.py` | active | repo | Supply inputs/build3-candidate/tests/test_chief_offer_rollout.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chiefs_grade_source.py` | active | repo | Supply inputs/build3-candidate/tests/test_chiefs_grade_source.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_chiefs_six_repair.py` | active | repo | Supply inputs/build3-candidate/tests/test_chiefs_six_repair.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_conveyor.py` | active | repo | Supply inputs/build3-candidate/tests/test_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_conveyor_integrity.py` | active | repo | Supply inputs/build3-candidate/tests/test_conveyor_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_core_hardening.py` | active | repo | Supply inputs/build3-candidate/tests/test_core_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_grade_folder_compat.py` | active | repo | Supply inputs/build3-candidate/tests/test_grade_folder_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_grade_independence.py` | active | repo | Supply inputs/build3-candidate/tests/test_grade_independence.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_history.py` | active | repo | Supply inputs/build3-candidate/tests/test_history.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_lane_families.py` | active | repo | Supply inputs/build3-candidate/tests/test_lane_families.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_lane_hardening.py` | active | repo | Supply inputs/build3-candidate/tests/test_lane_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_launch_receipt.py` | active | repo | Supply inputs/build3-candidate/tests/test_launch_receipt.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_pin_compat.py` | active | repo | Supply inputs/build3-candidate/tests/test_pin_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_preflight_integrity.py` | active | repo | Supply inputs/build3-candidate/tests/test_preflight_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_probe.py` | active | repo | Supply inputs/build3-candidate/tests/test_probe.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_reconciliation.py` | active | repo | Supply inputs/build3-candidate/tests/test_reconciliation.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_registration_validator.py` | active | repo | Supply inputs/build3-candidate/tests/test_registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_trigger_attribution.py` | active | repo | Supply inputs/build3-candidate/tests/test_trigger_attribution.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/tests/test_uploaded_driver.py` | active | repo | Supply inputs/build3-candidate/tests/test_uploaded_driver.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/verify_deployment.py` | active | repo | Supply inputs/build3-candidate/verify_deployment.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/build3-candidate/verify_routes.py` | active | repo | Supply inputs/build3-candidate/verify_routes.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/CONVEYOR-CHIEFS-RESULTS.md` | active | repo | Supply inputs/conveyor/CONVEYOR-CHIEFS-RESULTS.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/EVIDENCE-C1-SETTLEMENT.md` | active | repo | Supply inputs/conveyor/EVIDENCE-C1-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/EVIDENCE-C2-SETTLEMENT.md` | active | repo | Supply inputs/conveyor/EVIDENCE-C2-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/EVIDENCE-C3-GRADE.md` | active | repo | Supply inputs/conveyor/EVIDENCE-C3-GRADE.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/README.md` | active | repo | Supply inputs/conveyor/README.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/TEST-EVIDENCE.txt` | active | repo | Supply inputs/conveyor/TEST-EVIDENCE.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/api_ctl.py` | active | repo | Supply inputs/conveyor/api_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/brief_feed.py` | active | repo | Supply inputs/conveyor/brief_feed.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/brief_feed_preflight.py` | active | repo | Supply inputs/conveyor/brief_feed_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/brief_feed_register.py` | active | repo | Supply inputs/conveyor/brief_feed_register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/brief_preflight.py` | active | repo | Supply inputs/conveyor/brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/build-brief.md` | active | repo | Supply inputs/conveyor/build-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/capture_drills.py` | active | repo | Supply inputs/conveyor/capture_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/conveyor.py` | active | repo | Supply inputs/conveyor/conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/deploy_conveyor.py` | active | repo | Supply inputs/conveyor/deploy_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/grade-brief.md` | active | repo | Supply inputs/conveyor/grade-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/guard_drill.py` | active | repo | Supply inputs/conveyor/guard_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/interrupt_drill_turns.py` | active | repo | Supply inputs/conveyor/interrupt_drill_turns.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/kill_drill.py` | active | repo | Supply inputs/conveyor/kill_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/lane_ctl.py` | active | repo | Supply inputs/conveyor/lane_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/ops.py` | active | repo | Supply inputs/conveyor/ops.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/package-template.json` | active | repo | Supply inputs/conveyor/package-template.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/package.json` | active | repo | Supply inputs/conveyor/package.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/probe_live_shape.py` | active | repo | Supply inputs/conveyor/probe_live_shape.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/register.py` | active | repo | Supply inputs/conveyor/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/registration_validator.py` | active | repo | Supply inputs/conveyor/registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/run_admission_suite.py` | active | repo | Supply inputs/conveyor/run_admission_suite.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/stage_drills.py` | active | repo | Supply inputs/conveyor/stage_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/stage_files.py` | active | repo | Supply inputs/conveyor/stage_files.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/__init__.py` | active | repo | Supply inputs/conveyor/tests/__init__.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/fixtures/register.py` | active | repo | Supply inputs/conveyor/tests/fixtures/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_admission_a4.py` | active | repo | Supply inputs/conveyor/tests/test_admission_a4.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_brief_feed_bf1.py` | active | repo | Supply inputs/conveyor/tests/test_brief_feed_bf1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_brief_feed_bf2.py` | active | repo | Supply inputs/conveyor/tests/test_brief_feed_bf2.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_brief_feed_bf3.py` | active | repo | Supply inputs/conveyor/tests/test_brief_feed_bf3.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_brief_preflight.py` | active | repo | Supply inputs/conveyor/tests/test_brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_grade_independence_f1.py` | active | repo | Supply inputs/conveyor/tests/test_chief_grade_independence_f1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_ingest.py` | active | repo | Supply inputs/conveyor/tests/test_chief_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_ingest_enablement.py` | active | repo | Supply inputs/conveyor/tests/test_chief_ingest_enablement.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_ingest_legacy_tolerance.py` | active | repo | Supply inputs/conveyor/tests/test_chief_ingest_legacy_tolerance.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_ingest_pin_fix.py` | active | repo | Supply inputs/conveyor/tests/test_chief_ingest_pin_fix.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_offer_a123.py` | active | repo | Supply inputs/conveyor/tests/test_chief_offer_a123.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_offer_alias.py` | active | repo | Supply inputs/conveyor/tests/test_chief_offer_alias.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chief_offer_rollout.py` | active | repo | Supply inputs/conveyor/tests/test_chief_offer_rollout.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chiefs_grade_source.py` | active | repo | Supply inputs/conveyor/tests/test_chiefs_grade_source.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_chiefs_six_repair.py` | active | repo | Supply inputs/conveyor/tests/test_chiefs_six_repair.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_conveyor.py` | active | repo | Supply inputs/conveyor/tests/test_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_conveyor_integrity.py` | active | repo | Supply inputs/conveyor/tests/test_conveyor_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_core_hardening.py` | active | repo | Supply inputs/conveyor/tests/test_core_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_grade_folder_compat.py` | active | repo | Supply inputs/conveyor/tests/test_grade_folder_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_grade_independence.py` | active | repo | Supply inputs/conveyor/tests/test_grade_independence.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_history.py` | active | repo | Supply inputs/conveyor/tests/test_history.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_lane_families.py` | active | repo | Supply inputs/conveyor/tests/test_lane_families.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_lane_hardening.py` | active | repo | Supply inputs/conveyor/tests/test_lane_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_launch_receipt.py` | active | repo | Supply inputs/conveyor/tests/test_launch_receipt.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_pin_compat.py` | active | repo | Supply inputs/conveyor/tests/test_pin_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_preflight_integrity.py` | active | repo | Supply inputs/conveyor/tests/test_preflight_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_probe.py` | active | repo | Supply inputs/conveyor/tests/test_probe.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_reconciliation.py` | active | repo | Supply inputs/conveyor/tests/test_reconciliation.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_registration_validator.py` | active | repo | Supply inputs/conveyor/tests/test_registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_trigger_attribution.py` | active | repo | Supply inputs/conveyor/tests/test_trigger_attribution.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/tests/test_uploaded_driver.py` | active | repo | Supply inputs/conveyor/tests/test_uploaded_driver.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/verify_deployment.py` | active | repo | Supply inputs/conveyor/verify_deployment.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/inputs/conveyor/verify_routes.py` | active | repo | Supply inputs/conveyor/verify_routes.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/result.txt` | active | repo | Supply result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/agy-source.py` | active | repo | Supply scratch/agy-source.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/baseline-discovery.log` | active | repo | Supply scratch/baseline-discovery.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/baseline-established.log` | active | repo | Supply scratch/baseline-established.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/build-manifest.py` | active | repo | Supply scratch/build-manifest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/census-1.tsv` | active | repo | Supply scratch/census-1.tsv in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/census-2.tsv` | active | repo | Supply scratch/census-2.tsv in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/check-home-fixed.log` | active | repo | Supply scratch/check-home-fixed.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/check-home-fixed.py` | active | repo | Supply scratch/check-home-fixed.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/chief-source.py` | active | repo | Supply scratch/chief-source.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/edit-candidate.py` | active | repo | Supply scratch/edit-candidate.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix-delta.raw` | active | repo | Supply scratch/fix-delta.raw in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/CONVEYOR-CHIEFS-RESULTS.md` | active | repo | Supply scratch/fix1-applied/CONVEYOR-CHIEFS-RESULTS.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/EVIDENCE-C1-SETTLEMENT.md` | active | repo | Supply scratch/fix1-applied/EVIDENCE-C1-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/EVIDENCE-C2-SETTLEMENT.md` | active | repo | Supply scratch/fix1-applied/EVIDENCE-C2-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/EVIDENCE-C3-GRADE.md` | active | repo | Supply scratch/fix1-applied/EVIDENCE-C3-GRADE.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/README.md` | active | repo | Supply scratch/fix1-applied/README.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/TEST-EVIDENCE.txt` | active | repo | Supply scratch/fix1-applied/TEST-EVIDENCE.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/api_ctl.py` | active | repo | Supply scratch/fix1-applied/api_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/brief_feed.py` | active | repo | Supply scratch/fix1-applied/brief_feed.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/brief_feed_preflight.py` | active | repo | Supply scratch/fix1-applied/brief_feed_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/brief_feed_register.py` | active | repo | Supply scratch/fix1-applied/brief_feed_register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/brief_preflight.py` | active | repo | Supply scratch/fix1-applied/brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/build-brief.md` | active | repo | Supply scratch/fix1-applied/build-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/capture_drills.py` | active | repo | Supply scratch/fix1-applied/capture_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/conveyor.py` | active | repo | Supply scratch/fix1-applied/conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/deploy_conveyor.py` | active | repo | Supply scratch/fix1-applied/deploy_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/grade-brief.md` | active | repo | Supply scratch/fix1-applied/grade-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/guard_drill.py` | active | repo | Supply scratch/fix1-applied/guard_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/interrupt_drill_turns.py` | active | repo | Supply scratch/fix1-applied/interrupt_drill_turns.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/kill_drill.py` | active | repo | Supply scratch/fix1-applied/kill_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/lane_ctl.py` | active | repo | Supply scratch/fix1-applied/lane_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/ops.py` | active | repo | Supply scratch/fix1-applied/ops.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/package-template.json` | active | repo | Supply scratch/fix1-applied/package-template.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/package.json` | active | repo | Supply scratch/fix1-applied/package.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/probe_live_shape.py` | active | repo | Supply scratch/fix1-applied/probe_live_shape.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/register.py` | active | repo | Supply scratch/fix1-applied/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/registration_validator.py` | active | repo | Supply scratch/fix1-applied/registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/run_admission_suite.py` | active | repo | Supply scratch/fix1-applied/run_admission_suite.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/stage_drills.py` | active | repo | Supply scratch/fix1-applied/stage_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/stage_files.py` | active | repo | Supply scratch/fix1-applied/stage_files.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/__init__.py` | active | repo | Supply scratch/fix1-applied/tests/__init__.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/fixtures/register.py` | active | repo | Supply scratch/fix1-applied/tests/fixtures/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_admission_a4.py` | active | repo | Supply scratch/fix1-applied/tests/test_admission_a4.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_agy_ingest.py` | active | repo | Supply scratch/fix1-applied/tests/test_agy_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_brief_feed_bf1.py` | active | repo | Supply scratch/fix1-applied/tests/test_brief_feed_bf1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_brief_feed_bf2.py` | active | repo | Supply scratch/fix1-applied/tests/test_brief_feed_bf2.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_brief_feed_bf3.py` | active | repo | Supply scratch/fix1-applied/tests/test_brief_feed_bf3.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_brief_preflight.py` | active | repo | Supply scratch/fix1-applied/tests/test_brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_grade_independence_f1.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_grade_independence_f1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_ingest.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_ingest_enablement.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_ingest_enablement.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_ingest_legacy_tolerance.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_ingest_legacy_tolerance.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_ingest_pin_fix.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_ingest_pin_fix.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_offer_a123.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_offer_a123.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_offer_alias.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_offer_alias.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chief_offer_rollout.py` | active | repo | Supply scratch/fix1-applied/tests/test_chief_offer_rollout.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chiefs_grade_source.py` | active | repo | Supply scratch/fix1-applied/tests/test_chiefs_grade_source.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_chiefs_six_repair.py` | active | repo | Supply scratch/fix1-applied/tests/test_chiefs_six_repair.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_conveyor.py` | active | repo | Supply scratch/fix1-applied/tests/test_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_conveyor_integrity.py` | active | repo | Supply scratch/fix1-applied/tests/test_conveyor_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_core_hardening.py` | active | repo | Supply scratch/fix1-applied/tests/test_core_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_grade_folder_compat.py` | active | repo | Supply scratch/fix1-applied/tests/test_grade_folder_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_grade_independence.py` | active | repo | Supply scratch/fix1-applied/tests/test_grade_independence.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_history.py` | active | repo | Supply scratch/fix1-applied/tests/test_history.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_lane_families.py` | active | repo | Supply scratch/fix1-applied/tests/test_lane_families.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_lane_hardening.py` | active | repo | Supply scratch/fix1-applied/tests/test_lane_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_launch_receipt.py` | active | repo | Supply scratch/fix1-applied/tests/test_launch_receipt.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_pin_compat.py` | active | repo | Supply scratch/fix1-applied/tests/test_pin_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_preflight_integrity.py` | active | repo | Supply scratch/fix1-applied/tests/test_preflight_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_probe.py` | active | repo | Supply scratch/fix1-applied/tests/test_probe.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_reconciliation.py` | active | repo | Supply scratch/fix1-applied/tests/test_reconciliation.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_registration_validator.py` | active | repo | Supply scratch/fix1-applied/tests/test_registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_trigger_attribution.py` | active | repo | Supply scratch/fix1-applied/tests/test_trigger_attribution.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/tests/test_uploaded_driver.py` | active | repo | Supply scratch/fix1-applied/tests/test_uploaded_driver.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/verify_deployment.py` | active | repo | Supply scratch/fix1-applied/verify_deployment.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-applied/verify_routes.py` | active | repo | Supply scratch/fix1-applied/verify_routes.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/EVIDENCE-gen6-receipts.json` | active | repo | Supply scratch/fix1-repro/EVIDENCE-gen6-receipts.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/GEN7-RECEIPTS-MANIFEST.json` | active | repo | Supply scratch/fix1-repro/GEN7-RECEIPTS-MANIFEST.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/brief.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/rules.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/status.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/transcript.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/usage-after.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/usage-before.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/usage.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211235-3955188/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/brief.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/rules.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/status.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/transcript.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/usage-after.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/usage-before.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/usage.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211258-3957420/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/brief.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/inbox.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/inbox.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/result.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/rules.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/status.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/transcript.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/usage-after.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/usage-before.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/usage.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-211726-3971685/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/brief.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/inbox.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/inbox.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/result.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/rules.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/status.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/transcript.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/usage-after.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/usage-before.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/usage.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-212804-4004900/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/brief.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/inbox.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/inbox.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/result.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/result.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/rules.md` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/rules.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/status.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/status.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/transcript.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/transcript.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/usage-after.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/usage-after.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/usage-before.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/usage-before.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/usage.txt` | active | repo | Supply scratch/fix1-repro/inputs/agy-jobs-sample/20261117-213817-4039868/usage.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/scratch/build-manifest.py` | active | repo | Supply scratch/fix1-repro/scratch/build-manifest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/scratch/census-1.tsv` | active | repo | Supply scratch/fix1-repro/scratch/census-1.tsv in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/scratch/census-2.tsv` | active | repo | Supply scratch/fix1-repro/scratch/census-2.tsv in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/scratch/pc-watcher-check.txt` | active | repo | Supply scratch/fix1-repro/scratch/pc-watcher-check.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fix1-repro/scratch/rehearse.py` | active | repo | Supply scratch/fix1-repro/scratch/rehearse.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fixed-agy.log` | active | repo | Supply scratch/fixed-agy.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fixed-discovery.log` | active | repo | Supply scratch/fixed-discovery.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/fixed-established.log` | active | repo | Supply scratch/fixed-established.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/manifest-fixed.log` | active | repo | Supply scratch/manifest-fixed.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/pc-carriers.sha256` | active | repo | Supply scratch/pc-carriers.sha256 in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/recheck-census-1.tsv` | active | repo | Supply scratch/recheck-census-1.tsv in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/recheck-census-2.tsv` | active | repo | Supply scratch/recheck-census-2.tsv in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/rehearsal-fixed.log` | active | repo | Supply scratch/rehearsal-fixed.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/rehearse.py` | active | repo | Supply scratch/rehearse.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/run-common-suite.py` | active | repo | Supply scratch/run-common-suite.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/suite-deps/deploy_windmill.py` | active | repo | Supply scratch/suite-deps/deploy_windmill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/scratch/suite-parity.log` | active | repo | Supply scratch/suite-parity.log in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/CONVEYOR-CHIEFS-RESULTS.md` | active | repo | Supply work/CONVEYOR-CHIEFS-RESULTS.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/EVIDENCE-C1-SETTLEMENT.md` | active | repo | Supply work/EVIDENCE-C1-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/EVIDENCE-C2-SETTLEMENT.md` | active | repo | Supply work/EVIDENCE-C2-SETTLEMENT.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/EVIDENCE-C3-GRADE.md` | active | repo | Supply work/EVIDENCE-C3-GRADE.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/README.md` | active | repo | Supply work/README.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/TEST-EVIDENCE.txt` | active | repo | Supply work/TEST-EVIDENCE.txt in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/api_ctl.py` | active | repo | Supply work/api_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/brief_feed.py` | active | repo | Supply work/brief_feed.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/brief_feed_preflight.py` | active | repo | Supply work/brief_feed_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/brief_feed_register.py` | active | repo | Supply work/brief_feed_register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/brief_preflight.py` | active | repo | Supply work/brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/build-brief.md` | active | repo | Supply work/build-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/capture_drills.py` | active | repo | Supply work/capture_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/conveyor.py` | active | repo | Supply work/conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/deploy_conveyor.py` | active | repo | Supply work/deploy_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/grade-brief.md` | active | repo | Supply work/grade-brief.md in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/guard_drill.py` | active | repo | Supply work/guard_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/interrupt_drill_turns.py` | active | repo | Supply work/interrupt_drill_turns.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/kill_drill.py` | active | repo | Supply work/kill_drill.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/lane_ctl.py` | active | repo | Supply work/lane_ctl.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/ops.py` | active | repo | Supply work/ops.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/package-template.json` | active | repo | Supply work/package-template.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/package.json` | active | repo | Supply work/package.json in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/probe_live_shape.py` | active | repo | Supply work/probe_live_shape.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/register.py` | active | repo | Supply work/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/registration_validator.py` | active | repo | Supply work/registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/run_admission_suite.py` | active | repo | Supply work/run_admission_suite.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/stage_drills.py` | active | repo | Supply work/stage_drills.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/stage_files.py` | active | repo | Supply work/stage_files.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/__init__.py` | active | repo | Supply work/tests/__init__.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/fixtures/register.py` | active | repo | Supply work/tests/fixtures/register.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_admission_a4.py` | active | repo | Supply work/tests/test_admission_a4.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_agy_ingest.py` | active | repo | Supply work/tests/test_agy_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_brief_feed_bf1.py` | active | repo | Supply work/tests/test_brief_feed_bf1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_brief_feed_bf2.py` | active | repo | Supply work/tests/test_brief_feed_bf2.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_brief_feed_bf3.py` | active | repo | Supply work/tests/test_brief_feed_bf3.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_brief_preflight.py` | active | repo | Supply work/tests/test_brief_preflight.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_grade_independence_f1.py` | active | repo | Supply work/tests/test_chief_grade_independence_f1.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_ingest.py` | active | repo | Supply work/tests/test_chief_ingest.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_ingest_enablement.py` | active | repo | Supply work/tests/test_chief_ingest_enablement.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_ingest_legacy_tolerance.py` | active | repo | Supply work/tests/test_chief_ingest_legacy_tolerance.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_ingest_pin_fix.py` | active | repo | Supply work/tests/test_chief_ingest_pin_fix.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_offer_a123.py` | active | repo | Supply work/tests/test_chief_offer_a123.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_offer_alias.py` | active | repo | Supply work/tests/test_chief_offer_alias.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chief_offer_rollout.py` | active | repo | Supply work/tests/test_chief_offer_rollout.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chiefs_grade_source.py` | active | repo | Supply work/tests/test_chiefs_grade_source.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_chiefs_six_repair.py` | active | repo | Supply work/tests/test_chiefs_six_repair.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_conveyor.py` | active | repo | Supply work/tests/test_conveyor.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_conveyor_integrity.py` | active | repo | Supply work/tests/test_conveyor_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_core_hardening.py` | active | repo | Supply work/tests/test_core_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_grade_folder_compat.py` | active | repo | Supply work/tests/test_grade_folder_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_grade_independence.py` | active | repo | Supply work/tests/test_grade_independence.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_history.py` | active | repo | Supply work/tests/test_history.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_lane_families.py` | active | repo | Supply work/tests/test_lane_families.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_lane_hardening.py` | active | repo | Supply work/tests/test_lane_hardening.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_launch_receipt.py` | active | repo | Supply work/tests/test_launch_receipt.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_pin_compat.py` | active | repo | Supply work/tests/test_pin_compat.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_preflight_integrity.py` | active | repo | Supply work/tests/test_preflight_integrity.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_probe.py` | active | repo | Supply work/tests/test_probe.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_reconciliation.py` | active | repo | Supply work/tests/test_reconciliation.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_registration_validator.py` | active | repo | Supply work/tests/test_registration_validator.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_trigger_attribution.py` | active | repo | Supply work/tests/test_trigger_attribution.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/tests/test_uploaded_driver.py` | active | repo | Supply work/tests/test_uploaded_driver.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/verify_deployment.py` | active | repo | Supply work/verify_deployment.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/inputs/specimens/sevenfeed-fix1/work/verify_routes.py` | active | repo | Supply work/verify_routes.py in the sevenfeed-fix1 staging specimen |
| `scripts/staging-automator/specs/bf5-relay.json` | active | repo | Describe how to stage the bf5-relay fixture package |
| `scripts/staging-automator/specs/bf6-seat.json` | active | repo | Describe how to stage the bf6-seat fixture package |
| `scripts/staging-automator/tests/test_stage_package.py` | active | repo | Test staging, replay boundaries and specimen byte parity |
| `scripts/staging-automator/tool/stage_package.py` | active | repo | Validate and stage build and grade packages |
| `scripts/tests/test_driver_guard.py` | active | repo | Test driver guard |
| `scripts/tests/test_grade_launch_guard.py` | active | repo | Test grade launch guard |
| `scripts/tmux-lanes-server.sh` | active | handheld, pc | Manage the dedicated tmux server for lane drivers |
| `scripts/tmux-lanes.service` | active | handheld, pc | Run the dedicated tmux server for lane drivers |
| `shield-cue/cue.sh` | active | thinkcentre | Run the legacy Shield playlist cue chain |
| `shield-cue/fire_first.sh` | active | thinkcentre | Start playback of the first Shield playlist item |
| `watchdog/golden-watchdog.py` | active | thinkcentre | Restore watched live files from golden copies when they drift |
| `watchdog/manifest.tsv` | active | thinkcentre | Map golden files to the paths the watchdog restores |
