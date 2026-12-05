# Project checklist: homekey, conveyor, framework

Drafted 2026-11-14 by the Claude lane (Opus) for Five. Replaces the append-only
`project-checklist.md` (~388KB) as the readable checklist. Companion to PROJECT-HANDOFF.md.

Source keys are the same as PROJECT-HANDOFF.md: [CS] current state from Five, [REC] conveyor
records dump, [L13 hh:mm] / [L14 hh:mm] daily logs, [MEM] MEMORY.md, [PLAN] merged plan,
[WWA] where-we-are, [PF] prep folders, [AG] AGENTS.md.

Status values: **done**, **accepted**, **rejected**, **cancelled**, **running**, **queued**, **parked**.
UNVERIFIED means the staged sources do not establish the status.
"Record" is the conveyor record state from [REC] where one exists. Where record and outcome
differ, both are shown.

Counts from [REC]: 73 records. accepted 22, cancelled 24, rejected 15, blocked 5, grading 4,
built 1, building 1, queued 1. Clean toward cutover: 5 of 20.

Evening update (Five, 2026-11-14): conveyor-c4-fix-2 accepted and C4 DEPLOYED.
Hygiene settlements: batch23-harness-1 and submit-path-fix-1 rejected;
pc-support-smoke-20261114 and phase4-pkg01-contract-rules-fix-1 accepted
(historical, not clean); conveyor-c4 and drill-sweep cancelled. conveyor-c6
cancelled on Five's staging error (stray package.json pinned); conveyor-c6-2
registered and queued. New counts (75 records): accepted 25, rejected 17,
cancelled 27, blocked 4, building 1 (general-engine-5), queued 1 (conveyor-c6-2).

Late-evening update (Five, 2026-11-14): general-engine chain closed (grade 3
ACCEPT); SSO-Google chain closed by Five's ruling and landed in the handheld
live tree; cold test PASSED 5/5; the Five-led batch 1 rerun ran on the PC (0
verified, zero credential submits) and its grade-2 settled rejected;
page-understanding build DONE (1,446 tests, dev classification 82.8%), its
grade running on the Claude lane under James's 21:59 routing; GPT pool
throttle in force (James, 20:31). Latest counts (89 records, fresh dump
22:41): accepted 29, rejected 21, cancelled 35, blocked 4. Clean toward
cutover: still 5 of 20.

---

## 1. Homekey plan phases ([PLAN] section 4)

| Phase | Status | Note | Source |
| --- | --- | --- | --- |
| 0. Four short tests + baseline | done | Phase 0 baseline is the rollback test; PC baseline reads effective 15/15 at every sweep. | [CS], [L14 15:11] |
| 1. Core and install experiment | done | Closed 2026-11-13: rerun 5 passed the clean-account cycle (12/12, doctor 11/11, evdev 9/9, gate refused Pay/Send/Delete). | [L13 14:11] |
| 2. General sign-in engine | done (per [CS]) | CONFLICT: Five's 12:31 report listed Phases 0, 1, 3 done; sweeps kept the "Phase 2 live pass line" unflipped. [CS] wins. Live pass batch 1 closed; rerun parked. | [CS], [L14 12:42], [L14 15:11] |
| 3. Owner steering, try-all, warnings, typed entry | done | P3-A to P3-F all closed ACCEPT (section 2). | [L13], [CS] |
| 4. Learned records | running | pkg01 contract freeze declared; pkg02-05 ungated and queued. | [L14 14:16], [CS] |
| 5. Extension page channel | queued (UNVERIFIED) | Fable lists it as missing vs goal state. No package registered. | [L14 11:45] |
| 6. Second machine and beta test set | parked (second machine); queued (final beta) | Second machine parked by Five in writing. Final beta in [CS] queue. [MEM] also says "Phase 6 closed" on the ticket-system retirement; which plan's Phase 6 that refers to is UNVERIFIED. | [WWA], [CS], [MEM] |
| 7. In-site work | queued (UNVERIFIED) | No package in sources. Homekey is sign-in only today. | [L14 12:11] |
| 8. Windows and Mac | parked | Deferred until after the Linux release (owner decision 5). | [PLAN] |
| Final step: agent install prompts (Muse, Claude, GPT) | queued (UNVERIFIED) | Written last, after the install route is proven. | [PLAN] |
| Release test bar | queued | Zero unapproved commits, secret disclosures, wrong-account successes, retries after hard freeze. | [PLAN] |

---

## 2. Homekey packages before the conveyor (sweep/hand driven)

| Item | Status | Note | Source |
| --- | --- | --- | --- |
| P3-A sessions and owner facts | accepted | 50 tests; ACCEPT (Hermes Default); site inventory gap deferred. | [L13 16:31] |
| P3-B try-all (+ fix pass) | accepted | Fix pass ACCEPT, 133 tests rerun clean. Folders try-all, try-all-grade, p3b-fix-pass, p3b-fix-grade. | [L13 19:19], [PF] |
| P3-C SSO modules (Google, Microsoft) | accepted | 305 tests rerun; never touches network; 4 notations deferred. Fixtures only; live Google SSO is the separate sso-google package. | [L13 17:02], [L14 15:26] |
| P3-D warning table | accepted | 54 tests; 10 notations deferred. | [L13 16:50] |
| P3-E typed entry and keyring | accepted | Two full-weight passes; 57 rerun OK, canary clean. Folders typed-entry, typed-entry-grade. | [L13 19:01] |
| P3-F autofill adapter (fix 1, 2, 3) | accepted | Fix 1 NOT ACCEPT (F2); fix 2 ACCEPT; fix 3 ACCEPT 114 tests. Folders autofill-adapter, autofill-fix1..3 (+grade). | [L13 19:37], [L14 extraction 01:50 UTC] |
| Fixture builds 1 and 2 (+ fix1) | accepted | Originals DO NOT ACCEPT with fix-now findings; both corrections closed accepted. | [L13 19:37], [L14 extraction 01:50 UTC] |
| Recorder chain (fix 3) | accepted | "recorder and install chains closed"; C:9 manifest is recorder fix 3. | [L13 23:30], [L14 11:52] |
| Live engine binding + binding substrate | accepted | "live binding and substrate ACCEPT and personally re-verified". | [L13 23:30] |
| Five-host contracts design | done | Landed complete (42 KB). | [L14 extraction 04:50 UTC] |
| Five-host Package A (owner sign-in door) | accepted | 129/129, payments 20/20, baseline 15/15. | [L14 extraction 05:50 UTC] |
| Five-host Package P, Package C | UNVERIFIED | Named in sequencing ("A and P grades, then C"); outcomes not in sources. | [L14 00:04] |
| Live runtime | accepted (early hash) | Graded ACCEPT at an early hash, then edited through six-plus fix rounds (Fable A1); moved into the repo by the submit-path fix. | [L14 11:45], [L14 11:45 submit-path scope] |
| Batch 1 driver package | done | Driver built, rehearsal 14/14; production smoke blocked on handle contract, then fixed by Five. | [L14 05:56], [L14 06:01] |
| Five batch-night host fixes (admit-method, registration-race, approved-state, method-vocabulary, task-account) | accepted | Re-graded inside submit-path fix round 2 (code ACCEPT, all five). | [L14 13:03] |
| Live pass batch 1 (9 sites) | done | Closed 10:5x with corrected record: one unbooked real submit (site 5, sewage portal). | [L14 11:00], [L14 11:45] |
| Fable 5.2 thorough review | done | FABLE-REVIEW.md 38,122 bytes; S1 found. | [L14 11:45] |
| Fable decisions (7 items) | done | James answered all seven, 12:38; refined 12:54. | [L14 12:57] |
| Record corrections after S1 | done | LIVE-PASS-BATCH1-RESULTS.md and [WWA] corrected. | [L14 11:45] |
| Bulk page corpus capture (batch-001) | done | 277 pages captured (snapshot). | [L14 02:31] |
| Corpus labeling (Hermes) | done | 277 labels, gemini-4-carbon, $1.0928 of $8. | [L14 11:00] |
| Corpus spot-check grade | done | Labels usable; disagreement subset only. | [L14 11:29] |
| Corpus closeout rulings | done | IoU 0.50 scoring; blank row excluded. | [L14 12:28] |
| Local git commit of homekey | done | 098d7aa, 550 files, local only, no push. | [L14 13:41] |
| PC-free shift to handheld | done | Tree copied to handheld ~/homekey ~13:36-13:37; PC closed. | [L14 13:41] |

---

## 3. Homekey packages on the conveyor

### 3.1 Submit path

