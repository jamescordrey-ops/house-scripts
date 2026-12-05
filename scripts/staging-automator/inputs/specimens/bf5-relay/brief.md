# Brief: conveyor-brief-feed-bf5-build

Build BF-5 of the conveyor brief feed: one-pass
project registration (project intake), per the
accepted project-intake addendum design. Six
designed the feed in conveyor-brief-feed-1; Five
reviewed the designs; BF-1 (typed intake, ledger,
zero-effect shadow) is built, graded and landed;
BF-2 (drafting contract, strict pre-registration
preflight, personal-audit routing) is built,
fixed, rechecked PASS and landed; BF-3 (the
registrar) is built, graded, rechecked ACCEPT and
landed; BF-4 (the bounded repair loop) is built,
fixed, graded ACCEPT and landed. Five cleared
this build in relay comment 6968496005, the
per-stage clearance under the brief-feed handover
(relay 6963285675). This packet is Five's staging
of that commission. Six's intake ACK starts the
build.

## Governing documents (DESIGN-GOVERNS)

The accepted project-intake addendum governs this
build: inputs/INTAKE-DESIGN.md (sha256 383d04f8)
for scope and the five destination contracts, and
the BF-5 entry of inputs/IMPLEMENTATION-OUTLINE.md
(sha256 50d6c741) for package shape, tests and the
stage gate. Both are the exact bytes of
project-handoff commit
a3c202dbdd4aa66c6cfff34860d430664a8307a8 (Six
RESULT relay 6959558687, Five acceptance relay
6959607675). inputs/BRIEF-FEED-DESIGN.md (sha256
19459327), same commit, is the chain context; it
does not widen BF-5's scope. inputs/EVIDENCE-RULING.md
carries the governing record: the clearance, the
five destination contracts as they stand today,
Five's two rulings below, and the standing
constraints. Where this brief and the design
differ, the design wins. Where the design speaks
of a destination surface, the evidence file's
as-it-stands record governs what exists today.

## Base and pins

Base: windmill-conveyor main
5b9cb46ea781f026f108198ef9309754b933b32c (BF-4
landed on e1ab3101; landed-tree suite Ran 465
tests, OK). inputs/source/ is that tree's whole
source/ directory, 69 files, byte-identical.
Load-bearing pins at the base: brief_feed.py
8a5ec95d, brief_feed_preflight.py c6459883,
brief_feed_register.py d48c508b,
brief_feed_repair.py 9efff093, conveyor.py
7af64ad8, ops.py 6ea3ff9e, lane_ctl.py 3e8f8363,
register.py 7631a1c5, registration_validator.py
339db9a5, brief_preflight.py f101f17f.

## Five's rulings (part of the build contract)

1. Shadow-proof posture. The BF-1 live shadow
proof never ran: BF-1 landed repo-only at
ffc4e38 with the feed OFF and was never wired or
run live in shadow. BF-5 proceeds in the same
posture as BF-2, BF-3 and BF-4: shadow code only,
feed OFF and unwired, no live effect authorized
by this build. The proof obligation does not
disappear; it rides in BF-5's own stage gate
(build requirement 7): shadow first with all
effects trapped, and the one authorized project
canary only after the independent final grade,
Five's exact approval, and an end-to-end
active-generation/failure drill, as a separate
step Five clears on its own.

2. File scope. New files only: add
source/conveyor/brief_feed_intake.py and
source/conveyor/tests/test_brief_feed_bf5.py. No
edits to any existing file, conveyor.py,
lane_ctl.py, brief_feed.py,
brief_feed_preflight.py, brief_feed_register.py
and brief_feed_repair.py named explicitly. If
the design cannot fit the two-file scope, flag
it in the intake ACK with the reason; Five rules
on the flag before any work proceeds. Never
widen silently.

## Scope

