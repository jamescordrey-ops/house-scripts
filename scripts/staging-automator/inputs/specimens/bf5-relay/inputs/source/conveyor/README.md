# Package conveyor first build

The queue is on the ThinkCentre at `/srv/archive/windmill-stack/pilot/conveyor/packages/`.
The worker sees it at `/pilot/conveyor/packages/`.
The standing flow is `f/agent_browser_pipeline/conveyor` in `agent-browser-pipeline`.
It runs one serialized drive cycle, sleeps ten seconds, and repeats. No schedule is added.
The loop holds no worker while it sleeps. The house drivers run independently.
Five owns judgments and closure. Successful grades stay `grading` with `awaiting_five: true`.
Successful builds without a grade stay `built` with the same flag.

## Files

- `conveyor.py`: ownership checks, package state, retry routing, state export, pinned SSH transport.
- `lane_ctl.py`: remote preflight, dependency hashes, launch markers, house drivers, composite job probes.
- `deploy_conveyor.py`: script and standing flow deployment through `deploy_windmill.py --conveyor`.
- `api_ctl.py`: host-local start, status, cycle, and cancel commands. Auth stays in memory on the ThinkCentre.
- `stage_files.py`: stage a reviewed UTF-8 file bundle from inside the worker. Existing different files are refused.
- `register.py`: append a package to the queue under the conveyor lock. Existing IDs are refused.
- `ops.py`: record Five's accept, reject, unblock, or cancel decision under that lock.
- `package-template.json`: record template. Replace the placeholder paths, IDs, and hashes, and explicitly set the required top-level `sandbox`.
- `stage_drills.py`, `kill_drill.py`, `interrupt_drill_turns.py`, `guard_drill.py`: disposable acceptance helpers.

The durable source copy is `/srv/archive/windmill-stack/pilot/conveyor/source/`.
It contains `deploy_windmill.py` beside the `conveyor/` source folder.
No house script is changed. Codex seats 1 through 5 are supported on handheld and PC.
The package chooses its pool, model, effort, and driver timeout. Sol medium is the ordinary pick.
After dependency hashes and auth pass, preflight seeds trust for the exact reviewed work folder in Codex configuration. It appends only that project entry. Existing explicit distrust is preserved and blocks the launch for Five.

## First real package, after Five routes this build's independent grade

Do not reuse a drill record. Five supplies the real build brief, grade brief, and complete dependencies.
Do not launch homekey or framework through this build.

1. Choose a new package ID and a new handheld work folder. Copy `package-template.json` to `first-package.json` on the PC. Set `driver` to `windmill`, `machine` to `handheld`, the seat pool, model, effort, and timeout. Explicitly set the required top-level `sandbox` to the reviewed mode; the template supplies `workspace-write` as its example. Keep `grade_follows` true if a grade is required. Set both work orders' briefs, exact SHA-256 hashes, dependency manifests, and result paths. Paths are absolute for work folders and briefs. Dependency destinations are relative to the work folder. Every hash is the SHA-256 of the exact file bytes. The template placeholders are deliberately invalid.
2. Put both briefs and all named dependencies in the named work folders. Use a bundle with shape `{"package": <the complete record>, "files": {"/absolute/handheld/work/file": "exact UTF-8 contents"}}`. Save it on the PC as `first-package.bundle.json`. The staging helper will write only inside the record's named work folders. It refuses existing different files. For binary or large files, stage them through the existing authorized route and retain the same manifest checks.
3. Copy the two reviewed JSON files to the ThinkCentre. The following commands run from the PC. They do not launch work yet.

```sh
scp first-package.json first-package.bundle.json server@192.168.1.10:/tmp/
ssh server@192.168.1.10 'docker cp /tmp/first-package.bundle.json windmill-stack-windmill_worker-1:/tmp/first-package.bundle.json'
ssh server@192.168.1.10 'docker exec windmill-stack-windmill_worker-1 python3 /pilot/conveyor/source/conveyor/stage_files.py /tmp/first-package.bundle.json'
```

