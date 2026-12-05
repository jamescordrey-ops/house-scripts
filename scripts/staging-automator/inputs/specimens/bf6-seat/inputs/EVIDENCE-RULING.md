# EVIDENCE-RULING: brief-feed BF-6 build gate and clearance

This file is the governing record for the BF-6 build package. It is staged
into the package as a pinned input; the build brief cites it, never any
path outside the package.

## The approval (James, 2026-11-17 ~16:38 EST)

Chief end-to-end ownership plus an auto-land step inside the brief-feed
chain, gated on ALL of: (a) final grade ACCEPT by Five, Opus, or an Astra
seat, grader independent of the builder; (b) a complete landing packet
(changed files with sha256, patch-applies-clean proof, focused and
full-suite counts vs baseline, re-pin implications); (c) the package class
is NOT in the safety-critical list (sign-in submit paths, credential
handling, the gate and tickets, money movement, live-config pins; those
land by Five's hand only); (d) post-land verification by Five from the
landed tree, with rollback on mismatch. Until BF-6 lands and is separately
promoted, Five lands everything.

## The design basis (accepted)

- BF6-DESIGN.md sha256 9635b2b37ab33b7c104744639e267177ce5c1150d34138afa47064f05525c44c
- BF6-IMPLEMENTATION-OUTLINE.md sha256 f7ee629b9f8e250282f5c3f8c342dcb7a9e6c2b1181afbed9c9f9d19a9c39585
- Design RESULTS.md sha256 e7dc992ad0b89a65c4ef8fcc8329d1ebe1382742a809b5a904729e416ef58836
- The first design grade was NOT ACCEPT (3 fix-now findings); Six's
  revision closed all three; Five's review of the revision: PASS.
- Fresh independent grade of the revised design: ACCEPT, 8 of 8 checks,
  handheld seat 2, job 20261117-182017-2221465, verdict at
  ~/grades/conveyor-brief-feed-bf6-design-revision-grade/GRADE-VERDICT.md.
  The verdict grants no build or promotion clearance by itself.

## Gate element 1: BF-1 proven in shadow

BF-1 (stage 0, true shadow) landed on windmill-conveyor main ffc4e38 after
a focused recheck PASS; NOW.md records the landing under the heading
"BF-1 LANDED, PROVED OUT (2026-11-17 ~18:00 EST)" with the line "This
landing is BF-1 proving out." The part 1 shadow proof is DONE.

## Gate element 2: Five's clearance naming BF-6

Given in chat on 2026-11-17 ~22:50 EST: James asked whether part 6 could
be handed out to an available seat as a job; Five answered with the gate
check and, the gate being met, commissions this build. This file is the
record of that clearance. Scope of the clearance: the BF-6A build only
(inert evaluator, protected contracts, true shadow, per the accepted
outline). BF-6B and BF-6C are NOT cleared by this record; each needs its
own entry gate and Five's separate approval, exactly as the outline
states. Nothing in this clearance switches anything on: the brief feed
stays OFF and auto-land stays disabled at landing.

## Baseline pin

windmill-conveyor main 5b9cb46ea781f026f108198ef9309754b933b32c
(BF-1 landed ffc4e38, BF-2 landed 5c46b36, BF-3 landed e1ab310, BF-4
landed 5b9cb46; feed OFF). Staged source tree: inputs/source, 69 files,
taken by git archive from that commit on the PC git route; tar sha256
8fc6ba40457c04364da9198287ec15c456c4ed157cc13cd18b35ac139b26d6ac.
Landed pins verified in the staged tree: brief_feed.py 8a5ec95d,
brief_feed_preflight.py c6459883, brief_feed_register.py d48c508b,
brief_feed_repair.py 9efff093, run_admission_suite.py 39f47f2f.