| Record | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| submit-path-fix-1 | rejected (not verb-settled) | grading | NOT ACCEPT: G1 nav undercount (fix now), G2 tree changed mid-grade, G3 port collision. | [L14 12:26] |
| submit-path-fix-2 | rejected | rejected | All product checks passed; NOT ACCEPT on grade-process limit only (-I children). | [L14 13:03] |
| submit-path-cert-1 | rejected | rejected | Certifier drew builder seat 2; self-aborted as required. | [L14 13:10] |
| submit-path-cert-2 | accepted | accepted | 1326/1326, probes 8/8, diagnostics unchanged. Live turns resumed. | [L14 13:41] |

### 3.2 Table and landing

| Record | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| table-settle-1 | accepted | accepted | 14 rows settled from James's answers; 27/0. Clean. | [L14 12:42] |
| homekey-landing-1 | cancelled | cancelled | Brief cited ~/MEMORY.md (outside work dir). | [L14 14:35] |
| homekey-landing-2 | cancelled | cancelled | Brief gated on fix-2 ACCEPT instead of the cert settlement. | [L14 14:35] |
| homekey-landing-3 | cancelled | cancelled | Seat missing batch1_driver.py and signin.sqlite3. | [L14 14:35] |
| homekey-landing-4 | cancelled | cancelled | Seat missing capture_hold, NumPy, fixtures; partial build kept. | [L14 14:56] |
| homekey-landing-5 | rejected | rejected | Walk stops after document-reloading rejection (fix now). | [L14 15:11] |
| homekey-landing-6 | accepted | accepted | Walk fix; 1,354/1,354; spend 15/15. Fix round, not clean. | [L14 16:55] |

### 3.3 General engine and after

| Item | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| general-engine-1 | cancelled | cancelled | Truncated registered brief. | [L14 17:00] |
| general-engine-2 | cancelled | cancelled | pyproject.toml missing from file list. | [L14 17:17] |
| general-engine-3 | cancelled | cancelled | decision.py / intake.py missing from file list. | [L14 17:17] |
| general-engine-4 | cancelled | cancelled | Part 4.1 vs vocab.py PROVIDERS. | [L14 17:17] |
| general-engine-5 | running | building | Sol build; on ACCEPT register sso-google then page-understanding. | [CS], [REC] |
| sso-google | queued | none | Briefs drafted; holds until general-engine ACCEPT. | [L14 15:26], [CS] |
| page-understanding | queued | none | Briefs drafted; dev slice only; held-out pages reserved. | [L14 15:26], [CS] |
| livepass-batch1-rerun-1 | parked | none | Drafted; waits for James and the PC. Only PC package. | [CS], [L14 13:10] |
| Live batches 2-3 (complete native shapes) | queued (UNVERIFIED) | none | 104 shapes unexecuted; Fable put batch 1 rerun first. | [L14 11:29], [WWA] |
| Final beta (27 known + held-out) | queued | none | Full-weight grading. | [CS] |

### 3.4 Corpus

| Record | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| page-corpus-labeling-1 | rejected | rejected | First real conveyor package; lane had no DNS/key; labels came from Hermes route. | [L14 12:28] |

### 3.5 Batches 2-3 fixture harness

| Record | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| batch23-harness-1 | rejected (not verb-settled) | grading | BLOCKED, grade NOT ACCEPT; superseded. | [L14 11:11] |
| batch23-harness-2 | accepted | accepted | 1,327/1,327 cases; clean. | [L14 11:29] |

---

## 4. Phase 4 pkg01 chain

| Item | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| pkg01 intake assembly | done | none | Completed 2026-11-13 ~21:59; intake grade named seven blocking rows. | [L13 21:59], [L14 11:18] |
| Gate disposition C:6-C:8 (GATE-DISPOSITION.md) | done | none | Analysis job HH seat 1. | [L14 03:34], [L14 11:18] |
| Fresh replay | done | none | Adopted as working baseline with stated exception. | [L14 11:29] |
| Fresh replay acceptance | rejected | none | NOT ACCEPT (checker writes against read-only brief); exception ratified by James. | [L14 11:29], [MEM] |
| Five's decision record (FIVE-DISPOSITION-DECISION.md) | done | none | C:6, C:7, C:8 decided. | [L14 11:29] |
| phase4-pkg01-staging-1 | accepted | accepted | 102/102 hashes. Clean. | [L14 11:39] |
| phase4-pkg01-recorder-bind-1 | accepted | accepted | C:9/C:10 15/15. | [L14 11:52] |
| phase4-pkg01-interfaces-bind-hh-1 | accepted | accepted | C:11 handheld 45/45. | [L14 11:52] |
| phase4-pkg01-interfaces-bind-pc-1 | rejected | rejected | Try-all reconciliation impossible from PC. | [L14 11:52] |
| phase4-pkg01-tryall-reconcile-1 | accepted | accepted | C:11 try-all point reconciled. Clean. | [L14 11:59] |
| phase4-pkg01-manifest-bind-hh-1 | accepted | accepted | C:21 binding accurate; C:21 INCOMPLETE named limit. Probe-parked, unblocked by Five. | [L14 12:11], [L14 12:28] |
| phase4-pkg01-manifest-bind-pc-1 | rejected | rejected | INCOMPLETE; disclosed no-network breach. | [L14 11:59] |
| C:21 closing judgment | done | none | Closed as accepted inspection; INCOMPLETE carried. | [L14 12:28] |
| phase4-pkg01-contracts-repro-1 (Package A, C:65/66) | accepted | accepted | Five disagreements reproduced. Clean. | [L14 11:59] |
| phase4-pkg01-contract-rules-1 (B1, C:67-71) | accepted | accepted | NOT ACCEPT on F1, accepted with inline fix. Not clean. | [L14 12:28] |
| phase4-pkg01-contract-rules-fix-1 | accepted (via B1) | built | F1 fix verified by Five; record never settled. | [L14 12:28] |
| phase4-pkg01-contract-ops-1 (B2) | rejected | rejected | Stopped at step 1 on raw-verdict gate. | [L14 12:57] |
| phase4-pkg01-contract-ops-2 | cancelled | cancelled | Build done; grade pinned authored file. | [L14 12:57] |
| phase4-pkg01-contract-ops-grade-1 | accepted | accepted | Grade-only B2 ACCEPT 54/54. | [L14 13:03] |
| phase4-pkg01-freeze-1 (Package C, C:77) | cancelled | cancelled | BLOCKED at step 3 (package IDs). | [L14 15:25] |
| phase4-pkg01-freeze-2 | accepted | accepted | 226/226. | [L14 14:16] |
| Freeze declaration (FIVE-FREEZE-DECLARATION.md) | done | none | Declared ~14:16; C:21 INCOMPLETE and C:67 disagreements 2, 4 open on its face. | [L14 14:16] |
| Phase 4 pkg02 | queued | none | Ungated. Prep folders briefdraft/check/recheck; contents UNVERIFIED. | [CS], [PF] |
| Phase 4 pkg03 | queued | none | Ungated. Prep folders briefdraft/check; contents UNVERIFIED. | [CS], [PF] |
| Phase 4 pkg04 | queued | none | Ungated. Prep folders briefdraft/check; contents UNVERIFIED. | [CS], [PF] |
| Phase 4 pkg05 | queued | none | Ungated. Prep folders briefdraft/check/checkbrief-verify/verify; contents UNVERIFIED. | [CS], [PF] |

---

## 5. Windmill conveyor

### 5.1 Foundations

| Item | Status | Note | Source |
| --- | --- | --- | --- |
| Windmill trial approval | done | James, 2026-11-13 ~19:04. | [L13 19:04] |
| Conveyor design doc | done | Eight-state machine; cutover rule. | [L13 19:11] |
| Windmill CE install | done | v1.873.1, 6 containers, UI 8077 LAN/Tailscale only. | [L13 19:33] |
| Shadow conveyor core | done | lane_probe + shadow_reconcile every 2 min. | [L13 20:18] |
| Windmill pilot | accepted | ACCEPT 45/45. | [L13 23:30] |
| Conveyor generalization | accepted | Two handheld blocks (no SSH), then PC seat 4; ACCEPT. | [L14 02:26] |
| Conveyor PC-seat support (+ per-package sandbox field) | accepted | 35/35; grade ACCEPT. | [L14 04:25] |
| Failure drills (dead launch, bad SHA, grade-seat exclusion) | done | PASS 3/3, 14/14 assertions. | [L14 05:11] |
| Fable process findings carried to Opus consult | done | Six open findings listed. | [L14 13:11] |

### 5.2 Conveyor packages