4. Check the returned paths, sizes, and hashes. Review the actual record. Its named brief and every dependency will be checked again immediately before launch. A `source_path` on a dependency requests a hash-checked copy into its `path` destination before checking. Build artifacts are added automatically to the grade manifest. If the grade uses another work folder, the flow copies them there and verifies their hashes.
5. Register the package. This is the handoff to the already running flow and can launch it on the next cycle.

```sh
ssh server@192.168.1.10 'python3 /srv/archive/windmill-stack/pilot/conveyor/source/conveyor/register.py /tmp/first-package.json'
ssh server@192.168.1.10 'python3 /srv/archive/windmill-stack/pilot/conveyor/source/conveyor/api_ctl.py start'
ssh server@192.168.1.10 'python3 /srv/archive/windmill-stack/pilot/conveyor/source/conveyor/api_ctl.py status'
```

`start` returns the existing flow ID when it is already running. No second loop is started.
If Windmill itself was stopped, run `start` after it recovers. The next cycle reconciles the saved jobs.
To stop dispatch, use the helper's `cancel` command. Existing lane jobs keep running.

## State and evidence

`packages/<package_id>.json` is the authoritative package snapshot. Its work orders contain attempts, work order ID, lane key, job ID, launch intent, result metadata, and probes. Its `events` array records every transition atomically with the snapshot. `events.jsonl` is the append-only stream. A crash after a snapshot but before the append can leave that stream short by one event; the snapshot retains it.

`state-latest.json` and `/shadow/conveyor-latest.json` contain `probed_at`, `probe`, and `lanes`, matching the shadow envelope. Each lane has machine, lane, seat, job ID, state, and evidence. They also include the package map. Only the newest job for a seat occupies its lane entry. `history.jsonl` uses `ts` and a lane map with `job` and `state`. After each append, a size above `HISTORY_MAX_BYTES` (10 MB, 10,000,000 bytes) triggers an in-place trim keeping the newest half of the lines in order. Lines inside the retained window are never lost or altered. A trim failure (`OSError`) never breaks a cycle; a later cycle retries the size check.

The existing `/shadow/state-latest.json` remains the full live probe. Its existing reconcile script attaches a compact `conveyor` package map and matching-job ownership evidence. The existing two-minute schedule is unchanged. The pilot's `pilot-latest.json` is untouched.

A `sweep` or `five` record is never driven or rewritten. Operator tools that change records must take the same `drive.lock`. Registration already does so. An in-flight launch persists its intent before SSH. The handheld persists its attempt marker before systemd-run. A retry after an unknown response recovers the same intent and marker.

The dead-launch clock is 600 seconds without a status file, any result, or changing transcript or matching-work-folder rollout. Static transcript rewrites do not reset it. A dead job retries once on another seat. The second dead launch parks it for Five with evidence. A results file, including a partial deliverable or a previous attempt's result, forbids a retry. Failed or ambiguous probes open a 600-second suspect window without adding events. A live unit (active, activating, or deactivating) or tmux session clears suspicion. A changed transcript/rollout signature, or a deliverable, staged result, or result.txt appearing or changing, also clears it. A confirming probe may park for Five only after the full window with no progress, no live job, and no deliverable, staged result, or result.txt present. A live job is never parked by this suspect rule. Ordinary terminal failure is not a work retry. The existing unresolved-evidence timeout still applies. The grade excludes every builder attempt's seat.

This cut does not add doorbells, bridge writes, other lane families, model escalation, schedule changes, or Five decisions. It uses the existing queue and a short running loop for the scope in this brief.

## Operator decisions and settled states

Run from the source folder on the ThinkCentre:

```sh
python3 ops.py accept PACKAGE_ID --reason "Five reviewed the grade"
python3 ops.py reject PACKAGE_ID --reason "Five requires a new package"
python3 ops.py unblock PACKAGE_ID --reason "Five cleared the blocking cause"
python3 ops.py cancel PACKAGE_ID --reason "Five withdrew this package"
```

