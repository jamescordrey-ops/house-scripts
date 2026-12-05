# Machine coordinators (sub-chiefs): design

Approved by James 2026-11-15. Two GPT sub-chiefs, one on the PC and
one on the handheld, sit between Five and the worker seats.

## Shape

- Five plans and writes a CHIEF brief per stream: overview, plan,
  what done looks like, the chief's lane allowance and point
  sub-budget. Five's briefs to chiefs are deliberately lighter than
  worker briefs; turning them into detailed worker briefs is the
  chief's job.
- The chief (a Sol seat by default, Astra when Five names it) writes
  worker briefs, launches them ONLY through chief-launch.sh, reads
  results, and reports to Five in the charter's format.
- Workers are Luna-class bees by default (Sol when the chief's brief
  from Five allows it for a named harder package). One package per
  worker.
- A chief never grades its own tree. Grades go back to Five, who
  routes them (Opus first while Claude usage lasts).
- Five still monitors pool usage, owns grades of record and the
  safety paths, and reports to James.

## Drain protection (mechanical, not chief judgment)

1. The global daily point cap (10/day to the 2026-11-20 reset,
   20/day after) is a hard stop in the wrapper for every launch.
2. Five writes each chief an allowance file daily: seats owned, max
   concurrent lanes, point sub-budget. A stale (not today's)
   allowance refuses every launch.
3. The wrapper reads used_percent from the newest Codex session
   rollout before every launch, attributes pool movement to the
   chief conservatively (any rise while its jobs ran counts against
   it), and refuses past the sub-budget or the concurrency cap.
4. Chiefs launch only through the wrapper. The raw driver script is
   Five's and the sweep's path, not a chief's.

## How a chief is launched (grade F1, 2026-11-15)

Five launches each chief as a Codex seat through codex-rc-job.sh
with `--sandbox danger-full-access` and the stream dir as the work
dir. The default workspace-write sandbox cannot write ~/chief or
reach the systemd user bus, so a chief in that mode cannot use the
wrapper; the wrapper's refusal in that state was also misleading
(it reported a cap refusal), which the fix round's state checks
now prevent.

## Seat ownership (while a chief stream is active)

- Handheld chief: handheld seats 2-5. Handheld seat 1 stays Five's
   (grades and Five-launched work).
- PC chief: PC seats 2-5. PC seat 1 stays Five's.
- Desktop-touching work still takes the named desktop turn; a chief
   never runs two desktop jobs at once on its machine.

## Files

- CHIEF.md: the charter. Lives at ~/chief/CHIEF.md on each machine;
  every chief brief points the chief at it.
- chief-launch.sh: the launcher wrapper. Lives in
  ~/house-scripts/scripts/ on each machine. Accepts --sandbox MODE
  (passed through to the driver) and fails over to the next free seat
  when a driver launch fails, logging every attempt; launches.jsonl
  records the seat that actually launched and the sandbox used.
  A launch counts only when the driver itself started: the wrapper
  polls the driver's job folder in that seat's job root, treats a
  status.txt appearing within the startup window as a refusal (busy
  seat lock, no auth) and fails over, and logs every attempt,
  successes included, to stderr (grade F1/F2, corrected 2026-11-15;
  harness: run-harness-f1.sh).
- chief-launcher.sh: the wake-router's shim (deployed at
  ~/wake-router/chief-launcher.sh on the handheld). Appends
  --sandbox danger-full-access for chief-continue launches only.
- chief-brief-template.md: Five's brief shape to a chief.
- allowance.example.json: the allowance Five writes daily per chief
  (as ~/chief/allowance-<chief>.json).

## Windmill phasing

Chiefs write the same job folders, status files, and doorbell rings
everything else uses, so the sweep and the conveyor see chief work
with no new protocol. Chiefs become conveyor clients only after the
conveyor cutover (20 clean + family coverage + 7 audit days); the
wrapper is replaced by conveyor registration then, and the chief
keeps the briefing and judgment role. No bespoke chief-to-Windmill
protocol gets built before cutover.

## Known approximation

Per-chief point attribution is conservative, not exact: the pool is
shared, so a rise caused by another lane while a chief's job ran is
charged to the chief anyway. The error direction is safe (a chief
may be refused early; it can never overspend its sub-budget through
attribution drift). Caps are checked at launch time only, so one
launch wave can overshoot a cap by up to max_concurrent jobs' worth
of spend; the caps bind the next launch, not the wave in flight.
Five's own pool reads remain the global truth.