| Record / item | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| pc-support-smoke-20261114 | accepted (not verb-settled) | grading | Five accepted pre-verbs; dropped from clean count by strict definition. | [L14 04:25], [L14 11:45] |
| conveyor-verbs-prune-1 | accepted | accepted | Verbs + event coalescing; deployed. | [L14 12:11] |
| conveyor-probe-fix-1 | rejected | rejected | Tests not staged. | [L14 12:42] |
| conveyor-probe-fix-2 | rejected | rejected | ops.py not staged. | [L14 12:42] |
| conveyor-probe-fix-3 | accepted | accepted | 600s suspect window; deployed. | [L14 12:57] |
| conveyor-history-retention-1 | rejected | rejected | Grade blocked on stale hash in grade brief. | [L14 13:10] |
| conveyor-history-grade-1 | accepted | accepted | 42/42; deployed. | [L14 13:11] |
| C1 conveyor-core-1 | rejected | rejected | Truncated brief; package.json not staged. | [L14 13:41] |
| C1 conveyor-core-2 | rejected | rejected | Brief vs frozen test_probe.py:82. | [L14 13:56] |
| C1 conveyor-core-3 | cancelled | cancelled | Build 59/59; grade pin filename collision. | [L14 14:15] |
| C1 conveyor-core-3-grade-1 | rejected | rejected | DEPLOY-MANIFEST.md not staged. | [L14 14:15] |
| C1 conveyor-core-3-grade-2 | accepted | accepted | Deployed ~14:26-14:35. | [L14 14:35] |
| C2 conveyor-c2-1 | cancelled | cancelled | Brief contradiction. | [L14 14:56] |
| C2 conveyor-c2-2 | cancelled | cancelled | Frozen SSH-call assertions. | [L14 14:56] |
| C2 conveyor-c2-3 | accepted | accepted | Deployed ~15:24. | [L14 15:11] |
| C3 conveyor-c3-1 | rejected | rejected | F1 carried-pin rejection. | [L14 15:44] |
| C3 conveyor-c3-2 | accepted | accepted | Deployed 16:22-16:31. | [L14 16:31] |
| C4 conveyor-c4 | parked (zombie) | blocked | Wrong briefs; held seat 1. Retry cancel now that record reads blocked (UNVERIFIED it will succeed). | [L14 16:52], [REC] |
| C4 conveyor-c4-2 | cancelled | cancelled | Same staging bug; 0 attempts. | [L14 16:52] |
| C4 conveyor-c4-3 | cancelled | cancelled | Build landed; grade folder lacked payload. | [L14 17:00] |
| C4 conveyor-c4-grade-1 | cancelled | cancelled | Relative brief_path. | [L14 17:35] |
| C4 conveyor-c4-grade-2 | rejected | rejected | F1 grandfathered grade-folder validation. | [L14 17:11] |
| C4 conveyor-c4-fix-1 | cancelled | cancelled | Fix brief vs frozen lane-families test. | [L14 17:17] |
| C4 conveyor-c4-fix-2 | running | grading | Astra grade. On ACCEPT: Five settles, deploys C4, registers C6. | [CS], [REC] |
| C4 deploy | queued | none | Five personally, after fix-2 ACCEPT. | [CS] |
| C5 conveyor-c5 (lane_claim) | accepted | accepted | Installed handheld + ThinkCentre. | [L14 16:55] |
| C6 reconciliation (prep folder conveyor-c6) | queued | none | Briefs drafted; EVIDENCE-STALL.md written; registers after C4 deploy. | [L14 16:31], [L14 16:58], [CS] |
| O1 conveyor-o1-1 | cancelled | cancelled | No ThinkCentre SSH on seat; stuck ~70 min. | [L14 16:38] |
| O1 conveyor-o1-2 | accepted | accepted | Installed by Five by hand on James's "Install"; off-box copies not wired. | [L14 16:26] |
| D1 doorbell-heartbeat-1 | accepted | accepted | Deployed both hosts. | [L14 13:41] |
| D1 Five-direct follow-ons (VM listener rewrite, sweep cron additions) | done | none | Listener rewritten; cron D1 section applied. | [L14 14:15] |
| D1 VM push path | cancelled | none | Closed by architecture; do not re-attempt. | [L14 15:11] |
| D2 doorbell starts a conveyor cycle | queued | none | Briefs UNVERIFIED. | [CS] |
| R1 drills | queued | none | Scope UNVERIFIED. | [CS] |
| Seat reservation fix (terminal records) | queued | none | In C4 scope item 6. | [L14 16:11] |
| Settle stale records (harness-1, pc-support-smoke, submit-path-fix-1, contract-rules-fix-1) | queued | none | Housekeeping for Five. | [REC] |
| Cutover (20 clean + per-family + 7 audit days) | queued | none | 5 of 20 clean. | [L14 16:38] |

### 5.3 Drill records

| Record | Status | Record | Note | Source |
| --- | --- | --- | --- | --- |
| drill-20261114-bad-dependency-sha | done (drill) / parked (record) | blocked | Failure drill; drills PASS 3/3. | [L14 05:11] |
| drill-20261114-dead-launch | cancelled | cancelled | Failure drill; cleaned up. | [L14 16:11] |
| drill-20261114-grade-seat-exclusion | cancelled | cancelled | Failure drill; cleaned up. | [L14 16:11] |
| drill-a | cancelled | cancelled | Cleaned up. Origin UNVERIFIED. | [L14 16:11] |
| drill-b | cancelled | cancelled | Cleaned up. Origin UNVERIFIED. | [L14 16:11] |
| drill-kill | parked | blocked | Cancel refused (in flight); ghost seat 4. | [L14 16:11] |
| drill-kill2 | parked | blocked | No outcome in sources. UNVERIFIED. | [REC] |
| drill-kill3 | cancelled | cancelled | Ran during generalization; cleaned up. | [L14 02:11], [L14 16:11] |
| drill-missing-dependency | parked | blocked | No outcome in sources. UNVERIFIED. | [REC] |
| drill-sweep | queued | queued | No mention in sources. UNVERIFIED. | [REC] |
| drill-trust | cancelled | cancelled | Cleaned up. Origin UNVERIFIED. | [L14 16:11] |

---

## 6. Agent team framework

| Item | Status | Note | Source |
| --- | --- | --- | --- |
| Framework decision and design draft v1 | done | Goal goal_e3cba345bfe7; design at framework goal hidden_files. | [L13 22:51] |
| Build approval (parallel with homekey) | done | James, 2026-11-13 ~23:35. | [L13 23:35] |
| Wave 1: intake protocol | accepted | Deployed. | [WWA] |
| Wave 1: team charter | accepted | Deployed handheld 4 of 4, PC 2 of 2. | [WWA], [L14 11:18] |
| Wave 1: project template | accepted | Deployed. | [WWA] |
| dsh charter install | cancelled | James: "forget about dsh if it's a pain". | [L14 11:13] |
| Lane memory setup | done | Standing-rules files on all reachable lanes. | [L13 evening], [AG] |
| Opus framework consult (OPUS-CONSULT-1.md) | done | Wave 1 hardening, grade independence, external-driver records. | [L14 13:11] |
| Generalized conveyor (C1-C6 above) | running | C4 in fix round; C6 queued. | [CS] |
| Piece 5: dispatch parity | queued | Last framework piece; Hermes/dsh at most; no rush. | [L14 13:03] |
| Pilot H1 (Hermes) | queued | Waits on C4 external-driver records. | [CS] |
| Pilot K1 (Claude) | queued | Waits on C4 external-driver records. | [CS] |
| Pilot F1 (Five) | queued | Waits on C4 external-driver records. | [CS] |
| Project handoff (this job) | running | PROJECT-HANDOFF.md + CHECKLIST.md drafted; Five reviews; cold-start test pending. | [L14 17:35] |

---

## 7. Parked

| Item | Status | On whose word | Source |
| --- | --- | --- | --- |
| Batch 1 live rerun | parked | James (PC reopen) | [CS] |
| Second machine (Hermes install cycle) | parked | Five, in writing | [WWA] |
| MaM | parked | James, 2026-11-14 14:30 | [L14 14:30] |
| Dana's podcast app | parked | James, 2026-11-13 20:04 | [MEM] |
| Phase 8 Windows/Mac | parked | Owner decision 5 | [PLAN] |

---

## 8. Prep folders with no conveyor record ([PF])

Folders already covered above are not repeated. Each remaining folder, with what the sources say.