Every verb requires a non-blank reason and holds `drive.lock` for the whole
read, check, and write. It records exactly one `operator-<verb>` event with the
reason and actor `five`. Refusals leave the package file byte-unchanged.
`CONVEYOR_ROOT` overrides the host root for scratch tests; when unset, the root
is `/srv/archive/windmill-stack/pilot/conveyor`.

- `accept` and `reject` require `awaiting_five` true and state `built` or
  `grading`. They clear `awaiting_five` and set `accepted` or `rejected`.
  A running grade has no `awaiting_five` flag and cannot be accepted or rejected.
- `unblock` requires `blocked`. It restores the blocking event's `previous_state`
  if it is `queued`, `briefed`, `building`, `built`, or `grading`; otherwise it
  uses `queued`. It removes `needs_five`, `blocked_reason`, and `blocked_owner`
  from the record and preserves them in event evidence. Blocked work orders
  with a job return to `running`; those without a job lose the state marker.
  The next cycle validates again and probes existing jobs under the same rules.
  An unchanged blocking cause can block again.
- `cancel` requires an unsettled record and no work order with both a job and
  state `running`, judged from the snapshot only. It sets `cancelled` and clears
  `awaiting_five` and `needs_five`. It never probes a lane or signals a job.
  A previously launched job runs to its own end; a settled record ignores its
  results.

`accepted`, `rejected`, and `cancelled` are terminal. Every verb refuses them,
and `drive()` returns before validation or any record mutation. Accept, reject,
and cancel store `settled` with `verb`, `reason`, epoch `at`, and `by: "five"`.
A rejected package cannot be revived. Any redo needs a new registered ID.
Verbs record decisions without reading artifacts or re-running validation.

## Repeated events

Only consecutive events with the same name, resulting state, and dedupe key
fold into the last snapshot entry:

- `package-registered`: the resulting state (`queued` in normal driving).
- `launch-intent`: stage from evidence, and seat plus attempt_id from its
  launch configuration.
- `transport-unknown`: the reason string.

A fresh event has `repeat_count: 1`. A fold updates `ts` and `last_repeat_at`,
increments `repeat_count`, and atomically writes the snapshot. It leaves
`state_changed_at` and `event_id` unchanged and appends no `events.jsonl` line.
Missing repeat counts in old records mean 1. Earlier history entries remain
unchanged. Other names, changed states, and changed keys always append, with
increasing event ID suffixes. The snapshot is authoritative for repeat counts;
the stream retains the original emission. Alternating keys or names still
append; this rule does not prune existing history or cap all event growth.

## PC and sandbox support (2026-11-14)

`machine` accepts `handheld` or `pc`; `seat_pool` selects seats 1–5 on that machine. Reservation keys include the machine. Grade seats exclude every builder attempt on the package's machine. The record format and Five handoff are shared.

New registrations require an explicit top-level `sandbox`: `read-only`, `workspace-write`, or `danger-full-access`. The drivers pass the selected mode unchanged as `--sandbox MODE` for build and grade. Previously stored records that omit it continue to use the driver default (no flag is passed; the PC default is `workspace-write`). Launch intent and attempt records retain the requested sandbox (null means driver default), and new attempts retain the exact driver argv. Work-order sandbox overrides are not supported.

PC transport uses `/windmill-keys/windmill-pc` to `bazzite@192.168.1.10`, with a pinned ED25519 host key. The PC authorizes that dedicated public key only from `192.168.1.10`, with `restrict` and forced `/usr/bin/python3 -`. No new listener is opened. Staging chooses the same machine route as launch/probe. The key grants Python execution as bazzite for conveyor use; it is not an OS sandbox. Its private half remains only in the ThinkCentre's protected keys directory, already mounted read-only by the worker. No change to the handheld route or house drivers is needed.

The ThinkCentre keys directory remains server-owned, mode 0711 (traversal only for other users), and the PC private key is root-owned mode 0600. This lets the actual Windmill job user namespace read its dedicated key. Direct docker-exec testing alone does not establish job-sandbox access; `verify_routes.py` checks both routes from a real Windmill job. The handheld key and host pin remain unchanged.

## Core launch controls

