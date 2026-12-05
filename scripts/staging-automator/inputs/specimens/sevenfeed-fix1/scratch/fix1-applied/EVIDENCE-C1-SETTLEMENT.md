# C1 settlement and deploy record — baseline for conveyor C2

Stated by Five on 2026-11-14 from the conveyor's records and Five's
own deploy checks. The C2 build stages against the live post-C1
source; this file is the settlement citation for that baseline
(the raw grade file alone is never the citation).

- conveyor-core-3 build completed 59/59 tests (42 frozen + 17 new).
- conveyor-core-3-grade-2: independent grade ACCEPT (59/59 suite,
  12/12 replay groups, 51/51 hash comparisons, no findings). Five
  settled ACCEPT on 2026-11-14 (record state: accepted).
- Five deployed the graded payload to the live conveyor source on
  the ThinkCentre the same day: changed files matched the graded
  manifest hashes, then Five set ROUTE_ENABLED['pc'] to False in
  the live conveyor.py (the PC is closed). Live conveyor.py SHA-256
  after the flip: 134c21357068ca673157b6e191585f4f917976d322ec55a33d0a28c8a368089b
  (graded payload hash 1bfc3ff66e32af37eb254ce4cdf24a95cbf37f1f3effeee57932662ad97b0178;
  the one-constant difference is the recorded deploy difference).
- Deploy route: deploy_windmill.py --conveyor (script
  8d42d3d9b46f8cf6), flow restarted via api_ctl cancel/start, cycles
  advancing with 0 failed cycles, state-latest probed_at fresh,
  and package states unchanged across the deploy (Five's checks).
- Live suite after deploy: 58/59. The one failure is
  test_core_hardening.py test_shipped_constants, which asserts the
  shipped ROUTE_ENABLED defaults and trips on the recorded live
  pc:False difference. Accepted live-tree baseline, not a defect.
- Access fix recorded with the deploy: conveyor files are created
  root-owned with the C1 umask; Five set the pilot tree's group to
  server with setgid on its directories so Five's tooling keeps
  read/write access (files land root:server 660).
