# seven-conveyor-feed-1 landing packet

Builder self-check. The candidate adds `(pc, seven-gemini)` in generation 7 with shadow ingest and shadow offers. The five finished jobs preview as built streams. Shadow ingest writes zero durable agy records and dispatches zero agy offers. The six established homes retain generation 6 checkpoint authority. The build and its scratch checks were authorized by the run brief and Five’s settlement. An independent grade is pending.

## Baseline and census

`cd inputs && sha256sum -c ../BASELINE.sha256` exited 0 with **105 OK, 0 failures**. The manifest contains 64 conveyor files and 41 agy sample files. PC clone `main` resolved to `e1ab3101b5bcbe922584862334f568b704f7c726`, and its `conveyor.py` blob matched the staged file. The driver and the two separately pinned conveyor files matched the brief.

| Baseline file | SHA-256 |
| --- | --- |
| `inputs/conveyor/conveyor.py` | `7af64ad86a262cd8b7eb91ca97b70c40723143d28445d45912f8b74841c9949b` |
| `inputs/conveyor/ops.py` | `6ea3ff9ec159fcd1023793f429006a47d75ff362e9a03df4413d618f7c32eaca` |
| `EVIDENCE-agy-rc-job.sh` | `b1fbca042b0a5458182e4dd1d108a2d39e5af165a6c08303d81613ac0a3a4ca9` |
| `EVIDENCE-gen6-receipts.json` | `0c60bfcebb56dc7fc079faeafe037cff3057df2b581431f97cf6c238fb4f4706` |

The generation 6 manifest measured 39,076 bytes and held 57 receipts. It round-tripped byte-identically under `json.dumps(obj, sort_keys=True)` with default separators and no trailing newline.

Two separate read-only SSH censuses of PC `~/agy-jobs` each found five finished and zero unfinished. Each matched its staged census byte-for-byte. The 41 live carrier file hashes matched the staged sample.

| Census | SHA-256 |
| --- | --- |
| `scratch/census-1.tsv` and `scratch/recheck-census-1.tsv` | `8b5aa9ac7bc83e3d467a0073fe4be1f5af227975e539a0fab1a119c077e9d96c` |
| `scratch/census-2.tsv` and `scratch/recheck-census-2.tsv` | `8b5aa9ac7bc83e3d467a0073fe4be1f5af227975e539a0fab1a119c077e9d96c` |

| Job stamp | Census 1 | Census 2 |
| --- | --- | --- |
| `20261117-211235-3955188` | finished | finished |
| `20261117-211258-3957420` | finished | finished |
| `20261117-211726-3971685` | finished | finished |
| `20261117-212804-4004900` | finished | finished |
| `20261117-213817-4039868` | finished | finished |

## Watcher coverage

The active PC user unit `doorbell-watch.service` has exactly one `--root %h/agy-jobs`, watches `status.txt`, and writes to `/home/bazzite/.local/state/doorbell/ring.log`. All five jobs have a matching `RING pc file` entry. The PC kick configuration is `KICK_MODE=stream`. The lane watcher’s staged `pc-miss` source names that same PC ring log and its live PC watermark, which the checker advances after scanning the log. The watermark was `1794970696.149562836`, past the last agy ring at `1794969539.869`. This verifies PC-side log coverage. Individual downstream deliveries were outside the authorized PC checks. No watcher changes were needed.

Evidence is in `scratch/pc-watcher-check.txt`, `scratch/pc-lane-watcher-check.txt`, and `scratch/pc-carriers-check.log`. The reader recognizes the watcher’s `(found on add)` finish lines and follows its current and first rotated log. A finish whose ring has aged out of both files cannot be previewed from those files.

## Candidate and patch

Agy job stamps are the stream names. The record ID is `chief-stream-seven-gemini-<stamp>` with no machine component. Both successful and failed driver finishes map to built stream records with distinct completion evidence. The five IDs were checked against the 57 established receipt rows. An existing record owned by a different home with the same ID triggers the existing collision guard, which leaves the original record intact. The lane reads the driver’s ring and uses the original ring as the finish signal.