`ROUTE_ENABLED = {'handheld': True, 'pc': True}` ships with both routes enabled.
Five sets a machine's flag to `False` to stop driving its records. Both `cycle()`
and direct `drive()` calls read the flag each time. Disabled records wait without
probes, launches, state changes, or events. Five disables the live PC route when
the PC closes and records that deliberate difference from the graded source.

The per-machine `BREAKER` opens after two consecutive transport failures, with a
120-second cooldown. Records on that machine then wait unchanged while other
machines keep driving under the same global lock. After cooldown, one record is
driven as the half-open probe for that cycle. Transport failure opens a fresh
cooldown; completion without transport failure closes the breaker, and remaining
records resume next cycle. A successful transport call resets consecutive
failures. SSH status 255 and subprocess timeouts raise `TransportError`;
other nonzero exits remain lane failures and do not feed the breaker.
SSH keeps `ConnectTimeout=8`, adds `ServerAliveInterval=5` and
`ServerAliveCountMax=3`, and has a 45-second subprocess cap.
Host-unreachable consumes no attempt or dead attempt, even during launch or a
long probe outage. A durable launch intent survives with the same attempt ID for
reconciliation. Existing transport-unknown event bookkeeping still applies.

A finished build is checked for a first line that, after surrounding whitespace
is stripped, starts with `BLOCKED`. The probe's stage result is checked first,
then the job's `result.txt`, then declared deliverables in `result_paths` order
(the stage result deliverable is first in that list). The first match parks the
package blocked with that full stripped line as the reason, before grade binding
or launch. Absent and empty carriers do not match. This also applies to builds
without a following grade. Grade results keep their existing Five handoff.

Only registration mints `work_order_pin`, a SHA-256 over canonical sorted,
compact JSON. It covers driver, machine, sandbox, package model, effort, timeout,
grade flag, seat pool, work directory, and every stage's brief path and hash,
optional model override, result paths, registered dependency count and ordered
path/hash pairs. Runtime events, attempts, states, and timestamps remain free to
change. Grade binding still appends build artifact pairs to `dependencies`; an
unchanged copy of each pair also enters `bound_dependencies` as a receipt.
Verification checks the registered prefix and accounts for every suffix pair
against that receipt, including `source_path` and duplicate counts.
A mismatch parks before transport. Legacy records without a pin are exempt;
driving never mints one. A record Five legitimately hand-edits no longer matches
its pin and parks. Five must deliberately re-register it (registration still
refuses existing IDs) or clear its pin by hand. The conveyor does neither.

`cycle()` sets umask `007`, retaining group access and removing world bits from
new files and directories. Every process touching the pilot tree must share the
group. Otherwise the conveyor and Five's tooling can be locked out of each
other's files on the pilot mount with permission errors. Five confirms the shared
group before restarting the flow at deploy time. This change sets no group and
changes no existing modes; `deploy_conveyor.py` remains unchanged.

## C4 lane families and observed external jobs

New records use `driver: conveyor` (the effective default) or `driver: external`.
`family` defaults to `codex`. The legacy `windmill` driver remains a launch alias;
legacy `sweep` and `five` drivers remain observe-only records the conveyor does
not change. No old snapshots or pins need migration.

Models are checked at registration and before driving. `codex` accepts
`gpt-6.1-sol`, `gpt-6-astra`, `gpt-6.1-terra`; `claude` accepts `opus`, `sonnet`,
`fable`; `hermes`, `dsh`, and `five` require a non-empty assigned model string.
Only Codex lanes may use the launch driver. A stage may override `family` and
`model`, so an external build can receive an external grade by another family.
The package machine remains `handheld` or `pc`, using existing pinned routes.
Adding another machine/transport is outside C4.

External work orders retain the usual brief hash, dependencies and result paths.
Each also declares an absolute `job_root` and a positive Unix `job_started_at`:

```json
{
  "brief_path": "/fixture/work/build.md",
  "brief_sha256": "<measured SHA-256>",
  "dependencies": [],
  "result_paths": ["RESULTS.md", "artifact"],
  "job_root": "/fixture/external-job",
  "job_started_at": 1794672000
}
```