| Folder | Status | Note | Source |
| --- | --- | --- | --- |
| binding-substrate, binding-substrate-grade | accepted | Substrate ACCEPT. | [L13 23:30] |
| bulk-page-corpus | done | Briefed; capture done. | [L14 00:56], [L14 02:31] |
| conveyor-drills | done | Failure drills PASS 3/3 (inference: this folder). | [L14 05:11] |
| conveyor-pc-support | accepted | PC-support package. | [L14 04:25] |
| fable-consult | done | Fable review. | [L14 11:45] |
| five-host, five-host-contracts | done / accepted | Contracts design done; Package A ACCEPT; P and C UNVERIFIED. | [L14 extraction 04:50, 05:50 UTC] |
| fixture-build-1, fixture-build-1-grade, fixture-build-1-fix1, fixture-build-1-fix1-grade, fixture-build-2, fixture-build-2-grade, fixture-build-2-fix1, fixture-build-2-fix1-grade | accepted | Corrections closed accepted. | [L14 extraction 01:50 UTC] |
| fixture-evidence-b23, fixture-harness-b23 | UNVERIFIED | No mention. Likely inputs to batch23-harness (inference). | [PF] |
| framework-consult | done | Opus consult. | [L14 13:11] |
| handoff-build | running | This job. | [PF] |
| live-engine-binding, live-engine-binding-grade | accepted | Live binding ACCEPT. | [L13 23:30] |
| live-runtime | accepted (early hash) | See section 2. | [L14 11:45] |
| livepass-batch1-launch-brief.md | done | Batch 1 launch brief. | [L13 23:17] |
| livepass-fixture-exec2, livepass-round2-check | UNVERIFIED | No mention. | [PF] |
| package-d-regrade | UNVERIFIED | Package D = live acceptance batch in five-host sequencing; this regrade's outcome not in sources. | [L14 00:04] |
| page-corpus-grade | UNVERIFIED | No mention by name. | [PF] |
| pair-producer-research | UNVERIFIED | No mention by name. Five-host round 1 named "no native saved-record identity producer". | [L13 23:32] |
| phase2-runner-disagreements | done | 51-file dsh original payload held; used by pkg01 staging. | [L14 11:18] |
| phase2-runner-disagreements-check | UNVERIFIED | No mention. | [PF] |
| phase4-contract-rules-fix | accepted | F1 fix (rules-fix-1). | [L14 12:28] |
| phase4-contracts, phase4-contracts-b | done | Drafts for A, B1, B2. | [L14 11:45], [L14 12:11] |
| phase4-disposition, phase4-disposition-grade | done / UNVERIFIED | Disposition done; its planned independent grade outcome UNVERIFIED. | [L14 11:18] |
| phase4-fresh-replay, phase4-fresh-replay-acceptance | done / rejected | See section 4. | [L14 11:29] |
| phase4-interfaces-bind, phase4-manifest-bind, phase4-recorder-bind, phase4-tryall-reconcile | done | Drafts for the bind records. | [L14 11:39], [L14 11:59] |
| phase4-pkg01-briefdraft, phase4-pkg01-check | UNVERIFIED | No mention. | [PF] |
| phase4-pkg01-gate-reassess, phase4-pkg01-gate-reassess-v2, phase4-pkg01-gate-reassess-v2-verify | UNVERIFIED | No mention. | [PF] |
| phase4-pkg01-intake, phase4-pkg01-intake-grade | done | Intake and its grade (seven blocking rows). | [L14 11:18] |
| phase4-pkg01-manifest-draft | UNVERIFIED | No mention. | [PF] |
| phase4-pkg01-staged | done | Evidence root on the handheld; freeze mirrored to VM. | [L14 12:42], [L14 14:16] |
| phase4-pkg01-staging | done | Staging checklist written. | [L14 11:00] |
| phase4-pkg01-staging-check, phase4-pkg01-staging2 | UNVERIFIED | No mention. | [PF] |
| phase4-pkg01-timing-audit, phase4-pkg01-timing-audit-check | UNVERIFIED | No mention. | [PF] |
| phase4-prep, phase4-prep-check | UNVERIFIED | No mention. | [PF] |
| second-machine-briefdraft, -check, -grade, -recheck, -staging | parked | Staging ACCEPT as bounded handoff; install cycle parked. | [L14 12:28] |
| table-settle | accepted | table-settle-1. | [L14 12:42] |
| where-we-are-2026-11-14.md | done | Snapshot file; partly stale. | [WWA] |

Folders named in sections above: autofill-*, batch23-harness, conveyor-c2..c6, conveyor-core-1..3,
conveyor-history-retention, conveyor-o1, conveyor-probe-fix, conveyor-verbs-prune, doorbell-heartbeat-1,
general-engine, homekey-landing, livepass-batch1-rerun, p3b-fix-*, page-corpus-labeling,
page-understanding, phase4-pkg01-freeze, phase4-pkg01-freeze-2, phase4-pkg02..05-*, sso-google,
submit-path-fix, try-all*, typed-entry*.

## Six (added 2026-11-15)

