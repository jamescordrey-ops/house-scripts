NOT ACCEPT

Fix-now blocker. With 13 ordinary finished agy jobs and their rings retained, the shipped shadow profile returns zero agy previews and reports the whole home unavailable. The same run with 12 jobs previews all 12. This blocks acceptance of the continuing feed.

Independent grade on the handheld under the grade brief and Five’s settlement. I did not build the package or change the candidate.

## 1. Staging and baseline

- `sha256sum -c GRADE-INPUTS.sha256` passed 336/336 before opening the package. The initial inventory comparison found 336 unique pinned files, 0 missing files and 0 extra staged files after applying the brief’s exclusions and omitting the inventory manifest itself. `cmp grade-brief.md .codex-rc-20261117-223556-3180198/brief.txt` passed. A post-run checksum check passed again.
- `(cd package/inputs && sha256sum -c ../BASELINE.sha256)` passed 105/105, with 64 conveyor files and 41 agy files.
- `wc -c`, JSON parsing and `sha256sum` confirmed 39,076 bytes, 57 receipts and SHA-256 `0c60bfcebb56dc7fc079faeafe037cff3057df2b581431f97cf6c238fb4f4706` for the gen-6 manifest. The driver SHA-256 was `b1fbca042b0a5458182e4dd1d108a2d39e5af165a6c08303d81613ac0a3a4ca9`. The staged driver writes the complete final status by rename after processing the result.
- `cmp` matched both staged censuses and both recheck snapshots. All four hash to `8b5aa9ac7bc83e3d467a0073fe4be1f5af227975e539a0fab1a119c077e9d96c` and list five finished jobs. Running `sha256sum -c --quiet ../../scratch/pc-carriers.sha256` from the sample root verified all 41 carrier files against the staged PC inventory.

## 2. Patch integrity and scope

From a fresh `cp -a` of `package/inputs/conveyor`, `git apply --check` and `git apply` both exited 0. `diff -qr .grade-scratch/applied package/work` exited 0 with no differences. `git apply --numstat package/changes.patch` listed only the four expected files. All five hashes matched RESULTS.md.

| File | SHA-256 |
| --- | --- |
| `conveyor.py` | `f1457e022406ed7188ebe1a2a3305ffd9f58c7c6fed28e302cfea0d06847106e` |
| `tests/test_agy_ingest.py` | `e503c503b12771b6ed256a4cbcce634e10bd1d6980c015d04dc4f091a761fe34` |
| `tests/test_chief_ingest.py` | `971d33ad4fa424109cd93622c6a1c54ab4f3ce23322351035cec67a062443fa3` |
| `tests/test_chief_ingest_enablement.py` | `9a95ac65cb5ced9a923eec310588b7429b6e3e280a27036ddb5ac6a507791bc1` |
| `changes.patch` | `c400deb28f25bec03acd9bbd5b5160c18d8d818f9af04ffd08e707991017ccfe` |

## 3. Home shape and shadow discipline

- `python3 .grade-scratch/check-home.py` compared the staged profiles and full source rosters. The sole added home is `(pc, seven-gemini)` at `/home/bazzite/agy-jobs`. Its effective policy is gen 7 with shadow ingest. Offers remain shadow. Agy is outside the approved offer roster. The six gen-6 homes retain their paths, enabled ingest and gen-6 checkpoint and anchor authority. The other legacy source entries, legacy ID generator and ring-routing table are unchanged.
- The five agy IDs have the form `chief-stream-seven-gemini-<stamp>`, with no machine component. They are disjoint from the 57 staged historical receipt IDs. The collision test runs a valid legacy record and the agy source through the same ID, then checks that the existing record is unchanged and the second home writes nothing. The shared guard compares driver, machine, chief and work directory before applying a projected event.
- The staged receipts provide a historical ID inventory for those 57 rows. No retired-record queue export is staged. The historical naming code is unchanged and the fail-closed guard still covers a legacy slug beginning `gemini-` that happens to equal an agy stamp when the chief prefix is included.

## 4. Independent suite rerun

Ran `python3 "$grade/package/scratch/run-common-suite.py"` from both `package/inputs/conveyor` and `package/work`, with `PYTHONPATH="$PWD:$grade/package/scratch/suite-deps"`, `PYTHONDONTWRITEBYTECODE=1` and equivalent grade-local temporary directories. The supplied sibling `deploy_windmill.py` hashes to `6b0416b9b380bf3b32130c3b4417649608a7b49add423fd71ac42d7c6a7fa701`, matching the landing packet. From `package/work` in the same environment I also ran `python3 run_admission_suite.py` and `python3 -m unittest -v tests.test_agy_ingest`.

| Run | Run / passed | Failures | Errors | Skips |
| --- | ---: | ---: | ---: | ---: |
| Baseline established | 435 / 435 | 0 | 0 | 0 |
| Candidate established | 435 / 435 | 0 | 0 | 0 |
| Candidate full discovery | 443 / 443 | 0 | 0 | 0 |
| Candidate focused agy | 8 / 8 | 0 | 0 | 0 |