These are schema examples, not registerable fixtures. Five supplies measured
hashes and the actual external driver's start time. `job_root` holds the driver's
`result.txt`, optional `status.txt` and optional `transcript.txt`. Deliverables
remain relative to the work order's `work_dir` (or package `work_dir`).
The root and work folder may be the same. No environment, credential, key or
password fields are part of this interface. External drivers read their own
configuration; the conveyor never starts them or runs their auth tools.

The observer checks pinned input bytes on every probe. It blocks missing roots,
roots with no activity since `job_started_at`, and observed files older than
that start time. A `BLOCKED` first line in the driver result or a declared result
parks immediately. A `DONE` first line, all declared non-empty deliverables, a
driver `result.txt`, and 45 seconds without file changes complete the stage.
No DONE result by timeout plus the existing 600-second grace parks as stale.
Unknown process liveness is reported as unknown. No launch receipt or attempt is
invented. An unavailable transport retains the record for the existing breaker
and transport recovery rules. The external lane's existing driver owns claiming,
execution and replay; the C5 claim shim is outside this package.

Registration creates the C3 default grade folder unless an isolated
`grade_folder` is explicitly named. Explicit grade work directories and grade
folders overlapping the build are refused, including local symlink aliases.
The machine-side C3 preparation checks separation again. Grade brief/dependency
paths identify source inputs; the actual grade runs in `grade_folder`.
External grades use that prepared folder for deliverables and their own named
`job_root` for the completion signal. They get the same manifest copy and
post-grade rehash as launched grades. Write a DONE result only once the grade
is complete. A root must exist when observation reaches its stage; Five may
unblock once a missing dependency is ready. There is no automatic external retry.

A grade-only record uses this build work order instead of a build brief:

```json
{"manifest_path": "/fixture/work/build-manifest.json", "manifest_sha256": "<measured SHA-256>"}
```

The staged UTF-8 JSON file is a non-empty object mapping relative deliverable
paths to lowercase SHA-256 strings. Paths cannot escape the build work folder.
Registration verifies the manifest's file hash and every deliverable on the
record's machine before storing a built record. It pins the manifest reference,
binds the hashes into grade dependencies, and retains verification evidence.
A following grade is required. Either a conveyor Codex grade or an external
grade can then run. Grade preparation and completion recheck the artifact bytes.
An optional build `work_dir` selects a different artifact root.

`built_by_five` is an optional boolean, covered by the record pin.
`python3 ops.py status PACKAGE_ID` prints JSON including the mark, family,
driver, state and `awaiting_five`. Decision verbs still require `--reason`.
C4 safety-path grades and grades of `built_by_five` packages must use a different
lane family; old C3 records keep their existing model-family rule. The counting
script and independent grade routing belong to Five.

Only non-terminal records reserve launch seats. `accepted`, `rejected`,
`cancelled` and `blocked` records release running jobs and unresolved intents
from the reserved set on the next cycle. Active records keep their reservations;
external observations do not consume Codex launch seats.

## C6 ended jobs with incomplete results

For launched Codex jobs with any result ever observed, a confirming probe
finishes the work order once the job is not live, its transcript/rollout
signature has been quiet for at least 45 seconds, and time is strictly past
launch plus the stage timeout (falling back to the package timeout). This
also resolves suspect orders. A BLOCKED first line parks the record using
the existing carrier precedence; this covers partial build and reconciled
grade results. Ordinary complete grades retain their existing Five handoff.

Incomplete ordinary results take the normal finish path. Missing build
hashes are carried as empty strings, so existing grade preparation or
dependency validation refuses the gap. Builds without a following grade
and grades await Five with the observed artifact evidence, including missing
files. Finished does not mean accepted. Seen results never permit another
build attempt, even if the files later disappear.

Results-bearing jobs remain running while live or while the activity
signature is still growing, including beyond the old timeout grace. No-result
dead launches, no-result suspect handling, and external-driver observations
retain their prior rules. No record or pin migration is needed.

## Chief stream observation and offer rollout

