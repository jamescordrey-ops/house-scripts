# seven-conveyor-feed-1-fix1 — fix the agy shadow preview ceiling (grade fix-now: previews die at 13 retained finishes)

Build brief, fix round 1. Sandbox: this package dir (/home/bazzite/packages/seven-conveyor-feed-1-fix1) is your work dir. Build on the handheld. Pool read before this launch: 67.0% used. No live changes of any kind: no deploy, no receipt issuance, no commit, no push, no live census. All fixtures are synthetic; you do not need the PC for this fix.

## Why

The independent grade of seven-conveyor-feed-1 (build 3) returned NOT ACCEPT with one fix-now blocker and one fix-inline paperwork item. Everything else in build 3 passed and is not reopened: home shape, patch integrity, the paired suites, the gen-7 manifest, and the scratch rehearsal. The full verdict is staged as EVIDENCE-GRADE-VERDICT.md; read it before you edit.

## Baseline (verify before you edit; a mismatch stops the build)

- BASELINE.sha256 sits at the package root with 244 entries, paths relative to the package root. Run `sha256sum -c BASELINE.sha256` from the package root first; it must pass 244/244.
- work/ and inputs/build3-candidate/ are byte-identical copies of the graded build-3 candidate tree. This is the tree you fix. Key hashes from the verdict:
  - conveyor.py `f1457e022406ed7188ebe1a2a3305ffd9f58c7c6fed28e302cfea0d06847106e`
  - tests/test_agy_ingest.py `e503c503b12771b6ed256a4cbcce634e10bd1d6980c015d04dc4f091a761fe34`
  - tests/test_chief_ingest.py `971d33ad4fa424109cd93622c6a1c54ab4f3ce23322351035cec67a062443fa3`
  - tests/test_chief_ingest_enablement.py `9a95ac65cb5ced9a923eec310588b7429b6e3e280a27036ddb5ac6a507791bc1`
  - build-3 changes.patch `c400deb28f25bec03acd9bbd5b5160c18d8d818f9af04ffd08e707991017ccfe` (staged as EVIDENCE-build3-changes.patch)
- inputs/conveyor/ is the pristine pre-build-3 tree (64 files), staged for reference and for the reproducer's baseline profile. inputs/agy-jobs-sample/ holds the 41 staged carrier files.
- GEN7-RECEIPTS-MANIFEST.json at the package root: 42,684 bytes, 62 rows, sha256 `d5bb3fc419c8432655b31757969a3ddb81086d1ae548e4fd8717e72b982b1e72`. EVIDENCE-gen6-receipts.json is the gen-6 manifest (39,076 bytes, 57 receipts, pin 0c60bfce).

## The defect (from the verdict, verified against the staged code)

With the shipped shadow profile, the (pc, seven-gemini) home returns previews for 5 and 12 retained finished agy jobs, but at 13 retained finishes it returns zero previews and the home errors `{'chief-pc-seven-gemini': 'chief guarded ingest unavailable; checkpoint retained'}`. Evidence: EVIDENCE-check-home.log; reproducer: EVIDENCE-check-home.py.

Cause chain, in the candidate's conveyor.py:

- Shadow mode writes no checkpoint, so every rollout pass re-projects the home's full retained set from `old=None`.
- `_chief_project` (def at conveyor.py:2345) prepares two events per finished job through its `capture()` helper, which raises `ValueError('chief event budget exhausted')` when the prepared count reaches `_CHIEF_EVENT_LIMIT = 24` (conveyor.py:2143; the raise is at conveyor.py:2357). 12 jobs x 2 events = 24 fits exactly; the 13th job's first event crosses the budget, the projection raises, and the rollout reports the whole home unavailable.
- Second ceiling, hit earlier at 33 jobs: `_chief_observation` (def at conveyor.py:2257) raises `ValueError('chief snapshot stream limit')` when a snapshot carries more than 32 distinct streams (conveyor.py:2266), before projection even starts.

Both ceilings are inherited guards from the gen-6 enabled homes, where a checkpoint advances every pass and only the delta is projected. The shadow home never advances, so normal accumulation of retained finishes is guaranteed to cross them. Seven keeping 13 finished job folders is the ordinary operating case, not an edge case.

## Fix requirements

