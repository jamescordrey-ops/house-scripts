# Brief: brief-feed-bf6-build (BF-6A inert evaluator, true shadow)

## What this is

Build BF-6A of the brief-feed chain: the inert auto-land evaluator from
the accepted BF-6 design, at its true-shadow stage. BF-6A evaluates
landing tuples and reports what WOULD happen; it writes nothing, holds no
credentials, and contains no write adapter. The brief feed stays OFF and
auto-land stays disabled. BF-6B (conditional writer) and BF-6C (canary)
are out of scope and not authorized; see the gate record.

## Governing inputs (all inside this package; verify before building)

- inputs/design/BF6-DESIGN.md, sha256 9635b2b3 — the accepted design
  (revision; first grade's three findings closed; fresh grade ACCEPT,
  seat 2, job 20261117-182017-2221465).
- inputs/design/BF6-IMPLEMENTATION-OUTLINE.md, sha256 f7ee629b — stage
  definitions. THIS BUILD IS STAGE 6A ONLY, per its Build scope, Entry,
  Controls, and Exit lists.
- inputs/design/RESULTS.md, sha256 e7dc992a — the design delivery record.
- inputs/EVIDENCE-RULING.md — the four approval gates, the BF-1 shadow
  proof record, and Five's clearance naming BF-6 (6A scope only).
- inputs/source/ — the ENTIRE windmill-conveyor source tree at main
  5b9cb46ea781f026f108198ef9309754b933b32c (69 files; BF-1..BF-4 landed,
  feed OFF). BASELINE.sha256 at the package root pins every staged input.
  Verify it before building; a mismatch is a stop, not a detail.

## Build scope (new files only, the BF-1..BF-4 shape)

Deliver exactly two new files, standalone and unwired, mirroring the
landed brief_feed stages:

- source/conveyor/brief_feed_autoland.py
- source/conveyor/tests/test_brief_feed_bf6.py

No existing file changes. conveyor.py and lane_ctl.py must contain zero
references to the new module (grep-provable, as with BF-1..BF-4). The OFF
state returns before any input read and is indistinguishable from the
module being absent.

Components (design sections cited; the design is the spec):

1. Closed packet/provenance schema (design section 3): validate the
   versioned landing packet — repo ID and target ref, immutable base
   commit/tree and candidate commit/tree, exact ordered parent, scope,
   package/work-order and approved release tuple, policy/generation,
   owner and builder provenance, typed before/after delta (paths with
   renames as delete/add, file type and mode, per-file SHA256, explicit
   additions/deletions, resulting full tree identity), patch bytes and
   digest, suite evidence block, re-pin implications, readback receipts.
   Reject unlisted paths, ambiguous paths, links, submodules, permission
   changes, unsupported binary/deletion shapes, missing bytes. A missing,
   unverified, or inconsistent packet is a hard stop (held-evidence);
   nothing about a packet is ever inferred or repaired by the evaluator.