BF-5 only, per INTAKE-DESIGN.md and the outline's
BF-5 entry; nothing wider. Extend the same
registrar with a typed project-intake record and
shared fenced activation for exactly five scoped
artifacts: goal workspace, NOW.md board line,
matching projects-list line, project-memory line,
and watcher plus hourly fallback coverage. No
second intake path and no worker dispatch.

Feed OFF and unwired, in the BF-1/BF-2/BF-3/BF-4
build shape: scratch queues, synthetic fixtures
and inactive projections only. This build
performs NO live writes to any of the five
surfaces. Nothing in this build touches the
ThinkCentre deployment. BF-6 (auto-land) keeps
its own gate and is not part of this build.

## Build requirements

1. Typed project-intake/v1 record (design,
"Same registrar, new type"). Submit through the
landed registrar (brief_feed_register.py d48c508b,
consumed as-is), beside (not as) a finding. The
record carries an immutable owner-scope/producer
receipt and source revision, project ID,
canonical lowercase slug, fixed one-line
description, scoped goal seed, named owned
lanes/records/state sources, and policy/template
revision. Destination roots and writable fields
come from reviewed operator configuration, not
the record. Type checks deny paths outside
registered roots, secrets, instructions in
memory text, newline injection, aliases and
unowned sources. A project record is not an
ordinary build/grade order, an activation
request for an existing automation, or
permission to launch. Chief observations cannot
seed it by themselves.

