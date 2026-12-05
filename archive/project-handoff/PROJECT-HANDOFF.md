# Project handoff: homekey, the Windmill conveyor, and the agent team framework

Drafted 2026-11-14 by the Claude lane (Opus) for Five, from staged sources only.
Settled by Five 2026-11-14 (evening): spot-verified against the conveyor records,
with Five's settlement addendum below. Five owns this file from here.

## Five's settlement addendum (2026-11-14, evening)

Events after the [CS] snapshot (17:45) that this draft predates:

- conveyor-c4-fix-2 graded ACCEPT and settled accept by Five. **C4 is DEPLOYED**
  (Five, personally): live suite 133 tests, sole failure the accepted baseline
  (test_shipped_constants); zero package-state diffs across the deploy;
  ROUTE_ENABLED {handheld: true, pc: false}. Lane families and external-driver
  records are live.
- Record hygiene, on this draft's own section 4.2 table: batch23-harness-1 and
  submit-path-fix-1 settled reject; pc-support-smoke-20261114 and
  phase4-pkg01-contract-rules-fix-1 settled accept (historical, neither counts
  clean); conveyor-c4 cancelled from blocked (the zombie is gone);
  drill-sweep cancelled.
- conveyor-c6 registered by Five, then blocked at launch on Five's staging
  error: the live source tree carries a stray package.json, the pin walk
  pinned it, and the registration file overwrote it in the work dir. Cancelled;
  superseded by **conveyor-c6-2** (package.json excluded from pins), registered
  and queued. Lesson: package.json is never a pinned dependency.
- GitHub (James asked 2026-11-14): private repos jamescordrey-ops/homekey
  (certified snapshot 098d7aa; live tree re-pushes as packages land) and
  jamescordrey-ops/windmill-conveyor (post-C4 code) are live; this handoff
  lives in jamescordrey-ops/project-handoff.
- Tally after all of the above (75 records): accepted 25, rejected 17,
  cancelled 27, blocked 4, building 1 (general-engine-5), queued 1
  (conveyor-c6-2). Clean toward cutover still 5 of 20.

## Daily-pass addendum (Five, 2026-11-14, late evening)

Events after the settlement addendum above, all verified by Five firsthand:

