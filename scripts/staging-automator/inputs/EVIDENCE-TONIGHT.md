# Evidence: why this project exists (2026-11-17 evening)

Every package staged tonight was assembled by hand: a worker copied
trees, wrote manifests, computed hash pins, ran a fresh-clone parity
check, and (for Six) posted a staging offer. The conveyor staging
lessons in AGENTS.md/MEMORY.md are the accumulated scar tissue of that
hand assembly. Tonight's staging-caused failures, all verified
firsthand by Five:

1. Seven-feed grade (seat 2, job 20261117-223556-3180198): the build
   brief's file counts named the wrong tree (105 vs 64 files), which
   blocked the build until the brief was corrected.
2. Seven-feed build: a brief pinned bytes that only get created later
   in its own landing order (manifest circularity). The rule that came
   out of it: construct and pin such files inside the build, with the
   later operator step required to reproduce them byte-identically.
3. Auto-grade recheck 1 (58 seconds, zero candidate tests run): the
   grade brief demanded a manifest entry for every file in the grade
   dir, but the launch driver writes its own .codex-rc-<job>/brief.txt
   copy into the dir after the manifest is written, so the rule could
   never pass. Standing rule now: grade manifests exclude the driver's
   .codex-rc-*/ folder; its brief.txt is cmp-verified against the
   pinned brief instead.
4. Six demanded a staged package before it could ACK, three separate
   times (BF-4 build, BF-4 fix1, BF-5): the relay staging ritual
   (branch, six-jobs/<pkg>/ folder, dryrun-pins.sha256 under the
   32-path cap, TREE-MANIFEST.sha256, parity clone, offer post) is
   exact but entirely manual.
5. Auto-grade dispatch grade (seat 5, job 20261117-220519-3026641):
   the grade staging's GRADE-INPUTS.sha256 omitted grade-brief.md
   (16 entries over 17 staged inputs). Five's own staging defect,
   caught by the grader.

James approved automating staging in chat on 2026-11-17 (~22:58 EST):
"we gotta automate that lol any free seats that can do it as an entire
project?" and, asked whether the judgment stays with Five: "All of the
judgment stays right?" — yes. The tool does assembly and checking
only. It never writes or edits a brief, never posts an offer, never
registers a conveyor record, and refuses on anything ambiguous instead
of deciding.