Compared extracted IDs and outcomes from the four logs in `.grade-scratch/`. Both established ID sets and outcomes were identical, both failure sets were empty, and the eight added discovery IDs matched the focused run.

## 5. Agy ingest behavior

Read all eight focused tests and followed their source, projection and rollout calls. The tests exercise one built stream for the finished fixture, no stream without final status even with a ring, correct PC ring gating, a rotated found-on-add ring, refusal of a cross-home ID collision, zero durable writes and zero offer dispatch in shadow, malformed UTF-8 isolated to the agy home while a legacy record commits, and an in-place carrier change caught after the first read. The offer assertion exercises the shipped agy roster exclusion. It produces `no-approved-home` with zero transport calls and zero emit or park calls. The changed-carrier test injects the write to check the stability guard. Separately ran the production paged read and rollout entry point in scratch using the shipped profile, exact pinned manifest and driver-shaped fixtures. The retained-job capacity failure is recorded below.

## 6. Manifest and pin

`wc -c`, `sha256sum`, JSON assertions and the staged builder agree on 42,684 bytes, 62 rows and SHA-256 `d5bb3fc419c8432655b31757969a3ddb81086d1ae548e4fd8717e72b982b1e72`. The candidate policy pins that exact hash. The first 57 rows equal gen 6 in order. The appended rows match the five census stamps in order. Each starts at sequence 1 with a null predecessor, issued at `1794969539` and expiring at `1795574339` exclusive, 604,800 seconds later. I copied the staged builder and its inputs into grade scratch, ran `python3 .grade-scratch/repro/scratch/build-manifest.py` against the candidate, and compared the result to the staged manifest with `cmp`. The bytes matched.

## 7. Scratch rehearsal

Read `package/scratch/rehearsal.log` and the assertions in `rehearse.py`. Ran `python3 .grade-scratch/repro/scratch/rehearse.py` against the candidate and compared the output with the staged log using `cmp`. Six of six checks matched.

1. The old pin refused the new bytes before any source read.
2. Mixed rollout read seven homes and projected five agy built streams with zero durable agy records and zero agy offers.
3. Six gen-6 fixture checkpoints and six anchors stayed byte-identical.
4. The tampered proof refused under its own matching manifest pin. The agy anchor and queue stayed intact.
5. Scratch-only enabled ingest committed five built records and a generation 7 checkpoint and cleared the journal.
6. Sequence 1 replay refused after a valid advance to sequence 2. Checkpoint, anchor and record bytes stayed intact.

## 8. Live boundaries and watcher evidence

RESULTS.md states no deploy, live issuance, change, restart, commit or push. Nothing in the staged evidence contradicted it. The watcher evidence names one configured agy root, records active stream mode, and contains five matching PC rings. The recorded lane watermark `1794970696.149562836` is past the final agy ring `1794969539.869`. The staged patch has no watcher changes. I skipped the optional live PC census and did not independently observe downstream delivery or live checkpoint bytes. I did not deploy, issue receipts, commit, push or write to either live machine.

## Findings

- **Fix-now — agy shadow preview fails at 13 retained finishes.** Class: blocks the next step. Trigger: Seven completes a thirteenth ordinary job while the preceding twelve job folders and matching PC rings are still present. The reader returns all 13 valid reports. Because shadow writes no checkpoint, every pass starts from the full set and proposes two events per job. The inherited 24-event limit raises `chief event budget exhausted` before a preview is returned. In the independently reproduced runs, 5 and 12 jobs yielded 5 and 12 previews, while 13 and 32 jobs yielded zero previews and `chief guarded ingest unavailable; checkpoint retained`. At 33 jobs the inherited 32-stream snapshot ceiling rejects the home earlier. All runs wrote zero durable records. The five-job rehearsal passes and does not cover this trigger. Focused fix verification should include the shipped shadow profile across the 12/13 and 32/33 boundaries, with the gen-6 checkpoint and shadow-write checks retained. Evidence and reproducer are in `.grade-scratch/check-home.log` and `.grade-scratch/check-home.py`.
- **Named limit — historical inventory.** Trigger: an unlisted retired legacy record already carries the ID of an arriving agy stamp. That record would remain intact and the agy home would refuse the colliding pass. The staged 57 rows contain no such collision. The independent grade has no complete retired-record export.
- **Named limit — ring retention.** Trigger: the watcher rotates a finish ring out of both the current log and `.1` while its job folder remains. A later source pass will omit that job because ring membership is required for admission. The builder recorded this limit.
- **Fix-inline — conflicting closing-watch wording in the handoff.** Trigger: Five follows `follow-on.json` or the grade brief’s final follow-on text at landing. It gives the pre-settlement delta for durable new-home records. Settlement §3 and the verified shadow result require a delta of zero. Correct the handoff before the operator uses that criterion. No handoff edit was made in this grade.