| Changed file | SHA-256 |
| --- | --- |
| `work/conveyor.py` | `f1457e022406ed7188ebe1a2a3305ffd9f58c7c6fed28e302cfea0d06847106e` |
| `work/tests/test_agy_ingest.py` | `e503c503b12771b6ed256a4cbcce634e10bd1d6980c015d04dc4f091a761fe34` |
| `work/tests/test_chief_ingest.py` | `971d33ad4fa424109cd93622c6a1c54ab4f3ce23322351035cec67a062443fa3` |
| `work/tests/test_chief_ingest_enablement.py` | `9a95ac65cb5ced9a923eec310588b7429b6e3e280a27036ddb5ac6a507791bc1` |
| `changes.patch` | `c400deb28f25bec03acd9bbd5b5160c18d8d818f9af04ffd08e707991017ccfe` |

A fresh copy of the checksum-verified baseline passed `git apply --check` and `git apply`. `diff -qr` between the applied copy and `work/` exited 0 with no differences. Both legacy test changes retain their eight-chief fixture scope.

## Suite identity

The first baseline run hit one import error because the staged conveyor directory lacked its sibling `source/deploy_windmill.py`. Both final suites used the exact baseline helper from an existing local copy whose SHA-256 matched PC `main` at `6b0416b9b380bf3b32130c3b4417649608a7b49add423fd71ac42d7c6a7fa701`. It was supplied through the same scratch `PYTHONPATH` on each side. The other environment settings were also the same.

| Checks | Run | Passed | Failures | Errors | Skips |
| --- | ---: | ---: | ---: | ---: | ---: |
| Baseline, established suite | 435 | 435 | 0 | 0 | 0 |
| Candidate, established suite | 435 | 435 | 0 | 0 | 0 |
| Candidate, focused agy tests | 8 | 8 | 0 | 0 | 0 |
| Candidate, full discovery | 443 | 443 | 0 | 0 | 0 |

The established test IDs and outcomes matched. Both failure sets were empty. The agy tests cover one built stream per finish, unfinished folder exclusion, PC ring gating, found-on-add rings in the rotated log, a second home's colliding ID, shadow with zero durable records or offers, malformed carrier isolation, and a carrier changed during read. Logs are under `scratch/`.

## Scratch rollout and landing pin

All six rehearsal checks passed using the candidate and the frozen manifest in package-local scratch. The six legacy checkpoint and anchor pairs were fixtures at generation 6.

| Check | Result |
| --- | --- |
| Old pin against the exact generation 7 manifest | Refused before source reads |
| Shipped mixed rollout | Seven homes observed, five agy previews, zero durable agy records and zero agy offers |
| Split checkpoint policy | Six generation 6 checkpoint and anchor pairs loaded and stayed byte-identical |
| Tampered proof with its own matching manifest pin | Refused with the agy anchor and queue unchanged |
| Scratch-only durable enablement of agy | Five built records committed, generation 7 checkpoint confirmed, journal cleared |
| Replay of sequence 1 after a valid sequence 2 advance | Refused with the checkpoint, anchor and record bytes retained |

`GEN7-RECEIPTS-MANIFEST.json` contains **42,684 bytes and 62 receipts**. SHA-256 `d5bb3fc419c8432655b31757969a3ddb81086d1ae548e4fd8717e72b982b1e72` is the candidate policy pin. The canonical manifest preserves all 57 generation 6 rows in order and appends the five agy proofs in stamp order. Content marks bind carrier bytes without depending on filesystem mtime precision. `scratch/build-manifest.py` reproduced the same digest after validation.

Five issues the five new-home rows at landing, each at sequence 1 with a null predecessor under the virgin home anchor. The frozen issuance epoch is `1794969539` (the last census finish ring, rounded down to seconds). Expiry is `1795574339`, exclusive, exactly seven days later. Use the frozen fields and verify the issued manifest byte-for-byte against the artifact and against the candidate pin. Any drift stops deploy. The six existing homes keep their generation 6 checkpoints, anchors and receipt rows. Expected record delta during agy shadow is zero.

The build made no live changes, issued no live receipts, and performed no deploy, restart, commit or push. The ThinkCentre was untouched.