1. **Boundary behavior.** With the shipped shadow profile, scratch rollout passes over 5, 12, 13, 32, and 33 retained driver-shaped finishes each return that many preview records for the (pc, seven-gemini) home, with no home error and the home available. The grader's reproducer scenario (EVIDENCE-check-home.py) must pass at 13 and at 33+ retained finishes under the corrected expectation: its profile-shape and receipt sections pass unchanged; its capacity section as staged asserts the defect (for count > 12 it expects zero previews, the unavailable error, and the ValueError), so run it in an inverted form (your own copy under scratch/, e.g. scratch/check-home-fixed.py) where counts 13, 32, and 33 assert projected == count, errors empty, durable == 0, and no ValueError out of `_chief_observation` or `_chief_project`. Report the reproducer outcome per count in RESULTS.md.
2. **No moved cliff.** Do not fix this by raising `_CHIEF_EVENT_LIMIT` or the 32-stream ceiling to a larger constant: retained finishes grow without bound in normal operation, so any fixed per-pass ceiling on the shadow preview path re-creates this failure at a larger count. The shadow preview path must not be gated by a per-pass event budget or stream ceiling that retained finishes can exhaust. Any bound that remains on the agy shadow path (for example the snapshot byte limit at conveyor.py:2260) must be named in RESULTS.md as a stated limit with its real-world trigger. Gen-6 enabled homes keep their current guards exactly: the event budget and the stream ceiling still govern the enabled/commit path, and every gen-6 checkpoint, anchor, and shadow-write check in the retained suites passes unmodified. If your fix changes a shared constant or a shared function, RESULTS.md must carry the reconciliation: which gen-6 behavior changes, why it is safe, and which unmodified gen-6 fixtures prove it. Note: no staged test references 'chief event budget exhausted' or 'chief snapshot stream limit' (verified by grep over the candidate tests), so no frozen test pins the defective shadow behavior; do not edit existing tests to accommodate the defect.
3. **Shadow discipline and manifests unchanged.** Shadow passes write zero durable records at every tested count (the queue's packages dir stays empty and no records are emitted, as the reproducer asserts). Gen-6 homes, checkpoints, and anchors stay byte-identical in the rehearsal. GEN7-RECEIPTS-MANIFEST.json must still reproduce byte-identically by rerunning scratch/build-manifest.py against your fixed tree (pin `d5bb3fc4`), and EVIDENCE-gen6-receipts.json stays untouched. If your fix changes any byte that feeds the manifest, stop and say so in RESULTS.md instead of shipping it: the manifest pin is expected to survive this fix unchanged.
4. **Paperwork correction (the grade's fix-inline).** follow-on.json at this package root is the corrected handoff: its landing instruction reads records delta for the new home = ZERO durable records, per settlement section 3. The build-3 original (staged as EVIDENCE-follow-on-original.json) carried the pre-settlement wording 'records delta = only the new home's records'. Keep the corrected follow-on.json as a deliverable of this package, and make RESULTS.md and every other closing-watch or landing text you write use the same delta-zero criterion. No deliverable of yours may carry the pre-settlement delta.
5. **Suites.** Use the grade's recipe (scratch/run-common-suite.py, PYTHONPATH with scratch/suite-deps, PYTHONDONTWRITEBYTECODE=1):
   - Established paired suite from inputs/build3-candidate/: 435/435. From work/: 435/435, with ID sets and outcomes identical to the baseline run.
   - Full discovery from work/: the 443 build-3 IDs plus your new fixtures, all passing.
   - Focused agy (`python3 -m unittest tests.test_agy_ingest` from work/): the 8 existing tests pass unmodified, plus new boundary fixtures you add at 13 and at 33 retained finishes. The new fixtures drive the shipped shadow profile through `run_chief_rollout` with driver-shaped status files and rings and a scratch operator store (model them on EVIDENCE-check-home.py's `build_job` scenario) and assert previews == count, no home error, and zero durable records. State the new focused count in RESULTS.md.
   - The scratch rehearsal (scratch/rehearse.py) still passes 6/6 against work/.

## Deliverables (landing packet; no packet, no landing)

- work/ — the fixed tree. Edit only inside work/ (plus your own scratch/ additions and the deliverables at the package root).
- changes.patch at the package root — the fix delta only, from inputs/build3-candidate/ to work/: `git apply --check` clean against a fresh copy of inputs/build3-candidate/, and the applied tree byte-identical to work/.
- RESULTS.md at the package root — changed files with sha256, clean-apply proof, suite counts against the build-3 numbers (435 established / 443 discovery / 8 focused agy) with the new counts stated, the reproducer outcome at 5/12/13/32/33, the manifest reproduction proof, the remaining-limit statement (requirement 2), the gen-6 reconciliation if any shared code changed, and the re-pin statement (expected: none, the gen-7 manifest and its policy pin are unchanged; say so explicitly).
- result.txt at the package root, first line DONE.
- follow-on.json at the package root, corrected as staged, consistent with RESULTS.md.

## Out of scope

No deploy, no receipt issuance, no live census, no commit or push, no change to the gen-6 homes or their policy, no change to the agy driver (EVIDENCE-agy-rc-job.sh), no offers change (offers stay shadow), no change to inputs/ or to any EVIDENCE file.

## Follow-on (already decided, do not do it yourself)

Independent focused recheck by an uninvolved Sol seat (not seats 1, 2, 3, 4, or 5), scoped to the boundary fixtures, the shadow-write checks, and manifest reproduction. On ACCEPT: Five lands the profile commit via the PC git route and performs the deploy as the operator act per follow-on.json; receipt issuance must reproduce the gen-7 manifest byte-identically (pin d5bb3fc4) or the deploy stops. You do not commit, push, deploy, grade, or land anything.