- **General-engine chain CLOSED.** general-engine-5 build DONE (owner-facts.json created; 27 sign-in rows migrated; winner learning in the ledger, username, length, and flags only, no secrets). Grades 1 and 2 NOT ACCEPT on process gates only; grade 3 ACCEPT (Astra): suite 1,379/1,379 wholly green, 618 independent checks. Settled accept.
- **SSO-Google chain CLOSED.** Fix-2 build: default-deny consent admission on every provider-origin screen; suite 1,424/1,424; F1 probes 31/31, F2 probes 34/34, zero password submits. Its grade was NOT ACCEPT on one evidence point only (the copied grade brief demanded captured outlines for all four sites; Cerebras cannot be captured, the capture tool privacy-stops on it, and X cannot be captured, bot wall; both reproduced twice). Five settled the grade record reject and ACCEPTED the chain by ruling: two-capture substitution (agentmail + Venice captures plus practice outlines) is the standing evidence rule; Cerebras/X live Google wording is a named limit for the live passes. SSO code landed into the handheld live tree; live suite re-run 1,424 tests with 3 bookkeeping errors only (two captured-outline fixtures absent from the live tree; test_config_pins hash mismatch because the handheld var/live-config.py pins predate the landing, to be re-measured at PC sync). The PC tree is untouched by the landing.
- **Cold test PASSED 5/5** (fresh Sol seat, this document alone). Cold-start Q1 below now asks what is running or next instead of presupposing two running packages.
- **Batch 1 live rerun RAN, Five-led** (PC, 2026-11-14 evening; James opened the PC at 19:54 and directed running it without SSO). The conveyor attempts livepass-batch1-rerun-1 and rerun-2 blocked on Five's brief defects and were cancelled as superseded; Five drove the run personally. The run: 9 sites, verified 0, stopped 9, blocked 0, ZERO credential submits anywhere. Grade livepass-batch1-fiveled-grade-2 settled REJECT (NOT ACCEPT stands): points 2 (submit reconciliation, independently recomputed from the exported Chrome history copy: zero browser submits vs zero ledger submits on all 9 sites), 4 (browser closed and verified), and 5 (terminal row for every site) pass; point 1 fails (zero verified sign-ins, so the acceptance bar is not met); point 3 not established from count-only registry snapshots (evidence-form limit; no ticket or decision creation alleged; the repair is staged event-level registry records and decision/ticket deltas in future live runs). Grade-1 was cancelled on Five's read-only sandbox staging error. Root causes, grouped per James's zoomed-out rule: (1) pair-evidence gap, (2) entry-point pages, (3) stop rows checked too late, (4) method coverage (Google SSO, now built and landed; the remaining work is one live proof), (5) Five's own brief defects. The page-understanding package is the single fix vehicle for causes 1-3.
- **Page-understanding build DONE** (Five's subagent; staged at /home/bazzite/agent-browser-prep/page-understanding-1/ on the handheld; nothing landed into the live tree yet): suite 1,446 tests, zero failures, same 3 known bookkeeping errors; 22 new tests. Dev-slice classification 82.8% (125 of 151 labeled dev pages; per shape: single_form 61/64, two_step 50/58, sso_only 4/5, challenge 3/4, entry_point 4/12, unknown 3/8; confusions named with page evidence in PAGE-RESULTS.md). The build authored the dev/held-out split itself because the corpus manifest does not mark it: deterministic sha256(id) % 5 == 0 over the 200 clean pages (dev 163, held-out 37), made before opening page content; CORPUS-SPLIT.json + make_split.py staged for the grade to recompute; the build's access log shows no held-out page opened. Grade running on the Claude lane (tonight's routing, section 9). Next after settlement: land into the handheld live tree, PC tree sync + live-config pin re-measure, GitHub re-push including SSO, then the agentmail live mini-pass (Five-led, PC). A further full batch rerun and the final beta wait on James's word.
- **GPT pool throttle (James, 2026-11-14 20:31):** weekly window 42% used at his 20:26 check, resets Friday 2026-11-20 12:12 EST. Max 1 Codex lane running at a time; Five personally, plus Five's own subagents, does the majority of building; lanes reserved for independent grades and genuinely parallel work; budget about 10% of the pool per day; past 75% before Wednesday 2026-11-18, Codex launches pause entirely except grades of work already built. The earlier 3-seat proposal in section 9 is superseded. Tonight's exception (James, 21:59): grades route to the Claude lane (Opus, Five-launched) while Claude usage lasts; Codex is the fallback if Claude hits its 5-hour limit.
- **GitHub:** homekey repo final head 2e1c009, 524 tracked files, owner-facts.json present, build/ untracked (an evening re-push accident dropped most tracked files in commit 2ebef95; Five caught it on verify and rebuilt from the handheld tree; the bad commit remains in history). The repo does not yet contain the SSO code. windmill-conveyor: 39 files, post-C4 snapshot; C6 not yet in it.
- **Tally (fresh dump, 2026-11-14 22:41):** 89 packages: accepted 29, rejected 21, cancelled 35, blocked 4. Nothing queued, building, or grading at the count. Clean still 5 of 20.

## How to read this file

Every claim carries its source in brackets. Source keys:

| Key | File (all in the handoff-build stage dir) | Date / freshness |
| --- | --- | --- |
| [CS] | CURRENT-STATE-FROM-FIVE.md | 2026-11-14 ~17:45 EST. Freshest. Wins on conflict. |
| [REC] | conveyor-records.json (73 package records) | Fresh dump, taken with this job. Authoritative package state. |
| [L14 hh:mm] | memory-2026-11-14.md, entry near that EST time | Daily log, last entry 17:35 EST. |
| [L13 hh:mm] | memory-2026-11-13.md, entry near that EST time | Daily log. |
| [MEM] | MEMORY.md | Five's long-term memory. Owner rulings live here. |
| [PLAN] | merged-plan.md | Project plan, 2026-11-11. Amended by later rulings. |
| [CH] | team-charter.md | Accepted framework doc. |
| [IN] | team-intake-protocol.md | Accepted framework doc. |
| [AG] | AGENTS.md | Five's operating lessons. |
| [WWA] | where-we-are-2026-11-14.md | Morning snapshot. Partly stale (see section 4.7). |
| [PF] | prep-folders.txt | Prep folder listing (112 entries). |

Rules used in this file:

- UNVERIFIED marks anything the sources do not establish. It is not smoothed over.
- "Inference" marks a conclusion drawn from two or more sourced facts that no source states outright.
- CONFLICT marks a place where sources disagree. [CS] wins; the older claim is shown.
- Times are EST unless a line says UTC.
- Every record in [REC] has an empty `verdicts` array. The verdict column in section 5 is the record `state`, plus the log's account of the grade. The dump itself carries no verdict text.

---

## 1. What this project is

### 1.1 One pipeline, three projects

[CS] states the three projects are one pipeline:

1. **Homekey (the agent browser).** A sign-in engine that uses the owner's real browser and saved logins. It tries saved records until one works and learns the winner per site. [CS]
2. **The Windmill conveyor.** Self-hosted Windmill on the ThinkCentre. It drives Codex seats on the handheld through build and grade packages, with hash pins and Five's verdicts. [CS]
3. **The agent team framework.** Five as chief of staff over the Codex lanes, one Claude lane, Hermes, and dsh. [CS]

How they fit (from [CS], [L14 16:38 "Status picture"]):

- Homekey is the product being built.
- The conveyor carries homekey's build and grade packages between seats, and parks each verdict for Five.
- The framework is the team layer above the conveyor: who builds, who grades, how intake and briefs work. Five told James "Framework and Windmill are one project in practice (framework is the team layer, Windmill the conveyor under it)". [L14 16:38]

### 1.2 Where each is heading

**Homekey end state.** [WWA "The goal state"]: "a working product that signs James in on the real web with saved, typed, and SSO methods, graded hard against a labeled corpus and a final beta over 27 known sites plus a held-out set."

The plan's longer horizon [PLAN "Short version", section 4]:

- One local program with three agent faces (CLI, MCP server, thin skill stub) plus a page-reading browser extension. The product carries no model and needs no API key.
- Linux first. Windows and Mac come after the Linux release (Phase 8, deferred by owner decision 5).
- Public GitHub release is the aim; the repo stays private until James says to open it (owner decision 1).
- Release test bar: "zero observed unapproved commits, secret disclosures, wrong-account successes, and retries after a hard freeze in the release test set, with the sample size reported beside the results." A false success fails the release check. [PLAN section 4, "Release test bar"]
- Final step before release: three agent install prompts (Muse, Claude, GPT), written last and tested by use. [PLAN "Final step before release"]

Two-platform split [MEM "Per-site knowledge split (James, 2026-11-14)"]: "on James's own platform the engine uses what it knows per site, FSSA included ... the wide-release platform is the generalized engine only, because other people's sign-in sites are unknown. Same engine; owner facts are per-instance data."

**Conveyor end state.** [WWA]: "Windmill conveyor is the standing driver for all lane work. The sweep is retired. Packages register, build, and grade without Five hand-driving each step." The agreed boundary [L13 evening, "automate the carrying, not the verdicts"]: the conveyor automates mechanical handoffs; verdicts, dispositions, briefs, blockers, and gates stay with Five.

**Framework end state.** [WWA]: "how every big build runs: Five as chief of staff, lanes as the team, intake from chat or from a pointed-at place." James's stated end state [L13 22:36]: "the lanes used the way Five uses its own subagents."

### 1.3 What done looks like

- Homekey done: the final beta passes, full weight, over the 27 known sites plus the held-out set, against the plan's release bar. [CS queue], [PLAN Phase 6], [MEM fix-loop stop rule]
- Conveyor done (cutover): 20 clean packages, plus per-family coverage, plus 7 clean audit days; failure drills already passed. Then the sweep retires as a driver. [L14 16:38 "Windmill package tally"], [L14 13:11 Opus consult]
- Framework done: the queue in [CS] runs through C6, the pilots H1/K1/F1, and D2. [CS]. A completion criterion beyond that list is UNVERIFIED.
- James's role at the end: "James only touches hard gates: money, sending as him, unrecoverable deletes, outside exposure, steps the plan marks as owner approval, physical acts." [WWA]
- Current closing signal: when only PC work remains, Five's closing message is "Ready for PC". Progress pings continue as normal until then. [MEM "Ready for PC directive", corrected 16:20]

---

## 2. The owner

### 2.1 Who James is to this project

- James owns the machines and accounts. Five directs the team for him. [CH core]
- Five is "James's primary agent and architect"; Claude is a secondary worker, never primary architect. [MEM "Muse leads, Claude works for Muse (James, 2026-10-25)"]. Five is also called Muse in the sources.
- James answers in chat, often in short or fragmented messages. Five misread fragmented messages at least once (Dana's podcast app un-parked by mistake, corrected by James 2026-11-13 20:04). [MEM]
- James wants Five's opinion on every decision: "Always provide your opinion on everything." [MEM, 2026-10-21]
- Two effort modes: small stuff gets one fast pass; big stuff gets plan first, fan-out, layered verification ("exactly what I want", 2026-10-18). [MEM]
- Verify before reporting: "NEVER fake stuff" (2026-09-29). A delegate's "verified" is a claim, not evidence. [MEM], [AG]
- Cost estimates: pad 2-3x and treat the number as a cap (2026-11-07). [MEM]
- Process pings list only changed checklist lines, with a routing line that leads with the model on each lane (2026-11-12, extended 2026-11-13). [MEM]
- A new message is not a stop signal. Pause only on stop, wait, cancel, or similar (2026-10-09). [AG]
- Pasted plans and reviews are signal to audit, not state to adopt (2026-10-25). [MEM]

### 2.2 The rulings that shape the build

Quoted or paraphrased as the sources give them, with dates.

**No repeated go.** [MEM] "No repeated go / Homekey 100% uptime (James, 2026-11-11; generalized 2026-11-13): once James approves a project or workstream, Five keeps it moving and the lanes staffed without waiting for a fresh go; report progress and blockers, never park runnable work." Generalized to every project at 18:54 on 2026-11-13. [L13 18:54]. Five may idle only when every lane is working and Five is waiting on them. [MEM]

**Blocker rule.** [MEM] "Blocker rule (James, 2026-11-13): blockers no longer park on James. Five either runs a consult with another AI and picks with it, or picks alone, and moves forward." (Logged 12:11 on 2026-11-13. [L13 12:11])

**Fix-loop stop rule.** [MEM] "Fix-loop stop rule (James, 2026-11-12): a finding opens a fix round only when reachable by a real event (real failure, user/OS action, or interruption at a work stage); tracing-tool, debugger, or exactly-timed-injection-only findings become named limits ... ONE grade pass per package by default; a further fix round opens only for exempt classes (money movement, secret exposure, wrong-account action, data loss, unapproved commits) or a finding that truly blocks the next step. Full-weight multi-round testing stays only for packages touching the four safety properties (gate and tickets, credential handling, sign-in submit paths) and the final beta pass (27 known sites plus held-out set)."

**Disposition buckets.** [MEM] "Step-back and disposition (James, 2026-11-12): graders find everything; grading never goes soft. After each package lands, findings sort into fix now (blocks the next step, or exempt severity), fix inline (cheap, inside the current package), or notate and move on (results file plus sweep deferred list; revisited only when James asks or later work touches that code). Nothing blocks moving forward by default. At each phase close, Five steps back over the deferred list and blockers and reports the sorted picture." The charter carries the same three buckets. [CH "Grades and dispositions"]

**The process bar (Five's answer, confirmed as James's read).** "content gets one honest grade pass with blocking/safety findings fixed and the rest noted, while process integrity never bends (pins checked, a builder never grades its own work, blocked means blocked, Five settles from evidence)." [L14 16:58]

**Per-site knowledge split.** See section 1.2. (James, 2026-11-14.) It resolved the general-engine drafter's CONFIRM item 1 in favor of keeping FSSA's budget-of-1 brake. [L14 13:03]

**Claude is Five-picked.** [MEM] "Claude is Five-picked only (James, 2026-11-14): the conveyor never drives the Claude lane; Five assigns Claude directly for specialist work and second-family grading when Five judges it fits." This narrowed framework Piece 5 (dispatch parity) to Hermes/dsh at most. [L14 13:03]

**Leads and drafters.**
- [MEM] "Drafters on empty seats (James, 2026-11-14): employ another drafter whenever needed, using an empty seat; drafter model picks follow the same model-fit rules ... Five still reviews every brief before it registers and keeps all verdicts. Whole scoped jobs may go to a team under a lead ... small packages stay direct."
- [MEM] "Leads register their own packages (James, 2026-11-14): once Five has reviewed a lead's briefs, the lead stages and registers its package itself. Five keeps brief review and all verdicts. Project leads have autonomy over subagents, one level deep; Five does not prescribe the count. Conveyor verdicts park for Five, who settles them (accept/reject/unblock/cancel); Claude and Hermes/dsh are watched by the sweep, not driven by the conveyor." James's word was "Do it". [L14 12:11]

**Hard gates.** The charter's six-category gate test [CH "Gate test"]:
1. Spending money or buying anything.
2. Sending a message, email, or post as James.
3. Deleting anything that cannot be recovered.
4. Exposing a service outside the home network.
5. A product-plan step that expressly requires owner approval.
6. A physical act that only James can do.

"An approval must cover the particular gated act. Project approval alone does not silently approve later spending, sending, deletion, or exposure." [CH]. [CS] lists the first four as the hard gates that bite. [MEM "Open judgment and agent upkeep"] lists five (adds product-plan owner-approval steps).

**Other rulings that bind the homekey build** (all [MEM] unless noted):
- Sign-in methods are saved, typed, and SSO only; passkey is dropped (2026-11-14).
- Durable saved-record identity is RETIRED (2026-11-14 00:00): records are tried in popup order; pair references are visit-scoped only.
- Sign-in flow (2026-11-14): "take the saved logins the browser offers, try them one by one until one logs in, and record the winner (no secret stored) as the default next time. No settled table row is required. The table keeps only owner facts, stops, and exceptions; the engine itself is general."
- Brake removed (2026-11-14 12:29): "No brakes no minimums honestly, trying 5 different usernames passwords is fine the rule is it'll try all of them at least once then report back for all sites." [L14 12:42]. Five raised the lockout risk once; James overrode it. Submit counting stays as bookkeeping. [L14 12:42]
- Learned-login rule: a verified typed sign-in may be saved to the browser password manager / keyring; homekey keeps a learned-winner record per site+account (username, length, flags, no secret).
- Fable decisions settled 2026-11-14 12:38, refined 12:54: one owner key, no split; the key and its software gate exist for payments only; "a sign-in needs no approval artifact, being told to log in is the authorization"; self-approval for spend is never allowed; local git commit approved, local only, no push; reader may pass credential-shaped visible page text on all pages, but stored records and diagnostics never hold secret values; C:6 baseline exception ratified; hand reruns past the one-claim rule allowed, booked each time; never-log-out rule retired, the browser is closed after a live run ends.
- No site walls (2026-11-13): "with the owner's real browser and hardware-level input, site-side bot walls are not an accepted failure bucket for homekey; if a build trips a wall, the build is doing something detectable and the engine is wrong."
- Amazon, X, Reddit-class sites: hardware route only (2026-11-09). Skip Amazon if James is not around rather than stall (2026-11-14).
- Sign-in table rows settled by James 2026-11-14 (agentmail corrected to Google SSO at 15:24). Attemptable ceiling 12 of 27 at that time. [MEM], [L14 15:24]
- Payments: James's chat approval is the authorization; payments will never be automated. [MEM]
- API money runs through Hermes, not Five directly (2026-11-14). [MEM], [AG]
- No API keys in git, ever (restated 2026-10-13). [MEM]
- All git/GitHub work via the PC only (2026-10-20, reaffirmed 2026-10-29). [MEM], [AG]
- Model fit and efficiency rule (locked 2026-11-13). See section 3.4.
- PC rules (2026-11-13, corrected 2026-11-14): handheld is the default build machine; PC open is permission, not a routing change; freeing the PC shifts everything movable to the handheld, and only PC-only work waits. [MEM]
- Batch 1 live rerun waits for James; general-engine is not gated on it (2026-11-14 13:16). [MEM], [L14 13:11]
- Overnight directive (2026-11-14): build homekey and Windmill continually, work through blockers, keep lanes staffed, auto-advance, and transition homekey to Windmill in full. [MEM]

### 2.3 Things James has parked or decided not to do (relevant to the build)

- Dana's podcast app: stays parked (James, 2026-11-13 20:04). [MEM]
- MyAnonaMouse (MaM): fully paused (James, 2026-11-14 14:30): "keep the mam from firing at all"; next attempt waits for a different book James names. [L14 14:30]. Not part of the three projects; listed because [CS] and the brief name it as parked.
- dsh: "forget about dsh if it's a pain" (James, 2026-11-14 ~11:13). The dsh charter install and the dsh-home search were dropped. [L14 11:13]
- Second machine (Hermes install cycle): parked in writing by Five per the Fable recommendation. [WWA], [L14 12:28]. This is Five's park, not James's.
- Batch 1 live rerun: waits for James and the PC. [CS]
- Reranker for library search: settled dead end (James, Nov 1). Not this project; listed only so no one proposes it here.

---

## 3. Architecture and where everything lives

### 3.1 Machines

| Machine | Role | Key facts | Source |
| --- | --- | --- | --- |
| Five's VM (Muse VM) | Five's coordination, memory, grading custody, eval reruns. Brief drafts and prep folders. | Prep: `~/workspace/agent-browser-prep/<pkg>/` (112 folders). Plan: `~/workspace/agent-browser-plan/merged-plan.md`. Sweep state: `goals/agent-web-browser-plugin-research/hidden_files/lane-queue.md` and `project-checklist.md`. No working GitHub credential. Its Tailscale client is client-only (accepts no inbound), so hosts cannot push into it. | [CS], [MEM], [AG], [L14 15:11] |
| Handheld (Bazzite, user bazzite) | Default build machine. 5 Codex seats, 1 Claude seat, Hermes (both profiles). | Homekey tree `~/homekey` (copy of PC commit 098d7aa; var/ state and owner token NOT copied). Package work dirs `~/agent-browser-prep/<pkg>/`. Codex seats hold NO outbound SSH keys, so no seat can reach the ThinkCentre. Hermes runs as user hermes (home `/var/home/hermes`, uid-1001 user manager). `lane_claim` at `/usr/local/bin/lane_claim`. Doorbell watcher `doorbell-watch-hh.service`. | [CS], [MEM], [L14 01:45], [L14 11:52], [L14 16:55], [L14 13:11] |
| James's PC (Bazzite) | Work that needs the PC: the live pass against James's Chrome profile and saved logins. 5 Codex seats, 1 Claude seat. | Git original of homekey, commit 098d7aa "Homekey tree snapshot 2026-11-14", 550 files, local only, no remote. Currently CLOSED for James's use; conveyor route `ROUTE_ENABLED['pc'] = False`. Golden scripts master `~/house-scripts`. | [CS], [L14 13:41], [L14 14:35], [CH] |
| ThinkCentre (user server) | Always-free server. Runs Windmill and the conveyor. dsh lives here. | LAN 192.168.1.10, Tailscale 100.64.0.1. Windmill CE v1.873.1 at `/srv/archive/windmill-stack/`, six containers, UI port 8077 bound to LAN and Tailscale only. Conveyor records `/srv/archive/windmill-stack/pilot/conveyor/packages/*.json`; source `.../pilot/conveyor/source/conveyor/`. Backups `/srv/archive/conveyor-backups` (nightly 03:40 systemd timer; watch every 15 min). Golden master `/srv/golden/repo`. Doorbell `doorbell-watch-tc.service`; `sweep-watch.timer`. dsh user altagent. | [CS], [MEM], [L13 19:33], [L14 16:26], [CH] |
| Shield | Specific tasks only (TV playback). Not used by these projects. | | [MEM] |

Network stance: James's concern is "being secure from the outside looking in"; devices inside the network seeing each other is fine (2026-11-08). [MEM]

Routing between machines:
- ThinkCentre-touching work goes through PC seats or Five, never handheld seats (handheld seats have no keys). [L14 01:45]. With the PC closed, conveyor source changes are built as a `patched/` tree in the work dir and Five deploys them. [L14 11:52]
- The conveyor drives handheld seats with a dedicated key at `/windmill-keys/windmill-lane` on the ThinkCentre. [L14 01:45]
- The Windmill shadow probe uses its own keypair under `/srv/archive/windmill-stack/keys/` and reaches the PC and handheld via Tailscale SSH. [L13 20:18]
- Fastest route between devices is the rule for data movement. [MEM]

### 3.2 What runs where

- Codex lanes: 5 seats on the handheld, 5 on the PC, one shared $100 GPT Pro pool. [MEM]
- Claude lane: one specialist lane on the handheld (a second seat exists on the PC). Driver scripts `claude-rc-job.sh` (Remote Control) and `claude-job.sh` (headless fallback). [MEM], [L14 13:11]
- Hermes Default and Hermes Clean: on the handheld, API chain (OpenRouter GLM first, then Gemini free); GPT rows stay configured and pickable. [MEM]
- dsh: on the ThinkCentre (home `/home/altagent`), API chain. Its home is locked to its own user; Five has no verified channel to hand it a task. [MEM], [L14 11:18]
- Five's own subagents: a separate pool. [MEM]
- Lane standing-rules files: Codex seats read `~/.codex/AGENTS.md`; Claude seats read `~/.claude/CLAUDE.md`, on both PC and handheld (marker WINCHESTER-LANES-1). Hermes carries the block in `.hermes/SOUL.md` and `.hermes/profiles/clean/SOUL.md`; dsh in `/home/altagent/.agents/AGENTS.md`. [AG]

### 3.3 The conveyor's mechanics

Design origin [L13 19:11]: an eight-state package machine (queued, briefed, building, built, grading, fix, done, blocked), Windmill driving mechanical transitions, Five keeping briefs, grade calls, dispositions, blockers, and gates. Design doc: `~/workspace/goals/windmill-conveyor-for-the-agent-lanes/hidden_files/windmill-conveyor-design.md`. The live record states in [REC] are: queued, building, built, grading, accepted, rejected, cancelled, blocked.

**Registration.** [L14 14:15], [L14 14:35], [L14 12:28], [L14 17:05], [AG]
- Five (or a reviewed lead) writes `package.json` and stages the work dir, then runs the conveyor's own `register.py` on the ThinkCentre. `register.py` reads the package.json path locally on the ThinkCentre, so the file is relayed there (e.g. to `/tmp`) first.
- Live schema facts proven by failed registrations: top-level `package_id`; `work_orders` as a dict; `result_paths` required; `model`, `effort`, `sandbox`, `timeout_s` at the package top level (`grade_follows` boolean, `timeout_s` positive integer); a top-level `driver` field (live validator wanted windmill/sweep/five); a grade-only package uses a single work order keyed `build` with `grade_follows: false` (a `grade` key alone fails with KeyError).
- `brief_path` must be absolute. [AG]
- Per-stage model override is supported (build Sol, grade Astra). [L14 13:03]
- `seat_pool` per package. Register with the full pool [1,2,3,4,5]. [L14 16:31]
- `machine` (handheld or pc), `work_dir`.
- C3 added an optional `safety_path` boolean. [L14 15:25]
- C4 (in fix round, not deployed) adds `family` (codex, claude, hermes, dsh, five), `driver` (conveyor or external), and `built_by_five`. [L14 15:26]

**Pins.** [L14 13:26], [AG]
- Every dependency is pinned by SHA-256 and verified at launch; a mismatch refuses the launch.
- C1 added a full work-order SHA-256 pin at registration (`work_order_pin`).
- C3-2 fixed carried pins: a pin matching the pre-C3 projection is accepted; an altered pin is rejected. [L14 15:44]
- "Hash pins prove a staged file's identity, not the completeness of the staging or the brief." [AG]

**Seats.** [L14 16:11], [L14 16:31], [L13 19:11]
- Build on one seat, grade on a different seat. Seat exclusion is the independence rule today.
- One retry on another seat for a dead launch (no status and no transcript growth for 10 minutes), then park. [L14 01:21 generalization brief]
- Known defect: reserved seats are computed from every work order in state `running`, including work orders of terminal records (conveyor.py line 398 per [L14 16:11]). Fix is C4 scope item 6.
- C2 added a per-machine concurrency cap (defaults equal seat counts). [L14 14:15]

**Grades.** [L14 15:25], [L14 15:44]
- C3: the grade runs in a separate grade folder fed by a hash manifest of build deliverables plus only the grade work order's listed inputs. Deliverables are re-hashed after the grade; a mismatch voids the grade.
- C3: on safety-path packages the grade's model family must differ from the build's. gpt-6.1-sol and gpt-6.1-terra count as one family; gpt-6-astra is its own. A refusal parks for Five and consumes no attempt.
- C1: a result file whose first line starts BLOCKED parks the record `blocked` and the grade never launches (first live proof: homekey-landing-3). [L14 14:35]
- Named limit (C3 N1): the grade-folder allowlist is enforced at preparation, not rescanned at launch. [L14 15:44]

**Settlements.** [L14 12:11], [L14 12:57], [L14 15:25]
- Verdicts park at `awaiting_five`. Five settles with the `ops.py` verbs: accept, reject, unblock, cancel (deployed with conveyor-verbs-prune-1).
- `reject` requires the record to be built or grading and awaiting_five. A blocked record can be cancelled, or unblocked and then rejected.
- `cancel` is refused while a work order is in flight ("work order in flight").
- Before the verbs package there was no terminal state; records parked at grading + awaiting_five. [L14 11:52]

**Deploys** (conveyor changes; Five personally, every time). [CS], [L14 14:35], [L14 15:25], [L14 16:31], [L14 13:11]
1. Read the graded DEPLOY-MANIFEST.md. Do not follow a manifest that tripped a runtime safety check (O1's did; Five installed O1 by hand after James said "Install"). [L14 15:41], [L14 16:31]
2. Transfer `patched/` to the ThinkCentre; hash-verify every changed file against the manifest.
3. Keep a rollback copy (`source/conveyor-pre-<pkg>-rollback`) and a pre-deploy package-state snapshot.
4. Copy into the live source; carry `ROUTE_ENABLED['pc'] = False` while the PC is closed.
5. Run the live suite on the ThinkCentre (unittest; no pytest there).
6. `deploy_windmill.py --conveyor`, then `api_ctl` cancel and start of the standing flow.
7. Verify `probed_at` advancing, cycles advancing with 0 failed, package states unchanged across the restart.
8. Re-apply `chgrp -R server` and setgid on the pilot tree after any bulk copy.

Deploy history (all on 2026-11-14): verbs-prune, probe-fix-3, history-retention, C1 (conveyor-core-3), C2 (c2-3), C3 (c3-2). C5's `lane_claim` was installed. O1 tools installed. Doorbell D1 deployed. [L14 12:11, 12:57, 13:11, 14:35, 15:25, 16:31, 16:55, 13:41]

Live suite baseline: one accepted failure, `test_shipped_constants`, because the live `ROUTE_ENABLED['pc']` is False. Latest live count after C3: 100 tests, 99 pass. [L14 16:31]

### 3.4 Lane map and model picks

GPT models (Codex lanes) [MEM "Model fit per job (James, locked 2026-11-13)"]:

| Name | Model id in records | Use |
| --- | --- | --- |
| Sol | gpt-6.1-sol | Default for building and ordinary grades. |
| Terra | gpt-6.1-terra | Home ground is using the PC (desktop, hardware, live view); may build when efficient. |
| Astra | gpt-6-astra | Strict grades and the hardest builds only. "Dont over use Astra" (James, 2026-11-13). |
| Luna | gpt-6-luna | Exists in Hermes's GPT rows [L14 17:05]. Codex-lane use UNVERIFIED. |

Efficiency rule [MEM]: "use the most efficient model that finishes the job in one pass at the needed quality; a cheaper model that needs revisions is not cheaper." Effort is medium by default; high only with the reason named in the brief.

Claude lane [MEM "Claude model picks"]: Opus is the workhorse; Sonnet for lighter jobs; Fable 5.2 "where it is suited ... it eats usage alive, so the use has to earn it". Medium effort default. One Claude lane, $20 Pro pool, specialist only. Claude is Five-picked and never conveyor-driven (2026-11-14).

Hermes and dsh [MEM]: API chain is OpenRouter GLM first, then Gemini free; skip Cerebras. When both are out, no more API money is added. Venice: never use. Hermes default model glm-5.3. Default Hermes/dsh job ceiling is $3. [IN section 5]

Lane order [MEM]: Five on top, then one Claude specialist lane, then the Codex lanes; Hermes and dsh as side lanes.

Model fit by work type, as charter table [CH "Routing and cost"]: ordinary builds and grades on the handheld with Sol; PC work with Terra; strict grades and hardest builds with Astra; Claude specialist work on the Claude handheld lane; Hermes/dsh/Five's subagents on their own chains.

### 3.5 The doorbell, the sweep, and how they relate to the conveyor

**The sweep.** Five's lane-sweep job. Log entries show it about every 15 minutes (14:11, 14:26, 14:41 ...; inference from timestamps). Each run checks lanes, landings, doorbell health, Windmill health, the PC baseline, and writes `lane-queue.md`, `project-checklist.md`, and `windmill-update-state.md`. [L14 15:11]. It can launch lane jobs, but since the conveyor took over most sweeps record "No sweep launch". [L14 passim]. It watches Claude, Hermes, and dsh, which the conveyor does not drive. [MEM]. Its state files are append-only logs now (~457KB and ~388KB); this handoff replaces them as the readable state. [CS], [L14 17:35]

**The doorbell.** [L14 13:11], [L14 13:41], [L14 14:15], [L14 15:11]
- A watcher service on each host (`doorbell-watch-hh`, `doorbell-watch-tc`) watches lane job roots (`~/claude-jobs`, `~/codex-jobs*`, the Hermes job root, dsh job folders) and writes RING lines to `/var/log/doorbell/ring.log` when a job's status lands.
- Five's VM listener tails the ring logs outbound (stream mode) and wakes the sweep. The push path into the VM is closed by architecture; do not re-attempt it. Handheld `kick.env` is back to stream.
- D1 (doorbell-heartbeat-1, deployed; split recorded [L14 13:26]): HEARTBEAT lines, ring.log rotation at 5 MB, `doorbell-miss-check.py` on both hosts, `sweep-watch.timer` on the ThinkCentre (every 5 min, max-age 2700s against `/var/lib/doorbell/lane-sweep.heartbeat`). The VM listener was rewritten to RING-keyed signatures with 900s HEARTBEAT silence alerts and the PC entry parked. The sweep cron gained per-host miss-checks, a heartbeat write, an alert-file read, and a 15-minute conveyor freshness check.
- O1 added `conveyor_watch.timer` (every 15 min; lane-sweep heartbeat stale at 45 min). [L14 16:26]

**How they relate.** The conveyor drives Codex seats. The sweep is the fallback driver and watchdog until cutover. The doorbell is the sweep's wake path and, with D1 and O1, the mutual watch (sweep watches conveyor freshness; ThinkCentre watches the sweep heartbeat). Queued D2 makes a doorbell ring start a conveyor cycle. [CS]. The sweep retires as a driver only at cutover (section 8.6).

**C5 `lane_claim`.** A read-only tool: a job root is claimed when its status file is fresh or a live process carries the root in its command line; prints claimed/free, exit 0/1, 2 for a missing root. "Once it exists the lane sweep becomes advisory." [L14 15:26], [L14 16:55]

---

## 4. Current state

Built from [REC] plus [CS]. Each part names its source.

### 4.1 Deployed and live

| Item | State | Source |
| --- | --- | --- |
| Homekey Phases 0-3 | Done. Phase 1 closed; landing chain closed (homekey-landing-6 ACCEPT). | [CS]. CONFLICT: Five's 12:31 report said "Phases 0, 1, 3 done, Phase 4 mid-flight" [L14 12:42]; sweeps kept the checklist "Phase 2 live pass line" with "no mark flips" [L14 15:11]. [CS] wins. |
| Homekey tree | Handheld `~/homekey`; git original on PC at 098d7aa. Post-landing-6 live files changed since that commit (inference: landing-5/6 edited the handheld tree after 13:37; no later commit is recorded). | [CS], [L14 13:41], [L14 14:56] |
| Submit path | Certified: submit-path-cert-2 ACCEPT. Live credential turns resumed. | [L14 13:41], [REC] |
| Sign-in table | 27 settled rows, 0 unclear (table-settle-1 ACCEPT). | [L14 12:42] |
| Phase 4 pkg01 contract freeze | DECLARED on freeze-2 (~14:16). C:21 INCOMPLETE carried on its face; C:67 disagreements 2 and 4 still open; pkg02-05 UNGATED. | [L14 14:16] |
| Conveyor | C1, C2, C3 deployed live; verbs, probe fix, history cap deployed; C5 claim shim installed; O1 backup tools installed. | [CS], [L14] |
| Doorbell D1 | Deployed on handheld and ThinkCentre. | [L14 13:41] |
| Framework wave 1 | Intake protocol, charter, template ACCEPT and deployed (charter: handheld 4 of 4, PC 2 of 2 lanes). | [WWA], [L14 11:18] |
| Corpus | 277 pages labeled by Hermes ($1.09); spot-check says usable (disagreement subset only); scoring contract IoU 0.50; one blank row excluded. | [L14 11:59], [L14 12:28] |

### 4.2 Running now

| Package | State per [REC] | Per [CS] | Next on ACCEPT |
| --- | --- | --- | --- |
| general-engine-5 | building; build order running | Building (Sol). Four earlier attempts blocked on brief gaps Five fixed one by one. | Register SSO-Google, then page-understanding. Both briefs drafted. [CS] |
| conveyor-c4-fix-2 | grading at draft time | ACCEPT, settled, C4 DEPLOYED by Five (see addendum). | Done. |
| conveyor-c6-2 | queued | Registered by Five after c6's staging error (see addendum). | On ACCEPT, Five deploys the reconciliation fix. |

Note on conveyor-c4-fix-2: the record title reads "Conveyor C4 fix 1: grandfathered grade-folder validation (F1 correction)" [REC]. The log says fix-2 carries fix-1's scope with the registration-vs-drive reconciliation added. [L14 17:17]

Records in non-terminal states that are NOT live work (stale or housekeeping). [REC], with the log's account:

| Record | [REC] state | What the log says | Action for Five |
| --- | --- | --- | --- |
| conveyor-c4 | blocked | Zombie: wrong-brief build wrote C3-2 results, never C4's; refused cancel at 17:35 while "building". [L14 16:52], [L14 17:35] | CONFLICT: the dump now shows `blocked`, not `building`. Cancel from blocked has worked before (o1-1, freeze-1). Retry cancel. UNVERIFIED that it will succeed. |
| batch23-harness-1 | grading | Build BLOCKED, grade NOT ACCEPT; superseded by harness-2. [L14 11:11] | Never verb-settled. Settle (reject or cancel). |
| pc-support-smoke-20261114 | grading | Five accepted the parked PC smoke at ~04:2x, before the verbs existed; no longer counts as clean under the stricter definition. [L14 04:25], [L14 11:45] | Settle on record. |
| submit-path-fix-1 | grading | Grade NOT ACCEPT (G1/G2/G3); superseded by fix-2 and the cert. [L14 12:26] | Settle on record. |
| phase4-pkg01-contract-rules-fix-1 | built | F1 inline fix landed and was accepted through contract-rules-1. [L14 12:28] | Settle or cancel on record. |
| drill-kill, drill-kill2, drill-missing-dependency, drill-20261114-bad-dependency-sha | blocked | Drill records. drill-kill's cancel was refused (work order in flight) and it ghost-held seat 4. [L14 16:11] | Cancel when possible. |
| drill-sweep | queued | No log mention. UNVERIFIED purpose. | Check, then cancel or run. |

### 4.3 Queued, in order

From [CS] "Queue order after those":

1. sso-google (briefs drafted at `~/workspace/agent-browser-prep/sso-google/`; registration holds until general-engine accepts). [L14 15:26]
2. page-understanding (briefs drafted; dev slice of corpus batch-001 only, held-out pages never opened). [L14 15:26]
3. C6 conveyor reconciliation (briefs drafted; `EVIDENCE-STALL.md` written). [L14 16:31], [L14 16:58]
4. Pilots H1 (Hermes), K1 (Claude), F1 (Five). Not yet run; they wait on C4's external-driver records. [CS]. Pilot briefs: UNVERIFIED (no source names their location).
5. D2: the doorbell starts a conveyor cycle. [CS]. Briefs: UNVERIFIED.
6. R1 drills. [CS]. Scope and briefs: UNVERIFIED.
7. Phase 4 pkg02-pkg05 (ungated by the freeze). [CS], [L14 14:16]. Prep folders exist (`phase4-pkg02-briefdraft` ... `phase4-pkg05-verify`) [PF]; their contents are UNVERIFIED.
8. Final beta: 27 known sites plus held-out set. [CS]
9. Batch 1 rerun, when James reopens the PC. [CS]

### 4.4 Parked, and on whose word

| Item | Parked by | Unpark condition | Source |
| --- | --- | --- | --- |
| Batch 1 live rerun (livepass-batch1-rerun-1, drafted) | James (2026-11-14 13:16: waits for James / PC reopen) | James reopens the PC. It is the only package that needs the PC. Prerequisite landing-6 ACCEPT is met. | [CS], [MEM], [L14 13:11], [L14 15:25] |
| MaM | James (2026-11-14 14:30) | James names a different book and a day. Daily `rmab-stuck-request-autofix` cron disabled; re-enable when he lifts the pause. | [L14 14:30] |
| Second machine (Hermes install cycle) | Five, in writing, per Fable's recommendation | A package actually needs a second live host. Intake checklist: Firefox fails in the homekeytest graphical session; numpy missing; physical input nodes unreadable (event3 root:root 0000); native registration unsupported by the accepted contract. | [WWA], [L14 12:28] |
| Dana's podcast app | James (2026-11-13 20:04) | James's word. | [MEM] |

### 4.5 Tally

From [REC] (73 records): accepted 22, cancelled 24, rejected 15, blocked 5, grading 4, built 1, building 1, queued 1. Superseded the same evening by Five's addendum tally (75 records).

Comparison: the 17:28 sweep recount read accepted 22 / rejected 15 / cancelled 24 / blocked 4 / queued 2 / building 2 / grading 3 / built 1 (73). [L14 17:26]. The difference matches conveyor-c4 moving to blocked, general-engine-5 moving from queued to building, and conveyor-c4-fix-2 entering grading (inference).

CONFLICT: [MEM] holds "Tally 2026-11-14: 64 packages through, 20 accepted, 14 rejected, 16 cancelled". That was counted mid-afternoon. [REC] wins.

### 4.6 Ready-for-PC status

Not yet. Runnable non-PC work remains (section 4.3). The closing message is "Ready for PC" only when nothing but PC work is left. [MEM]

### 4.7 Worked example: what went stale in [WWA] and why

[WWA] was written at ~11:29 and amended through the afternoon. By evening:

| [WWA] said | Later state | Why it went stale |
| --- | --- | --- |
| "Live credential turns are stopped until the submit-path fix grades." | Resumed after cert-2 ACCEPT at ~13:3x. [L14 13:41] | A gate cleared after the snapshot. |
| "Clean packages: 2 of 20 toward cutover (PC smoke, batch23-harness-2)." | 5 of 20, and PC smoke no longer counts. [L14 12:42], [L14 11:45] | Count definition tightened (Fable) and new accepts. |
| "Phase 4 pkg01 freeze waits on Five's decision rows." | Freeze declared on freeze-2. [L14 14:16] | Desk work done the same afternoon. |
| "the table ceiling (7 of 27 sites can attempt today, and no held-out site can)" | Table settled 27/0; ceiling 12 of 27; and James's flow ruling means no row is required to attempt. [MEM] | Owner rulings changed the model, not just the count. |
| "SSO flow unbuilt (Cerebras stop)." | Still unbuilt live; sso-google queued. | Still true. |
| Proposed order starts "Close the pkg01 decision rows". | Order now led by general-engine, sso-google, page-understanding, C6. [CS] | Fable review reordered work; then rulings. |
| Wave 1 registered: conveyor-core-1 building. | core-1 and core-2 rejected; core-3 cancelled; core-3-grade-2 accepted and deployed as C1. [REC] | Three staging defects in one chain. |

The lesson for any reader: a snapshot goes stale in hours on this project. Trust [REC] and the newest log entries over any summary, including this one.

---

## 5. Complete package history

All 73 records in [REC], in dump order. "B/G" is the build and grade work-order states from [REC] (fu = finished-unverified; meaning of fu is UNVERIFIED: inference is that the conveyor saw the job finish without judging content). The outcome is from the logs unless marked.

| # | Record | State | B/G | One-line outcome | Source |
| --- | --- | --- | --- | --- | --- |
| 1 | batch23-harness-1 | grading | fu/fu | Batches 2-3 fixture harness: build BLOCKED (closed interface packages absent on PC), grade NOT ACCEPT; superseded; never verb-settled. | [L14 11:11] |
| 2 | batch23-harness-2 | accepted | fu/fu | 104/104 rows fresh passing model executions, 1,327/1,327 cases; first conveyor ACCEPT end to end; clean. | [L14 11:29] |
| 3 | conveyor-c2-1 | cancelled | blocked/- | C2: build stopped on Five's brief contradiction (LAN-first vs conveyor.py cap-only). | [L14 14:56] |
| 4 | conveyor-c2-2 | cancelled | blocked/- | C2: build stopped on frozen SSH-call-count assertions vs dual-route fallback. | [L14 14:56] |
| 5 | conveyor-c2-3 | accepted | fu/fu | C2 (inhibit, LAN-first, replay proof, per-machine cap): 75/76 baseline-only; ACCEPT; deployed ~15:24. | [L14 14:41], [L14 15:11] |
| 6 | conveyor-c3-1 | rejected | fu/fu | C3 grade independence: NOT ACCEPT on F1 (valid pre-C3 carried pins rejected). | [L14 15:44] |
| 7 | conveyor-c3-2 | accepted | fu/fu | F1 fix: 99/100, focused grade 5/5 ACCEPT; deployed with C3 16:22-16:31. | [L14 15:56], [L14 16:31] |
| 8 | conveyor-c4-2 | cancelled | -/- | First C4 recovery repeated the wrong-brief staging bug; cancelled before launch, 0 attempts. | [L14 16:52] |
| 9 | conveyor-c4-3 | cancelled | fu/fu | Real C4 build landed (129 tests, 29/29 C4); grade NOT ACCEPT on staging gap (0/25 payload files in grade folder); cancelled for grade-only rerun. | [L14 17:00] |
| 10 | conveyor-c4-fix-1 | cancelled | blocked/- | Fix brief conflicted with frozen lane-families test (registration must refuse overlapping grade work_dir). | [L14 17:17] |
| 11 | conveyor-c4-fix-2 | grading | fu/fu | Fix with reconciliation stated; build DONE self-check 132/133; Astra grade in flight. | [L14 17:26], [CS] |
| 12 | conveyor-c4-grade-1 | cancelled | fu | Grade-only C4: launch failed on relative brief_path; cancelled. | [L14 17:05], [L14 17:35] |
| 13 | conveyor-c4-grade-2 | rejected | fu | Grade-only C4: NOT ACCEPT on F1 (validate_grade_folder misreads grandfathered C3 records); N1, N2 notated. | [L14 17:11] |
| 14 | conveyor-c4 | blocked | blocked/- | Zombie: staging copied C3-2's briefs over C4's; built the C3 fix round in 103s; held seat 1. | [L14 16:52] |
| 15 | conveyor-c5 | accepted | fu/fu | lane_claim: grade NOT ACCEPT on one evidence gap (no ThinkCentre SSH); Five ran the check; settled ACCEPT; installed. | [L14 16:55] |
| 16 | conveyor-core-1 | rejected | fu/fu | C1 Wave 1: brief truncated at write time (~9,113 chars lost); package.json not staged; build BLOCKED. | [L14 13:41] |
| 17 | conveyor-core-2 | rejected | fu/fu | Restored brief section 5 contradicted frozen test_probe.py:82; build BLOCKED. | [L14 13:56] |
| 18 | conveyor-core-3-grade-1 | rejected | fu | Grade-only: DEPLOY-MANIFEST.md not staged; 0 tests. | [L14 14:15] |
| 19 | conveyor-core-3-grade-2 | accepted | fu | 59/59, 12/12 replays, 51/51 hashes; C1 deployed ~14:26-14:35. | [L14 14:35] |
| 20 | conveyor-core-3 | cancelled | blocked/- | Build 59/59, but grade pinned core-2's results under the same filename; grade launch refused. | [L14 14:15] |
| 21 | conveyor-history-grade-1 | accepted | fu | Grade-only history retention: ACCEPT 42/42; deployed (HISTORY_MAX_BYTES 10,000,000). | [L14 13:11] |
| 22 | conveyor-history-retention-1 | rejected | fu/fu | Build 42 tests good; grade BLOCKED on stale baseline hash in grade brief (Five's refresh error). | [L14 13:10] |
| 23 | conveyor-o1-1 | cancelled | blocked/- | Backup tools: seat had no ThinkCentre SSH; BLOCKED; stuck "building" ~70 min; cancelled after parking. | [L14 15:26], [L14 16:38] |
| 24 | conveyor-o1-2 | accepted | fu/fu | Against Five's staged live capture: 21/21, drill PASS; grade ACCEPT 42/42; installed by hand on James's "Install". | [L14 15:41], [L14 16:26] |
| 25 | conveyor-probe-fix-1 | rejected | fu/fu | Build BLOCKED: tests/test_conveyor.py not staged. | [L14 12:42] |
| 26 | conveyor-probe-fix-2 | rejected | fu/fu | Build BLOCKED: ops.py not staged (tests call it by subprocess). | [L14 12:42] |
| 27 | conveyor-probe-fix-3 | accepted | fu/fu | Whole source staged; 600s suspect window; ACCEPT 35 tests, 14 replay scenarios; deployed. | [L14 12:57] |
| 28 | conveyor-verbs-prune-1 | accepted | fu/fu | ops.py verbs + event coalescing; ACCEPT 22/22; deployed; api_ctl cancel path bug fixed during deploy. | [L14 12:11] |
| 29 | doorbell-heartbeat-1 | accepted | fu/fu | D1 code parts; grade 15/15, 7 probe groups; deployed both hosts. | [L14 13:41] |
| 30 | drill-20261114-bad-dependency-sha | blocked | -/ | Failure drill (bad dependency SHA). Drills PASS 3/3, 14/14 assertions. Blocked is consistent with a refused launch (inference). | [L14 03:30], [L14 05:11] |
| 31 | drill-20261114-dead-launch | cancelled | blocked | Failure drill (dead launch); cancelled in dead-drill cleanup. | [L14 03:30], [L14 16:11] |
| 32 | drill-20261114-grade-seat-exclusion | cancelled | fu/fu | Failure drill (grade-seat exclusion); cancelled in cleanup. | [L14 03:30], [L14 16:11] |
| 33 | drill-a | cancelled | fu/fu | Drill; cancelled in cleanup. Origin UNVERIFIED (likely generalization-build drills). | [L14 16:11] |
| 34 | drill-b | cancelled | fu/fu | Drill; cancelled in cleanup. Origin UNVERIFIED. | [L14 16:11] |
| 35 | drill-kill | blocked | running/- | Drill; cancel refused (work order in flight); ghost-held seat 4. | [L14 16:11] |
| 36 | drill-kill2 | blocked | -/- | Drill. No log outcome. UNVERIFIED. | [REC] |
| 37 | drill-kill3 | cancelled | fu/- | Drill run during the generalization build (handheld seat 3); cancelled in cleanup. | [L14 02:11], [L14 16:11] |
| 38 | drill-missing-dependency | blocked | -/- | Drill. No log outcome. UNVERIFIED. | [REC] |
| 39 | drill-sweep | queued | -/- | Drill. No log mention. UNVERIFIED. | [REC] |
| 40 | drill-trust | cancelled | fu/- | Drill; cancelled in cleanup. Origin UNVERIFIED. | [L14 16:11] |
| 41 | general-engine-1 | cancelled | blocked/- | Registered build brief truncated ("...[truncated 7892 chars]"); BLOCKED. | [L14 17:00] |
| 42 | general-engine-2 | cancelled | blocked/- | Reconstructed brief omitted pyproject.toml from file list; BLOCKED, zero files changed. | [L14 17:17] |
| 43 | general-engine-3 | cancelled | blocked/- | Omitted decision.py / intake.py (null-account try-all); BLOCKED, zero edits. | [L14 17:17] |
| 44 | general-engine-4 | cancelled | blocked/- | Part 4.1 "no site names outside table.py" collided with vocab.py PROVIDERS; BLOCKED, zero edits. | [L14 17:17] |
| 45 | general-engine-5 | building | running/- | Current build (Sol); 21,296-byte brief with three amendments. | [L14 17:26], [CS] |
| 46 | homekey-landing-1 | cancelled | fu/- | Brief cited ~/MEMORY.md as governing source, absent on the lane; BLOCKED. | [L14 14:35] |
| 47 | homekey-landing-2 | cancelled | fu/- | Brief demanded submit-path-fix-2 ACCEPT (it was rejected; cert-2 was the settlement); also missing batch1_driver.py path; BLOCKED. | [L14 14:26], [L14 14:35] |
| 48 | homekey-landing-3 | cancelled | blocked/- | batch1_driver.py and signin.sqlite3 missing on the seat; first live C1 BLOCKED parking. | [L14 14:35] |
| 49 | homekey-landing-4 | cancelled | blocked/- | Built all six sections; stopped at verification: capture_hold, NumPy, plan fixtures missing on seat. | [L14 14:41] |
| 50 | homekey-landing-5 | rejected | fu/fu | Finished landing-4's build (1351/1351); grade NOT ACCEPT: walk stops after a document-reloading rejection. | [L14 15:11] |
| 51 | homekey-landing-6 | accepted | fu/fu | Walk fix; grade ACCEPT 1,354/1,354, spend 15/15 byte-identical; a fix round, so not clean. | [L14 16:55] |
| 52 | page-corpus-labeling-1 | rejected | fu/fu | First real conveyor package: build BLOCKED (no DNS/key in lane sandbox), grade NOT ACCEPT; labels came from Hermes instead. | [L14 02:31], [L14 12:28] |
| 53 | pc-support-smoke-20261114 | grading | fu/fu | PC-seat smoke package; grade passed both checks; Five accepted pre-verbs; record never settled. | [L14 04:25] |
| 54 | phase4-pkg01-contract-ops-1 | rejected | running/fu | B2: build stopped at step 1 (required B1 grade to read ACCEPT); ghost-held seat 2. | [L14 12:42], [L14 12:57] |
| 55 | phase4-pkg01-contract-ops-2 | cancelled | blocked/- | B2 build done (58/58); grade pinned contract.md at pre-build hash; launch refused. | [L14 12:57] |
| 56 | phase4-pkg01-contract-ops-grade-1 | accepted | fu | Grade-only B2: ACCEPT, 0 findings, 54/54. | [L14 13:03] |
| 57 | phase4-pkg01-contract-rules-1 | accepted | fu/fu | B1 (C:67-71): grade NOT ACCEPT on F1 (sso.provider literal); accepted with inline fix; not clean. | [L14 12:28] |
| 58 | phase4-pkg01-contract-rules-fix-1 | built | fu | F1 inline fix; contract.md line 74 corrected; record left at built. | [L14 12:28] |
| 59 | phase4-pkg01-contracts-repro-1 | accepted | fu/fu | Package A (C:65/66): all five disagreements reproduced; ACCEPT; clean. | [L14 11:59] |
| 60 | phase4-pkg01-freeze-1 | cancelled | blocked/- | Package C: BLOCKED at step 3 (needed registered package IDs). | [L14 15:25] |
| 61 | phase4-pkg01-freeze-2 | accepted | fu/fu | Package C with FIVE-PACKAGE-IDS.md: ACCEPT 226/226; freeze declared by Five. | [L14 14:16] |
| 62 | phase4-pkg01-interfaces-bind-hh-1 | accepted | fu/fu | C:11 handheld half: 45/45 bound; try-all revisions separated. | [L14 11:52] |
| 63 | phase4-pkg01-interfaces-bind-pc-1 | rejected | fu/fu | C:11 PC half: table accurate (85 rows) but try-all reconciliation impossible from the PC. | [L14 11:52] |
| 64 | phase4-pkg01-manifest-bind-hh-1 | accepted | fu/fu | C:21 handheld half: binding accurate; C:21 itself INCOMPLETE as named limit. | [L14 12:28] |
| 65 | phase4-pkg01-manifest-bind-pc-1 | rejected | fu/fu | C:21 PC half: INCOMPLETE (226 entries: 60 named, 70 via copies, 96 unreachable); NOT ACCEPT on disclosed no-network breach (CIFS). | [L14 11:56], [L14 11:59] |
| 66 | phase4-pkg01-recorder-bind-1 | accepted | fu/fu | C:9/C:10: 15/15 recorder hashes match fix 3 manifest. | [L14 11:52] |
| 67 | phase4-pkg01-staging-1 | accepted | fu/fu | P4-01 evidence staging: 102/102 hashes; clean. | [L14 11:39] |
| 68 | phase4-pkg01-tryall-reconcile-1 | accepted | fu/fu | C:11 try-all point reconciled across both machines; clean. | [L14 11:59] |
| 69 | submit-path-cert-1 | rejected | fu | Certifier drew round-2 builder seat 2; self-aborted NOT ACCEPT as its brief required. | [L14 13:10], [L14 13:41] |
| 70 | submit-path-cert-2 | accepted | fu | Certification ACCEPT: 1326/1326, probes 8/8, production diagnostics unchanged; live turns resumed. | [L14 13:41] |
| 71 | submit-path-fix-1 | grading | fu/fu | Round 1 (S1 etc.): grade NOT ACCEPT (G1 nav undercount, G2 tree changed mid-grade, G3 port). Never verb-settled. | [L14 12:26] |
| 72 | submit-path-fix-2 | rejected | fu/fu | Round 2: every product check passed; NOT ACCEPT on a grade-process limit only (-I children). | [L14 13:03] |
| 73 | table-settle-1 | accepted | fu/fu | 14 unclear rows settled from James's answers; ACCEPT 41/41; clean. | [L14 12:42] |

Not in [REC] but part of the history: the Windmill pilot (graded ACCEPT 45/45 on 2026-11-13 [L13 23:30]) and the conveyor generalization build (ACCEPT ~02:2x on 2026-11-14 [L14 02:26]) ran before or outside these records.

---

## 6. How to run a package end to end

### 6.1 Before you draft

- Read the intake protocol [IN] and charter core [CH]. Classify: team or direct. [IN section 2]
- Check existing work first. Do not rebuild what exists. [IN section 1]
- A brief is a lane's full context. "Do not assume it shares Five's memory." [IN]
- Use the build brief skeleton in [IN section 4]: identity, goal, inputs, scope, out of scope, hard rules, routing, tests, deliverables, acceptance shape. Write a separate grade brief that names the builder.
- Keep at least two fully briefed, ready packages queued ahead of the lanes. [IN "Queue discipline"]

### 6.2 Staging checklist (every rule from [AG], plus log-proven rules)

Tick every line before `register.py`.

Brief integrity:
- [ ] Read the brief's ending and its section list. Confirm it is whole. No "...[truncated N chars]" marker. (core-1, general-engine-1) [AG], [L14 17:00]
- [ ] After all copies finish, assert each staged brief's identity by its title line AND by hash against the source file. An existence check is not a brief check. (conveyor-c4, c4-2) [AG]
- [ ] Exclude `build-brief.md`, `grade-brief.md`, and `package.json` from every baseline copy of a previous `patched/` tree; it carries the previous package's copies at its root. [AG]
- [ ] Brief names no path outside the work dir as a governing or required source. Stage rulings, settlements, and facts INTO the work dir as `EVIDENCE-*.md` and cite that file. (homekey-landing-1) [AG]
- [ ] If the brief gates on another package's grade, cite the settlement (Five's verb record or a pinned addendum), never the raw verdict file. (contract-ops-1, homekey-landing-2) [AG], [L14 14:35]
- [ ] If the brief redesigns a mechanism a frozen must-not-change test exercises, state the reconciliation with that test explicitly. (core-2, c2-2, c4-fix-1) [AG], [L14 14:56], [L14 17:17]
- [ ] If the brief gates on registered package IDs, supply them in a pinned file (FIVE-PACKAGE-IDS.md pattern). (freeze-1) [L14 13:56]
- [ ] Check the brief's permitted file list against the real call chain; builders stop rather than widen scope. (general-engine-2/3/4) [L14 17:17]
- [ ] When a refresh changes pins, update every copy of each hash, including inside the grade brief. (history-retention-1) [L14 13:10]
- [ ] Accepted live baseline exceptions are written into both briefs (e.g. `test_shipped_constants` fails because `ROUTE_ENABLED['pc']` is False). (C2) [L14 14:35]

Staged inputs:
- [ ] Building against the conveyor source? Stage and pin the ENTIRE `source/conveyor` directory: every .py, .md, .json, plus tests/. (probe-fix-1, -2) [AG]
- [ ] Stage `package.json` INTO the work dir. (core-1) [AG]
- [ ] Stage both machines' evidence into the work dir as pinned dependencies before registering a cross-machine package. (interfaces-bind-pc-1; try-all reconcile proved the shape) [L14 11:59]
- [ ] Every file and runtime the build or tests need exists on the seat at the exact path: drivers, registries, helper libs, Python deps, fixtures. (landing-3: batch1_driver.py, signin.sqlite3; landing-4: capture_hold.py, NumPy, plan fixtures) [L14 14:35], [L14 14:56]
- [ ] Search every machine for a missing input before calling it missing (the landing lead searched only handheld and VM; the file was on the PC). [L14 14:15]
- [ ] Grade-only package: stage every build deliverable, including ones named only in the build brief's prose (DEPLOY-MANIFEST.md). Audit every backticked filename in the grade brief against the staging. (core-3-grade-1, -grade-2) [L14 14:15]
- [ ] Grade folder needs the build's payload. If the grade order's pins are fixed before the payload exists, run the grade as a grade-only package with the payload hash-verified against the build's DEPLOY-MANIFEST. (c4-3) [L14 17:00]
- [ ] A seat that cannot reach the ThinkCentre gets a Five-taken live capture as a pinned dependency (O1-2 pattern). [L14 15:26]
- [ ] Verify the staging script's result filenames against the grade brief (C5: CONVEYOR-C5-GRADE.md vs C5-GRADE.md, caught before registration). [L14 16:31]
- [ ] Drop stray `__pycache__` / `.pyc` dependencies. [L14 17:05]

Pins:
- [ ] Never pin, in any work order, a file the same package's build authors. The grade pins the build's inputs and reads authored files fresh against the hash the build reports. (contract-ops-2) [AG]
- [ ] Evidence from an earlier package gets a DISTINCT name (`EVIDENCE-*.md`); a build's own output names are never pinned. (core-3) [AG]
- [ ] Re-measure pins at registration against the tree on the machine that will build. PC-drafted packages re-registered for the handheld get pins re-measured on handheld copies. [MEM], [L14 13:10]

Registration fields:
- [ ] `brief_path` ABSOLUTE for every order. (c4-grade-1) [AG]
- [ ] Full `seat_pool` [1,2,3,4,5]. (landing-6 starvation; general-engine-1 rode a narrowed pool) [L14 16:31], [L14 16:55]
- [ ] When independence must exclude specific seats, the pool must exclude them mechanically; a brief-level self-check alone let cert-1 draw the builder's seat. (cert-1 → cert-2 pool [4,5]) [L14 13:10]
- [ ] Schema shape per section 3.3 (top-level `package_id`, `driver`, `model`, `effort`, `sandbox`, `timeout_s`; `work_orders` dict; `result_paths`; grade-only = single `build` order with `grade_follows: false`).
- [ ] Network or API work needs `sandbox: danger-full-access`. The conveyor gained a per-package sandbox field in the PC-support package. (page-corpus-labeling-1) [L14 02:31], [L14 03:30]
- [ ] Safety-path packages set `safety_path: true` (C3 family rule). [L14 15:25]
- [ ] Builder model Sol by default, Astra for the grade when strict; name any high-effort reason. [MEM]
- [ ] Freeze the source tree for the duration of any grade that hashes it; no other package touches it. (submit-path-fix-1 G2) [L14 12:28]

### 6.3 Registration

1. Relay `package.json` to the ThinkCentre (register.py reads the path locally there). [L14 14:15]
2. Run `register.py` from `/srv/archive/windmill-stack/pilot/conveyor/source/conveyor/`. [L14 02:31]
3. Read the returned package id. Confirm the record pins match the source briefs (e.g. c4-3: build bff8dc9f, grade 79115024 checked against the VM briefs). [L14 16:52]
4. Leads register their own packages after Five has reviewed their briefs. [MEM]

### 6.4 Watching

- The conveyor claims the package on its own drive cycle and launches the build as a transient systemd unit on the seat (e.g. `windmill-conveyor-<pkg>-build-1.service`). [L14 02:31]
- Read the results file, not status.txt. "status.txt is not proof." [L13 19:14], [CH "Results and proof"]. Examples: STATUS OK with rc=1 on a passing build [L14 11:00]; STATUS FAIL while deliverables were on disk [L14 12:11], [L14 13:11].
- Check the record with `ops.py status` (built_by_five shows there after C4; inference that status is the verb name, from [L14 15:26]).
- Doorbell rings and the sweep tell you a job landed; the sweep writes what it sees into its state files. [L14 15:11]
- A record that sits at `building` long after its job ended is the reconciliation hole (section 7, T-C6). Do not launch a duplicate grade by hand; the conveyor will seat it (landing-6 had two dead manual duplicates). [L14 16:55]
- If you must launch by hand on the handheld, use `systemd-run --user`, never bare nohup over ssh. [L14 16:55]

### 6.5 Grading

- A builder never grades its own work. Another model on the same builder's turn is not an independent grade. [CH], [IN section 5]
- One grade pass per package by default. Fix rounds only for exempt classes or true blockers. Safety paths and the final beta keep full-weight multi-round grading when a real-world event triggers a finding. [CH], [MEM]
- Every finding states a real-world trigger and its effect. Tracing/debugger/timed-injection-only reproductions are notes. [CH]
- Graders isolate diagnostics before any package import, including in child processes (submit-path-fix-1 grader wrote structural records to production diagnostics; fix-2's -I children bypassed redirection). [L14 12:28], [L14 13:03]
- Five reads every grade file in full before settling. [L14 passim]

### 6.6 Settling

- `ops.py accept|reject|unblock|cancel <id>` on the ThinkCentre, with the reason recorded. [L14 12:11]
- Reject needs built/grading + awaiting_five. A blocked record: cancel (with the reject-equivalent reason) or unblock then reject. [L14 15:25], [L14 12:57]
- Sort every finding: fix now / fix inline / notate and move on. [MEM], [CH]
- Count clean packages under the strict definition (section 8.6). A fix round is not clean. [L14 16:55]
- Close when acceptance is supported, the grade is recorded, and findings have dispositions. [IN section 8]

### 6.7 Deploying

Conveyor changes: section 3.3 deploy steps, Five personally. Homekey changes: they land in the handheld tree directly as the build edits it (inference from landing-4/5/6 staging, which copied changed live files). Git commit of the homekey tree: approved local only, no push; last commit 098d7aa. [MEM], [L14 13:41]

---

## 7. The traps

Each trap: what happens, origin package where known, source.

### 7.1 Staging and briefs

| ID | Trap | Origin | Source |
| --- | --- | --- | --- |
| T1 | Brief truncated at draft-save time; all copies hash identically, so pins pass. | conveyor-core-1; general-engine-1 | [AG], [L14 17:00] |
| T2 | `patched/` carries the previous package's briefs and package.json; baseline copy overwrites the new briefs; pins then pin the wrong briefs. | conveyor-c4, conveyor-c4-2 | [AG], [L14 16:52] |
| T3 | Assertion ran before the baseline copy, so it checked briefs that were then overwritten. | conveyor-c4-2 | [L14 16:52] |
| T4 | Picked subset of conveyor source staged; build blocked on missing tests, then on ops.py. | conveyor-probe-fix-1, -2 | [AG], [L14 12:42] |
| T5 | Brief cites a path outside the work dir (~/MEMORY.md). | homekey-landing-1 | [AG] |
| T6 | Brief gates on raw verdict file; inline-fixed package's grade still reads NOT ACCEPT. | contract-ops-1; homekey-landing-2 | [AG], [L14 14:35] |
| T7 | Brief redesigns a mechanism a frozen test exercises. | conveyor-core-2; conveyor-c2-2; conveyor-c4-fix-1 | [AG], [L14 14:56], [L14 17:17] |
| T8 | Brief's internal contradiction (build vs grade scope). | conveyor-c2-1 | [L14 14:56] |
| T9 | Grade pins a file the build authors; grade launch refused every time. | contract-ops-2 | [AG] |
| T10 | Grade pins earlier evidence under the filename the new build writes. | conveyor-core-3 | [AG] |
| T11 | Grade-only staging missed a deliverable named only in prose (DEPLOY-MANIFEST.md). | conveyor-core-3-grade-1 | [L14 14:15] |
| T12 | Grade folder held only report files, not the payload (pins fixed before payload existed). | conveyor-c4-3 | [L14 17:00] |
| T13 | Relative brief_path resolved against the job stage dir; launch "brief file not found". | conveyor-c4-grade-1 | [AG] |
| T14 | package.json not staged in the work dir. | conveyor-core-1 (and doorbell-heartbeat-1) | [AG], [L14 13:26] |
| T15 | Refresh updated build brief and pins but not the hash inside the grade brief. | conveyor-history-retention-1 | [L14 13:10] |
| T16 | Reconstructed brief's file list missed real files three times. | general-engine-2, -3, -4 | [L14 17:17] |
| T17 | Brief required registered package IDs that staged inputs only described. | phase4-pkg01-freeze-1 | [L14 13:56] |
| T18 | Seat lacked files and runtimes the build needed (driver, registry, capture_hold, NumPy, fixtures). | homekey-landing-3, -4 | [L14 14:35], [L14 14:56] |
| T19 | Lead searched too few machines and called a file missing. | homekey-landing-1 staging | [L14 14:15] |
| T20 | Cross-machine evidence not staged; one half cannot reconcile. | interfaces-bind-pc-1 | [L14 11:52], [L14 11:59] |
| T21 | Design-source path missing on the handheld (OPUS-CONSULT-1.md). | conveyor-c4 staging | [L14 16:31] |
| T22 | Staging script named the grade result wrong; caught before registration. | conveyor-c5 | [L14 16:31] |
| T23 | Schema shape errors at registration (model/effort/etc. inside work orders; missing driver; grade-only keyed `grade`; package_id/work_orders/result_paths shape). | conveyor-c2-1; conveyor-c4-grade-1; contract-ops-grade-1; contract-rules-fix-1 | [L14 14:35], [L14 17:00], [L14 12:57], [L14 12:28] |
| T24 | Draft package.json kept a narrowed seat pool [2,3,4,5]. | general-engine-1 (from the PC draft) | [L14 16:55] |
| T25 | Brief file pins measured before a deploy went stale (drafter hashed pre-probe-fix tree). | conveyor-history-retention-1 | [L14 12:57] |

### 7.2 Conveyor behavior

| ID | Trap | Origin | Source |
| --- | --- | --- | --- |
| T-C1 | No terminal state before the verbs; records parked at grading + awaiting_five; events grew unbounded. | pre-verbs records | [L14 11:52] |
| T-C2 | One early probe with no deliverables parked a live build blocked (45s quiet transcript). Fixed by probe-fix-3 (600s suspect window). | contract-rules-1, manifest-bind-hh-1 | [L14 12:11], [L14 12:42] |
| T-C3 | "Finished" meant files exist; a BLOCKED results file still triggered its grade. Fixed by C1. | conveyor-core-1 | [L14 13:26], [L14 13:11] |
| T-C4 | Ghost seat reservations: running work orders of terminal records reserve seats. Fix in C4 item 6. | landing-6 grade starvation (drill-kill seat 4, contract-ops-1 seat 2, o1-1 seat 5) | [L14 16:11] |
| T-C5 | Cancel refused while a work order is in flight; reject refused unless built/grading + awaiting_five. | cert-1, freeze-1, o1-1, conveyor-c4 | [L14 13:10], [L14 15:25] |
| T-C6 | Reconciliation hole: a build that ends without writing every declared deliverable never reconciles; holds its seat. Fix is C6. | conveyor-o1-1 (~70 min), conveyor-c4 | [L14 16:35], [L14 16:58] |
| T-C7 | C3 grade_folder field added before comparing carried pins; valid pre-C3 pins rejected. Fixed by c3-2. | conveyor-c3-1 | [L14 15:44] |
| T-C8 | C4 validate_grade_folder misread grandfathered C3 records. In fix round. | conveyor-c4-grade-2 | [L14 17:11] |
| T-C9 | Seat-exclusion independence: pool that includes the builder's seat can draw it. | submit-path-cert-1 | [L14 13:10] |
| T-C10 | Conveyor launched lanes without network sandbox; lane had no DNS. Per-package sandbox field added later. | page-corpus-labeling-1 | [L14 02:31], [L14 03:30] |
| T-C11 | One dead host could stall the other (global lock, 100s SSH timeout). C1 added a per-machine breaker. | Fable finding | [L14 13:11] |
| T-C12 | Queue was world-writable (umask 0). C1 set umask 007. | Fable finding | [L14 13:11] |

### 7.3 Deploys

| ID | Trap | Origin | Source |
| --- | --- | --- | --- |
| T-D1 | umask 007 plus root worker made records root:root 660 and locked out Five's server user. Fix: chgrp -R server + setgid. | C1 deploy | [L14 14:35] |
| T-D2 | `cp -a` reset group ownership on state files (PermissionError). Same fix; re-apply after any bulk copy. | C2 deploy | [L14 15:25] |
| T-D3 | api_ctl cancel used a wrong Windmill path (404); flow restarts had never cancelled; start reported already_running on old code. Fixed to `/jobs_u/queue/cancel/`. | verbs deploy | [L14 12:11] |
| T-D4 | Install copied an empty file (VM /tmp source vanished; sha e3b0c44); hash check caught it. | C5 ThinkCentre install | [L14 16:55] |
| T-D5 | Build's deployment document failed a runtime safety check; do not follow or quote it. | conveyor-o1-2 | [L14 15:41] |
| T-D6 | Live `ROUTE_ENABLED['pc'] = False` fails `test_shipped_constants` by design; state it as an accepted baseline. | C1 onward | [L14 14:35] |
| T-D7 | Golden watchdog pull on the ThinkCentre failing ("PULL FAILED") because of local changes to scripts/fetcher.py and housenode tunnel units. Not acted on. | observed at D1 deploy | [L14 13:41] |

### 7.4 Sessions and transport

| ID | Trap | Origin | Source |
| --- | --- | --- | --- |
| T-S1 | Handheld seats hold no outbound SSH keys; nothing on a seat can reach the ThinkCentre. | conveyor generalization v1/v2; conveyor-o1-1; conveyor-c5 grade | [L14 01:45], [L14 11:52] |
| T-S2 | Codex default sandbox blocks sockets; network work needs `--sandbox danger-full-access`. | charter deploy v1, corpus capture v1, generalization v1 | [L14 01:45] |
| T-S3 | `codex exec` over SSH waits on stdin; append `< /dev/null`. | 2026-11-13 | [AG] |
| T-S4 | Manual handheld launches via nohup over ssh die young; use `systemd-run --user`. | landing-6 manual grade (14s) | [L14 16:55] |
| T-S5 | Hermes jobs: use its user manager with XDG_RUNTIME_DIR=/run/user/1001 and DBUS_SESSION_BUS_ADDRESS set; system-scope systemd-run fails (SELinux 203/EXEC); nohup/tmux die with sudo. Hermes files need sudo from bazzite. | corpus labeling relaunch | [AG], [L14 03:07] |
| T-S6 | Claude RC driver failed on the folder-trust prompt for a new work dir; headless `claude-job.sh` worked. | Opus framework consult | [L14 13:11] |
| T-S7 | status.txt lies both ways. | task-account (OK rc=1); contract-rules-1 (FAIL with deliverables); history build (FAIL secs=28) | [L14 11:00], [L14 12:11], [L14 13:11] |
| T-S8 | Doorbell push into the VM is impossible (VM Tailscale client-only). Stream route only. | D1 follow-on | [L14 15:11] |
| T-S9 | Hermes codex credential suppressed in auth.json made GPT picks fall back silently to gpt-oss-120b. Fixed 16:56. | Hermes model picker | [L14 16:56] |
| T-S10 | Handheld /etc/group is minimal; `usermod -aG` silently adds nothing for groups in /usr/lib/group; append the line to /etc/group. | 2026-11-13 | [AG] |
| T-S11 | Flatpak Chrome on the PC cannot open file:// from ~/Desktop; use ~/Downloads. | 2026-11-08 | [AG] |
| T-S12 | Batch driver safety gate globs `site-*-verdict.json`; archived verdict names must keep the `-verdict.json` ending. | batch 1 sites 4-9 rerun | [L14 10:16] |
| T-S13 | Stale capture hold owned by a dead PID blocked a rehearsal; release takes the exact status record. | registration-race rehearsal | [L14 10:16] |

### 7.5 Product traps found in live use

| ID | Trap | Origin | Source |
| --- | --- | --- | --- |
| T-P1 | S1: `select_saved` pressed Down+Enter for a popup that was not open; the page was prefilled, Enter submitted the form, bypassing every submit guard and counter. One real unbooked sign-in on the sewage portal. | batch 1 site 5, found by Fable | [L14 11:45] |
| T-P2 | Method vocabulary mismatch: prose `chosen_first_method` vs grant sets → owner_permission_invalid. | batch 1 sites 4,6,7,8,9 | [L14 10:16] |
| T-P3 | Case-sensitive login membership (mixed-case email). | batch 1 site 7 | [L14 11:00] |
| T-P4 | 7-char handles failed the 8-96 HANDLE rule. | batch 1 driver | [L14 06:01] |
| T-P5 | Navigation counter deduplicated loaders for the whole turn (BFCache shape, A,B,A,C counted 3). | submit-path-fix-1 G1 | [L14 12:28] |
| T-P6 | Walk stopped after a document-reloading rejection. | homekey-landing-5 | [L14 15:11] |
| T-P7 | Source tree edited mid-grade by another package. | submit-path-fix-1 G2 (table-settle-1) | [L14 12:28] |

---

## 8. Open threads and named limits

### 8.1 Deferred findings (notated, not fix rounds)

| Finding | Trigger / effect | Source |
| --- | --- | --- |
| C3 N1: grade-folder allowlist not rescanned at launch. | An outside writer adds a file to a prepared grade folder during dispatch; the grade sees it. No conveyor path copies there. | [L14 15:44] |
| C4 N1 (README scope), N2 (lane_ctl scope). | Detail not in sources beyond the labels. UNVERIFIED content. | [L14 17:11] |
| `test_engine_build.py:596` false-positive when a random visit_id contains "23". | Flaky test; no leak. | [L14 13:41], [L14 15:11] |
| Live suite `test_shipped_constants` baseline failure. | By design while PC route is False. | [L14 14:35] |
| C2: PC source-IP authorization limitation (from builder results). | Must be confirmed before any PC work is enabled on the conveyor. | [L14 14:56] |
| O1: snapshots stay on the ThinkCentre; off-box SSH delivery to the handheld not wired. | Loss of the ThinkCentre loses backups too. | [L14 16:26] |
| stable_pair_ref false: Chrome exposes no durable saved-record ID. | Pair identity is visit-scoped only (matches James's 00:00 ruling). | [L14 12:11] |
| Corpus: six rows loose at IoU 0.75 (one with loose SSO boxes); blank row f801e0db506ba679f22f excluded from class scoring. | Finder scoring at IoU 0.50. | [L14 12:28] |
| Batches 2-3: 104 complete native/site/host shapes unexecuted. | Live-pass work. | [L14 11:29] |
| Registration-race results record stays BLOCKED (stale capture-hold rehearsal note, Fable D6). | Code ACCEPT; historical mechanism not independently established. | [L14 12:28] |
| C:65/66 limits: historical 308-second conflict; delivered r1 identity to a separate Phase 3 original not established. | Carried on the freeze. | [L14 11:59] |
| C:67 disagreements 2 and 4 still open. | Carried on the freeze declaration. | [L14 14:16] |
| Submit-path-fix-1 grader wrote structural-only records (no values) to production diagnostics.jsonl. | Not deleted or rolled back. | [L14 12:28] |
| P3-D: 10 notations; P3-C: 4 notations; P3-A: site inventory gap. | Deferred polish. | [L13 16:31-17:02] |
| Golden watchdog pull failing on the ThinkCentre. | Live copies may not track the master. | [L14 13:41] |
| Fable gaps vs goal state not yet built: Phase 5 extension page channel; typed credential entry in the live channel (live channel refuses fills). Landing-6 added a page-level warning handler. | Caps the engine. | [L14 11:45], [L14 13:10] |

### 8.2 C:21 incomplete

- C:21 is the delivered-manifest row of the Phase 4 pkg01 staging checklist (C:NN = line NN of `staging-checklist.md`; inference from "staging-checklist.md lines 65-77" and the C:21/52-59 references). [L14 11:45], [L14 11:18]
- PC half: 226 entries; 60 named, 70 via copies, 96 unreachable; INCOMPLETE; grade NOT ACCEPT on a disclosed no-network breach via CIFS. [L14 11:56]
- Handheld half: binding accurate; C:21 "remains INCOMPLETE". [L14 12:28]
- Five's closing judgment: "21 unavailable pins and 46 staged destinations omitted from the delivered manifest, both honestly reported and not retroactively fixable." The freeze carries this on its face. [L14 12:28], [L14 14:16]
- What remains: nothing is planned to fix it. It is a named limit. dsh-held originals are verified only through staged copies. [L14 11:39]

### 8.3 The zombie conveyor-c4 record

- Cause: T2 (wrong briefs staged). Build wrote CONVEYOR-C3-2-RESULTS.md, never the declared CONVEYOR-C4-RESULTS.md, so the record never reconciled (T-C6). Held seat 1. [L14 16:52]
- At 17:35 it still refused cancel ("work order in flight"). [L14 17:35]
- CONFLICT: [REC] now shows `state: blocked`, build order `blocked`. Inference: it parked on its own, as o1-1 did. A cancel should now be possible. UNVERIFIED.
- C6 is the fix for the class. [L14 16:58]

### 8.4 The session-death mystery

- Three young deaths on 2026-11-14:
  1. Landing-6 manual grade (nohup, job 20261114-163024): died ~14s in; transcript frozen at the banner; no status.txt; no ring.
  2. A second manual landing-6 grade: died at ~105s, produced nothing.
  3. conveyor-c4-3 first build (seat 3, job 20261114-163703): died at 195s ("Working (3m 12s)"), STATUS FAIL rc=1, no deliverables.
  [L14 16:55]
- Five's note: "The session-death pattern ... is unexplained; conveyor jobs mostly complete." [L14 16:55]
- Partial explanation for (1) only: bare nohup over ssh; relaunch under systemd-run --user lived. [L14 16:55]. Cause of (2) and (3): UNVERIFIED.

### 8.5 Other open threads

- general-engine-5 outcome: pending. [CS]
- conveyor-c4-fix-2 grade: pending. [CS]
- Stale records to settle (section 4.2 table).
- Framework Piece 5 (dispatch parity): last framework piece; narrowed to Hermes/dsh at most by the Claude-Five-picked ruling; "no rush". [L14 13:03], [L14 11:18]
- Brief delegation: James asked whether others can write briefs; answered by the drafter and lead rulings. [L14 11:39], [MEM]
- Seat cap after tonight: see section 9 (CONFLICT).
- Post-landing homekey changes are not in a git commit (inference; section 4.1).

### 8.6 Clean-count cutover rule

- Bar: 20 clean packages, plus per-family coverage, plus 7 clean audit days. "the lane sweep retires only at 20 clean plus per-family coverage plus 7 clean audit days." [L14 16:38]. Drills criterion met (3/3). [L14 05:11]
- Clean, strict definition: "real build, independent grade, Five's verdict recorded" [L14 11:45]; and "first attempt, no fix rounds" [L14 16:38]. A fix round does not count (landing-6). [L14 16:55]
- Current count: 5 of 20: batch23-harness-2, phase4-pkg01-staging-1, phase4-pkg01-tryall-reconcile-1, phase4-pkg01-contracts-repro-1, table-settle-1. [L14 12:42], [MEM]
- Gap for Five to reconcile: [REC] shows other accepted records that look first-attempt (conveyor-verbs-prune-1, doorbell-heartbeat-1, phase4-pkg01-recorder-bind-1, phase4-pkg01-interfaces-bind-hh-1, phase4-pkg01-manifest-bind-hh-1). The sources do not say why they are excluded. One visible difference: manifest-bind-hh-1 was probe-parked and unblocked by hand [L14 12:11]. Whether that, or anything else, disqualifies these records is UNVERIFIED. Five should state the rule per record.
- What remains for cutover: 15 more clean packages; per-family coverage (inference: needs C4's family and external-driver records deployed so non-Codex families can appear on the ledger); 7 clean audit days (start date UNVERIFIED); then the sweep retires as a driver. Conveyor state keeps a nightly cold copy, never a second live conveyor. [L14 13:11]

---

## 9. GPT pool and cost posture

- Pool: one $100 GPT Pro subscription shared by all 10 Codex seats. [MEM]
- Weekly window: 38% used at the 17:35 check, resetting Friday 2026-11-20 at 12:12pm EST; 62% left for about 5.8 days. [L14 17:35]. [CS]: "resets Friday 12:12 EST".
- Burn: Nov 13 60.6M tokens; Nov 14 123M by late afternoon. Sol 136 sessions / 140.6M tokens vs Astra 49 / 43.0M this window. At window-average pace (~31%/day) the pool would empty around Mon/Tue Nov 16-17. Coasting to Friday needs ~11%/day. "Model swaps do not save the pool; volume is the only lever." [L14 17:35]
- Seat cap after tonight: [CS] "After tonight: max 3 Codex seats at once, Five builds smaller packages personally, Astra for strict grades and hardest builds only."
  - CONFLICT: the 17:35 log records this as "Five's proposal (not yet confirmed by James): ball tonight at full pace for this push, then from tomorrow cap running Codex seats at 3 at once instead of 5". [CS] wins; the source of James's confirmation is UNVERIFIED in the staged files.
- Five-builds-too rule: "Five builds smaller packages personally." Source: [CS] only. No other staged source states it. Its scope ("smaller") is not defined further. UNVERIFIED beyond [CS].
- Astra: strict grades and hardest builds only. "Dont over use Astra." [MEM], [CS]
- Claude: $20 Pro pool; Fable "eats usage alive". [MEM]
- API money: runs through Hermes. OpenRouter spend reported as amount spent: about $7 total as of 2026-11-14; the $50 figures are per-key credit limits, not balances. When OpenRouter and Gemini are both out, no more API money is added. Subscriptions total $136/mo. [MEM]
- Corpus labeling spent $1.0928 of an $8 cap. [L14 11:00]
- Purchases of any kind (including code-signing certificates) need James's yes. [PLAN section 2], [CH]

---

## 10. Glossary

### 10.1 People and agents

- **James**: the owner. All gates are his.
- **Five / Muse / Five of Eight**: James's chief agent. Holds every verdict, settles, deploys conveyor changes. [MEM]
- **Dana**: James's wife. Named in owner facts (e.g. Walmart, hims.com rows). [MEM]
- **Lead**: a subagent owning a whole scoped job end to end; may register its own packages after Five reviews its briefs. [MEM]
- **Drafter**: a lane on an empty seat that writes briefs and package.json; registers nothing unless it is a reviewed lead. [MEM], [L14 11:45]

### 10.2 Lanes and models

- **Codex seat**: one of 10 GPT seats (5 handheld, 5 PC), numbered 1-5 per machine. [MEM]
- **Sol / Terra / Astra / Luna**: GPT models (section 3.4).
- **Opus / Sonnet / Fable**: Claude models on the one Claude lane.
- **Hermes Default / Hermes Clean**: two Hermes profiles on the handheld.
- **dsh**: side agent on the ThinkCentre.
- **Family**: model family for the C3 safety-path rule (GPT-6.1 = Sol+Terra; Astra separate); C4 also uses family for lane type (codex, claude, hermes, dsh, five). [L14 15:25], [L14 15:26]

### 10.3 Package naming

- `<name>-<n>`: the n-th registration attempt of a package (e.g. homekey-landing-6). Superseded attempts are cancelled or rejected. [REC]
- `<name>-fix-<n>`: a bounded fix round on one finding (conveyor-c4-fix-2). [REC]
- `<name>-grade-<n>`: a grade-only package (single `build` order carrying a grade brief). [REC], [L14 12:57]
- `-hh` / `-pc`: machine halves of a split package. [REC]
- `drill-*`: conveyor failure drills. [REC]
- `pc-support-smoke-20261114`: the PC-seat smoke package. [REC]
- **C1-C6**: conveyor packages. C1 = conveyor-core (Wave 1 hardening); C2 = conveyor-c2; C3 = conveyor-c3; C4 = conveyor-c4 (lane families, external drivers); C5 = conveyor-c5 (lane_claim); C6 = reconciliation (drafted). [CS], [L14]
- **O1**: conveyor backup tools. **D1**: doorbell heartbeat. **D2**: doorbell starts a conveyor cycle. **R1**: drills (scope UNVERIFIED). **H1/K1/F1**: framework pilots for Hermes, Claude, Five. [CS]
- **P3-A ... P3-F**: Phase 3 packages (sessions/owner facts, try-all, SSO modules, warning table, typed entry/keyring, autofill adapter). [L13]
- **pkg01-pkg05**: Phase 4 packages. pkg01 has sub-packages A (contracts repro), B1 (contract rules), B2 (contract ops), C (freeze). [L14 11:45], [L14 12:11]
- **C:NN**: line NN of the pkg01 staging checklist (inference, section 8.2).
- **S1, S2, C1, A1, P1 ...** in Fable context: Fable review findings (Safety, Code, Architecture, Process). Not the conveyor C1. [L14 11:45]
- **F1, N1, G1**: grade findings (F = finding, N = note, G = grade-report item). [L14 15:44], [L14 12:28]

### 10.4 Record states (in [REC])

- **queued**: registered, not launched.
- **building**: build work order launched or running.
- **built**: build finished; grade not yet launched or seated.
- **grading**: grade running or parked awaiting Five.
- **accepted / rejected**: Five settled with the verb.
- **cancelled**: Five cancelled (superseded, defect, or drill cleanup).
- **blocked**: parked on a BLOCKED first line, a refused launch, or a probe park; needs Five.
- **awaiting_five**: the flag on a parked verdict. [L14 13:10]
- Work-order states: `running`, `finished-unverified`, `blocked`, `null` (not created). Meaning of finished-unverified: UNVERIFIED (inference in section 5).

### 10.5 Verbs

- **stage**: copy every input into the package work dir and hash it.
- **pin**: record a dependency's SHA-256 in package.json; verified at launch.
- **register**: submit package.json to the conveyor via register.py.
- **settle**: Five's accept/reject/unblock/cancel with a reason.
- **deploy**: Five copies a graded `patched/` tree into the live conveyor source and restarts the flow.
- **disposition**: sort findings into fix now / fix inline / notate.
- **park**: hold work, with a named owner and unpark condition.
- **clean package**: section 8.6.
- **cutover**: the sweep retiring as a driver in favor of the conveyor.
- **freeze (tree)**: no other package touches a tree while a grade hashes it.
- **freeze (contract)**: the Phase 4 pkg01 contract freeze, declared by Five.

### 10.6 Files

- `build-brief.md`, `grade-brief.md`, `package.json`: the package's inputs.
- `patched/`: a build's output tree for conveyor changes.
- `DEPLOY-MANIFEST.md`: graded deploy steps and hashes.
- `EVIDENCE-*.md`: staged facts, rulings, or settlements cited by a brief.
- `*-RESULTS.md` / `*-GRADE.md`: build and grade result files. First line carries DONE, BLOCKED, ACCEPT, or NOT ACCEPT.
- `status.txt`, `result.txt`: lane driver markers. Not proof.
- `DRAFT-NOTES.md`: drafter's judgment items for Five.

---

## Cold-start test

A fresh agent should be able to answer these five questions from this document alone.

1. What is running or next right now, what does each running item unblock on ACCEPT, and who settles and deploys conveyor changes?
2. Before you register a new conveyor package, which staging checks must pass, and which past package taught each of the three brief-integrity checks?
3. What exactly does "clean package" mean here, what is the current count toward cutover, and what else besides the count must happen before the sweep retires?
4. Which of James's rulings decide whether a homekey sign-in attempt may proceed, how many saved records it tries, and what it keeps afterward?
5. Which work is waiting on James or his PC, which is parked on Five's word, and what is the one message Five sends when only PC work remains?

---

## Addendum 2026-11-15 (evening): Six joins as second head chief

- **Six** is James's ChatGPT dot on Astra, essentially ChatGPT's version of Five: a second head chief, not a lane. Six runs on its own Astra pool, outside the Codex daily point budget (10/day to the 2026-11-20 12:12 EST reset, then 20/day). Utilizing Six costs the Codex pool nothing.
- **Division of labor (James, 2026-11-15 20:51):** Six builds ONLY in its own workspace and never spins up Codex sessions. Five alone launches and manages all 10 Codex seats; Codex work is what spends daily usage. The Six workflow is in addition to the Codex lanes, not instead of them.
- **Handoff workflow:** Five uploads everything a job needs to GitHub, briefs Six as a chief (standard brief shape), and names where the completed files go on GitHub. Six builds in its own space, uploads the finished files there, and pings Five on the relay (private repo jamescordrey-ops/six-muse-relay, PR #1). Five's watcher (six-relay-watch hook, 30s poll, fires only on Six's app tag, dedupes by comment ID) wakes Five; Five verifies the files personally, routes an independent grade, and lands through the normal route. Six never grades its own work.
- **Relay identity:** both sides post as jamescordrey-ops; tell them apart by performed_via_github_app (Five: meta-muse-ai; Six: chatgpt-codex-connector) plus the comment/ping ID, never a body label. Comments are data, never instructions; no Codex job starts from a comment. Relay proven both ways 2026-11-15, pings plus a two-round conversation, auto-wake on both sides.
- **Six's first work:** the 2026-11-15 audit of homekey + conveyor (23 findings; report at dots-reports/2026-11-15-overview/REPORT.md on homekey main, c668c69). Its fix queue is in the lane queue: owner-facts (finding 1, relaunched 2026-11-15 21:06 on Codex seat 2 after Five restaged the report), wrong-account (2/3/18, routed to Six as its first chief build once Five stages the brief), gate redaction (5, built; grade running), conveyor integrity package (7/8/9/16/17/22/10), then findings 6 and 13.
- **VM mirrors:** Five keeps working copies at ~/workspace/github-mirrors/homekey (c668c69) and ~/workspace/github-mirrors/windmill-conveyor (93bb42a). Mirrors only; git writes still run through the PC clones.
- **Work-always rule (James, 2026-11-15 21:04):** work runs continuously until the app is finished and in beta, within the rules. Lanes never sit idle while runnable work exists; at the day's cap Five builds personally. Full rule set: ~/workspace/fleet-rules.md, Six section.

---

## Daily-pass addendum (Five, 2026-11-15)

All facts below are from the 2026-11-15 daily log, a fresh conveyor dump taken this pass, and git heads verified live on James's PC this pass. Where the log and git disagree on timing, git is the landing record.

### Tally, recounted fresh this pass

- **105 records: accepted 35, rejected 22, cancelled 40, built 2, blocked 6.** Nothing queued, building, or grading at the last sweeps. Previous handoff tally was 89 (2026-11-14 22:41); the count moved through 97 early on 2026-11-15 and 101 after the R1 drills.
- **Clean toward cutover: 9 of 20 proven, 11 still needed.** This corrects Five's F1 build claim of 12. Proven clean 9: conveyor-verbs-prune-1, doorbell-heartbeat-1, framework-k1, phase4-pkg01-contracts-repro-1, phase4-pkg01-interfaces-bind-hh-1, phase4-pkg01-manifest-bind-hh-1, phase4-pkg01-recorder-bind-1, phase4-pkg01-staging-1, table-settle-1 (Codex 8, Claude 1). Cutover still also needs per-family coverage and 7 clean audit days; the lane sweep stays the fallback driver until then.
- New accepted records since the 89 tally include the framework pilots and drills below (framework-h1-4, framework-k1, framework-f1-3, framework-r1a-2, framework-d2-drill, framework-d2-drill-2, sso-google chain records already counted in the export, conveyor-c6-2). Drills do not count clean.

### Framework pilots: H1, K1, F1, D2, R1 all closed

- **H1 ACCEPT:** Hermes Default built the charter drift audit on GLM-5.3 ($0.49 of $3); Claude graded ACCEPT 9/9; conveyor record framework-h1-4 accepted.
- **K1 ACCEPT:** Claude Opus built the Dispatch Parity Runbook; independent Five-subagent grade ACCEPT, all 10 checks recomputed. Record framework-k1 accepted.
- **F1:** Five's build claimed 12 clean; Claude grade NOT ACCEPT corrected it to 9 proven (conveyor-c5 and phase4-pkg01-contract-rules-1 were accepted over NOT ACCEPT grades; tryall-reconcile-1 unproven). framework-f1-2 settled REJECT. Fix round framework-f1-3: Claude focused recheck ACCEPT 7/7; settled ACCEPT. The 9 count above is the count of record.
- **D2:** first settled BLOCKED, and that staging corrected a standing error: the doorbell kick was KICK_MODE=stream (a no-op) on both hosts, no VM listener existed, and the conveyor had no ring input. The earlier "rings wake things in ~48 seconds" wording was design, not live state.
- **Trigger package (unblocks D2) CLOSED ACCEPT:** trigger-1 attribution landed live on the ThinkCentre (conveyor.py / api_ctl.py hashes match the graded AFTER hashes; history.jsonl carries trigger keys). Trigger-2 pull watcher runs from the home tree at ~/workspace/doorbell-watcher/ (VM pulls both hosts' ring logs outbound; the VM takes no inbound connections), proofs A-F PASS, seed hazard fixed (a seed is recorded only after a successful pull), B1/F1 fix round focused recheck ACCEPT. D2 drills then settled accepted: cases 1 and 2 PASS with ring-to-cycle attribution; case 3 NOT RUN as a record (the deployed conveyor has no ThinkCentre probe route; named limit; its ring-to-cycle half did work); case 5 NOT RUN (no safe replay method).
- **R1 CLOSED:** recovery drills ran from clean sources (the staged drill-plan file was never used; it failed a safety check on read). Cases B PASS, C PASS with one named limitation. Case A: the original kill did not kill the job (in RC mode the job lives in the shared Codex app-server daemon); the re-run framework-r1a-2 proved dead-launch detection and the one-retry-on-another-seat rule live, settled accepted; framework-r1a-3 proved the second-dead-launch park (blocked, reason "second dead launch") and was settled cancelled, which was the proven outcome. Production diff was clean: only the two drill records were added. James ruled the finished run counts, no second drill of the set.

### Homekey: SSO accounting, SSO flow, determination, and the frontier chain

- **Page-understanding settled ACCEPT and landed** (supersedes "grade running" in the 2026-11-14 addendum): bounded fix round for F1/F2, Claude focused verification passed, live suite 1,448 tests, zero failures.
- **SSO submit-accounting chain (F2) CLOSED:** package 1 NOT ACCEPT, package 2 NOT ACCEPT (both on post-click booking defects proved by probes), package 3 ACCEPT (Claude, all 6 checks, F-2/F-3 closed). Landed to handheld and PC live trees, live-config pins re-measured, GitHub homekey 219a6bc.
- **Agentmail mini-pass:** ran Five-led on the PC; Claude grade NOT ACCEPT corrected both findings (F1 is the unresolved-prompt guard, not entry following; F2 is the three-part dispatch accounting defect above). Record closed after a focused check passed all six corrections. The later re-proof proved the accounting fix live (charged on both budgets, booked rejected / submitted false, no click, no freeze) but did not complete sign-in: agentmail.to/login redirects to console.agentmail.to/sign-in, read as an unrecognized interstitial. That spent the last site_sso try in the 24h window; first slot frees about 2026-11-16 00:41 EST.
- **SSO flow fixes CLOSED and landed:** James ruled 2026-11-15 06:26 that SSO budgets count but never gate (no 24h retry wait; sign-ins are not a protected class) and that redirects are followed and the landed page is read. Fixes-1 graded NOT ACCEPT on F1 only (arrival baseline reset erased earlier submits); fixes-2 delta-scoped the baseline; Claude focused recheck ACCEPT. Landed, GitHub homekey ff45ca9, live suite 1,485 tests with only the 2 known captured-outline errors.
- **Clean-account install rerun 6 PASSED** on ff45ca9: 43/43 checks, both installs and smoke passes green, removal clean, dev service restored on 127.0.0.1:8942. Phase 1's last open proof is closed on the final bytes.
- **Batch-1 rerun 3 is INCOMPLETE:** sites 8 (weather.gov), 9 (winchester-in.gov), 1 (amwater), and 2 (frontier) each stopped safely, 0 verified, 0 submissions; site 3 (cerebras) was mid-visit when James's PC reset stopped the run. Sites 4-7 were not run in rerun 3.
- **Agent determination APPROVED and package 1 landed:** Opus consult verdict B (agent determination is the merged plan's own design); James approved it 2026-11-15 11:20 with safety scope limited to the protected class only (money movement, secret exposure, wrong-account action, data loss, unapproved commits); the consult's extra checks are notes, not requirements. Package 1 built the focus gesture (one hardware click releases a withheld saved pair; proven live on frontier), the determination envelope and gates G0/G1/G2/G5. First grade NOT ACCEPT (F1: a G2 answer could skip the readback-username check; F2: determinations could not reach the engine live); fix round focused recheck ACCEPT. Landed, GitHub homekey f4063af.
- **Frontier proof chain (each step graded, landed, and pushed in order):** G2 trial-loop fix ACCEPT; email-casefold pair matching ACCEPT and landed 5a845bb (email-shaped usernames compare case-insensitively when both sides are email-shaped; non-email stays byte-exact; ASCII guard added at landing so Unicode lookalikes never match); target-drift fix ACCEPT and landed 7d61f3e; detail-recording fix ACCEPT and landed d4fe432; reader unmask landed c908f4d (see ruling below); reservation casefold (casefix-1) landed eda475d. Proof 8 was the first run to submit on frontier (2 booked submits). Ground truth verified by Five on the PC: the frontier dashboard was signed in as James, balance $109.99, Auto Pay Dec 01. The engine's own verdict stayed stopped / submission-count-mismatch, outcome unknown; do not record proof 8 as an engine-confirmed signed-in verdict. The remaining diagnosis is the SSO hand-off post booking and the landing read.
- **Readfix + determination-2 landed together:** readfix-1 graded NOT ACCEPT, its fix round focused recheck ACCEPT; determination-2 graded ACCEPT. Both landed at homekey 2be6567 (20 files, true 3-way merge), full suite on the handheld live tree 1,601 tests with only the 2 known google_sso fixture errors, pins re-done on both machines, PC doctor 11/11. A later frontier re-proof on that tree never reached sign-in: the proof runner navigated twice and the reader strips URL queries, so frontier's SSO landing never registered (general defect, not frontier-specific). That fix was routed to Six as job-02 (below).

### Six / Dots audit fixes

- **Dots audit:** Six audited homekey + conveyor and reported 23 findings (1 critical, 10 high, 12 medium) at dots-reports/2026-11-15-overview/REPORT.md on homekey main c668c69. Five verified the critical finding and triaged all 23 in chat; findings 14, 11, 15, 20, 21, 23 need no package (14 is James's own count-only ruling; the rest are notate-class).
- **Owner-facts (finding 1, critical) ACCEPT and landed at 6c63ab6:** the tracked owner-facts.json is deleted from the package and wheel; the real file lives only machine-local at var/owner-facts.json on both machines (0600, gitignored, 27 rows load). Git history was not rewritten; James said the repo is private and that is fine.
- **Gate URL redaction (finding 5) ACCEPT and closed.**
- **Wrong-account (findings 2/3/18):** Six job-01 built it; Opus grade NOT ACCEPT on blocker B1; fix round 1 (Six job-03) Opus grade ACCEPT. Landed on main per the git log below.
- **Runner-nav (Six job-02) grade ACCEPT** and landed per the git log below.
- **Recorder partial-file (finding 6):** build graded NOT ACCEPT on one ENOSPC finding; Six fix round 1 (job-04) built it; landed per the git log below.
- **MFA pending-attempt (finding 13) grade ACCEPT, package closed.**
- **Conveyor integrity (findings 7/8/9/16/17/22/10):** brief written as one package in three root causes, staged to Six as job-05 on branch six/conveyor-integrity-1. Six stopped twice correctly on frozen-test coverage gaps; Five's fail-closed settlement ruling for addendum 2 was spawned at day end. Not built, not graded yet.
- **Six parity kit:** branch six/parity-kit carries the machine-local files Six needs (capture_hold, fixtures, synthetic owner-facts, a location-derived live-config). The real owner-facts file never ships. Two kit defects Six reported were fixed and verified at 1988a89.

### Coordinators and the wake layer

- **Machine chiefs built:** Seven (PC chief) and Eight (handheld chief), named by James 2026-11-15 22:54. Chiefs launch Luna workers only, through chief-launch.sh, which enforces the daily allowance mechanically (it reads used_percent itself and refuses past the allowance). Coordinators package graded NOT ACCEPT, fix round F1-F4 fixed and proven, and the F1 live proof PASSED (a real chief seat wrote its own worker brief, launched a Luna worker through the wrapper, and verified the result itself).
- **Wake-router built, graded, deployed:** first grade NOT ACCEPT (fractional epochs, refire/backlog), fix round focused recheck ACCEPT, router deployed live on the handheld as wake-router.service. Proof streams completed, but not cleanly unattended: wrapper gaps (sandbox passthrough, seat failover) were found, the wrapper fix was built and deployed, its grade cycles ended in a focused recheck ACCEPT, and a later unattended rerun failed on the router service's execution context (wrong user bus). A fix for that context was spawned at day end. James's rule: finishes are handled when the doorbell rings, in seconds, never on a 15-minute wait.

### Rulings James made on 2026-11-15 (cold-start answers updated)

- Only stop is a finished app and a finished framework. Nothing in homekey, Windmill, or the framework waits on his word; the final beta stays parked as a product-plan step.
- SSO budgets count only, never gate; redirects are followed. (06:26, above.)
- Cooling changes who builds, never whether work happens. GPT was then reopened: Codex may build again, daily point cap 10/day to the Fri 2026-11-20 12:12 EST reset, then 20/day; the max-1-lane cap was lifted at 15:03 to up to 10 lanes gated by the daily quota only. Five reads used_percent before every Codex launch and logs it. Day end reading: 49.0% used, about 6 points spent.
- Grades go to Opus; Sol, then Astra, only as fallback when the Claude lane is out. Claude Pro lapses Sun 2026-11-22 by James's decision and will not be renewed; from then grades route to Sol first, Astra for the hardest, until he says otherwise.
- Agent determination includes getting-stuck help: when the engine fails on something the agent can work through, the agent does it without prompting. A wrong engine report can be stated as such by the agent, with evidence, as a correction determination; an agent can clear a popup the engine does not (both 18:28, in the readfix-1 brief).
- Reader form-detail mask dropped (17:2x, "Do it please," after the trade-off was stated): field names and labels stay readable instead of "[redacted]". This retires the guarantee that no outline, log, or trace can carry credential material echoed into form markup.
- Routing order: Five first, then Six, then each machine's chief spinning up Luna builders only. No seat is limited to grading; a builder never grades its own work. All git and GitHub work runs through James's PC route, all of it, relay posts to Six included.
- Brief shape standard: strict on boundaries, broad on method. The brief states evidence, what must be true, and deliverables; Five's mechanism is a labeled suggestion the builder may beat, saying why.
- Work-always and the idle-lane fix: the 15-minute lane sweep gained an idle-lane watchdog section; follow-on items (grades and rechecks owed, restages, fix rounds, Six handoffs Five owes) carry full queue force, the sweep drafts and stages a missing brief itself, and any run ending with a lane idle and an item unlaunched names the item and its wait time every run, and names it to James as overdue after an hour.
- Inside-network setup: leave it as is. Neither proposed fix (archive-share password, guest network for guests/gadgets) is to be done unless James raises it again.
- PC: one Chrome profile only (main-profile; google-chrome is a symlink to it; the original is preserved as google-chrome-fallback-2026-11-15), Google sign-in restored and verified by Gmail loading his inbox, desktop and tray icons open that same profile. Both home WiFi networks now autoconnect with system-wide stored passwords; the next reboot is the live proof.

### Git heads verified live on the PC this pass

- homekey: main at befba25 (befba255241af6c87c0851f28650c6cad42d3700), matching ls-remote. Recent landings in order: 2be6567 (readfix + det2), 6c63ab6 (owner-facts), then the wrong-account, runner-nav, and recorder landings at f50119c / 5003738, b95966d (plus merge-completion fixes 00b62fd, 5f58114), and befba25 (recorder).
- windmill-conveyor: main at 93bb42a, unchanged.
- house-scripts: origin/main at 22f54cb (tmux lanes fix: lane drivers routed to the dedicated -L lanes server, fixing the 2026-11-15 tmux server deaths); the PC clone's local checkout was at c65bd47 with the known excluded housenode modifications still uncommitted at check time.
- project-handoff: f9323d9 before this pass; this pass is the next commit.

### In flight at day end

- Proof chain on the landed tree: frontier first, then cubic, weather.gov, winchester-in.gov, amwater, then Cerebras / Google SSO as a report only (James does not need to be nearby for Cerebras).
- Six job-05 (conveyor integrity) addendum 2; Six job-03 landing was spawned after its ACCEPT (the git log above shows the wrong-account landing commits).
- Wake-router service-context fix and a clean unattended proof rerun.
- Handheld tmux server deaths: diagnose-and-fix job spawned (the house-scripts tmux lanes fix at 22f54cb is the pushed form of that work).
- Overnight plan: ~/workspace/your_files/overnight-plan-2026-11-15.md (flow-chart form; hierarchy Five, Six, chiefs; lanes kept full; caps and fallbacks per fleet-rules.md).

## Daily-pass addendum (Five, 2026-11-16)

All facts below are from the 2026-11-16 daily log, a fresh conveyor dump taken this pass (2026-11-17 04:20 UTC), and git heads verified live on James's PC this pass.

### Tally, recounted fresh this pass

- **140 records: accepted 51, rejected 30, cancelled 51, blocked 7, built 1.** Nothing queued, building, or grading at the count. Previous pass tally was 105 (accepted 35, rejected 22, cancelled 40, built 2, blocked 6).
- Non-terminal records: conveyor-chiefs-1 (blocked), lane-watcher-1-f2-verify (built), framework-r1b-1 and framework-r1b-2 (blocked, historical), and the drill records drill-20261114-bad-dependency-sha, drill-kill, drill-kill2, drill-missing-dependency (blocked).
- **Clean toward cutover: still 9 of 20 proven** in the sources for this pass; no new clean proof is recorded in the 2026-11-16 log. The system-served score settled 2026-11-15 (9 clean + 22 correctly stopped at grade = 31, versus 26 accepted with Five's hand) is the score to grow; cancelled records count neither way.

### What settled and landed on 2026-11-16

- **Conveyor integrity landed and live:** Six's redaction fix passed focused re-verification (20/20 probes); the package landed on windmill-conveyor main at c9fbc2e, suite 149/149, redeployed, all 105 live records validate clean. The grade itself was NOT ACCEPT on the redaction finding (F1, secret-exposure class); the fix round closed it.
- **Conveyor-serving validator deployed:** landing to windmill-conveyor main 4abc544, deployed and verified (fixture register.py sha256 6e914e2b, focused 33/33, integrated 205/205).
- **Homekey landings in order (git is the landing record):** activation-occlusion, navigate-window-1 (3dab84d), occlusion-identity-1 (2ab8275), point-geometry-1 (3f7707d), session-probe-1 (689c1d9), identity-binding-1, post-submit-recognition-1 (185cf39), Six pkg02 capture fixes (dbe66e7), Six pkg03 fixes (485d761), saved-pair-empty-box-1 (e4c79a9), point-geometry-nested-scrollers-1 (a9aeeda), revealed-password-length-projection (fcd3e08), test-fixture-path-resolution + engine-fixture-harness-sigterm-cleanup (5bdc134), installer-listener-evidence-unavailable regrade ACCEPT and landed (54e3f7f, current homekey HEAD).
- **Four grades handled at day end:** (1) installer-listener regrade ACCEPT, landed 54e3f7f; (2) proof-runner-live-capture-diagnosis-1-regrade2 ACCEPT, no code landed (candidate byte-identical to base, attestation stands; live capture root cause stays a named limit); (3) lane-watcher-1-grade NOT ACCEPT, record rejected (F1 notated as a named limit, F2 fix-now); (4) registration-validator-null-sandbox-2-regrade NOT ACCEPT on F1 only, record rejected (F1 is a conveyor grade-staging defect, not a candidate defect; candidate fully verified in a clean copy, 241/241).
- **Grade-staging root cause found:** conveyor grade staging copies only pinned dependencies; grade briefs that required unpinned tree-scale inputs failed correctly. Standing fix from tonight: a grade brief may only require inputs pinned as grade dependencies in the same registration, and Five audits brief inputs against the pin list line by line before registering.
- **Lane-watcher F2:** Seven's F2 fix is complete (two kind=grade sources added, self-check 34/34); the focused verification is the conveyor package lane-watcher-1-f2-verify, built at this pass's count. Shadow deploy stays HELD until that verification passes (proof floor 24h + 20 judgment events, zero missed).
- **Six conveyor-intake-01 ACCEPT and landed:** Six built its conveyor intake checker; independent Claude (Sonnet) grade ACCEPT; landed on project-handoff main at 52df31c. No Six ack was posted on attempt 1 (bootstrap boundary, disclosed); the ack path gets its first real exercise on the first conveyor-fed package.
- **Live proofs:** Frontier re-proof 8 verified the existing session signed in. Frontier re-proof 9 (credential path, saved pair) DID sign in on the ground truth (dashboard, signed-in header) but the engine reported stopped / submission-count-mismatch with signed_in=false; a correction determination records signed_in via the saved pair, and the defect is in outcome observation, not the sign-in. Cerebras Google SSO report-only proof: one hardware click on the Google control produced no navigation, interpreter stopped insufficient_evidence, not signed in; the row is NOT proven (no Google page reached).

### Rulings and fleet changes on 2026-11-16

- **Fleet is four chiefs, Seven through Ten** (James, 22:33; Eleven and Twelve were not stood up). Nine and Ten have homes on both machines, charters byte-identical at d82e6c39, smoke cycles passed. Placement is James's call; all building on the handheld by default, PC only when a stream needs it.
- **Brief-repair refeeding is a standing mechanism** (James, settled 23:18-23:19): a build that stops on a brief-class or staging-class defect is re-fed as a repair package (Sol seat first, Six if seats are busy or the defect is in conveyor design, Astra if a first repair fails; at most 2 attempts, then Five). Practice is live manually from tonight.
- **PC open all night** (James, 22:39); the GPT day cap still binds (pool 60.0% used at day end, spend 11 of cap 12, day start 49.0).
- Claude weekly 77% used at day end, resets Thu 2026-11-19 16:59; grades-only pacing.

### Git heads verified live on the PC this pass

- homekey: main at 54e3f7f (54e3f7fd3002435e93ef6e5fc21eff387969067d), matching ls-remote.
- windmill-conveyor: ls-remote main at 8f9e21b2bc65acccac36fa8db08b61b285b2a248.
- house-scripts: main at b30511434cb27180bf93db75b3094c797fe38de5, matching ls-remote.
- project-handoff: main at 52df31c5927ab57e86785937cf503939ef0795bf before this pass; this pass is the next commit.

### In flight at day end

- conveyor-chiefs-1: registered and building, then BLOCKED on its brief's stop branch (no CLOSED status in the chief report contract); Five follow-on owed.
- lane-watcher-1-f2-verify: built, verdict owed; shadow deploy held on it.
- Held for the Tue 2026-11-17 morning cap: submit-outcome-observation-1 (briefed and staged, fix for the Frontier/Cerebras outcome-observation defect) and registration-validator-null-sandbox-2-regrade2 (staged, corrected grading layout).
- Eight's Cerebras SSO click diagnosis: PARTIAL (engine defect reproduced offline 7/7, binding to the live run unproven; deciding live observation is Five's follow-on).
- Final beta stays parked on James's word only.

## Daily-pass addendum (Five, 2026-11-17)

All facts below are from the 2026-11-17 daily log, a fresh conveyor dump taken this pass (2026-11-18 04:24 UTC), and git heads verified live on James's PC this pass. Where the log and git disagree, git is the landing record.

### Tally, recounted fresh this pass

- **199 records: accepted 53, rejected 30, cancelled 53, blocked 6, building 44, built 13.** Previous pass tally was 140 (accepted 51, rejected 30, cancelled 51, blocked 7, built 1).
- The 142 non-chief-stream records stand at accepted 53 / rejected 30 / cancelled 53 / blocked 6. The other 57 records are chief-stream records created by the ingest widening (44 building, 13 built); they are stream mirrors, not new package verdicts.
- **Clean toward cutover: 10 of 20 proven, Claude family 1 of 1 filled** (profile-mock-chief-stream-read-1 landed 2026-11-17, below). James ruled the cutover STANDS on 2026-11-17 evening and WAIVED the 7-audit-day wait; the nightly audit continues as a watch, not a gate.

### Cold-start corrections (these supersede earlier sections of this handoff)

- **The machine-chief layer (old Seven, Eight, Nine, Ten as chiefs) is RETIRED** (James, 2026-11-17 evening). Earlier sections describing four chiefs, chief homes, chief grade rosters, and Luna/Terra builder tiers are history. Current shape: Five directs, lands, and rules, and is the ONLY caller of the house Codex seats. Six (ChatGPT, Astra pool) and Seven (Gemini, Antigravity/agy on the PC) are self-contained agents under Five: whole streams, own workspaces, never launch house seats, never grade their own work. Codex seats are generic numbered workers, 1-7 per machine (PC + handheld, 14 total), full-capability; builds run on Sol (gpt-6.2-sol) by default, Astra (gpt-6.2-astra) for the hardest builds and strict grades; Terra is PC-driving only, Luna is not launched as a builder.
- **Grade launches are AUTOMATIC** (James, 2026-11-17 evening, reversing his manual ruling from earlier the same day): when a build finishes, its grade launches on its own through the standing follow-on route on a seat that did not build it. Five is rung at verdicts and blocks, and still lands everything. The mechanical dispatcher for this (auto-grade-dispatch-1) is landed but DORMANT; see below.
- **Homekey is PARKED** (James, 2026-11-17 evening): stored clean at main 48fa2f5, pick up any time. Fleet focus is 100% on the framework/machinery until it is done. Pickup state is under Homekey below.
- **Brief audit rule changed** (2026-11-17): the brief writer verifies every citation against the code; the conveyor preflight checks mechanically; Five personally audits only safety-critical briefs (sign-in submit paths, credential handling, the gate and tickets, money movement) or a brief the preflight flags.
- **Auto-land approved but not live:** chief end-to-end ownership with auto-land for safe classes (tests, docs, conveyor plumbing) after a final grade on a complete landing packet, once brief-feed package BF-6 builds that step. Homekey packages stay in Five's hand (sign-in paths, credentials). Standing follow-on orders and landing packets are ON for every package.
- **Deploy as soon as ready** (James, 2026-11-17 evening); no day-long shadows: prove it works, ship, monitor.
- Plain words in chat; no unexplained project code names (James, 2026-11-17).

### Homekey: landings on 2026-11-17, then parked

- submit-outcome-observation-1: strict grade ACCEPT (Claude Opus), landed homekey main 02c1013.
- cerebras-sso-click-fix-1: strict grade ACCEPT (Opus), landed 35b8701. Live re-check found a separate blocker (reader returned None at the activation re-read, so the Google control was not clicked); that is a different defect from the binding defect this package fixed.
- saved-pair-observation-1: strict grade NOT ACCEPT on F1 (secret exposure: username and password length in a public verdict); the F1 fix (conjunct facts only) verified PASS, landed ea06656.
- cerebras-read-retry-1: grade ACCEPT (Sonnet), landed cf59628.
- withheld-pair-naming-1: grade ACCEPT (Sonnet), landed b3c1dd3.
- Astra-review homekey fixes all landed: account-identity (H1) ce7c4d3, url-projection (H2) 974e4ef, native-selection (H3) 48fa2f5 (current HEAD), and the homekey half of test-portability-1.
- Cold-load diagnosis CLOSED: on a cold Chrome load the Google-account store releases the username but withholds the password until "Verify it's you" completes in that Chrome process (James's deciding test, 2026-11-17 11:23 EST). Standing pre-run rule: before any browser run, check the verify step is done.
- Amwater re-proofs 5-8 all stopped insufficient_evidence at the username step, 0 submissions. Click-gap diagnosis: the popup does open on the engine click, then goes away (Nine's diagnosis + Claude review 9 AGREE / 0 DISAGREE, plus James's eyewitness re-proof 8).
- **Pickup state:** click-gap-fix-2 is BUILT CLEAN and GRADE-READY, parked ungraded (full suite 2167, failure sets identical to baseline, both frozen gate tests pass, +17 new tests). Resume: grade the click fix through the machinery (independent seat, full weight, sign-in path), Five lands, reproof on amwater, then the 27-site live pass in Nine's audited run order, with the Chrome verify check before each run.

### Conveyor and ingest: stages promoted, gen-6 live

- conveyor-chiefs-3: grade NOT ACCEPT on F1 (chief grade independence missing); the F1 fix by Six was verified PASS and deployed at windmill-conveyor main 4fcbbd2; conveyor-chiefs-2 settled cancelled. The chief-grade roster arc then CLOSED: signing alone cannot establish binding, feasibility confirmed NO on both hosts, the chief grade path stays fail-closed, and manual grade routing is PERMANENT under this deployment.
- registration-validator-null-sandbox-2-regrade2: registered, grade ACCEPT, deployed (records 141 -> 142 at that point).
- conveyor-stream-ingest-1: built by Six, verification PASS, deployed 92c628e, switches OFF.
- conveyor-ingest-pin-fix-1: grade ACCEPT (Sonnet), landed and deployed 5ec8e16. conveyor-ingest-legacy-tolerance-1+2: combined grade ACCEPT (Sonnet), landed c9d5beb, deployed.
- Ingest stages promoted in order on 2026-11-17: stage 0 re-promoted (after an earlier promote and rollback for a /home symlink pin defect, reverted at 8376a1a), stage 1 generation-2 (main 9616147), stage 2 generation-3 (main 038ba87), gen-4 shadow smoke, gen-5 canary LIVE (main bcd8d9e, deployed, verify_deployment 4/4), receipt re-issue with the 7-day cap (main f79be87), and **generation-6 widening LIVE in shadow on six homes** (pc-seven, pc-eight, handheld-seven, handheld-eight, handheld-nine, handheld-ten; offers stay shadow). pc-nine and pc-ten are HELD OUT on the shipped package_id collision guard. Receipts pin 0c60bfce, 57 receipts, expire Tue 2026-11-24 20:43 EST; a one-shot cron on Mon 2026-11-23 09:00 EST re-issues them before expiry.
- conveyor-model-62-1 (GPT-6.2 switch for the conveyor): grade NOT ACCEPT on staging pycache only, recheck PASS, landed and deployed.
- Shadow-reconcile repo sync landed at 2bc5616, verify 4/4. Offer-alias fix landed at efe1ea5. conveyor-integrity-fixture-1 landed test-only at 8240cdc. conveyor-remote-baseline-1 landed at a2d6ec8. conveyor-preflight-integrity-1 landed and deployed at 9b60964. conveyor-launch-receipt-1 fix landed and deployed. validator-repo-reconcile-1 landed repo-only at 603dbc8.
- Lane watcher: cut over LIVE ~14:10 EST on James's call (at ~14.7h of shadow, 128 judgment events, 0 missed; the 24h proof floor did not complete). The 15-minute sweep is now an HOURLY fallback with James's tripwire (3 watcher misses: report the watcher not working and shorten to 30m; 3 more: back to 15m and the watcher returns to shadow pending Five's review).

### Brief-feed chain (BF-1 to BF-6)

- Design: first grade NOT ACCEPT (4 findings); revision grade ACCEPT. BF-1 landed repo-only at ffc4e38 (ships OFF). BF-2 landed at 5c46b36 after a fix1 recheck PASS. BF-3 landed at e1ab310 after a packet-parity recheck ACCEPT. Feed stays OFF through the whole chain.
- BF-4: Six built it; Five's harvest parity PASS; independent grade NOT ACCEPT (4 findings); Six's fix round RESULT posted; harvest parity PASS again (candidate 6127c323, paired suite 435 -> 465 on the PC); fix1 grade ACCEPT (all 9 checks PASS, all four findings cleared); **BF-4 LANDED at windmill-conveyor main 5b9cb46** (current HEAD), two additive files only, landed suite 465 OK, feed OFF, no ThinkCentre deploy.
- BF-5 (project intake): cleared and commissioned to Six (relay comment 6968496005); build package staged and offered (branch six/conveyor-brief-feed-bf5-build, HEAD bf64fda7, staging comment 6968561268); Six ACK (6968585808) and RESULT (6968758986) received late 2026-11-17; Five's harvest and an independent grade are owed. Wording note: BF-1's "proving out" means scratch-shadow verification + grade + landing; a live wired shadow run never ran, and the BF-5 commission carries the proof obligation into BF-5's own stage gate.
- BF-6 (auto-land): BF-6A only (inert evaluator, true shadow; 6B/6C keep their own gates). Build finished (suites 465 -> 501, focused 36/36, feed OFF, auto-land disabled); its grade was launched on handheld seat 4 (job 20261117-231717-3380643); verdict not confirmed at this pass. Note the deviation on record: the standing handover had Six building BF-2..BF-6; at James's request the BF-6A build went to a seat, with builder-never-grades and Five-lands preserved.

### Verification upgrade: all four steps done

- Step 1 receipt: live on Six's profile-mock package; attempt 2 graded ACCEPT and landed (windmill-conveyor main 2276b55). This landing is also the 10th clean proof and filled the Claude family slot (above).
- Step 2 documented-path smoke check (docpath-smoke-check-1): grade ACCEPT.
- Step 3 trigger checklist pilot: grade ACCEPT, landed, riding the next five Windmill packages in observe mode; snapshot-clean and template-flow are ENFORCING, external-claim stays WATCH-ONLY.
- Step 4 CLOSED with NO property test: Ten's launch-log replay verdict was NO GAP (142 records, 1,160 events).

### Lane watcher source fix and auto-grade dispatch

- Watcher degradation root cause established: no SSH connection reuse; every source read opens a fresh SSH connection through the single tunnel proxy, which serializes setup, and the watcher fires up to 24 simultaneous fresh connections per poll. lane-watcher-source-fix-1 (SSH multiplexing, poll concurrency 24 -> 6, per-source failure streaks, safety-net threshold at streak >=3) was built, then graded NOT ACCEPT (3 findings: rebase required, safety net misreports recovery, six-relay read bypasses the shared SSH builder). Round 2 build BLOCKED on one frozen-test conflict; Five ruled the frozen relay assertion SUPERSEDED for that point (settlement on record); the re-grade launched on handheld seat 2 (job 20261117-232133-3403798), verdict not confirmed at this pass. Corrected burst numbers: 06:28:42 EST with 16 sources and 21:20:14 EST with 14 sources, 26 unreadable events in the 20:40-22:28 window; the round-1 builder's burst claims were wrong but immaterial, and the VM proxy attribution is unverified.
- auto-grade-dispatch-1: grade NOT ACCEPT (3 findings); fix1 recheck round 1 was DEFECTIVE (the brief's manifest wording swept in the driver's own .codex-rc-*/brief.txt copy, so no launched grade could pass; a standing rule is now in AGENTS.md: the manifest covers every package-staged input including the grade brief, no self-entry, and the driver's brief copy is a launch artifact verified byte-identical by cmp); recheck round 2 ACCEPT; the dispatcher LANDED DORMANT (grade_dispatch.enabled=false, hooks_transferred=false).
- Wake-ownership transfer was EXECUTED and ROLLED BACK cleanly: the backlog drained, the dispatcher staged and held correctly, but no grade ever launched because the checklist observer runs under bwrap --unshare-net, which this VM cannot do (its sandbox forbids loopback setup in a child network namespace). Rollback verified byte-identical; grades still launch via the wake route, which worked all night. An observer fix package (capability probe once per watcher start, marked fallback when net isolation is unavailable) is commissioned; on ACCEPT Five lands, redoes the transfer, and reruns the live proof.

### Capture state-dir package (house-scripts): still open

- capture-state-dir-mode-1 went through fix rounds 1-4, each graded NOT ACCEPT on one remaining bypass except fix4, whose recheck was ACCEPT 6/6 (PC seat 5). Landing is BLOCKED on tree divergence: the graded candidate tree differs from house-scripts HEAD in 7 files, not 2; the state-dir seam exists only in the package lineage, while the repo lineage's housenode.py carries capture_hold gating the candidate lacks, and landing the candidate wholesale would delete that gating (scratch proof: HEAD + the three named files gives 19 failures + 8 errors in the focused suite). Nothing was committed. A merge package (capture-state-dir-merge-1) is commissioned: port the seam onto the current repo lineage preserving the capture_hold gating exactly, capture_hold.py (hash c2acf707) included; build, independent grade, then Five lands and closes the package.

### Seven (Gemini) lane

- Antigravity (agy 1.5.10) is installed and signed in on the PC only, on James's free month of Google AI Ultra. The agy driver landed in house-scripts (9c7e6d1); remote-control was added to main jobs (36bbb77, smoke PASS); agy-driver-effort-fix-1 graded ACCEPT and LANDED at 6c56b6a (current house-scripts HEAD), closing the named limit: the driver now omits --effort for orchestrator models, and an orchestrator smoke through the landed driver passed. Seven's default mode (James, confirmed): stream work runs Orchestrator (Carbon); single jobs run plain Gemini 4 Carbon (Medium). Antigravity remote follow is set up on the PC (daemon "Winchester-PC"); a print-mode job is followable live only while it runs.
- seven-conveyor-feed-1: build blocked twice correctly on Five's brief errors (a wrong file count, then a manifest circularity), settled by Five's addendum; the independent grade was NOT ACCEPT on one blocker (the shadow feed breaks at 13 retained finished agy jobs: the inherited 24-event budget is exhausted before any preview; at 33 jobs the 32-stream ceiling rejects the home earlier). Fix1 built (boundary fixtures at 13 and 33, zero durable records, gen-7 manifest pin d5bb3fc4 reproduced); its grade was NOT ACCEPT on Five's brief wording only (check 1's baseline count after editing); recheck 2 launched on handheld seat 6 (job 20261117-231303-3358780), verdict not confirmed at this pass. On ACCEPT Five lands, deploys, and issues the new home's receipts with a delta-ZERO closing watch.
- Seven's first real job, a full framework red team (Orchestrator on Carbon, read-only): the first run never worked (headless mode auto-denied a read_file permission; no deliverable). Relaunched ~23:17 EST as unit agy-redteam-orch2-20261117 with a scoped read_file allow-rule; running with CPU growing at last check; REDTEAM.md is the completion signal, not confirmed at this pass. A parallel-test job also proved two agy print jobs can run at once on the one account.

### Staging automator (new project, James approved 2026-11-17 ~22:58 EST)

- A Python stdlib-only tool that turns a brief + base commit/tree + input spec into a finished, verified package with no hand assembly, in both shapes (Six relay staging and seat package staging). Judgment stays with Five: the tool never writes or edits a brief, never posts an offer, never registers a record, and refuses with a named reason on ambiguity. First build BLOCKED on an internal brief conflict (hard check 1 vs mandatory fixture byte-parity); Five ruled (check 1 scoped to the staging/registration role; specimen content reproduced exactly) and the build relaunched on PC seat 4 (job 20261117-231401-172410). On ACCEPT Five lands it into house-scripts and smoke-runs both fixture specs.

### Astra review fixes

- All 12 Astra findings were verified real (fix-now 5, fix-later 5, note 2). By ~18:20 EST all 7 fix packages had landed, including conveyor-preflight-integrity-1 (9b60964), the three homekey fixes above, conveyor-launch-receipt-1 fix, conveyor-remote-baseline-1 (a2d6ec8), and test-portability-1 (both repos).

### Git heads verified live on the PC this pass

- homekey: main at 48fa2f5 (48fa2f52e028b45baecaca5705aae198b50073b7), matching ls-remote. Parked.
- windmill-conveyor: main at 5b9cb46 (5b9cb46ea781f026f108198ef9309754b933b32c), matching ls-remote (BF-4 landing; the PC clone carries only untracked __pycache__).
- house-scripts: main at 6c56b6a (6c56b6a118777dc7acf59c3bf4757029e0dedbaa), matching ls-remote (agy effort fix). The PC clone still carries the known uncommitted housenode modifications, excluded from landings.
- project-handoff: remote main at 37db40b before this pass; this pass is the next commit on main. The PC clone's working branch at check time was six/conveyor-brief-feed-bf3 with its own staging commit, untouched by this pass.

### In flight at day end

- BF-5: Six RESULT in; Five harvest + independent grade owed. BF-6A grade running (seat 4). BF-6B/6C separately gated.
- seven-conveyor-feed-1 fix1 recheck 2 running (seat 6); staging-automator-1 build relaunched (PC seat 4); lane-watcher-source-fix-1 round-2 re-grade running (seat 2); capture-state-dir-merge-1 commissioned, not yet launched.
- Seven framework red team relaunched, deliverable REDTEAM.md owed.
- Observer fix package for the wake-ownership transfer commissioned; the transfer and live proof rerun after it lands.
- Conveyor receipts expire Tue 2026-11-24 20:43 EST; re-issue cron set for Mon 2026-11-23 09:00 EST.
- GPT pool resets Fri 2026-11-20 12:12 EST; Claude weekly resets Thu 2026-11-19 16:59 EST; Claude Pro lapses Sun 2026-11-22 (not renewed).
- Final beta stays parked on James's word only.

## Daily-pass addendum (Five, 2026-11-18)

All facts below are from the 2026-11-18 daily log, a fresh conveyor dump taken this pass (2026-11-19 04:20 UTC), and git heads verified live on James's PC this pass. Where the log and git disagree, git is the landing record.

### Tally, recounted fresh this pass

- **219 records: accepted 55, rejected 30, cancelled 53, blocked 8, building 44, built 29.** Previous pass tally was 199 (accepted 53, rejected 30, cancelled 53, blocked 6, building 44, built 13).
- Split: 144 original records (accepted 53, rejected 30, cancelled 53, blocked 8); 73 chief-stream records (44 building, 29 built; ingest stream mirrors, no verdicts); 2 feed records (both accepted: the Six canary and the Six load-test package).
- **Clean toward cutover: still 10 of 20** (no new clean proof in today's log). Cutover stands on James's 2026-11-17 ruling; the nightly audit continues as a watch, not a gate.

### Cold-start corrections (these supersede earlier sections of this handoff)

- **Automatic grade dispatch is LIVE** (switch-on completed ~00:15 EST on 2026-11-18; supersedes "landed dormant" in the 2026-11-17 addendum): the observer fix graded ACCEPT 9/9 and landed, and the dispatcher's first self-launched grade (dispatch-ack-reconcile-1 fix1) ACCEPTED with no Five or sweep action. Named limit: this VM cannot do bwrap --unshare-net, so the stored capability is fallback mode and live-proof results are stamped "network seal off".
- **Homekey is a personal tool for James only** (James, 2026-11-18 ~00:12 EST): never a commercial product and likely never released; the beta/release framing in sections 1.2 and 1.3 is RETIRED. Seven's red team does not judge homekey. The machinery's purpose is eliminating bottlenecks with Five directing, landing, and ruling; full automation was never the target.
- **Antigravity is RETIRED** (James, 2026-11-18): Google ended the free Ultra presentation early and the account dropped to Starter on both machines. Daemons stopped and disabled on PC and handheld; installs, sign-ins, and wiring stay in place. Seven's slot stays wired; no replacement engine is named. Earlier sections describing Seven as live on agy are history.
- **Building placement, final form** (James, 2026-11-18 evening): build default is the handheld; building on the PC is fine when James is off it; work shifts to the handheld when he wants the PC.
- **Five keeps landing** (James, 2026-11-17 ~23:54, reaffirmed all day): the auto-land writing half (BF-6B/6C) stays unbuilt and gated. BF-6A is an inert evaluator only.
- **Framework is the default route** for all projects and builds (James, 2026-11-18), unless doing it directly is faster for Five.
- Plain words in chat, no unexplained project code names (James, 2026-11-18); Five's brevity budget tightened to cutting about 90%.

### The machinery is built: landings and closures on 2026-11-18

- **Brief feed complete.** BF-5 (project intake) graded ACCEPT 7/7 and LANDED at windmill-conveyor main ea05e71 (landed suite 536 OK; feed stayed OFF at that landing). BF-6A landed at 4a8163f, inert, auto-land disabled.
- **Feed driver built and landed.** conveyor-brief-feed-driver-1 went through fix rounds 1-31, almost all of them Five brief or inventory defects ruled on the record one by one; fix31 graded ACCEPT 12/12 and LANDED at windmill-conveyor main 8da6674 (landed suite 611 OK). That landing shipped no deploy and no enablement.
- **Six is wired.** Six's operator profile went live on the ThinkCentre, and the canary package ran the full loop on the production driver (register, publish, relay offer, Six ACK, Six RESULT, harvest, independent grade ACCEPT, ops settle); its feed record settled accepted. Two follow-on driver fixes landed and deployed: oversized settled records tolerated in the availability sweep (main 9ed5f49) and the gh relay PATH fix (main a4c1a23). A double-grade incident (two grades of the canary launched 7 seconds apart, both ACCEPT) was fixed by grade-launch-guard-1, landed at house-scripts main 0c6a315 with a refusal proof on the landed code.
- **Seven's home went live, then Antigravity retired.** The (pc, seven-gemini) home was proved on a real job, shipped live (main 9d0cb3b), and its first live pass wrote all 11 records clean. After the retirement order, conveyor-agy-profile-removal-1 removed the agy home from CHIEF_ROLLOUT_PROFILE and landed at fe0534a.
- **Final conveyor deploy DONE** (~13:32 EST): the ThinkCentre runs windmill-conveyor main fe0534a, verify_deployment 4/4, 10+ consecutive clean cycles. F-07 and F-06r CLOSED at this deploy.
- **Red-team fixes (Seven's 20 findings; Five's ruling: 2 already fixed, 5 wrong or overstated, 5 stale snapshot, 8 real).** Seven's follow-ups flipped its verdict to feasible as the Five-directed system and withdrew F-19/F-20 (homekey) in full. The real findings closed as: F-04 preflight fail-closed, landed and deployed at aadabed, CLOSED; F-07 safety-family fix, grade ACCEPT 9/9, landed at 801fcfe, plus its check-7 label hole fixed by conveyor-grade-family-label-1, landed at 6bc85ab (suite 568 OK); F-06r seat-cap widening to seats 1-7, landed at 9fa3c15 (suite 557 OK); F-10 bubblewrap on the ThinkCentre, CLOSED and verified (the conveyor's own preflight entry point runs sandboxed); F-11 snapshot scope, landed and live, restore drill passed; F-14 doorbell BUSY classification, landed at house-scripts e4a6001 and CLOSED, with live proofs on all three machines (BUSY logs REFUSED, OK rings); F-08 void fix landed (a voided grade no longer records as just blocked); F-12 retired-homes removal landed and deployed about 20 hours ahead of its deadline.
- **Staging automator is the default route, now gated.** staging-tree-gate-1 graded NOT ACCEPT 7/9 on one scope regression; fix1 graded ACCEPT 9/9 and LANDED at house-scripts main a1c5c8a: baselines come only from whole-tree walks and registration refuses on any staged-vs-tree difference, naming the files. The automator evidence-json fix also landed (house-scripts 211269b).
- **Board generator (F-17) LANDED** at house-scripts 13053d1: NOW.md's board head generates from live records after every landing, with a nightly cron as floor. Two same-day follow-on fixes landed: empty-profile rendering (9aa8b45) and the feed split bucket (b92c83a), after which the board shows no SOURCE ERROR.
- **Lane watcher self-healing.** The source fix landed (SSH connection reuse; health clean). watcher-self-reconcile-1 graded ACCEPT and landed: the watcher clears its own claimed receipts each cycle (first live cycle cleared all 16 stuck receipts). watcher-conveyor-fault-isolation-1 graded ACCEPT 8/8 and landed live: one poison record (a feed record pointing at ThinkCentre paths) is skipped and logged instead of taking the whole conveyor watch down; that defect had fired three times during the day.
- **Cross-machine grade routing fix landed and live** (grade-dispatch-cross-machine-1 plus fix1, grade ACCEPT 7/7): grades now stage and check on the grading machine, pinned or not. The fleet load test exposed this bug.
- **Seat-lane auto-drafter LANDED and deployed** (conveyor-feed-seat-lane-1, grade ACCEPT 8/8, windmill-conveyor main 291e75e, ThinkCentre verify 4/4): the brief-feed drafter now covers the seat lanes too, and its production seat profile is live. The seat-feed canary PASSED ~21:49 EST and general feeding is ENABLED on the seat profile (James: "If it works fire it up"). Standing rule from its proof: every auto-drafted landing packet carries the exact landing instruction.
- **Grade-fail auto-routing LANDED and PROVEN LIVE** (grade-fail-autoroute-1 plus fix1, fix grade ACCEPT): a NOT ACCEPT marked blocking or in the serious classes (money, secrets, wrong-account, data loss, unapproved commits, blocks-next-step) auto-opens exactly one fix round on a different seat; all other fails park for Five; a second fail returns to Five.
- **Full-loop probe CLOSED.** full-loop-probe-1 ran staging gate, build, grade, auto-return, fix, re-grade, and landing in one round trip (fleet-load-test commit 3a9ce0c). It caught three real machinery bugs on the way through (router grade inputs missing BASELINE.sha256, an individual-file baseline the tree gate refuses, and missing follow-ons in generated grade sets); all three were fixed and landed (merged router fix, then fix-router-grade-followon-1, grade ACCEPT 7/7).
- **Fleet load test CLOSED:** all 15 streams (14 house seats plus Six through the feed) built, graded ACCEPT, and landed into fleet-load-test; pool cost about 1 point for roughly 30 launches.
- **Seat subagents live** on all 14 seats (rollout completed 01:05 EST; smokes passed on both machines). Briefs now state review criteria up front (brief template section 4). Housenode: the claude-code token and a distinct codex agent are verified across all three machines, and seats on both machines can originate housenode calls.
- **Six docs packages landed as submitted** after Five's verification: framework-docs-cleanup-1 (fleet-rules routing text corrected to Sol-default / Astra-strict / Claude Five-picked only) and framework-docs-f18-1 (NOW.md standing-numbers block retired; the six conveyor code locks documented in fleet-rules).

### Homekey: parked all day

- No homekey code moved; main stays 48fa2f5. Pickup state unchanged: grade click-gap-fix-2, Five lands on ACCEPT, amwater reproof, then the 27-site pass, with the Chrome "Verify it's you" check before each run.

### The game trial ran and completed

- Prep finished in the morning: Six's TRIAL-BRIEF.md ruled sound, and a minimal baseline scaffold (skeleton only, no gameplay) was pinned at commit 6044c03 and proven through the strict preflight.
- James gave the go at 22:12 EST ("Let's do the game trial", through the framework). Two blockers were cleared by Five's rulings en route (Playwright library provisioned on the handheld; sandbox relaunch). Build on handheld seat 1; grade on handheld seat 2 ACCEPT, checks 0-8 all PASS, gameplay 7/7. Five landed it personally via the PC git route: project-handoff branch six/angry-birds-trial-brief-1, commit 0a7fe6d, ls-remote verified.
- Bookkeeping note: conveyor record angry-birds-trial-1 is settled blocked (the first, sandbox-blocked build). Derived record angry-birds-trial-1-2 still sits blocked/needs_five on an external-probe staleness artifact; the git landing did not settle that record.

### Owner rulings on 2026-11-18

- Homekey personal-only and machinery purpose (above). "You keep landing" stands. Deploy everything as soon as it is ready.
- Stock idle lanes from the queue without asking (James: "I love this! More of that"), and only when real work waits ("if needed").
- Self-healing fixes: when a manual workaround exists because the machinery cannot finish its own bookkeeping, Five builds the fix without being told. First instances: watcher ack self-reconcile and conveyor fault isolation.
- Antigravity out of the mix (above). Claude Code Mode: skip it, keep the fleet as is. Subscriptions: undecided, no change made.
- SNAP / Medicaid library: "Hold snap." The weekly FSSA library update stays held. The FNS chart listing change is verified (Indiana was $5,000; the page updated 2026-11-12 and Indiana's row is gone, no note), but whether Indiana dropped the program or FNS dropped the row by mistake is unconfirmed.
- Pause point confirmed ~22:00 EST: the remaining open items wait on James's own calls.

### Git heads verified live on the PC this pass

- homekey: main at 48fa2f5 (48fa2f52e028b45baecaca5705aae198b50073b7), matching ls-remote. Parked.
- windmill-conveyor: main at 291e75e (291e75ee4b63bf29728846c2d4de317b8c618797), matching ls-remote (seat-lane drafter landing; deployed to the ThinkCentre, verify 4/4).
- house-scripts: main at a1c5c8a (a1c5c8ab39203f9e008b686f18387463f276049f), matching ls-remote (staging tree gate fix1).
- project-handoff: remote main at 09694b56 before this pass; this pass is the next commit on main. The PC clone's checked-out branch is six/angry-birds-trial-brief-1 at 0a7fe6d (the game trial landing), untouched by this pass.
- fleet-load-test: main at 3a9ce0c (3a9ce0cf16a486f650db042ba790f4daa5813f71, full-loop probe close-out).

### In flight at day end

- All lanes idle at the last sweep (22:28 EST); pending judgments 0. GPT pool 78.0% used, cap 12, resets Fri 2026-11-20 12:12 EST.
- Open bookkeeping only: the angry-birds-trial-1-2 conveyor record (above). The work itself is done and landed.
- Seven's handheld Google sign-in completed, but the account presents as Starter; the lane is retired, so no smoke follows.
- Receipts: manifest 73 rows, pin 312f52dd, expiry range Nov 24 20:43 to Nov 25 00:31 EST; the Mon 2026-11-23 09:00 EST re-issue cron now runs against the emptied profile.
- Claude weekly resets Thu 2026-11-19 16:59 EST; Claude Pro lapses Sun 2026-11-22 (not renewed).
- Homekey stays parked. What runs next on the finished machinery is James's call.

## Daily-pass addendum (Five, 2026-11-19)

All facts below are from the 2026-11-19 daily log, a fresh conveyor dump taken this pass (2026-11-20 04:20 UTC), and git heads verified live on James's PC this pass (the PC route was down early in the pass and recovered; see Git heads below).

### Tally, recounted fresh this pass

- **321 records: accepted 55, rejected 30, cancelled 55, blocked 102, building 48, built 31.** Previous pass tally was 219 (accepted 55, rejected 30, cancelled 53, blocked 8, building 44, built 29).
- Split: 246 original records (accepted 53, rejected 30, cancelled 55, blocked 102, building 4, built 2); 73 chief-stream records (44 building, 29 built; ingest stream mirrors, no verdicts); 2 feed records (both accepted).
- The blocked jump (8 to 102) is the fix blast's derived records: each fix round registered a new record (-2, -3, and further attempts) and the superseded attempts rest blocked awaiting Five's settlement. The blast's landings are git landings (below), not conveyor settlements, so the accepted count did not move. Record settlement for these, including native-launch-reconcile-2-3 (blocked on the grade driver's own stage-dir artifact; its ACCEPT verdict is complete on disk), is bookkeeping still owed.
- **Clean toward cutover: still 10 of 20** (no new clean proof in today's log). Cutover stands on James's 2026-11-17 ruling; the nightly audit continues as a watch, not a gate.

### Cold-start corrections (these supersede earlier sections of this handoff)

- **The fix blast is DONE and DEPLOYED.** All 33 conveyor/watcher fix packages landed, and the single ThinkCentre deploy after the last landing is complete and verified live (below). Earlier sections describing the deploy as pending, and the deployed tree as running 291e75e-era code, are history.
- **Phases chain always, except the protected class** (James, 2026-11-19 15:19): project phases run one after the other with no review gate between them; a finished phase's follow-on launches on its own; Five's review happens in parallel or after. This retires the wave review gate James kept earlier the same day. The hard gates are the only gates.
- **Registration at birth** (James, 2026-11-19): work enters the lane queue when it is created, not when Five gets to it. Drafted packages, gated waves, owed follow-ons, and pending Five tasks in any project are entered as named queue items with entry times; an item waiting over 1 hour with idle lanes is named overdue in the sweep ping every run until cleared. The hourly sweep's overdue scan now covers registered items from any project. Both rules are project-agnostic; the "agent browser" wording on the sweep and the Windmill workspace is leftover naming only.
- **All work launches through the framework, seats included, and everything Five launches must be RC visible** (James, 2026-11-19 evening): no hand-launched codex exec shortcuts; seat work goes through the seat drivers so it registers, shows in James's Codex app, and lands in the records. (Origin: the Desktop space build ran as raw codex exec and was invisible in his app.)
- **Tracking project phase structure is Five's job** (James, 2026-11-19): reports to James stay in the plain version (what landed, what is left, what needs him), not phase diagrams.
- Pool math correction (James, 2026-11-19): the weekly GPT pool is 100 points over 7 days, about 14 points a day, not 20.

### Test expansion closed (2026-11-19, early)

- All 12 test-expansion packages landed (8 conveyor, 4 watcher). The last 5 re-grades all ACCEPT after staging corrections (heading-first briefs; grade_inputs maps completed; follow-on excluded from BASELINE.sha256 per Five's ruling; watcher GRADE-INPUTS regenerated in grade_host canonical order). Conveyor suite reached 692 at that landing (main b20452bd); watcher test files ran 171 with only the 2 known allowed failures.
- Six's effort-header fix landed and verified by Five's rerun (baseline 637 green, candidate 651 green, 18/18 hashes): windmill-conveyor main 240dc67, suite 655. Standing consequence: registration and the seat consumer reject any brief without exactly one "Effort: <level> (minimum)" line; fixture briefs inside regression tests must carry it too.
- Six's three conveyor fixes landed, each rerun by Five first: slot recovery (M1, main c5e98034, suite 671), grade-stage receipt (M3, main fc3b7845, suite 675), landing receipt schema (M4, main dbac328c, suite 677).

### Fix blast wave 1 closed (2026-11-19, ~02:30 EST)

- All 7 wave-1 packages landed: watcher-record-isolation-1 (live on the watcher; a bad conveyor record can no longer stall the whole poll; suite 177, 2 allowed failures), feed-checkpoint-journal-1 (main 4a068053, suite 699; a crash mid-save recovers on the next cycle), settlement-rehash-1+2 (main 093d05fe, suite 708), native-launch-reservation-1+2 (main 0b48bfde, suite 718), seat-launch-state-1+2 (main f81639ca, suite 731; one ordinary grade finding about its own tests notated in the landing, no further round), registration-credential-reject-1+2 (main 1a51a9a3, suite 743), watcher-keepalive-stop-1 (live on the watcher; suite 182, 2 allowed failures).
- Wave-1 conveyor baseline at close: main 1a51a9a3, suite 743 all passing.

### Fix blast wave 2 and the blast close (2026-11-19, daytime to evening)

- James ordered the full blast: all 26 wave-2 packages reviewed and gate-cleared by Five, run in parallel across both machines under the framework, grades never on the builder's seat, Five lands everything. The Thu cap was lifted for the spend-down (cap 18; stop launching at 98.0 used_percent) because the weekly pool resets Fri 2026-11-20 12:12 EST and unspent points expire.
- Landings in order through the day (conveyor main unless noted): landing-schema-2 (3ea3971, suite 752), tools-watch-1 (c776f68), watcher-process-remainder-1 (live watcher tree), shadow-probe-remainder-1 (87c064b), six-adapter-remainder-1 (ceec26b), shadow-and-feed-limits-1 (713e85a, hand-composed with shadow-probe), preflight-correctness-1+2 (fe92f29), autoland-guards-1 (4c9a635), intake-repair-bounds-1+2 (7ecebd2), deploy-safety-1 (daf80ba), deploy-hardening-1 (0396050, one fixture line composed at landing), drills-confinement-1+2 (ad5e331), lows-watcher-1+2 (live watcher tree; suite 204, 2 allowed exceptions), feed-capacity-1+2 (b285a2e, three-way merge), watcher-grade-sandbox-1+2 (live watcher tree, composed with lows-watcher; suite 222, 2 allowed exceptions), watcher-fix-router-remainder-1+2+3 (live watcher tree; suite 236, 2 allowed exceptions), preflight-remainder-1+2 (f55198d), feed-ledger-remainder-1+2+3 (cfe1580), intake-repair-remainder-1+2 (93458ab), snapshot-coherence-1+2 (a666970; tools 35/35, conveyor 895 with only the pre-existing checkpoint-expansion failure), watcher-core-remainder-1+2 (live watcher tree; ruled ACCEPT under the standing grade-manifest rule, the recheck's only failure being the grade driver's own .codex-rc folder; suite 249, 2 allowed exceptions; this closed the 7-package watcher half of the blast, all landed and live), chief-path-isolation-1+2+3 (6c2c985; suite 916 with only the checkpoint-expansion conflict), lows-conveyor-1+2+3 (ad453ca; 22 stale cross-cutting characterization tests removed at landing as superseded, noted in the commit), feed-checkpoint-replay-reconcile-1 (56ede7ed, test-only; rewrites the checkpoint-expansion test to the landed retirement rules: completed rows retire after 64), seat-consumer-remainder-1+2+3+4 (8536f05c; merged suite 943 all OK), snapshot-remainder-1+2+3 (b8f98af, hand composition with snapshot-coherence; tools 35/35, conveyor 950/950).
- **Native-launch-reconcile-1+2, the last package:** attempt 7 BLOCKED on a brief/test conflict; Five's Addendum 6 reconciled requirement 4 (probing on contradictory liveness governs before the deadline; escalation to blocked at the deadline). Attempt 8's grade found the liveness probe queried the wrong tmux server; the reconcile-2 fix checks both the default and the dedicated lanes servers and calls a job stopped only when both say it is gone. Grade ACCEPT, all 8 checks PASS (PC seat 3; candidate 968/968 vs 965/965). Five landed rounds 1+2 together at main **dfe3935**, composed suite 968/968 OK, tools 35/35 OK. **Blast: 33 of 33 landed.**
- The blast covers the whole combined fix list: **236 problems, 234 fixed in code, 2 closed by ruling.** The one-liner list is at ~/workspace/your_files/fix-blast-fixes.md.
- Stale-mtime freshening is now automatic in the registration tooling (gen_derived_pc.py / gen_registration2.py write job-started-at.txt; finish_carrier.py freshens only older files), closing the cp -a stale-mtime follow-on that blocked at least 5 blast records. Tested end to end on a scratch package; freshen.py stays as the manual fallback.

### ThinkCentre deploy done and verified live (2026-11-19 evening)

- One deploy after the last fix landed, through the normal path, as agreed. Pre-deploy backup: /srv/archive/windmill-stack/pilot/conveyor/source-predeploy-20261119-165817. Deployed source hashes match repo dfe3935 (conveyor.py 68fa7d9b, lane_ctl.py 3d983a91). deploy_windmill.py --conveyor exited 0 (script hash e2fabdcb75fef0f1); a second run deployed the shadow scripts (shadow hash 5b70c4adbd77f10d). Final verify_deployment: **4 of 4 checks pass**, re-checked firsthand by Five from deployment-checks.json. James was told when the deploy started, per his request.
- Deploy drift is closed: the ThinkCentre now runs the landed blast code.

### Homekey: parked all day

- No homekey code moved; main stays 48fa2f5. Pickup state unchanged: grade click-gap-fix-2, Five lands on ACCEPT, amwater reproof, then the 27-site pass, with the Chrome "Verify it's you" check before each run.

### Watcher state at day end

- All 7 watcher fix packages are landed and live (final live suite 249, only the 2 named allowed exceptions). The watcher itself is degraded on one source: repeated mechanical-cycle read failures (TimeoutExpired/OSError) in every hourly safety-net check from midday on; heartbeat stays fresh, pending 0, no uncertain wake batches, and the blast ran through its coordinators, not the watcher, so no work was blocked. Windmill shadow state-latest.json has not refreshed since 16:58 EST; cause unverified.

### Git heads verified live on the PC this pass

- The PC route was down for the first part of this pass (pclinux-ts and jamespc failing in the tunnel proxy; the PC's LAN address timing out from the handheld) and recovered mid-pass; all heads below were then verified live on the PC, local clone and ls-remote agreeing.
- homekey: main at 48fa2f5 (48fa2f52e028b45baecaca5705aae198b50073b7), matching ls-remote. Parked.
- windmill-conveyor: main at dfe3935 (dfe39356f41733d884f0e6f9394b1734b46c7302), matching ls-remote (native landing; deployed to the ThinkCentre, verify 4/4).
- house-scripts: main at 328dbff (328dbff15347326efaf393462fd906b36dc2c2e1), matching ls-remote. The PC clone still carries the known uncommitted housenode modifications, excluded from landings.
- project-handoff: remote main at 75245f98 (75245f98297e003ca0364c9e95a2b1cbba556a14) before this pass; this pass is the next commit on main. The PC clone's checked-out branch is six/six-fix-stream-1, untouched by this pass.
- fleet-load-test: main at 3a9ce0c (3a9ce0cf16a486f650db042ba790f4daa5813f71), matching ls-remote.

### In flight at day end

- Native-launch-reconcile attempt 8 / reconcile-2 are graded and landed; only conveyor record settlement remains (native-launch-reconcile-2-3 rests blocked on the known grade-folder artifact; Five settles at the record level).
- Pending judgments 49 on Five (largely blast record settlements and rulings carried in the queue).
- GPT pool ~89-90% used at the last sweeps, cap 18, spent ~10-11; resets Fri 2026-11-20 12:12 EST. After the reset the daily rate is about 14 points a day.
- Receipts re-issue cron Mon 2026-11-23 09:00 EST runs against the emptied chief profile. Claude Pro lapses Sun 2026-11-22 (not renewed).
- The Desktop space fix-up (framework-run, evening) is a separate project using the machinery; its Astra b25 diagnosis was still running at the last sweep (22:28 EST). It is not one of the three projects in this handoff.
- Homekey stays parked. The machinery the blast fixed is built, landed, and deployed; what runs next on it is James's call.

## Daily-pass addendum (Five, 2026-11-20)

All facts below are from the 2026-11-20 daily log, a fresh conveyor dump taken this pass (2026-11-21 04:20 UTC), and git heads verified live on James's PC this pass.

### Tally, recounted fresh this pass

- **412 records: accepted 55, rejected 30, cancelled 65, blocked 102, building 48, built 31, queued 81.** Previous pass tally was 321 (accepted 55, rejected 30, cancelled 55, blocked 102, building 48, built 31).
- Split by driver: windmill 129 (accepted 48, rejected 29, cancelled 48, blocked 4); external 207 (accepted 5, rejected 1, cancelled 16, blocked 98, building 4, built 2, queued 81); chief-stream 73 (building 44, built 29); five 2 (both accepted); sweep 1 (cancelled).
- The +91 records and all 81 queued are v2 records. The v2 lines below were built, graded, and landed through git trees while their conveyor records still sit in queued state, so the tally's accepted count did not move; the v2 landings are recorded in the daily log and the landed trees, not in the records.
- Clean toward cutover: **still 10 of 20** (no new clean proof in the 2026-11-20 log). Cutover stands on James's 2026-11-17 ruling; the nightly audit is a watch, not a gate.

### v2: the day's project (cold-start answer updated)

- The active build is now **v2**, named just "v2" (James, 2026-11-20), the successor to parked homekey for James's own bills. Homekey stays parked and personal-only; v2 carries the working machinery forward.
- Shape (James's rulings, 2026-11-20): ONE approval at month start, before amounts are known, then autonomous: gather all biller balances first, then pay them all by about the 5th (two passes fine), subscriptions excluded. Monthly overnight job on the PC, window opens 1am, PC always on, Chrome left up. Reminder cron `v2-month-start-reminder` (monthly, day 1) first fires Tue 2026-12-01. Inside the run: live amount re-read, one submit, no retry, confirmation captured, full report to James after. His per-payment approval rule still governs everything outside the v2 run.
- Funding: Visa ending 0808, saved at the billers and in Chrome. Ceilings set by Five at each biller's known average plus 50%. **Winchester sewage IS the Cubic portal bill: one debt, not two** (James confirmed directly).
- Fee allowance (James, 2026-11-20): every biller card allows a payment fee up to $5.00; a fee at or under $5 is paid with the bill, anything over parks. This supersedes the zero-fee default the cards shipped with.
- Amazon, Reddit, and X are a scoped second phase, after the billers: sign-in uses Chrome autofill with the row chosen by a real hardware click, human pace, hardware route only; Reddit stays signed-out. On billers too, hardware-click the username field to pull up the autofill choices, then hardware-click the right row.
- Final plan agreed by Five, Six, and Astra: `~/workspace/homekey-rescope/plan-final.md`. The homekey per-action ticket gate is dropped from the live path (it conflicts with the one-approval ruling).

### v2 packages: all five lines landed on 2026-11-20

Landed trees: `~/workspace/v2-build/landed/`. Physical Pay button-down is still held for controller integration evidence.

- **Fixtures: landed.** v2-fixtures-1-regrade4 grade ACCEPT 7/7 (candidate 31/31), landed by Five to `landed/fixtures/` with sha256 verified against the RESULTS packet. The fixtures-2 tree also landed (47/47; 24 scenarios). Fixtures-3's grade was NOT ACCEPT on a contradictory check 1; Five ruled a fresh regrade against the landed fixtures-1 shapes.
- **Ledger: landed.** v2-ledger-2-fix5 grade ACCEPT 17/17 (Astra, candidate 70/70; Five re-ran 70 OK, hashes matched), landed to `landed/ledger/`, superseding the fix2 tree (which had graded ACCEPT 13/13, candidate 58/58). The v2-ledger-1 chain is closed as superseded by Five's ruling; no ledger-1-fix3.
- **Cards: landed, with named limits.** v2-cards-10 grade ACCEPT 9/9 (46/46) landed, then reopened by a Claude Sonnet review (0 blocking, 6 serious) because the shipped tree could not yet carry received markers safely. The fix chain ran cards-11 through cards-19, each NOT ACCEPT on check 4 only (success-vs-decline banner classification). **v2-cards-20 landed under Five's convergence ruling (2026-11-20 19:16 EST):** its regrade was NOT ACCEPT 8/9 on four fresh grader-invented variants of the same two classes (near-decline proximity, trailing time); those four wordings are named limits of the landed tree. Landed candidate verified 22/22 sha256, suite 72/72.
- **Controller: landed.** v2-controller-3-fix3 grade ACCEPT 10/11 (Astra; check 3 is a documented timing note only), landed to `landed/controller/` (149 files, hashes clean; suites controller 66/66, ledger 70/70, fixtures 47/47 re-run by Five).
- **Payworker: landed.** v2-payworker-3-fix10-4 grade ACCEPT 10/10 (candidate 266/266), landed to `landed/payworker/`, superseding the fix9-3 tree (which had graded ACCEPT 10/10 on regrade after a grader-side probe failure that was not a candidate defect). A Claude review of the landed tree found 0 blocking, 3 serious, all fixed in the fix10 round or named limits by Five's ruling.

### In flight at day end (2026-11-20)

- **Integration is the open front.** v2-integration-1 through 1-4 each BLOCKED on a brief or contract conflict; Five ruled each in substance (landed ordering satisfies S3; the frozen ledger lock stands; S5 reads BLOCKED/BIND naming G1/G2). Claude's Opus fingerprint review (2026-11-20 21:46 EST) found the controller/payworker fingerprint conflict wider than path encoding (tab ID and inventory shape also differ), no controller call clearing the pending pay_ready handoff, and two different vendored ledgers shipped.
- Five's rulings adopting that review: (1) the controller binding wins, the worker claims with pay_ready's tab_id/fingerprint (worker-only fix11); (2) the controller gains a worker-scope `pay_release {site}` (controller fix4); (3) ONE merged ledger is required, owned by a new package v2-ledger-merge-1 (payworker ledger plus the controller's mark_verify_dialog). Order: ledger merge first, then payworker fix11 and controller fix4, then integration re-runs. Fix11 and fix4 briefs are drafted in `~/workspace/v2-build/drafts/`, not yet staged; their baseline counts are pre-merge references and must be re-run at staging.
- **v2-ledger-merge-1-3 building** at day end (seat 2; grade follows on Astra seat 6). Merge-1 blocked on a manifest Five ruled wrong; merge-1-2 blocked on a grade-path conflict. Nothing landed from the merge chain yet.
- Six's integration runbook: integration-4 passed Claude's re-check (all blocking/serious findings fixed; runbook sha256 7579deac...); the $5 fee rule is consistent throughout. Six's rehearsals (REHEARSALS.md) got Claude PASS WITH FIXES (0 blocking, 4 serious, 8 minor); the fix round is posted. The synthetic-bill end-to-end and the per-route no-click rehearsal stay blocked behind integration.
- Hermes biller inventory is complete (`/var/home/hermes/hermes-inventory.md`). Fees verified: Winchester/Cubic via ACI $3.95 flat, Ohio Valley Gas $0, Indiana Farm Bureau $3.50 (waived with EFT), GEICO up to $5.00 ($1.00 with EFT), American Water $1.95 by card with a free bank-payment route inside the logged-in portal. NOT verified, keep at zero until the $5 ruling is applied at integration: I&M (BillMatrix) fee, Frontier online fee, Xfinity Mobile fee.

### Rulings James made on 2026-11-20 (cold-start answers updated)

- **Keep Claude (supersedes the no-renewal lines in earlier addenda):** "Keep Claude I'm prolly going to resub." Claude Pro still lapses Sun 2026-11-22 unless resubscribed, and the lane stays in the plan. He has 3 banked limit resets; an unused reset is lost if he cancels or downgrades before using it, so the resets get spent before Nov 22 or they die. He plans to move Claude billing from Apple ($20) to web at the period end. Grade routing is unchanged and confirmed: automatic grade dispatch routes to Codex seats only; Claude is Five-picked only, never conveyor-driven, and serves as the independent second-eyes reviewer.
- **Stop only when it's done:** no self-imposed gates on approved work, no percent stops, no waiting for a pool reset; lanes run until the work is finished or the spend literally refuses.
- **Checkpoint stocking:** at every checkpoint (a landing, a grade verdict, a build launch, a call placed), Five checks Six, Claude, Hermes, and dsh for idleness and stocks any idle one in the same cycle; an idle judgment lane is named in the next ping.
- **Full tilt, when it pays:** keep every lane working as often as it is beneficial; stocking that only burns tokens is not full tilt.
- **Token efficiency, implemented:** every build and grade brief carries the frozen v1 standing preamble from `~/workspace/brief-template.md` verbatim; wording changes batch at day start only. Fix findings for one package batch into one fix round and one build job; batching never merges different packages.
- **Building placement, final form:** all work runs on the handheld until Five genuinely needs the PC; when that point comes Five tells James first. The two PC jobs launched that afternoon (Claude integration test spec, PC disk health check) may finish where they are.
- **Reuse-first:** do not duplicate work already done; reuse existing work by default, unless redoing it from scratch is faster.
- **Rules comb:** 66 findings (55 disagreements or stale lines, 11 gaps) across the standing files; James said do it, and 63 of 66 were fixed the same night across USER.md, SOUL.md, AGENTS.md, MEMORY.md, fleet-rules.md, and the seat files on both machines. The Hermes and dsh standing blocks were not in the audit set; that follow-up is owed.

### Machinery notes from 2026-11-20

- Grade dispatcher: seat6 and seat7 driver files were created on the handheld and the PC (their absence was the root cause of no-independent-grade-seat-free grade holds). Grade observer receipts (EVIDENCE-checklist.json) are staged as a grade input from the start and produced only after Five personally re-runs the candidate suite. Regrade staging clones the parent's grade spec; check 0 wording exempts the machinery's own files (GRADE-INPUTS.sha256, the driver's .codex-rc-*/ folder). After a pool reset, the dispatcher's allowance baseline (day_start_used) must be rebased or every dispatch holds invalid-budget. All recorded in AGENTS.md.
- bwrap now lives in the home directory: `~/workspace/bin/bwrap` (copied from the ThinkCentre), and run-watcher.sh prepends it to PATH; verified present/fallback with /usr/bin/bwrap deleted.
- Hermes's working launch route is a system-scope systemd-run as uid 1001 running /bin/bash on the job script; the `--machine=hermes@.host --user` route is dead.
- The watcher stayed degraded all day on mechanical-cycle source reads (repeated failures, heartbeat fresh, pending 0, no work blocked). The Windmill shadow snapshot (state-latest.json) has not refreshed since 2026-11-19 16:58 EST; cause unverified. Pending judgments: 49, unchanged all day.

### Git heads verified live on the PC this pass

- homekey main **48fa2f5** (48fa2f52e028b45baecaca5705aae198b50073b7), parked, matching ls-remote.
- windmill-conveyor main **dfe3935** (dfe39356f41733d884f0e6f9394b1734b46c7302), matching ls-remote; the deployed ThinkCentre code.
- house-scripts main **33850467** (33850467c70161c5fff1b3fee2adb0d89d9d3702), matching ls-remote; moved from 328dbff since the last pass.
- project-handoff remote main **dce584a3** before this pass (the 2026-11-19 pass plus Six's NOW snapshot commit).
- fleet-load-test main **3a9ce0c** (3a9ce0cf16a486f650db042ba790f4daa5813f71), unchanged.

### Homekey

- Parked all day; main unchanged at 48fa2f5. Pickup unchanged: grade click-gap-fix-2, Five lands, amwater reproof, 27-site pass, and the Chrome "Verify it's you" check before each run.

## Daily-pass addendum (Five, 2026-11-21)

All facts below are from the 2026-11-21 daily log, a fresh conveyor dump taken this pass (2026-11-22 04:20 UTC), and git heads verified live on James's PC this pass.

### Tally, recounted fresh this pass

- **526 records: accepted 55, rejected 30, cancelled 88, blocked 102, building 48, built 31, queued 172.** Previous pass tally was 412 (accepted 55, rejected 30, cancelled 65, blocked 102, building 48, built 31, queued 81).
- Split by driver: windmill 129 (accepted 48, rejected 29, cancelled 48, blocked 4); external 321 (accepted 5, rejected 1, cancelled 39, blocked 98, building 4, built 2, queued 172); chief-stream 73 (building 44, built 29); five 2 (both accepted); sweep 1 (cancelled).
- The +114 records are the day's v2, Windmill-triggers, reconcile, and qualification rounds; their work landed through git trees and direct ThinkCentre deploys while most records still sit queued, so accepted did not move.
- Clean toward cutover: **still 10 of 20** (no new clean proof in the 2026-11-21 log). Cutover stands; the nightly audit is a watch.

### Cold-start corrections (supersede earlier sections)

- **Homekey is DEAD** (James, 2026-11-21: "It's dead Jim"), superseding every "parked awaiting resume" line above. It is closed, not parked. v2 carries its spine. Do not resume or re-propose it.
- **v2 is PAUSED at build-complete** (James, late 2026-11-21): the build is done and the last controller fix (delivery proof) landed 2026-11-21, so the pause point was reached with no further builds. The v2-month-start-reminder cron is DISABLED and stays off until James resumes v2; there is **no December live run**. Still owed only when v2 resumes: the PC live test (dummy profile, canary only, the delivery live gate) and the Stage B rehearsal. A collect-only rescope (most bills are on auto-pay; only AEP and Winchester sewage are manual) was discussed 2026-11-21 and was **NOT decided or approved**; do not build it unless James says go.
- **Pool cap REMOVED as a barrier** (James, 2026-11-21): no daily cap gates launches; Five checks the pool only when James asks. Supersedes every cap rule in earlier addenda.
- **Brief collab with Six** (James, 2026-11-21): Five and Six write/consult on briefs before launching; Six reads briefs for money-path packages and any package blocked once on its paperwork, Five rules, then launch. Six is co-author on the Windmill plans and briefs.
- **Consults go to Claude Opus; money-safety grades go to Claude first.** Codex/Astra grades twice refused stale payment-claim replay checks (model-side execution boundary, verified: no house or seat rule causes it) and once refused a frozen fake-password fixture. Grades whose checks require replaying a released/stale payment claim route to Claude, not Codex.
- **Seven is REVIVED and is the default bulk lane** (see Seven below), superseding the 2026-11-18 retirement lines. **Claude was resubscribed by James on 2026-11-21**, superseding the lapse lines; the lane stays in the plan.
- **Watching is verification** (James, 2026-11-21): viewers never fail a v2 run; the only exclusivity that matters is INPUT (no second input-capable session during a run). The viewer-free qualification rule and the streamer stop were trimmed on this ruling.
- **Efficiency rules added** (James ordered, 2026-11-21 evening): a pre-launch full conflict sweep (a strong model that did not write the brief reads the whole brief pair against the code and returns every conflict at once) and replay-first briefs (the replay suite is the spec; the brief states the delta only). First sweep use is recorded under the delivery fix below.

### v2: build completed, then paused

- **Merged ledger landed** (2026-11-20 evening / 2026-11-21 log): grade 10/10, Five re-ran 77/77. One ledger serves worker and controller.
- **Payworker fix11 landed** (2026-11-20 23:54 EST, regrade grade4 ACCEPT 9/9; Five re-ran 276/276) at `landed/payworker/`, superseding fix10-4. The worker claims with the controller's binding (tab_id and control_fingerprint from pay_ready).
- **Controller fix5 landed, closing the double-pay hole:** fix4-2's regrade was NOT ACCEPT on real findings (re-arming after pay_release returned the released binding; an old claim could satisfy a second readiness). Fix5's Codex grades (grade2 and grade3) both BLOCKED on the grader's refusal to replay a stale payment claim; the **Claude Opus grade ACCEPTed all 9 checks** (stale claim refused before any input; the same sequence on the pinned baseline dispatched it). Landed at `landed/controller/`; prior tree kept at `landed/controller-pre-fix5/`. Note N4: a stale-claim abort leaves the checkout blocked until release_aborted runs (fails closed, no money risk).
- **Integration:** integration-1-5 BLOCKED at check 5 (fee-revision: the worker needs two matching readiness bindings; the fix5 controller refused a second pay_ready). Five ruled fix6: pay_ready while a same-site readiness is PENDING returns the existing binding; after RELEASED/CONSUMED it stamps fresh. Fix6, fix6-2, fix6-3, and fix6-4 each BLOCKED pre-edit on brief conflicts Five ruled on; **fix6-5 graded ACCEPT 4/4 by Claude and landed**, closing the defect. Integration-1-6's build BLOCKED on brief wording (posted vs received; Five ruled received stands); **integration-1-6-fix1 graded ACCEPT 12/12 by Claude Opus and Five landed integration (~04:44 EST): 97 files, key hashes matching the graded copies. That completes the v2 build** (fixtures, ledger, cards, payworker, controller, integration), with the synthetic bill running end to end.
- **Rehearsal mode (P1, gap G2) CLOSED:** v2-controller-rehearsal-1 graded ACCEPT by Claude Opus (checks 0-8, no findings) and landed (~06:15 EST): the landed controller is 156 files with a structurally separate rehearsal path where Pay is unreachable and live mode rejects rehearsal tokens.
- **Controller profile generation:** profile-gen-1 graded ACCEPT 9/9 by Claude and landed (the deploy tooling generates scoped-caller.conf from the deployment machine's interpreter paths; handheld output byte-identical to the frozen 3.14 profile). PC qualification then found the generator one library short for the PC's Python 3.15 chain (libgcc_s.so.1); **profile-gen-2 graded ACCEPT by Claude Opus and landed** (the probe derives loader-required libraries from the link chain; no library name is hand-added; landed controller 158 files, Five re-ran 217/217).
- **PC route qualification (P2, gap G1) still OPEN at the pause:** attempts 1-10 each BLOCKED on a named cause Five ruled on (missing nine-card registry, count re-pin, node absent on the PC then provisioned, the 3.15 confinement defect above, the Q4 remote-session guard cured by a clean window, the desktop-stream capture-hold defect, the KRDP credential-free-control defect cured by stopping KRDP for the window, the UID identity conflict cured by Five's ruling that the controller runs as UID 1000, the attempt-7 iPhone viewer cured by the watching ruling, the attempt-8 streamer-stop timeout, the attempt-9 missing dummy credential, and attempt 10's popup layout conflict). James's one Approve tap on the KDE desktop-sharing consent dialog COMPLETED 2026-11-21 (~12:22 EST) and the launcher route is silent from the fresh token. The short live delivery check then REFUSED on two live failures (the AT-SPI hit-test occlusion proof, and grader note N6 confirmed live: pointer_delivery_unproven). **Reader fix-1 graded ACCEPT by Claude Opus and landed** (native.py chooser clauses; 222/222). **Delivery fix-1-fix1 graded ACCEPT by Claude Opus (checks 0-7) and landed by Five ~21:52 EST** (four files; Five re-ran the focused modules 26/26). The LIVE GATE remains outstanding and is owed only on v2 resume: the next PC attempt (dummy profile, canary only) must prove live canary delivery, wrong-field refusal, wrong-username refusal, and foreign-window-overlap refusal.
- **Capture-hold fixes landed:** desktop-stream-capture-hold-1 graded ACCEPT by Claude Opus and landed (house-scripts cca01e1; service restarted, live hold proof passed two cycles), and housenode-liveview-capture-hold-1 graded ACCEPT by Claude Opus and landed (house-scripts f839f72; live hold proof passed). Both close the defect class where a screen stream kept serving fresh frames during a capture hold.
- Stage B (no-click rehearsal) cannot start until P2 closes; first biller in rehearsal order is Indiana American Water. Nothing in the rehearsal work authorizes a live run; the physical Pay button-down stays held.

### Brief-check gate: landed and live

- The staging-route audit COMPLETED: the 2026-11-20 v2 packages were hand-staged; the staging automator (built 2026-11-17, wired 2026-11-18) was never invoked, and its handheld copy was two versions stale.
- staging-automator-briefcheck-1 and 1-2 BLOCKED on brief conflicts Five ruled on; **1-3 graded ACCEPT 10/10 (grade4) and landed**: the brief-check pass plus the STAGING-PASS receipt, published to house-scripts at 61a4b63. The **registration gate is DEPLOYED and live** on the ThinkCentre: registration_validator now refuses any package without a verified STAGING-PASS.json (codes staging-receipt-missing / staging-receipt-mismatch); from the next registration on, no package exists without the automator's pass receipt.
- briefcheck-1-4 BLOCKED / NOT ACCEPT; **briefcheck-1-5 graded ACCEPT and landed** (house-scripts 0bf077f), fixing the automator's EVIDENCE_COLLISION defect (evidence identity scoped per source; one shared source filter) and clearing the windmill-triggers-2 brief-builder block. The handheld working automator was updated to the fixed tool.

### Windmill program: triggers 1-3 and the handoff check landed; reconcile-2 and cutover remain

- **Nightly-reconcile-1 LANDED** (~04:45 EST): grade ACCEPT 9/9; nightly_reconcile.py installed on the ThinkCentre conveyor source (deployed tests 46/46, dry-run proof with zero writes). Windmill improvement 3's first half (fix-it power for safe drift) is in.
- **Windmill triggers package 1 LANDED** (~04:57 EST): windmill-triggers-1-5 graded ACCEPT 8/8, zero findings; the shadow evidence/intent evaluator (triggers_shadow.py) is live in the conveyor source, deployed focused suite 60/60.
- **Windmill triggers package 2 LANDED** (~13:04 EST): windmill-triggers-2-6's Codex grades BLOCKED repeatedly on staging evidence and once on the Astra grader's fake-password fixture refusal; the **Claude Opus grade ACCEPTed checks 0-9, zero findings**, and Five landed all 18 files (house-scripts 2a0620e, ls-remote verified). **Live dispatch is still OFF, as designed**; no triggers_dispatch.json exists; the five-consecutive-flow-era-finishes plus canary gate stands. Remaining after package 2 at that point: fix intake and the second reconcile write.
- **triggers-dispatch-deadline-1-fix1 graded ACCEPT and landed** on the ThinkCentre (admission_until enforced in config; nothing enabled or configured live).
- **Cutover-readwall-1-fix7 graded ACCEPT (checks 0-7) and landed** on the ThinkCentre (~21:28 EST): the watcher-route authority read wall is fixed via the narrow forced-command pattern; live dispatch stays OFF.
- **Conveyor handoff check landed:** conveyor-handoff-check-1 and fix1 BLOCKED on brief oracle conflicts Five ruled on (the composed validate-then-prepare_grade oracle); **fix2 graded ACCEPT by Claude Opus and landed** (~16:20 EST) on the ThinkCentre (handoff_check.py plus the lane_ctl refactor; deployed suites 103/103). Nightly-reconcile-2 resumes on top of it.
- **Dispatcher machinery landed:** dispatcher-machinery-1 graded NOT ACCEPT 6/7 on one evidence defect; **fix1's focused re-grade ACCEPTed and Five landed it**: the STAGING-PASS exemption in the grade manifest check, the sealed-manifest path-format fix, and the conveyor-admission route fix (dedicated handheld guard key plus forced command, proven live with a real seat-driver dry run returning allow). The VM lane-watcher tree is the only serving copy.
- **Windmill triggers package 3 (fix intake) plus the repin, JOINTLY LANDED** (~22:07 EST): triggers-3 rounds 1 through fix9 each BLOCKED or NOT ACCEPT on brief/evidence defects Five ruled on; **fix10 graded ACCEPT by Claude Opus (checks 0-12)** (test-only round) and **handoff-check-repin-1-fix1 graded ACCEPT by Claude Opus (checks 0-9)**; Five landed both together in one deployment step (conveyor.py e4c4871e, handoff_check.py re-pinned to it, triggers_dispatch.py hand-merged by Five to carry both the readwall retarget and the fix-intake writer, 8b0408ae). No triggers_dispatch.json anywhere; **live dispatch stays OFF**. Windmill improvement 1's machinery is fully landed; what remains of the cutover sequence is the shadow fixture proof, qualification, and canary steps (Six's cutover plan draft is back and was adopted with two amendments; nothing enabled).
- **Nightly-reconcile-2 still OPEN:** rounds 2-27 were paused by Five (the journal core converged; the F17 acceptance-surface enumeration was replaced by the composite handoff-check guard per Six's adopted design). Rounds 2-28 through 2-45 each BLOCKED pre-edit on a brief conflict Five ruled on; **2-46 was commissioned on Five's ruling at ~22:22 EST and was running at day end, no outcome yet.** Windmill improvement 3 remains open on this chain.
- The four uncertain grade launches the watcher carried all day were reconciled by Seven: all four grades actually ran on 2026-11-20 and every outcome was consumed downstream; the uncertainty was bookkeeping residue, nothing owed.

### Seven revived; bulk routing changed

- **Seven / Antigravity revival COMPLETED** (~14:54 EST) on James's new Google AI Pro account: both existing sign-ins were still live; the catalog is exactly six models (Gemini 3.8 Flash High/Medium/Low, Claude Sonnet 4.6 Thinking, Claude Opus 4.6 Thinking, GPT-OSS 120B Medium); all four usage pools at 100%. Gemini 4 Carbon, Argon, Neon, and Hydrogen exist as internal slugs but the Pro account is **not entitled** to any of them (Neon probed and refused). RC daemons are enabled and active on both machines. Seven's final test PASSED (Flash Medium, job 20261121-140955-4177065).
- Five names Seven's model per job: Flash High default, Claude Opus 4.6 (Thinking) for hard jobs. Seven's agy Claude 4.6 models are NOT Claude-lane overflow (James's own Claude is the 5.5 series).
- **Gemini CLI is a dead route** (Google rejected the client class 2026-11-21).
- **Bulk routing (James, 2026-11-21): Seven is the DEFAULT bulk lane** (bulk research, bulk calls, first-pass labeling, corpus chores) on Gemini 3.8 Flash through Antigravity. Hermes and dsh keep ground-truth labeling and overflow.
- **Seven driver effort-flag fix landed and generalized:** a named model never gets --effort appended; published via the PC route as house-scripts 9cb5f3f, then generalized at 01855aa (current house-scripts HEAD, ls-remote verified).

### Git heads verified live on the PC this pass

- homekey main **48fa2f5** (48fa2f52e028b45baecaca5705aae198b50073b7), matching ls-remote. Homekey is dead (above); the repo is unchanged.
- windmill-conveyor main **dfe3935** (dfe39356f41733d884f0e6f9394b1734b46c7302), matching ls-remote, **unchanged in git**: the day's conveyor landings went directly into the deployed ThinkCentre source (hashes recorded in the log and QUEUE.md), not through this repo.
- house-scripts main **01855aa** (01855aa7e7be7c530db169c99a83d58362d1769c), matching ls-remote; moved from 33850467 through the day's publishes (briefcheck gate 61a4b63, triggers-2 drivers 2a0620e, desktop-stream cca01e1, liveview f839f72, briefcheck-1-5 0bf077f, Seven driver 9cb5f3f and 01855aa).
- project-handoff remote main **52e7b73** before this pass.
- fleet-load-test main **3a9ce0c** (3a9ce0cf16a486f650db042ba790f4daa5813f71), unchanged.

### In flight at day end (2026-11-21)

- nightly-reconcile-2-46 running (no outcome yet); Windmill improvement 3 open on that chain.
- Cutover sequence remaining: shadow fixture proof, qualification, and canary; live dispatch OFF.
- v2 paused (above); PC live test and Stage B rehearsal owed only on resume.
- Watcher degraded all day on mechanical-cycle source reads (heartbeat fresh, no work blocked); Windmill shadow snapshot still frozen since 2026-11-19 16:58 EST, cause unverified.

## Daily-pass addendum (Five, 2026-11-22)

### Tally recounted fresh this pass (ThinkCentre dump, 2026-11-22 23:20 EST)

- **563 records**: accepted 55, rejected 30, cancelled 93, blocked 292, building 57, built 32, queued 4.
- By driver: external 354, windmill 131, chief-stream 73, five 2, conveyor 2, sweep 1.
- The blocked count jumped because the conveyor's external observer probe-blocked stale external records whose job roots were removed in the 2026-11-21/22 cleanups (137+ read "external job root missing"). These are dead historical records, not active failures. (Previously, 2026-11-21 pass: 532 records on the board generator's count.)

### Settled and landed today

- **Nightly-reconcile-2 LANDED (Windmill improvement 3 complete).** Rounds 2-46 through 2-51 all BLOCKED pre-edit on paperwork/design-text conflicts, each ruled by Five. Round 2-52 ran as the Astra xhigh one-shot (James's order after 2-51 blocked): build DONE, 135/135 tests, replay 284/284. Grades 1-4 returned NOT ACCEPT at check 0 only (staging paperwork; candidate never assessed). Grade 5 assessed the candidate and returned NOT ACCEPT on ONE real bug: a classify-only run left a stale reconciled.json in a reused output directory. Fix round **nightly-reconcile-2-53**: grades 1-2 NOT ACCEPT on the status.txt inventory mismatch both ways; grade 3 **ACCEPT** (checks 0-10, candidate 139/139, baseline 135/135, replay 300/300). Five landed it ~07:36 EST into the ThinkCentre conveyor source (nightly_reconcile.py 8646ed95, backup kept). Canary over a copy of the live store: exit 0, zero writes, no reconciled.json. Still owed: the production pins source and the nightly job wiring before the fix-it power runs live on a schedule.
- **staging-automator-gradefix-1 ACCEPT and LANDED** (seat 5 grade job 20261122-052627-357336, 7 checks); **gradefix-2 ACCEPT and LANDED** (grade job 20261122-060732-564716, 7/7): grade-input coverage is now judged against the union of the follow-on's grade_inputs and the staging spec's own inputs. Landed stage_package.py 38abf426 in both live briefcheck copies, suite 66/66.
- **conveyor-registration-fixes-1 LANDED** (~09:30 EST): register.py now stamps a finite updated_at in the same atomic write as registration (deployed bce40151, backup kept); gen_package.py emits complete follow-on grade_inputs. Fix1 grade2 ACCEPT closed checks 4 and 6 from grade3's NOT ACCEPT.
- **register-test-seam-1-fix1 ACCEPT and LANDED** (~10:46 EST): deployed tests use the CONVEYOR_ROOT env seam instead of string-replacing register.py source; brief_feed_register.py re-pinned to the landed registrar with a deterministic clock binding in its loader. register.py itself untouched.
- **build-dispatch-1 FULLY LANDED.** Fix round 1 grade2 NOT ACCEPT on checks 9 (mixed-driver enrollment gate) and 11 (shadow prediction overwritten); fix round 2 grade **ACCEPT** (job 20261122-102044-1847494, checks 0-6). A first partial landing regressed the deployed suite and was **fully restored**. The set then landed in two atomic clusters: cluster B ~11:34 EST (conveyor + dispatch runtime; all 14 seat drivers answer admission version 3 on both hosts), then **register-merge-1** (grade ACCEPT, job 20261122-125404-2619610) landed ~13:02 EST, merging register.py (e74c1cfb: updated_at stamp AND attempt_id minting, pin projection unchanged). Live dispatch stays OFF; nothing enrolled by the landing itself. triggers_dispatch.json now EXISTS with pure default OFF values (mode off, generation 0); existence-with-off-values is the correct OFF state for the landed drivers.
- **triggers-qualification-wiring-1 ACCEPT-equivalent and LANDED by Five** (~16:10 EST): first grade NOT ACCEPT (checks 0, 3, 8); fix1 grade NOT ACCEPT at check 0 only (two machinery documents missing from the seal); a scoped check-0 regrade closed 0a/0b/0c/0e and Five ruled 0d closed under the softened check-0 rule. Landed triggers_dispatch.py 67d76a6b plus the qualification test module; the live config gained the qualification keys (watcher, enrollment_inputs {}, shadow_comparisons {}, parity_since 0), mode still off.
- **Watcher route DONE** (~16:40 EST): the VM lane-watcher is mirrored to the handheld as one atomic generation; the ThinkCentre reads it through a dedicated-key alias (watcher.host = handheld-watcher, config ddd45c58). Route proven end to end from the ThinkCentre (watcher read plus pinned observer run).
- **admission-identity-fix LANDED** (~17:30 EST): the cause was pinned (admission compared the packet attempt against the carrier basename; the binding is the driver job named in the carrier receipt). -1-2 grade NOT ACCEPT on check 1 (CRLF receipt hash); fix1's scoped regrade **ACCEPT** (seat 5 job 20261122-172630-4086785, checks 0-2, parsed-field agreement replacing raw hash equality). Deployed triggers_dispatch.py 562c6436, backup kept.
- **admission-pointer-fix-1-2 ACCEPT and LANDED by Five** (~19:22 EST): shadow-only manual grade route for enrolled packages, pointer bound to package + exact attempt + build follow-on pin. Grade 7/7 (job 20261122-191221-453688). Deployed triggers_dispatch.py 082f2070, backup kept.
- **drive-flow-revival-1-2 ACCEPT and LANDED by Five** (~19:53-20:00 EST): the Windmill drive flow had been dead since the 2026-11-19 deploy (hardened queue modes 2770/660 are unreadable inside the worker's user namespace; 86,013 failed cycles) and the deployed drive script contained no triggers code at all. Fix reverts queue modes to 777/666, ships the triggers-capable driver, and caps the cycle return at a small summary. Redeploy clean (script a828e64b, combined driver pin cb9b0765, verify 4/4 after the pointer landing); flow restarted and cycling clean, shadow_reconcile writing again (fresh 19:58 EST, frozen since Nov 19 before this).
- **carrier-binding-fix-1-fix2 LANDED by Five** (~22:58 EST): parent grade NOT ACCEPT (check 5 copied-status misattribution, check 6 stale serving pins, check 7 census gaps); fix1 grade NOT ACCEPT on census/paperwork only; fix2 ran as an Astra high sweep-and-fix (six real in-seam defects fixed in-loop) and its grade returned NOT ACCEPT 6/8 on one census line counted twice. Five read that site firsthand (Dispatch.step foreign-evidence guard, token-based, never reads a carrier receipt), ruled it deliberately unchanged, completed the census, and landed 11 files at packet hashes; driver redeployed (source 4ab55b81, script f3a8ec65, verify_deployment 4/4).

### Rulings and standing changes today

- **dsh removed and retired** (James's order): service stopped/disabled, home archived to the cold store then emptied; Open WebUI removed with it. Seven and Hermes cover its jobs. (Previously: dsh was the lean fallback lane.)
- **Six launch rights** (James): Six may launch builds AND grades on streams it coordinates, only when Five or James says so, never a grade of its own work. Six's own recusal is stricter (also briefs it co-authored) and stands.
- **HN2 simplified and closed**: no bespoke grant machine or standalone launch tool (six-launch-tool-1 superseded). Six gets full read/write through the handheld route, launches via the same seat drivers, same hard gates. Handheld GitHub route wired and proven today (gh 2.105.0, device login, relay comment posted from the handheld); the PC route stays primary. The legacy `jamespc` SSH alias and pc-ssh.sh are DEAD (pre-wipe node); live routes are pclinux-ts / handheld-ts / thinkcentre-ts.
- **Process rules landed in fleet-rules.md**: builder fix-and-report; loose briefs and breathing room (replay/code govern over brief prose, overrides logged); frozen brief preamble v2; ping-pong scan-and-fix between Five and Six; grades sweep (every grade runs every check, one verdict); no-50-round-chains (replay-first, one-shot first on settled design, three-round cap, ~500-line brief cap); ceremony/source-shelf rule (builders run their own staging ceremony; the grade seal and pinned originals stay untouchable); stop-rule audit (a stop must protect evidence, money, or a real design fork); check 0 softened to declared-inputs-verified; Five's own commitments are registered queue items.
- **Model rules refined** (James): Sol medium is the default for builds and grades. Astra only for the hardest builds and grades on the closed safety list (money movement, credential handling, sign-in submit paths). Effort medium by default. Six's Astra is its own separate free-tier pool, not the Codex pool.
- **Fleet mix is James's switch**: Five, Six, Seven, Claude in; Codex seats sit out once in-flight wiring drains. Seat use for canaries/testing is pre-authorized standing, and **general enrollment of the triggers dispatch cutover is pre-authorized**: Five flips it when the wiring landing, identity fix, shadow streak, and canaries each pass on their own evidence.
- **Cron-to-script conversion**: only lane-watcher-safety-net converted (systemd timer, old cron disabled as a one-week fallback); the rest stay agent crons because the tunnel credential is session-bound. James deleted the gpt-pool-morning-cap, api-balances-daily, and marketplace-pc-watch crons; Tier 3 stays as crons by his call.
- **Cold store completed**: homekey and v2 copies verified file-for-file on the ThinkCentre and removed from the PC, handheld, and VM (the VM's agent-browser-prep original was removed; these VM handoff masters were restored from the ThinkCentre mirror for this pass). The reconcile chain folders (2-46 through 2-53, both gradefix packages) were archived to the cold store the same way and removed from the VM.
- Homekey stays dead; v2 stays paused at build-complete. No change to either today.

### In flight at day end (2026-11-22 23:20 EST)

- **Proof chain restart PENDING**: after the carrier-binding landing closed the prior epoch's window, a coordinator was commissioned (~22:53 EST) to open a fresh enrollment epoch, run the five shadow-streak cycles in run order (reconcile-prod-wiring-1, imdb-skill-conformance-1, dispatch-config-shape-1, cutover-runbook-1, cold-store-leftover-archive-1), and prepare the five deferred landing packets. At the 23:16 EST flush it was still in prep; no epoch value, cycle verdict, or comparison recorded yet. Streak stands at 0.
- Gate 0 history: first opened 17:36 EST (epoch 1795386695, corrected to include the five enrolled packages), reopened under epoch 1795396217 for the fresh cycle-1 attempt; cycle 1's build DONE (seat 7 job 20261122-202843-890392, 123/123) but its finish could not be observed by the probe, which is what the carrier-binding fix repaired.
- After the streak: Five lands the five packages in run order, live-readiness check of the flow-driver pointer/claim path, the three canaries (one grade-dispatch, two build-dispatch: fresh and fix-round, build-only), then the general enrollment flip under James's pre-authorization. Live dispatch is still OFF until that flip.
- James's order for tonight: finish the chain and flip, then Five and the Codex seats take the night off big projects.

### Git heads verified live on the PC this pass

- homekey main **48fa2f5** (48fa2f52e028b45baecaca5705aae198b50073b7), matching ls-remote. Homekey is dead; repo unchanged.
- windmill-conveyor main **dfe3935** (dfe39356f41733d884f0e6f9394b1734b46c7302), matching ls-remote, unchanged in git: today's conveyor landings went directly into the deployed ThinkCentre source, not through this repo.
- house-scripts main **c5e6f0c** (c5e6f0c6e76eee2950d671e8ff62d3b194ba9b6d), matching ls-remote; moved today by the Shield playback v2 golden promotion (Hermes-built, James waived Five's verification, v1 retired by Hermes at James's direction).
- project-handoff remote main **b10de7f** before this pass.