2. Independent read-only tree comparator (design section 3, "Before
   writing" paragraph, evaluated in shadow): independently reproduce the
   delta from immutable Git objects in isolated scratch, replay the
   declared patch exactly without executing worktree hooks, and confirm
   full candidate-tree equality. A failed clean apply or a differing
   reconstructed tree is held-apply. Scratch only; the comparator never
   touches a live worktree, remote, or ref.
3. Policy/effect classifier (design section 2): protected, versioned
   allowlist judging declared intent AND verified effect over the exact
   final tree delta. Eligible classes: reviewed tests, docs, conveyor
   plumbing, individually listed other non-safety-critical work. Always
   manual: sign-in submit paths, credential handling, the gate and
   tickets, money movement, live-config pins — including indirect effects
   via imported helpers, manifests, workflows, symlinks, or generated
   artifacts — and BF-6's own policy, classifier, provenance, and landing
   machinery. Mixed class, unknown or unlisted scope, unresolved call
   paths or effects, and conflicting classifiers all route to manual. A
   manual decision never recategorizes the same attempt for later replay.
   The classifier is data-driven from a protected policy input, never
   from worker-supplied assertions.
4. Final-grade receipt validation (design section 1): a final ACCEPT
   counts only from Five, Claude Opus, or an Astra seat, bound by a
   trusted route receipt (principal, lane, job ID, model identity,
   candidate/base and packet digests, policy generation, final
   designation, evidence hash, verdict), with the grader provably
   disjoint from the chief, builders, writers, repairers, and internal
   approvers of the candidate. A Sol grade, builder-supplied text, a bare
   ACCEPT without the packet binding, or an unsupported/forged grader
   identity never counts. Five cannot final-grade Five's own build.
   Conflicts, stale or revoked evidence, unknown authorship, or a
   materially changed candidate stop the evaluation.
5. Replay ledger (design sections 7 and 8): the shadow ledger walks
   observed → eligible-shadow / manual / held-* with the section 8
   outcome table (held-apply, held-evidence, held-stale-base,
   held-effect-config or manual target, held-reconcile) and emits only
   redacted would-land / hold / manual reasons with exact evidence
   digests, recorded in isolated scratch. Duplicate and restart replays
   are idempotent: readback is not a retry, and no evaluation ever
   produces a second intent or a write. Upstream holds are honored, not
   routed around: absent or unverifiable BF-2 release evidence or BF-3
   native grade hold keeps the tuple held in shadow/manual, and the F1
   native staffing refusal in the staged conveyor.py stands as-is.

## Controls the tests must cover (outline 6A exit list)

Safe test and doc positives reaching eligible-shadow; all five protected
classes routed manual; mixed, indirect, and unlisted class routed
manual; a disguised workflow or deploy hook routed manual; self-grade
via an alternate seat refused; Five grading Five's build refused;
unsupported or forged grader refused; bare ACCEPT refused; packet-only
refused; incomplete or changed packet held-evidence; missing CI or an
alternate SHA refused; wrong-parent refused; changed modes refused;
side-path or extra tree content refused; duplicate, restart, and
rollback-anchor replays failing off with zero writes. A preview (shadow
evaluation) must provably call no write surface: the module imports no
network, subprocess, or git-write capability, and the tests assert the
trapped-effect counters stay at zero on every path, in the BF-1 shadow
Trap style.

## Anchors

The design's anchors were verified at 2bc5616; this build's pin is
5b9cb46. Re-verify every anchor the module relies on against
inputs/source (the F1 staffing provider sits at conveyor.py:794 in this
tree; check, do not assume) and report the actual line numbers in
RESULTS.md. If an anchor's substance has changed since the design pin,
stop and report BLOCKED with the drift; do not silently adapt the design.

## Suites

Use the shipped runner (inputs/source/conveyor/run_admission_suite.py,
sha256 39f47f2f, unmodified) in identical staging for both trees:
baseline (inputs/source as staged) runs 465 tests OK; candidate (the
same tree plus the two new files) runs 465 + the new BF-6 tests, OK;
failure sets identical (both empty). Report exact counts and the full
test-ID delta (new BF-6 tests only, zero removals).

## Deliverables (in this package dir)

- candidate/ — the full source tree: inputs/source byte-identical plus
  exactly the two new files.
- changes.patch — applies clean to inputs/source and reproduces
  candidate/ exactly.
- RESULTS.md — the step-1 RECEIPT (base pin, rubric = this brief's
  sha256, candidate file hashes) plus the landing packet: changed files
  with sha256, patch-applies-clean proof, focused and full-suite counts
  vs baseline, re-pin implications (expected: none; say so explicitly).
- CHANGED-FILES.md and TEST-EVIDENCE.txt, in the BF-1..BF-4 shapes.

## Hard rules

- Work only inside this package dir. inputs/ is read-only.
- New files only; no modification of any existing file anywhere.
- No live systems: no ThinkCentre, no deploy tooling, no conveyor cycle,
  no git commit/push/branch anywhere, no network calls. Scratch work
  happens in the package dir or a temp dir only.
- The feed stays OFF; auto-land stays disabled; this build switches
  nothing on and wires nothing into the driver.
- No write adapter, no credential handling, no ref-update code of any
  kind — that is BF-6B, separately gated, not this build.
- A builder never grades its own work. This brief authorizes the build
  only.
- Sandbox for this work order: danger-full-access (the launch carries
  it; the scope limits above are the binding constraint, not the OS
  sandbox).

## Follow-on

Independent grade by an uninvolved seat (excluded: the build seat and
the BF-6 design graders, seats 2 and 3), staged under
~/grades/brief-feed-bf6-build/ per follow-on.json. On ACCEPT: Five lands
BF-6A per its packet (new files only onto windmill-conveyor main via the
PC git route only, landed-tree suite check, no ThinkCentre deploy, feed
stays OFF, auto-land stays DISABLED). On NOT ACCEPT: findings sort per
the disposition rules.
