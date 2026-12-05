# Build brief: conveyor C3 fix round (carried-pin compatibility)

## Goal

Fix exactly one finding from the conveyor-c3-1 grade (staged as
EVIDENCE-C3-GRADE.md): F1. The C3 pin projection includes the new
`grade_folder` field, so a submission carrying a valid pre-C3
work_order_pin is rejected at registration. Previously valid
submissions must stay valid. Everything else C3 built stands as
graded: 6 of 7 check groups passed, and this round touches
nothing else.

## Baseline

The staged source in this work dir is conveyor-c3-1's graded
`patched/` payload, pinned in package.json. The C3 settlements
and grade evidence are staged as EVIDENCE files.

## Build scope (F1 only)

1. When registration validates a SUBMITTED (carried)
   work_order_pin, the comparison must accept a pin minted under
   the pre-C3 projection (which has no grade_folder field) when
   the submission otherwise matches that projection exactly. The
   record the conveyor stores then carries its own newly minted
   C3 pin, including grade_folder, for the rest of its lifecycle.
2. A carried pin that matches NEITHER the pre-C3 projection nor
   the C3 projection is still rejected as altered. Unpinned
   submissions register exactly as before. Legacy records drive
   exactly as before.
3. Tests in tests/test_grade_independence.py (or a new
   tests/test_pin_compat.py) proving the grade's five focused
   verifications: legacy carried pin accepted; altered carried
   pin rejected; the stored record's minted pin includes
   grade_folder; unpinned registration preserved; legacy driving
   preserved.

## Hard rules

- Scope is the pin comparison only. No other C3 behavior changes;
  no C1 or C2 semantics change; the frozen test files
  (test_conveyor.py, test_probe.py, test_history.py) stay
  byte-identical.
- N1 from the grade (grade-folder allowlist enforced at
  preparation, not rescanned at launch) is a named limit, out of
  scope for this round.
- No live deployment; deployment is Five's step from the
  manifest after this fix is accepted.

## Deliverables (in this work dir)

- `patched/` with the complete conveyor source carrying the fix.
- `CONVEYOR-C3-2-RESULTS.md`: what changed, the five focused
  verifications with evidence, full suite counts (the sole
  accepted failure is test_shipped_constants).
- `DEPLOY-MANIFEST.md`: refreshed payload hashes and the same
  deploy steps as C3's manifest (quiet point, hash verify,
  ROUTE_ENABLED['pc'] stays False, rollback, the unsettled-C3-
  records warning now reading that C3 deploys only through this
  fix).

## Acceptance shape

The five focused verifications pass; the full suite is green
except the one accepted baseline failure; the C3 feature tests
(18) still pass unchanged in behavior; the diff against the
staged baseline is confined to the pin comparison and its tests.
