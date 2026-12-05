# seven-conveyor-feed-1-fix1

Builder self-check for the authorized handheld fix round. The grade’s fix-now finding blocked the next step when Seven retained a thirteenth completed job with its finish ring. The shared 24-event projection budget rejected the pass. At 33 retained streams the shared snapshot ceiling rejected it before projection. Both failures left the home unavailable with zero previews. The grade’s fix-inline handoff already carried the corrected landing criterion in this package. That criterion is **records delta for the new home = ZERO durable records**. Any nonzero delta stops landing.

## Patch proof

All 244 baseline entries passed before editing. The starting work tree matched `inputs/build3-candidate/` byte-for-byte. All 242 other pinned entries passed again after editing. From a fresh copy of the build-3 tree, `git apply --check` and `git apply` exited 0. The applied tree matched `work/` with `diff -qr`. The patch contains only the two work files below. The corrected handoff is the staged file.

| File | SHA-256 |
| --- | --- |
| `work/conveyor.py` | `3049efd099e2eb1cdaaf940f58f551ff7413f3134ecfb0e53cc3b6a1cd5be743` |
| `work/tests/test_agy_ingest.py` | `286a50f11d52ce23b6f30ef35d7a58082c7780832fd61bc0f07ac711d578212d` |
| `changes.patch` | `c8f58af800041a89cfb3d192c7aa3e46cc0f6c4d8aac612c4eadbe7334eff8fc` |
| `follow-on.json` | `806e0185d4eb5e215e4e2524cc26b87bb9699897e1b0c075f1a128f5515f64fd` |

## Boundary reproduction and shadow writes

`scratch/check-home-fixed.py` passed the grade’s profile-shape and receipt assertions with the shipped profile and exact manifest. The bounded lane reader returned every driver-shaped status and ring in the scenarios below. Each row produced one diagnostic for `pc-seven-gemini`, an empty error map, an empty package list, and an empty queue packages directory. Direct calls to observation and projection in the same preview mode completed at every count.

| Retained finishes | Source reports | Preview records | Home errors | Durable records |
| ---: | ---: | ---: | ---: | ---: |
| 5 | 5 | 5 | 0 | 0 |
| 12 | 12 | 12 | 0 | 0 |
| 13 | 13 | 13 | 0 | 0 |
| 32 | 32 | 32 | 0 | 0 |
| 33 | 33 | 33 | 0 | 0 |
| 200 | 200 | 200 | 0 | 0 |

The 200-finish case used two production source pages. A separate mixed-rollout scenario let the first enabled gen-6 home consume all 24 durable event slots on 12 builds. Agy still previewed 33 records and wrote zero durable agy records, checkpoints, or anchors. The default helper guards independently refused 13 new builds at projection and 33 streams at observation. See `scratch/check-home-fixed.log`.

## Gen-6 reconciliation and remaining limits

The shared observation and projection functions keep the 32-stream and 24-event guards on by default. The rollout bypasses them only for the agy home in its effective shadow mode. Once the aggregate durable event budget is spent, the rollout still skips every home that was previously stopped by that budget except agy shadow. The gen-6 home selection order, receipt qualification, checkpoint and journal writes, anchor handling and ring authorization behave as before. Enabled agy uses the same guards as enabled gen-6. The shadow branch returns its diagnostic before durable write paths.

The unchanged fixtures `test_all_home_read_fixture_never_falls_through_or_adds_a_ninth`, `test_missing_corrupt_and_stale_checkpoint_cannot_reinitialize`, `test_interrupted_checkpoint_publish_recovers_event_and_pending_ring_once`, and `test_shadow_with_qualified_report_never_applies_or_delivers` passed. So did the eight existing agy tests, including `test_shipped_shadow_projects_no_records_or_offers_durably`. The rehearsal compared all six gen-6 checkpoints and six anchors byte-for-byte across the mixed rollout and subsequent scratch-only scenarios.

- **Collection and snapshot size.** The wire and observation caps remain 1 MiB, with at most 16 pages of 64 KiB. Accumulated report paths and carrier metadata can exceed that size and cause the home to refuse the snapshot. The four-second rollout collection budget can defer availability when reads across homes consume the budget or when slow transport requires continuation. A source change between pages invalidates the accumulated digest.
- **Source scan.** The underlying reader still allows 2,048 scan steps, 8 MiB of carrier bytes and two seconds per scan. A large job directory, many carrier reads, large transcripts, or a slow filesystem can exhaust these limits. The step budget counts filesystem work such as each job directory seen and each carrier read and verified.
- **Ring logs.** Current and first-rotated logs each remain bounded to 8 MiB and 100,000 lines. An oversized or incomplete log can refuse a source pass. When a finish ring ages out of both files, the job is omitted even if its folder remains.
- **Authority and identity.** The mixed profile requires a readable, correctly pinned receipt manifest of at most 2 MiB and 256 rows. If that shared file is missing, changed, or oversized, collection stops before preview. Retained finishes without individual receipts can still preview as unqualified. An existing queue record with a conflicting driver, machine, chief, or work directory under the same ID causes the home to refuse projection. The staged historical receipt inventory covers 57 legacy rows.

## Suites

Used the staged common-suite runner, `scratch/suite-deps` on `PYTHONPATH`, and `PYTHONDONTWRITEBYTECODE=1`. Ran full discovery via `run_admission_suite.py` and focused agy via `python3 -m unittest -v tests.test_agy_ingest`.

| Check | Build 3 | Fix 1 | Failures / errors / skips in the runs |
| --- | ---: | ---: | ---: |
| Established paired suite | 435/435 | 435/435 | 0 / 0 / 0 |
| Full discovery | 443/443 | 445/445 | 0 / 0 / 0 |
| Focused agy | 8/8 graded | 10/10 | 0 / 0 / 0 |
| Scratch rehearsal | 6/6 graded | 6/6 | 0 / 0 / 0 |

Established IDs and outcomes matched exactly. All 443 build-3 discovery IDs passed again. The two new IDs cover 13 and 33 finishes. They exercise the complete shipped home roster and ingest modes with a scratch operator store and a fixture receipt pin so the tests can run from the tree alone. Both fixtures compare the full queue and operator file state before and after rollout. See `scratch/suite-parity.log` and `scratch/rehearsal-fixed.log`.

## Manifest and handoff

The unchanged `scratch/build-manifest.py` ran from an isolated copy with `work/` on `PYTHONPATH`. The staged watcher file required by the script was absent here. The original build packet and the independent grade’s staged copy agreed byte-for-byte, so the scratch rerun used that file. Its SHA-256 is `f5252e7eda4d207a9e8b6fa9a8684364d3b1c2747ef1fe1fd1150be64e9e1582`.

The regenerated manifest matched `GEN7-RECEIPTS-MANIFEST.json` with `cmp`. It has 42,684 bytes, 62 receipt rows, and SHA-256 `d5bb3fc419c8432655b31757969a3ddb81086d1ae548e4fd8717e72b982b1e72`. The five agy rows use issuance epoch `1794969539` and exclusive expiry `1795574339`. The first 57 rows match the pinned gen-6 evidence, SHA-256 `0c60bfcebb56dc7fc079faeafe037cff3057df2b581431f97cf6c238fb4f4706`. **Re-pin required: none.** The gen-7 manifest bytes and profile policy pin are unchanged. See `scratch/manifest-fixed.log`.

The package is ready for the assigned independent focused recheck. The brief authorizes this offline fix and its scratch checks. Live census, receipt issuance, commit, push, deployment and landing were outside this run.