2. One ledger entry (design, "One ledger
entry"). Keyed by owner scope and canonical
slug, with a unique request ID and pinned
intent. Exact replay resumes or returns the
existing receipt. Same slug with different
intent, or unexpected ownership/surface state,
stops as conflict: no overwrite, no name-based
adoption, no duplicate watchers, no changes to
another project. A distinct request ID cannot
evade the slug reservation.

3. Five outputs, each verified by independent
readback before activation (design table;
contracts as they stand are pinned in
inputs/EVIDENCE-RULING.md):
   (1) Goal workspace: the owned project
   directory at ~/workspace/goals/<slug>/, a
   regular GOAL.md matching the approved seed,
   and directories files/ and hidden_files/.
   Reopen through the approved root; check
   expected path, owner/scope, types, hash and
   unique project ID; refuse a link, a nonempty
   unowned directory or conflicting bytes.
   (2) NOW.md board: exactly one scoped line in
   WHOLE BOARD, canonical slug, title and plain
   one-line description; read back the correct
   section and exact bytes/identity; preserve
   other sections and lines.
   (3) Projects list: the same canonical line,
   byte-for-byte, under the same project ID,
   verified through the user-facing read path,
   not only at the write endpoint; exactly one.
   Derive the line from the shared plan rather
   than retyping it.
   (4) MEMORY.md: one factual project line in
   the authorized project catalog, keyed to the
   slug and pinned goal record; read back that
   one line and verify the surrounding entries
   are unchanged. Continuity data only, never
   instructions.
   (5) Sweep and watcher coverage: stage only
   this project's sources in the existing
   watcher and hourly fallback catalog; verify
   the effective watcher source list AND the
   fallback check plan each resolve the exact
   authorized lanes, records and state
   locations; probe with harmless synthetic
   event/record data, duplicate suppression
   included, with job dispatch disabled. An
   entry in a config file alone is not proof of
   coverage.
   In this build all five are exercised against
   scratch or inactive projections only.

4. One logical publish (design, "One logical
publish, recoverable on failure"). Plan and
reserve: verify authorization and all five
destination contracts read-only; record the
expected write set, revision, target/version
preconditions and replay identity; if any
reader lacks a tested activation fence or any
writer has excessive scope, fail before
applying. Prepare and verify: stage the five
scoped outputs in the registrar's transaction
namespace or approved inactive projections;
read each back and record not-started / staged
/ verified / failed / conflict plus version/hash
and typed reason; the first unverified output
stops the pass; preserve exact already-prepared
outputs as inactive and resume only the gaps on
an exact authorized retry; per-artifact
idempotency keys and compare-and-set; unknown
outcomes are reconciled by readback, never
blindly retried or deleted. Five alone
activates: the approval binds the exact slug,
manifest and all five verification receipts,
operator policy, expected generation and write
scope; a stale approval cannot activate; commit
a single new active generation only after
rechecking all five against the plan. No shared
reliable activation fence means staging only
and report blocked; never simulate a transaction
with five independent edits to active surfaces.
In this build, activation is modeled and
rehearsed in shadow only (requirement 7).

5. After failure (design). Preserve the old
active generation and the pending receipt. If
readback disagrees after a cutover, stop
further effects; Five pauses the new project
via the reviewed profile/generation. No
destructive rollback, automatic backfill or
silent widening; no touching unrelated active
entries. Report recovery or conflict, not
success.

6. Pin the readers (design closing line; outline
BF-5 inputs). The build pins the actual five
destination readers and their authority
contracts, starting from the as-it-stands record
in inputs/EVIDENCE-RULING.md. Unsupported
surfaces remain preview-only. The only
domain-write surface is these five
project-scoped artifacts. No fleet-rule edits,
no deletion, no new launch privileges, no
production activation.

7. Stage gate (design; outline BF-5). Shadow
first with all effects trapped; feed OFF and
unwired. The one authorized project canary is
NOT part of this build: it comes only after the
independent final grade, Five's exact approval,
and an end-to-end active-generation/failure
drill, as its own step. Five can pause to the
reviewed prior generation, with receipts
retained and no deletion, rule changes or
widening.

## Test plan

Run the shipped runner
(inputs/source/conveyor/run_admission_suite.py)
in fresh scratch trees on the supported host:
paired runs, baseline (the 5b9cb46 tree, 465
tests) and candidate (baseline plus the two new
files). Failure and error sets identical; no
removed tests; the test-ID delta is exactly the
new BF-5 tests, all passing. Six's own runs
follow the established pattern (paired runs with
failure-set identity, the delta stated exactly).
Verify the two-file scope, the OFF behavior, and
that every effect on the five real surfaces is
trapped (zero live writes).

Required controls (the outline's BF-5 test list,
all of them):
- Each artifact verified by independent
  readback (all five).
- Injected failure after each artifact (five
  cases): the pass stops, prepared outputs stay
  inactive, the old generation is preserved.
- Missing Five approval; stale Five approval:
  no activation.
- Partial or ambiguous write, then restart:
  reconciled by readback, never blind retry.
- Exact retry: resumes or returns the existing
  receipt; activates exactly once in shadow
  rehearsal.
- Same-slug conflicting request: conflict stop,
  no overwrite, no adoption.
- Malformed path; unowned workspace: refused.
- Board/list byte parity: the NOW.md line and
  the projects-list line are byte-identical
  under the same project ID.
- Independent watcher and fallback verification:
  both effective views resolve the staged
  coverage; synthetic probes with dispatch
  disabled; duplicate suppression.
- Unrelated entries unchanged on every surface.
- A good example activates exactly once (shadow
  rehearsal); a bad or incomplete one never
  appears active and never runs coverage.

## Deliverables

Under six-results/conveyor-brief-feed-bf5-build/:
RESULTS.md carrying the step-1 RECEIPT (base
5b9cb46, this brief as rubric, the pins) and the
landing packet (changed files with sha256,
clean-apply proof of changes.patch against
5b9cb46, focused and full suite counts against
the 465 baseline, re-pin implications);
CHANGED-FILES.md; TEST-EVIDENCE.txt;
changes.patch; source/conveyor/brief_feed_intake.py;
source/conveyor/tests/test_brief_feed_bf5.py.

## Process

Intake ACK first: parity against this packet
(trusted checker over dryrun-pins.sha256 and
TREE-MANIFEST.sha256, exact file inventory), and
the two-file scope flag there if it arises. The
ACK starts the build. Build in Six's own
workspace. RESULT post when done. Six never
grades its own work: Five harvests, stages the
independent grade, and lands on ACCEPT. The feed
stays OFF throughout; no live changes of any
kind.
