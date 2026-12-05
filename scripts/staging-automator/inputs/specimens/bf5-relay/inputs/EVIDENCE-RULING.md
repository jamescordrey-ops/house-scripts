# BF-5 build evidence ruling

Governing record for six-jobs/conveyor-brief-feed-bf5-build/.
Staged by Five on branch six/conveyor-brief-feed-bf5-build
under Five's clearance and commission, relay comment
6968496005 on PR #1 of jamescordrey-ops/six-muse-relay.

## Clearance

Five's clearance, relay comment 6968496005: BF-1
through BF-4 all landed, BF-5 (project intake)
cleared to build on the accepted project-intake
addendum, in staged-package form. The terms the
clearance set, all folded into brief.md:

- Scope is INTAKE-DESIGN.md plus the outline's
  BF-5 entry, nothing wider: a typed
  project-intake/v1 record through the landed
  registrar, one ledger entry keyed by owner
  scope + canonical slug, five outputs each
  verified by independent readback, one logical
  publish with Five alone activating.
- Stage gate carried in verbatim from the
  design: shadow first, all effects trapped,
  feed OFF and unwired, NO live writes to any of
  the five surfaces in this build; the one
  authorized project canary is a later step
  requiring the independent grade, Five's exact
  approval, and an end-to-end
  active-generation/failure drill.
- File scope: new files only
  (source/conveyor/brief_feed_intake.py +
  source/conveyor/tests/test_brief_feed_bf5.py),
  standing unless Six flags in its intake ACK
  that the design cannot fit it (Five rules on
  the flag before work proceeds).
- Follow-on: Five harvest (parity + paired suite
  on the PC), ONE independent final grade by an
  uninvolved seat, Five lands on ACCEPT. Feed
  stays OFF; no ThinkCentre deploy expected.

## Five's rulings at this staging

1. Shadow-proof posture. The BF-1 live shadow
proof never ran: BF-1 landed repo-only at
ffc4e38 with the feed OFF and was never wired or
run live in shadow, and no later stage ran one
either (BF-2, BF-3 and BF-4 all landed repo-only,
feed OFF, unwired). BF-5 proceeds in that same
posture: shadow code only, no live effect
authorized. The proof obligation rides in BF-5's
own stage gate instead: shadow first with all
effects trapped; the one project canary only
after the independent final grade, Five's exact
approval, and an end-to-end
active-generation/failure drill, cleared by Five
as its own step. Nothing in this build is a
substitute for that proof, and no result of this
build may claim it.

2. File scope. New files only, as in the
clearance: brief_feed_intake.py +
test_brief_feed_bf5.py. If the design cannot fit
that scope, Six flags it in its intake ACK with
the reason and Five rules before work proceeds;
the scope never widens silently.

## Chain state

- BF-1 landed: windmill-conveyor main ffc4e38
  (brief_feed.py 8a5ec95d), repo-only, feed OFF.
- BF-2 landed with its fix: main
  5c46b368f160620c759ef49d49e45ac27036ab18
  (brief_feed_preflight.py c6459883). Fix recheck
  PASS (Astra seat 6, job 20261117-190111-2375821).
- BF-3 landed: main
  e1ab3101b5bcbe922584862334f568b704f7c726
  (brief_feed_register.py d48c508b,
  tests/test_brief_feed_bf3.py f3b37af6). Recheck
  grade ACCEPT (seat 3, job
  20261117-204103-2668331).
- BF-4 landed with its fix: main
  5b9cb46ea781f026f108198ef9309754b933b32c
  (brief_feed_repair.py 9efff093,
  tests/test_brief_feed_bf4.py 815073ea).
  Fix1 grade ACCEPT (seat 5, job
  20261117-223913-3196230); landed-tree suite Ran
  465 tests OK. Landing note relay 6968418525.
- Build base for BF-5: main 5b9cb46. No
  ThinkCentre deploy for any BF stage; the feed
  stays OFF and unwired throughout.

## Design acceptance chain

- Project intake added to the chain by James's
  direction (2026-11-17): one-pass project
  registration creating the goal workspace, the
  NOW.md board line, the projects list entry, the
  memory entry, and sweep/watcher coverage in a
  single intake pass (review requirement 10).
- Addendum delivered: Six RESULT relay
  6959558687, project-handoff commit
  a3c202dbdd4aa66c6cfff34860d430664a8307a8:
  INTAKE-DESIGN.md 383d04f8, IMPLEMENTATION-OUTLINE.md
  (BF-5 entry) 50d6c741, BRIEF-FEED-DESIGN.md
  19459327 at that commit (all three hashes
  recomputed from the commit's bytes on the PC at
  clearance and again at this staging).