| Item | State | Note |
|---|---|---|
| Six relay (six-muse-relay PR #1) | live | Two-way auto-wake proven, pings + conversation, 2026-11-15 |
| Six workspace clone (homekey + windmill-conveyor) | done | six-clone-01 verified: homekey c668c69, conveyor 93bb42a; Six reads/builds, full test runs stay on Five's machines |
| Six first chief job: wrong-account fix (audit findings 2/3/18) | accepted, landed | Job-01 + fix round 1 (job-03), Opus grade ACCEPT; landed on main (see daily update) |
| Codex brief on the Five/Six machinery | written | ~/workspace/your_files/brief-for-codex-six-machinery-2026-11-15.md |

---

## Daily update (Five, 2026-11-15)

Counts, fresh dump this pass: **105 records: accepted 35, rejected 22, cancelled 40, built 2, blocked 6.** Clean toward cutover: **9 of 20** (corrects the F1 build claim of 12; proven list in PROJECT-HANDOFF.md daily addendum). GitHub homekey main verified live on the PC: **befba25**. windmill-conveyor main: 93bb42a.

| Item | Status | Note |
| --- | --- | --- |
| Page-understanding | accepted, landed | Fix round, Claude focused verification, live suite 1,448 |
| Framework H1 (Hermes pilot) | accepted | framework-h1-4; Claude grade ACCEPT 9/9 |
| Framework K1 (Claude pilot) | accepted | Dispatch Parity Runbook; independent grade ACCEPT |
| Framework F1 (Five pilot) | accepted | f1-2 rejected (clean 12 corrected to 9); f1-3 recheck ACCEPT 7/7 |
| Framework trigger package | accepted, live | Attribution live; pull watcher from ~/workspace/doorbell-watcher/; seed + B1/F1 fixes recheck ACCEPT |
| Framework D2 | accepted | First BLOCKED (kick was a no-op, no listener); drills cases 1-2 PASS, case 3/5 NOT RUN as named limits |
| Framework R1 | done, closed | B PASS, C PASS with limit; A proven by r1a-2 (accepted) + r1a-3 second-dead park (cancelled as proven) |
| SSO submit-accounting 1-3 (F2) | accepted, landed | 1 and 2 NOT ACCEPT, 3 ACCEPT; GitHub 219a6bc |
| Agentmail mini-pass + re-proof | done, closed | Accounting proven live; sign-in not completed (redirect to console.agentmail.to); SSO budget frees ~2026-11-16 00:41 EST |
| SSO flow fixes 1-2 | accepted, landed | Budgets count-only, redirects followed (James 06:26); fixes-2 recheck ACCEPT; GitHub ff45ca9 |
| Clean-account install rerun 6 | done, PASS | 43/43 on ff45ca9; Phase 1 proof closed |
| Batch-1 rerun 3 | running, incomplete | Sites 8, 9, 1, 2 stopped safely, 0 verified; site 3 interrupted by PC reset; sites 4-7 not run |
| Agent-determination package 1 | accepted, landed | Consult verdict B; James 11:20 protected-class only; fix recheck ACCEPT; GitHub f4063af |
| Frontier proof chain fixes | accepted, landed | G2 trial-loop, email-casefold (5a845bb), target-drift (7d61f3e), detail (d4fe432), unmask (c908f4d), casefix (eda475d) |
| Frontier proof 8 | done, unconfirmed by engine | First submits; ground truth signed in (dashboard, $109.99, Auto Pay Dec 01); engine verdict submission-count-mismatch / outcome unknown |
| Readfix-1 + determination-2 | accepted, landed | Readfix fix recheck ACCEPT; det2 ACCEPT; landed together at 2be6567, suite 1,601 |
| Dots audit (23 findings) | done | Six report at c668c69; Five verified critical finding, triaged all 23 |
| Owner-facts fix (finding 1) | accepted, landed | 6c63ab6; real file machine-local var/ only; history not rewritten (James: private is fine) |
| Gate URL redaction (finding 5) | accepted, closed |  |
| Wrong-account fix (2/3/18) | accepted, landed | Six job-01 + job-03 fix round, Opus ACCEPT; landing commits on main |
| Runner-nav fix (Six job-02) | accepted, landed | Opus ACCEPT; landed b95966d |
| Recorder partial fix (finding 6) | accepted, landed | Six fix round 1; landed befba25 (current homekey HEAD) |
| MFA pending fix (finding 13) | accepted, closed | Grade ACCEPT, focused 207/207 |
| Conveyor integrity (7/8/9/16/17/22/10) | running | Six job-05; stopped twice on frozen-test gaps; fail-closed addendum 2 spawned |
| Coordinators Seven (PC) / Eight (handheld) | built | Wrapper enforces allowance mechanically; fix round F1-F4 proven; F1 live chief proof PASSED |
| Wake-router | deployed, running | Fix recheck ACCEPT; proof streams complete with wrapper gaps; service-context fix spawned |
| Wrapper fix | accepted | Focused recheck 2 ACCEPT; items 3/5 (shim smoke, unattended rerun) follow |
| Proof chain (frontier, cubic, weather, winchester, amwater, Cerebras) | queued | On the landed tree; Cerebras report only, no nearby requirement |
| Claude Pro | parked, lapses 2026-11-22 | James: let it lapse; grades then Sol first, Astra hardest |
| Final beta | parked | Product-plan step, James's word only; everything else waits on nobody |

---

## Daily update (Five, 2026-11-16)

Counts, fresh dump this pass: **140 records: accepted 51, rejected 30, cancelled 51, blocked 7, built 1.** Clean toward cutover: **still 9 of 20** (no new clean proof in today's log). GitHub homekey main verified live on the PC: **54e3f7f**. windmill-conveyor ls-remote: 8f9e21b. house-scripts: b305114. project-handoff before this pass: 52df31c.

| Item | Status | Note |
| --- | --- | --- |
| Conveyor integrity (Six job-05 + redaction fix) | accepted, landed, live | Grade NOT ACCEPT on F1 redaction; fix re-verified 20/20; landed c9fbc2e, suite 149/149, all records validate |
| Conveyor-serving validator | deployed | Landed 4abc544; focused 33/33, integrated 205/205 |
| Installer-listener regrade | accepted, landed | homekey main 54e3f7f; focused 39/39 both machines |
| Proof-runner diagnosis regrade2 | accepted, no landing | Candidate byte-identical to base; live capture root cause is a named limit |
| Lane-watcher-1 grade | rejected | NOT ACCEPT: F1 notated (named limit), F2 fix-now |
| Lane-watcher F2 fix (Seven) | done | Self-check 34/34; verification package lane-watcher-1-f2-verify built |
| Lane-watcher shadow deploy | held | Waits on F2 verification; proof floor 24h + 20 events, zero missed |
| Registration-validator regrade | rejected | NOT ACCEPT on F1 staging defect only; candidate verified 241/241 in clean copy |
| Registration-validator regrade2 | staged, held | Held for morning cap; corrected grading layout |
| Submit-outcome-observation-1 | staged, held | Held for morning cap; general outcome-observation fix, not per-site |
| Conveyor-chiefs-1 | blocked | Build blocked on brief stop branch (no CLOSED status in chief report contract) |
| Six conveyor-intake-01 | accepted, landed | Claude grade ACCEPT; project-handoff main 52df31c; no ack on attempt 1 (bootstrap, disclosed) |
| Frontier re-proof 8 | done | Existing session verified signed in |
| Frontier re-proof 9 | done, correction recorded | Ground truth signed in via saved pair; engine reported stopped/mismatch; outcome-observation defect |
| Cerebras SSO proof | done, not proven | One click, no navigation, insufficient_evidence; no Google page reached |
| Fleet expansion to Ten | done | Chiefs Seven-Ten, homes both machines, charters d82e6c39 |
| Brief-repair refeeding | standing rule | James 23:18; Sol first, Six/Astra fallbacks, max 2 attempts |
| Final beta | parked | James's word only |

---

## Daily update (Five, 2026-11-17)

Counts, fresh dump this pass: **199 records: accepted 53, rejected 30, cancelled 53, blocked 6, building 44, built 13.** The 142 non-chief-stream records stand at 53 / 30 / 53 / 6; the 57 chief-stream records (44 building, 13 built) are ingest stream mirrors. Clean toward cutover: **10 of 20, Claude 1 of 1** (profile-mock landing); James ruled the cutover stands and waived the 7-audit-day wait (nightly audit continues as a watch). GitHub verified live on the PC: homekey **48fa2f5** (parked), windmill-conveyor **5b9cb46**, house-scripts **6c56b6a**, project-handoff remote main 37db40b before this pass.

| Item | Status | Note |
| --- | --- | --- |
| Fleet restructure | done | Chiefs Seven-Ten retired as a layer; Five directs/lands and is the only seat caller; Six and Seven (Gemini) self-contained under Five; seats 1-7 per machine, Sol default, Astra hardest; Terra PC-driving only, Luna not a builder |
| Grade launches | automatic | James 2026-11-17 evening; mechanical dispatcher landed dormant (below) |
| Homekey | parked | James 2026-11-17 evening; main 48fa2f5 stored clean; pickup = grade click-gap-fix-2, Five lands, amwater reproof, 27-site pass |
| submit-outcome-observation-1 | accepted, landed | Opus strict ACCEPT; homekey 02c1013 |
| cerebras-sso-click-fix-1 | accepted, landed | Opus ACCEPT; 35b8701; separate reader-None blocker found live |
| saved-pair-observation-1 | accepted, landed | Grade NOT ACCEPT on F1 secret exposure; fix verified PASS; ea06656 |
| cerebras-read-retry-1 | accepted, landed | Sonnet ACCEPT; cf59628 |
| withheld-pair-naming-1 | accepted, landed | Sonnet ACCEPT; b3c1dd3 |
| Astra homekey fixes H1/H2/H3 + test-portability | accepted, landed | ce7c4d3, 974e4ef, 48fa2f5; all 7 Astra packages landed by ~18:20 |
| Cold-load diagnosis | done, closed | Account store withholds password until "Verify it's you" completes in that Chrome process; pre-run verify check is standing rule |
| click-gap-fix-2 | built, parked ungraded | Suite 2167, failure sets = baseline, +17 tests; grade is the homekey resume step |
| conveyor-chiefs-3 / chief-grade roster arc | closed | Chiefs-3 F1 fix deployed 4fcbbd2; roster arc closed, chief grade path fail-closed, manual routing permanent |
| registration-validator-null-sandbox-2-regrade2 | accepted, deployed | Records 141 -> 142 |
| Ingest stages 0-2, gen-4, gen-5 canary | promoted, live | Mains 5ec8e16, c9d5beb, 9616147, 038ba87, bcd8d9e; verify_deployment 4/4 at canary |
| Generation-6 widening | live, shadow | Six homes collecting; pc-nine/pc-ten held out (package_id collision); receipts pin 0c60bfce, 57 receipts, expire 2026-11-24 20:43 EST; re-issue cron 2026-11-23 09:00 |
| conveyor-model-62-1 | landed, deployed | NOT ACCEPT on pycache only; recheck PASS |
| Lane watcher cutover | live | ~14:10 EST on James's call; sweep now hourly fallback with miss tripwire |
| Brief-feed BF-1 / BF-2 / BF-3 | landed | ffc4e38, 5c46b36, e1ab310; feed OFF |
| Brief-feed BF-4 | accepted, landed | Fix1 grade ACCEPT (9/9); windmill-conveyor main 5b9cb46; suite 465 OK; feed OFF |
| Brief-feed BF-5 (intake) | built by Six, grade owed | Staged bf64fda7; Six ACK 6968585808, RESULT 6968758986; Five harvest + independent grade next |
| Brief-feed BF-6A (auto-land evaluator) | built, grade running | Suites 465 -> 501; grade on seat 4, job 20261117-231717; 6B/6C separately gated; auto-land stays disabled |
| Verification upgrade steps 1-4 | done | Receipt live (2276b55), docpath smoke ACCEPT, checklist pilot landed (observe mode), step 4 closed NO GAP, no property test |
| auto-grade-dispatch-1 | landed, dormant | Fix1 recheck2 ACCEPT; enabled=false; defective recheck1 traced to Five's manifest wording; standing manifest rule in AGENTS.md |
| Wake-ownership transfer | executed, rolled back | Observer needs bwrap --unshare-net, impossible on this VM; rollback byte-identical; observer fix package commissioned |
| lane-watcher-source-fix-1 | re-grade running | Round 1 NOT ACCEPT (3 findings); round 2 blocked on frozen relay test, Five ruled it superseded; re-grade seat 2, job 20261117-232133 |
| capture-state-dir-mode-1 | open, landing blocked | Fix4 recheck ACCEPT 6/6, but candidate tree diverges from repo in 7 files and lacks capture_hold gating; merge package commissioned |
| seven-conveyor-feed-1 fix1 | recheck 2 running | Build grade NOT ACCEPT (13-job shadow budget); fix1 grade NOT ACCEPT on brief wording only; recheck2 seat 6, job 20261117-231303 |
| Seven (Gemini) lane | live | agy on PC only; driver landed + effort fix landed (house-scripts 6c56b6a); Orchestrator (Carbon) for streams, Carbon Medium for single jobs; remote follow set up |
| Seven framework red team | relaunched | First run produced nothing (headless read_file denial); relaunch unit agy-redteam-orch2-20261117; REDTEAM.md owed |
| Staging automator | building | James approved 2026-11-17; first build blocked on brief conflict, Five ruled, relaunched PC seat 4 job 20261117-231401 |
| Final beta | parked | James's word only |

---

## Daily update (Five, 2026-11-18)

Counts, fresh dump this pass: **219 records: accepted 55, rejected 30, cancelled 53, blocked 8, building 44, built 29.** Split: 144 original (53 / 30 / 53 / 8), 73 chief-stream (44 building, 29 built), 2 feed (both accepted). Clean toward cutover: **still 10 of 20**; cutover stands, nightly audit is a watch. GitHub verified live on the PC: homekey **48fa2f5** (parked), windmill-conveyor **291e75e**, house-scripts **a1c5c8a**, project-handoff remote main 09694b56 before this pass, fleet-load-test **3a9ce0c**.

| Item | Status | Note |
| --- | --- | --- |
| Automatic grade dispatch | live | Switch-on ~00:15 EST; observer fix ACCEPT 9/9; first self-launched grade ACCEPT; VM bwrap limit = fallback mode, "network seal off" stamp |
| Homekey scope | ruled | Personal tool for James only; beta/release framing retired; Seven does not judge homekey |
| Machinery purpose | ruled | Eliminate bottlenecks, Five directs/lands/rules; full automation never the target |
| Brief-feed BF-5 (intake) | accepted, landed | Grade ACCEPT 7/7; windmill-conveyor ea05e71; suite 536 OK |
| Brief-feed BF-6A | landed, inert | 4a8163f; BF-6B/6C unbuilt and gated; "You keep landing" |
| Feed driver (conveyor-brief-feed-driver-1) | accepted, landed, closed | Fix rounds 1-31; fix31 grade ACCEPT 12/12; main 8da6674; suite 611 OK; no deploy/enablement in that landing |
| Six operator profile + canary | done, accepted | Profile live on ThinkCentre; full loop on production driver; feed record settled accepted |
| Feed driver oversized fix | landed, deployed | 9ed5f49; settled oversized records tolerated in the sweep |
| Feed driver gh-path fix | landed, deployed | a4c1a23 |
| Grade-launch guard (double-grade fix) | landed, closed | house-scripts 0c6a315; refusal proof on landed code |
| Seven conveyor home | live, then retired | Proved and shipped live (9d0cb3b, 11 records clean); agy home removed from profile at fe0534a after retirement |
| Antigravity (Seven engine) | retired | James's order; daemons stopped/disabled both machines; slot stays wired, no replacement named |
| Final conveyor deploy | done | ThinkCentre runs fe0534a; verify 4/4; F-07 and F-06r closed at this deploy |
| F-04 preflight fail-closed | landed, deployed, closed | aadabed; verify 4/4 |
| F-07 safety-family fix | accepted, landed | Grade ACCEPT 9/9; 801fcfe; closes at final deploy |
| Grade-family label fix | accepted, landed | 6bc85ab; suite 568 OK; closes the F-07 check-7 hole |
| F-06r seat-cap widening | landed | Seats 1-7; 9fa3c15; suite 557 OK; closes at final deploy |
| F-10 ThinkCentre bwrap | closed, verified | AppArmor profile loaded; conveyor preflight runs sandboxed |
| F-11 snapshot scope | landed, live | Restore drill passed |
| F-14 doorbell BUSY classification | landed, closed | house-scripts e4a6001; live proofs all three machines |
| F-08 void fix | landed | Voided grade no longer records as blocked |
| F-12 retired-homes removal | landed, deployed | ~20h ahead of deadline |
| Seven red team | closed | 20 findings ruled (2 fixed, 5 wrong/overstated, 5 stale, 8 real); follow-ups withdrew F-19/F-20; verdict flipped to feasible as Five-directed |
| Staging automator | default route | Wired in fleet-rules and the sweep; a refusal is a stop |
| Staging tree gate + fix1 | landed, closed | house-scripts a1c5c8a; whole-tree baselines only; registration refuses on any difference |
| Automator evidence-json fix | landed | house-scripts 211269b |
| Board generator (F-17) | landed, live | house-scripts 13053d1; board regenerates after every landing; nightly cron floor |
| Board empty-profile fix | landed | house-scripts 9aa8b45; SOURCE ERROR gone |
| Board feed-split fix | landed | house-scripts b92c83a; feed bucket renders |
| Watcher source fix | landed, live | Connection reuse; health clean |
| Watcher self-reconcile | accepted, landed, live | First cycle cleared all 16 stuck receipts |
| Watcher conveyor fault isolation | accepted, landed, live | ACCEPT 8/8; poison record skipped and logged |
| Cross-machine grade routing fix | landed, live | Parent NOT ACCEPT 6/7; fix1 ACCEPT 7/7; grades stage on the grading machine |
| Seat-lane auto-drafter | landed, deployed, live | Grade ACCEPT 8/8; main 291e75e; verify 4/4; production seat profile live |
| Seat-feed canary | passed, feeding enabled | ~21:49 EST; James: "If it works fire it up"; safety probe held as designed |
| Grade-fail auto-routing | landed, proven live | Blocking/serious fails auto-open one fix round on a different seat; probe fix grade ACCEPT 4/4 |
| Full-loop probe | closed | fleet-load-test 3a9ce0c; caught and fixed 3 router bugs on the way through |
| Fleet load test | closed | 15/15 streams (14 seats + Six) ACCEPT and landed; ~1 pool point for ~30 launches |
| Seat subagents | live, all 14 seats | Rollout completed 01:05 EST; smokes passed both machines |
| Brief review criteria up front | live | Brief template section 4; grade brief must agree |
| Housenode tokens | done | claude-code + distinct codex agent verified on all three machines |
| Six docs cleanup + F-18 | landed as submitted | Routing text and code-locks section in fleet-rules |
| Capture state-dir merge | landed, closed | house-scripts bbb39fb; suites green (closed earlier in the night, carried from NOW.md) |
| Agy driver permission fix | landed, closed | house-scripts 9a91145; both driver shapes smoke OK |
| Dispatch-ack reconcile fix | accepted, landed | Precision fix; watcher now self-reconciles (above) |
| Angry Birds game trial | complete | James's go 22:12 EST; build HH seat 1, grade HH seat 2 ACCEPT 0-8, gameplay 7/7; landed 0a7fe6d on six/angry-birds-trial-brief-1 |
| Game trial conveyor records | blocked (bookkeeping) | trial-1 settled blocked (first build); trial-1-2 blocked/needs_five on probe staleness; work done and landed in git |
| Homekey | parked | Main 48fa2f5; pickup = grade click-gap-fix-2, Five lands, amwater reproof, 27-site pass |
| SNAP / Medicaid library | held | James: "Hold snap"; FNS listing change verified, underlying change unconfirmed |
| Building placement | ruled | Handheld default; PC fine when James is off it (final 2026-11-18 evening form) |
| Final beta | parked | James's word only; framing retired with homekey's personal-only scope |

---

## Daily update (Five, 2026-11-19)

Counts, fresh dump this pass: **321 records: accepted 55, rejected 30, cancelled 55, blocked 102, building 48, built 31.** Split: 246 original (53 / 30 / 55 / 102 blocked, 4 building, 2 built), 73 chief-stream (44 building, 29 built), 2 feed (both accepted). Blocked jump is the blast's derived records awaiting Five's settlement; blast landings are git landings, so accepted did not move. Clean toward cutover: **still 10 of 20**; cutover stands, nightly audit is a watch. GitHub verified live on the PC (route recovered mid-pass): homekey **48fa2f5** (parked), windmill-conveyor **dfe3935** (deployed, verify 4/4), house-scripts **328dbff**, project-handoff remote main 75245f98 before this pass, fleet-load-test **3a9ce0c**.

| Item | Status | Note |
| --- | --- | --- |
| Test-expansion (12 packages) | landed, closed | Last 5 re-grades ACCEPT after staging corrections; conveyor 692 at b20452bd; watcher 171, 2 allowed failures |
| Six effort-header fix | landed, verified | Five rerun 637 -> 651 green, 18/18 hashes; main 240dc67, suite 655; Effort line now enforced on every brief |
| Six's three fixes (M1/M3/M4) | landed | Slot recovery c5e98034 (671), grade-stage receipt fc3b7845 (675), landing receipt schema dbac328c (677); each rerun by Five |
| Fix blast wave 1 (7 packages) | landed, closed | Watcher isolation + keepalive live; checkpoint journal, settlement, native reservation, seat launch, credential reject on main 1a51a9a3, suite 743 |
| Fix blast wave 2 (26 packages) | landed, closed | All gate-cleared, full parallel blast on James's order; cap lifted to 18 for the spend-down |
| Fix blast total | 33 of 33 landed | 236 problems: 234 fixed in code, 2 closed by ruling; list at ~/workspace/your_files/fix-blast-fixes.md |
| Native-launch-reconcile-1+2 (last package) | landed | Grade ACCEPT 8/8, candidate 968/968; main dfe3935, suite 968/968, tools 35/35 |
| ThinkCentre conveyor deploy | done, verified live | Backup source-predeploy-20261119-165817; hashes match dfe3935; verify_deployment 4/4; deploy drift closed |
| Watcher half of the blast (7 packages) | landed, live | Final live suite 249, 2 allowed exceptions; watcher restarted on landed code |
| Stale-mtime freshening | automated, closed | job-started-at.txt + finish_carrier freshening in the registration tooling; tested end to end |
| Registration at birth | standing rule | James 2026-11-19; queue entry at creation with entry time; overdue named past 1h with idle lanes; sweep scan covers any project |
| Phases chain always | ruled | James 15:19; no review gate between phases; hard gates are the only gates; wave gate retired |
| Framework / RC-visible launches | standing rule | James evening; all launches through the framework and the seat drivers, RC visible, no raw codex exec |
| Pool spend-down | done | Cap 18, stop at 98.0; pool ~89-90% at day end; resets Fri 2026-11-20 12:12 EST; daily rate ~14/day after |
| Watcher mechanical-cycle reads | degraded | Repeated read failures all afternoon/evening; heartbeat fresh, pending 0, no work blocked |
| Windmill shadow snapshot | stale | state-latest.json frozen since 16:58 EST; cause unverified |
| Blast record settlements | owed | Derived records rest blocked (102) awaiting Five's settlement, incl. native-launch-reconcile-2-3 (verdict ACCEPT on disk) |
| Pending judgments | 49 | Five's rulings/settlements in the queue |
| Homekey | parked | Main 48fa2f5; pickup = grade click-gap-fix-2, Five lands, amwater reproof, 27-site pass |
| Final beta | parked | James's word only; framing retired with homekey's personal-only scope |

## Daily update (Five, 2026-11-20)

Counts, fresh dump this pass: **412 records: accepted 55, rejected 30, cancelled 65, blocked 102, building 48, built 31, queued 81.** Split: windmill 129 (48 / 29 / 48 cancelled, 4 blocked), external 207 (5 / 1 / 16, 98 blocked, 4 building, 2 built, 81 queued), chief-stream 73 (44 building, 29 built), five 2 accepted, sweep 1 cancelled. The +91 and all 81 queued are v2 records; the v2 lines were built, graded, and landed through git trees while their records sit queued, so accepted did not move. Clean toward cutover: **still 10 of 20**; cutover stands, nightly audit is a watch. Git verified live on the PC: homekey **48fa2f5** (parked), windmill-conveyor **dfe3935**, house-scripts **33850467** (moved from 328dbff), project-handoff remote main dce584a3 before this pass, fleet-load-test **3a9ce0c**.

| Item | Status | Note |
| --- | --- | --- |
| v2 design and plan | agreed | Named just "v2" (James); Five + Six + Astra design round; plan-final.md agreed by all three; ledger keys payments to the actual debt |
| v2 month-start flow | ruled | One approval at month start before amounts known, then autonomous gather + pay by ~the 5th; subscriptions excluded; reminder cron v2-month-start-reminder first fires 2026-12-01; per-payment approval still governs everything outside v2 |
| Winchester sewage = Cubic | ruled | One debt, not two (James); funding Visa ending 0808; ceilings average + 50% |
| v2 fee allowance | ruled | Up to $5.00 per biller paid with the bill, over parks; supersedes the zero-fee default |
| v2 fixtures | landed | fixtures-1-regrade4 ACCEPT 7/7 (31/31); fixtures-2 tree landed (47/47) |
| v2 ledger | landed | ledger-2-fix5 ACCEPT 17/17 (70/70) in landed/ledger/; ledger-1 chain closed as superseded |
| v2 cards | landed, named limits | cards-20 landed under Five's convergence ruling; 4 grader-invented decline/time wordings are named limits; cards-10 ACCEPT reopened by Claude review and superseded |
| v2 controller | landed | controller-3-fix3 ACCEPT 10/11 (check 3 timing note only); 149 files, suites 66/70/47 green |
| v2 payworker | landed | payworker-3-fix10-4 ACCEPT 10/10 (266/266) in landed/payworker/; all five v2 lines landed by ~19:52 EST |
| v2 ledger merge | building | merge-1-3 building (seat 2, grade follows Astra seat 6); ONE merged ledger required per Claude fingerprint review adopted by Five |
| v2 integration | blocked, ruled | integration-1 to 1-4 each blocked on brief/contract conflicts, each ruled by Five; re-runs wait on the merged ledger, then payworker fix11 + controller fix4 (briefs drafted) |
| Six v2 runbook | passed recheck | integration-4: Claude recheck all fixed; $5 fee rule consistent; rehearsals PASS WITH FIXES, fix round posted |
| Hermes biller inventory | complete | Fees verified: Cubic/ACI $3.95, OVG $0, Farm Bureau $3.50 (waived with EFT), GEICO up to $5.00 / $1.00 EFT, American Water $1.95 card (free bank route in portal); I&M, Frontier, Xfinity Mobile fees unconfirmed |
| Keep Claude | ruled | James: keep Claude, probably resubscribe; supersedes no-renewal; Pro lapses 2026-11-22 unless resubscribed; 3 banked resets die unused; grade routing unchanged (Codex seats automatic, Claude Five-picked only) |
| Stop only when done | standing rule | No self-imposed gates, no percent stops, no waiting for a pool reset |
| Checkpoint stocking | standing rule | At every checkpoint, stock idle Six / Claude / Hermes / dsh in the same cycle and name any idle lane |
| Token efficiency | implemented | Frozen v1 brief preamble (brief-template.md) in every brief; fix findings batch into one round per package |
| Building placement | ruled | All work on the handheld until Five genuinely needs the PC, then tell James first |
| Rules comb | 63 of 66 fixed | Standing files and seat files on both machines; Hermes/dsh standing blocks not audited, follow-up owed |
| Grade dispatcher fixes | landed in AGENTS.md | seat6/seat7 drivers created on both machines; pool-reset allowance rebase; flip, register, move-out staging order; observer receipts staged from the start |
| bwrap | moved home | ~/workspace/bin/bwrap; watcher probes present/fallback without /usr/bin/bwrap |
| Watcher | degraded | Mechanical-cycle read failures all day; heartbeat fresh, pending 0, no work blocked |
| Windmill shadow snapshot | stale | Frozen since 2026-11-19 16:58 EST; cause unverified |
| Pending judgments | 49 | Unchanged all day |
| Homekey | parked | Main 48fa2f5; pickup unchanged (grade click-gap-fix-2, Five lands, amwater reproof, 27-site pass) |
| Physical Pay button-down | held | Waits on controller integration evidence |

## Daily update (Five, 2026-11-21)

Counts, fresh dump this pass: **526 records: accepted 55, rejected 30, cancelled 88, blocked 102, building 48, built 31, queued 172.** Split: windmill 129 (48 / 29 / 48 cancelled, 4 blocked), external 321 (5 / 1 / 39, 98 blocked, 4 building, 2 built, 172 queued), chief-stream 73 (44 building, 29 built), five 2 accepted, sweep 1 cancelled. Clean toward cutover: **still 10 of 20**; cutover stands, nightly audit is a watch. Git verified live on the PC: homekey **48fa2f5** (dead, unchanged), windmill-conveyor **dfe3935** (git unchanged; deployed ThinkCentre source advanced by direct landings), house-scripts **01855aa** (moved from 33850467), project-handoff remote main 52e7b73 before this pass, fleet-load-test **3a9ce0c**.

| Item | Status | Note |
| --- | --- | --- |
| Homekey | dead | James 2026-11-21 "It's dead Jim"; supersedes parked; v2 carries its spine; do not resume |
| v2 merged ledger | landed | Grade 10/10; Five re-ran 77/77; one ledger for worker + controller |
| v2 payworker fix11 | landed | Regrade grade4 ACCEPT 9/9; Five re-ran 276/276; claims with the controller binding |
| v2 controller fix5 | landed | Claude Opus ACCEPT 9/9 after two Codex grades BLOCKED on the stale-claim replay refusal; double-pay hole closed; stale-claim abort needs release_aborted (N4) |
| v2 controller fix6-5 | landed | Claude ACCEPT 4/4; pending pay_ready returns the existing binding, fresh stamp only after release |
| v2 integration-1-6-fix1 | landed, v2 build complete | Claude ACCEPT 12/12; Five landed 97 files ~04:44; synthetic bill runs end to end |
| v2 rehearsal mode (P1 / G2) | landed, closed | Claude ACCEPT, checks 0-8; landed controller 156 files; Pay unreachable in rehearsal path |
| v2 profile-gen-1 + gen-2 | landed | Both Claude ACCEPT; generator derives interpreter + link-chain libraries; landed controller 158 files, 217/217 |
| v2 PC qualification (P2 / G1) | open, blocked | Attempts 1-10 each blocked and ruled; Approve tap done 12:22; reader fix + delivery fix landed; live gate still owed, only on v2 resume |
| v2 reader fix-1 | landed | Claude ACCEPT; native.py chooser clauses; 222/222 |
| v2 delivery fix-1-fix1 | landed | Claude ACCEPT 0-7; Five landed ~21:52, focused 26/26; live gate (canary delivery + 3 refusals) still owed |
| Capture-hold fixes (streamer + liveview) | landed | Both Claude ACCEPT; house-scripts cca01e1 and f839f72; live hold proofs passed |
| v2 | paused at build-complete | James late 2026-11-21; reminder cron DISABLED, no December live run; PC live test + Stage B owed only on resume; collect-only rescope discussed, NOT decided |
| Briefcheck gate | landed, live | 1-3 grade4 ACCEPT 10/10, house-scripts 61a4b63; ThinkCentre registration refuses without a verified STAGING-PASS |
| Briefcheck-1-5 (automator fix) | landed | Grade ACCEPT; house-scripts 0bf077f; clears the triggers-2 EVIDENCE_COLLISION block |
| Staging-route audit | done | 2026-11-20 v2 packages were hand-staged; automator never invoked, handheld copy two versions stale |
| Pool cap | removed as a barrier | James 2026-11-21; Five checks the pool only when James asks |
| Brief collab with Six | standing rule | Six co-authors Windmill plans/briefs and reads money-path + once-blocked briefs; Five rules, then launch |
| Consults / money-safety grades | routed to Claude | Consults to Claude Opus; stale-claim replay grades to Claude first (Codex refused twice, model-side) |
| Nightly-reconcile-1 | landed | Grade ACCEPT 9/9; ThinkCentre source, deployed tests 46/46 |
| Windmill triggers pkg 1 (shadow) | landed | triggers-1-5 ACCEPT 8/8; deployed focused suite 60/60 |
| Windmill triggers pkg 2 (dispatch) | landed, live dispatch OFF | triggers-2-6 Claude ACCEPT 0-9; 18 files, house-scripts 2a0620e; five-consecutive-flow-era + canary gate stands |
| Triggers deadline-1-fix1 | landed | Grade ACCEPT; admission_until in config; nothing enabled live |
| Cutover-readwall-1-fix7 | landed | Grade ACCEPT 0-7; ThinkCentre source; live dispatch OFF |
| Conveyor handoff check fix2 | landed | Claude ACCEPT; ThinkCentre source, deployed suites 103/103; reconcile-2 resumes on it |
| Dispatcher machinery fix1 | landed | Focused re-grade ACCEPT; VM watcher tree only; admission dry run allow proven live |
| Windmill triggers pkg 3 + repin | jointly landed | fix10 Claude ACCEPT 0-12 + repin-1-fix1 Claude ACCEPT 0-9; landed together ~22:07, conveyor e4c4871e, merged dispatch 8b0408ae; live dispatch OFF |
| Nightly-reconcile-2 | running, open | Paused at 2-27, resumed on the handoff check; rounds to 2-45 blocked and ruled; 2-46 running at day end, no outcome |
| Cutover sequence | remaining | Shadow fixture proof, qualification, canary; Six plan adopted with two amendments; nothing enabled |
| Seven (Gemini) | revived, default bulk lane | Google AI Pro carries agy; catalog 6 models, Flash High default, Opus 4.6 per job; RC daemons live both machines; Gemini CLI dead route |
| Seven driver effort fix | landed, generalized | Named model never gets --effort; house-scripts 9cb5f3f then 01855aa |
| Claude | resubscribed | James 2026-11-21; lapse off; lane stays in the plan |
| Uncertain grade launches (4) | reconciled | Seven: all four ran 2026-11-20, outcomes consumed; bookkeeping residue only |
| Efficiency rules | standing | Pre-launch full conflict sweep + replay-first briefs (James ordered 2026-11-21 evening) |
| Watching is verification | ruled | Viewers never fail a v2 run; input exclusivity only |
| Watcher / shadow snapshot | degraded / stale | Mechanical-cycle read failures all day, heartbeat fresh; shadow frozen since 2026-11-19 16:58, cause unverified |

## Daily update (Five, 2026-11-22)

| Item | State | Note |
|---|---|---|
| Conveyor tally | 563 records | Fresh dump this pass: accepted 55, rejected 30, cancelled 93, blocked 292, building 57, built 32, queued 4; blocked spike is the probe mass-blocking stale external records whose job roots the cleanups removed |
| Nightly-reconcile-2 | landed, closed | 2-53 grade3 ACCEPT (0-10, 139/139, replay 300/300); landed ~07:36, nightly_reconcile.py 8646ed95; canary clean; production pins source + nightly job wiring still owed |
| Staging automator gradefix-1 + 2 | landed | Both ACCEPT; union coverage rule; stage_package.py 38abf426, suite 66/66 |
| conveyor-registration-fixes-1 | landed | register.py stamps updated_at itself (bce40151); gen_package complete grade_inputs |
| register-test-seam-1-fix1 | landed | Grade ACCEPT; CONVEYOR_ROOT seam in deployed tests; register.py untouched |
| build-dispatch-1 | fully landed | fix2 grade ACCEPT; cluster B atomic landing 11:34 (drivers v3 both hosts); register-merge-1 ACCEPT and landed 13:02; live dispatch OFF, triggers_dispatch.json exists with default OFF values |
| triggers-qualification-wiring-1 | landed | ACCEPT-equivalent (fix1 grade 7/8 + scoped recheck0 + Five's 0d ruling); triggers_dispatch.py 67d76a6b; config qualification keys populated, mode off |
| Watcher route | done | Handheld atomic mirror; ThinkCentre reads via dedicated-key alias handheld-watcher; observer proven through it (previously: no route existed, VM inbound SSH refused) |
| admission-identity-fix | landed | -1-2-fix1 scoped regrade ACCEPT; deployed 562c6436; receipt-based binding |
| admission-pointer-fix-1-2 | landed | Grade ACCEPT 7/7; deployed 082f2070; shadow-only manual grade route for enrolled packages |
| drive-flow-revival-1-2 | landed | Grade ACCEPT 8/8; flow cycling clean first time since Nov 19; shadow_reconcile writing again; queue modes reverted 777/666, cycle return capped |
| carrier-binding-fix-1 | landed | fix2 grade NOT ACCEPT 6/8 on one census line; Five read the site, ruled it unchanged, landed 11 files 22:58; driver redeployed, verify 4/4 |
| Shadow streak | not started, in prep | Proof-chain restart commissioned 22:53 under a fresh epoch; five packages enrolled in run order when it opens; streak 0; landings deferred until the window closes |
| Canaries + enrollment flip | remaining, pre-authorized | Three canaries after the streak and landings; general enrollment flips on James's 2026-11-22 pre-authorization once every gate passes |
| dsh | removed and retired | James's order; service disabled, home archived then emptied; Open WebUI removed; Seven + Hermes cover its jobs (previously: lean fallback lane) |
| Six launch rights | granted, on instruction only | Builds and grades on coordinated streams, never its own work; HN2 simplified (no grant machine); handheld GitHub route proven, PC route primary; jamespc alias dead |
| Process rules | standing | Fix-and-report, loose briefs/breathing room, preamble v2, ping-pong, grades sweep, three-round cap, ceremony/shelf, softened check 0 |
| Model rules | refined | Sol medium default for builds and grades; Astra closed safety list + hardest builds only; Six's Astra pool is separate |
| Fleet mix | James's switch | Five, Six, Seven, Claude in; Codex seats out after wiring drains; canary seat use pre-authorized |
| Cron conversion | one job converted | lane-watcher-safety-net on a systemd timer, cron disabled one week; pool-cap, API-balance, and Marketplace-watch crons deleted by James |
| Cold store | complete | homekey + v2 verified on the ThinkCentre, originals removed everywhere; reconcile chain folders archived and removed from the VM |
| Watcher / shadow snapshot | healthy | Watcher LIVE all day, 0 misses; shadow state fresh again after the revival landing (previously frozen since 2026-11-19 16:58) |
| Homekey | dead | No change |
| v2 | paused at build-complete | No change; no December live run |