Both existing flags are off in the shipped source: CHIEF_STREAM_INGEST_ENABLED
is False; CHIEF_OFFER_MODE is disabled. CHIEF_ROLLOUT_PROFILE defaults to None.
No live switch, credential, protected receipt, watcher, or schedule is provisioned
by this checkout. Five owns separately reviewed promotion and rollback commits.

A reviewed profile has explicit ingest and offer modes (disabled, shadow,
enabled), bounded machine/chief pairs from HOMES, a receipt manifest SHA-256
pin (policy), and optionally a positive policy generation (default 1). An
invalid profile fails off. Empty scope authorizes nothing. Live apply additionally
requires the original ingest switch or the matching offer mode respectively.
Ingest preview is in-memory, bounded, emits only a separate cycle result preview,
and never creates a record, writes a watermark, or attempts a ring. True offer
shadow has no durable fallback or assignment side effects. Seven on handheld
alone needs that exact home in the approved list. All eight homes can be selected
for observation; only Seven and Eight can be selected for offers; both scope and
A4 still apply. Disabled applies to new work, not implicitly canceling already
assigned work.

Five must independently verify the ThinkCentre writer census and effective
mount/owner/modes, the exact Bazzite source contract, clock/allowance lag and
live watcher/log rotation behavior before any promotion. Do not set up access by
loosening a permission guard. The operator storage (default
/pilot/chief-ingest-operator) is independent of the queue, with non-writable
parents for unauthorized parties and owner-only control of receipts, journals,
and anchors. The profile's policy hash pins exact bytes of receipts.json (schema
1 with a receipts list). Each receipt binds a home and stream/package, source
marks, canonical observation digest, exact operative report projection when
applicable, sequence/predecessor digest and bounded approval interval. A file
or caller claiming an identity is not an approved receipt. Initially provision
only the explicitly verified virgin home anchor: anchor-MACHINE-CHIEF.json with
generation 0 and digest null, never over an established or restored home. Do
not share operator storage with chief/worker write access. Verify the conveyor
and authorized operator settle process already use the correct authorized
identity before live apply. If they cannot, stop for Five's separately scoped
decision rather than changing permissions as part of rollout.

Protected source pages are digest-bound, retained only in memory, completed
before validation, and never act as partial evidence. A source change restarts
assembly without moving its checkpoint; an over-hard-limit home holds instead
of accepting an incomplete observation. Each pass has a four-second controller
window, source steps/bytes/time bounds, at most 24 new events and four append
attempts; local filesystem stalls are not a hard real-time guarantee. Ingest
runs after dispatch under the existing cycle lock. Indeterminate log rotation
holds the original notification; when identity/hash is qualified, retry the same
line under the original log identity. No new watcher protocol is assumed.
Unknown/no-identity rings and unresolved operator-close authorization remain
held for manual verification, not re-identified or forced through automatically.

Commit/recovery uses a separate protected prepared journal and per-home
checkpoint cross-checked against the independent anchor. Bounded event evidence
and intended ring ID are in the same atomic package snapshot. Do not delete
checkpoint or pending/acked state when disabling. Missing-after-init, stale,
rollback and policy mismatch hold that home; retain the last trusted snapshot
and protect quarantined data. A pre-existing legacy chief-ingest.json requires
explicit operator reconciliation before apply, not implicit import/reset.
Never restore the whole set from one shared snapshot and assume it unchanged:
the anchor is a distinct trust/restore domain. At repeatable storage or history
caps, involve Five rather than resetting accepted receipts or ring identities.

Chief stream records remain observe-only and never have orders, a work-order pin,
manifest, or seats. Five verifies any artifact, lands changes and routes
independent chief-affected grading manually. Five or Five's authorized operator
uses the existing operator settlement path, including explicitly scoped
no-manifest review where applicable. New stage/scope changes need a reviewed
source commit, pinned runner and existing black-box deploy route followed
by verify_deployment.py plus scope-specific live evidence. Build qualification
uses python3 run_admission_suite.py, not un-wired unittest discovery. Nothing in
this build turns on either feature.