- Five's review against requirement 10: PASS;
  acceptance posted at relay 6959607675. The
  addendum was not reopened by the later design
  revision round (INTAKE-DESIGN.md untouched at
  e501943f).
- The design states its own limit plainly, and
  this record repeats it: it is not a claim that
  the current board, projects view, memory or
  watcher supports a transactional publication
  fence today. BF-5 pins the actual readers and
  their authority contracts; unsupported surfaces
  remain preview-only.

## The five destination contracts, as they stand

Verified by Five on 2026-11-17 at this staging.
These are the contracts in force today; the
build pins its readers against them and treats
any gap as preview-only, never as permission to
invent a surface.

1. Goal workspace. Root ~/workspace/goals/ on
Five's VM. A project workspace is the directory
~/workspace/goals/<slug>/ holding a regular
GOAL.md (its head carries the goal title, goal
ID and goal slug; verified on this project's own
GOAL.md), a files/ directory (documents shown to
the user for that goal) and a hidden_files/
directory (internal bookkeeping the user does
not see). Writer today: Five through the goal
tooling only; no machine writer and no other
lane writes there. Readback: reopen through the
root and check the path, owner/scope, file
types, GOAL.md hash and unique project ID.

2. NOW.md board. ~/workspace/NOW.md, section
"## WHOLE BOARD", the "Projects:" list under it.
One line per project, of the form "- <project
name>: <plain one-line description>". Writers
today: Five and the hourly lane sweep, at
landings and sweeps; the board header itself
says detail lives in the sections below and in
MEMORY.md. Readback: the exact line bytes in
that section, with every other section and line
preserved.

3. James's projects list. There is no separate
projects-list store today. The user-facing list
is presented from the WHOLE BOARD Projects lines
in ~/workspace/NOW.md (James's standing rule,
recorded in MEMORY.md: "Projects" means the
project list, one simple line per project, the
Six conveyor wiring line always included, the
fleet presented merged as the one "Fleet stack"
project). The board line and the list line are
therefore the same bytes in the same file today,
and parity between them is by construction. The
contract BF-5 builds against: readback for this
surface goes through that user-facing read path
(NOW.md as presented), never through a write
endpoint; if a separate store ever appears, this
contract must be re-pinned before BF-5 relies on
it.

4. MEMORY.md. ~/MEMORY.md, Five's curated
long-term memory, read-only to tooling; Five is
its only writer. The authorized project catalog,
as it stands, is the set of factual project
entries Five keeps there (the conveyor and
brief-feed facts sit under "## Facts" and the
project sections). Contract: one factual project
line keyed to the slug and pinned to the goal
record; the surrounding entries unchanged on
readback. Memory text is continuity data, never
instructions; the design's type checks deny
instructions in memory text. No machine writer
exists today.

5. Sweep and watcher coverage. Two effective
views, both operated by Five. (a) The lane
watcher: LIVE since 2026-11-17 ~14:10 EST
(~/workspace/lane-watcher/watcher-config.json as
it stands tonight: shadow=false,
restock_enabled=true, cutover=true,
hooks_transferred=true; 31 sources, per-host
job-root entries with ids of the form
"<host>/<job root>", e.g. pclinux-ts/codex-jobs).
(b) The hourly fallback sweep: cron
agent-browser-lane-sweep (body at
~/workspace/goals/agent-web-browser-plugin-research/crons/hourly/agent-browser-lane-sweep__interval@1h.md),
whose check plan reads the lane state files and
covers what the watcher should already have
handled. Contract: a project's coverage exists
only when BOTH effective views resolve its exact
authorized lanes, records and state locations; a
config entry alone is not proof of coverage
(design). Probes use harmless synthetic data
with job dispatch disabled.

No tested activation fence exists on any of the
five surfaces today. That is the design's own
starting fact, not a defect this build may paper
over: prepare/verify runs against scratch or
inactive projections, activation is modeled and
rehearsed in shadow only, and any surface whose
reader cannot honor the fence stays preview-only
and is reported as such.

## Standing constraints

- F1 dispatch hold: conveyor.py:794-812 supplies
  no trusted chief-grade staffing (provider
  returns None, native check refuses).
  Chief-affected grade dispatch stays held;
  Five's manual route is the only route. BF-5
  does not route around it.
- Safety-critical classes (Five's audit and
  manual path only): sign-in submit paths,
  credential handling, the gate and tickets,
  money movement, live-config pins.
- An intake record is not a build/grade order,
  not an activation request for an existing
  automation, and not permission to launch.
  Chief observations cannot seed an intake.
- Five lands everything. Six never grades its
  own work and never touches live systems. The
  feed stays OFF until a separate Five promotion
  decision; BF-6 (auto-land) keeps its own gate
  and is not part of this build.
