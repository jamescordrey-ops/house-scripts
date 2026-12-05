# capture-state-dir-mode-1-fix4 — judge get/view containment on the fully resolved destination, so a write landing in the state root passes through the seam first

Build brief, fix round 4. Sandbox: this package dir (/home/bazzite/packages/capture-state-dir-mode-1-fix4 on the PC) is your work dir. Build on the PC. A staging copy of this package also sits on the handheld at the same path; work only in the PC copy. Pool read before this launch is recorded by the launcher in NOW.md.

## Where this stands

Round 1 (package capture-state-dir-mode-1, builder handheld seat 5) built the shared seam `ensure_state_dir` and routed most state-dir creation paths through it; its grade (handheld seat 3) returned NOT ACCEPT on check 1 with two bypass paths. Fix round 1 (builder handheld seat 1) routed those two paths through the seam; its focused recheck (handheld seat 2) returned NOT ACCEPT on check 3 with one traversal bypass. Fix round 2 (builder handheld seat 6) normalized the hnode output path before the containment decision; its focused recheck (handheld seat 7) returned NOT ACCEPT on check 3 with one destination-equals-root bypass. Fix round 3 (builder handheld seat 4) made `_prepare_output` refuse a destination that resolves to the state-root path itself; its focused recheck (PC seat 2) passed 5 of 6 checks — destination-equals-root is clean — and returned NOT ACCEPT on the invariant (its section 3) with exactly one bypass remaining, the symlink case below. All four verdicts are staged as evidence in this package dir — EVIDENCE-round1-GRADE-VERDICT.md, EVIDENCE-fix1-recheck-GRADE-VERDICT.md, EVIDENCE-fix2-recheck-GRADE-VERDICT.md, and EVIDENCE-fix3-recheck-GRADE-VERDICT.md; read the fix3 recheck verdict (its section 3) before you edit. Fix round 3's RESULTS.md and patch are staged as EVIDENCE-fix3-RESULTS.md and EVIDENCE-fix3-changes.patch. Everything the rechecks passed stands — do not redo it. This round closes the CLASS the bypass belongs to, not just the one case: any get/view write whose fully resolved destination lies inside, through, or onto the state root must pass through the shared seam before the write lands.

## Baseline

- inputs/house-scripts/scripts/housenode/ is the fix3 candidate tree (62 files; hnode.py sha256 fab371dff86bfdb0a0f47bf84e589f8f86f7630ced35110b1302b3a7690fe36a, housenode.py sha256 d796b9614fc1eef6a9917989c26f4eb24153671afbc7b81854644acf9c9d2060, tests/test_state_dir.py sha256 002e34963a0dd8930b40624011cd924abf7d68fee97c5909f14232f27753876a — the exact tree the fix3 recheck measured). inputs/proof_runner.py is the pinned reference (sha256 bad2a1cdfc1f3adf001103af4da3936e2ce05fa56f65904d5597d31b182b3c56). BASELINE.sha256 sits at the package root (63 entries, paths relative to inputs/). Verify before you edit: run `sha256sum -c ../BASELINE.sha256` from inside inputs/; a mismatch stops the build.

## The one failing path (from the fix3 recheck, section 3 — fix-now)

**hnode.py `_prepare_output`** (fix3 candidate, lines 120–133). The helper resolves the output PARENT (`directory = local.parent.resolve()`), builds `output = directory / local.name`, and fix3's equality refusal correctly judges `output.resolve()` against the state root. But the containment decision that routes a write through the seam still judges the PARENT: `if directory.is_relative_to(resolved_state): _ensure_state_dir(state)`. When the output's final component is an existing file symlink whose target is a file INSIDE the state root, the alias's parent is OUTSIDE the root, so the seam is skipped; the write then follows the symlink and lands inside the root without any provisioning. The recheck reproduced it once per command (get and view) with a fresh 0755 fixture root and an ordinary persistent file symlink: both commands exited 0, wrote the expected bytes to a 0644 file inside the root, and left the root at 0755 — after which the pinned capture guard (`_capture_exclusion()` in the hold reference) refuses the root with `PermissionError: capture exclusion unavailable`, so the next capture is blocked. The trigger needs no timing or injection.

## Fix requirements

1. **Judge containment on the fully resolved destination.** In `_prepare_output`, keep fix3's equality refusal exactly as it is and first (a resolved destination equal to the state-root path is refused before anything else). Then, if the fully resolved destination (`output.resolve()`) lies inside the resolved state root, call `_ensure_state_dir(state)` before any mkdir or write — the same seam, the same call shape as the existing contained path. This covers destinations reached directly, through `..` shapes, through a symlinked parent, through a final-component file symlink, and through a chain of symlinks, because the judgment is made on the final resolved path.
2. **The seam runs before the write lands.** When the seam succeeds, the root exists as a 0700 directory before the write follows any symlink into it, so the write lands in a capture-eligible root and the root still measures 0700 afterward.
3. **Seam failure is a refusal.** If the seam raises (the root is a symlink, has another owner, or otherwise cannot be created or tightened to 0700), the error propagates, the command exits non-zero with that clear error, and no write happens — no fallback path, no partial write.
4. **Everything prior stays.** Fix round 1's quarantine and get/view seam routing, fix round 2's normalization and traversal refusal, and fix round 3's destination-equals-root refusal do not change in behavior. Ordinary outside destinations — whose fully resolved destination lies outside the root — keep today's behavior and modes exactly: no seam call for them, and a pre-existing root elsewhere is left untouched by an outside write.
5. **The invariant, full form.** After any get/view call, the state root either does not exist, or is a directory measuring 0700. These commands must never leave a regular file (or any non-directory) at the root path, never create the root at any other mode, and never leave a root they wrote into at a wider mode, by any path shape.
6. **Scope.** Only hnode.py and tests/test_state_dir.py are expected to change. housenode.py stays byte-identical to the baseline. The seam itself (`_ensure_state_dir` and its housenode counterpart) does not change — if you believe it must, stop and report instead of changing it.

## Off-limits (byte-identical when you finish)

- proof_runner.py (reference only; its mode check and hold check stay exactly as they are).
- The capture-hold contract ('capture-hold-v1', the hold state shape, the lock). EVIDENCE files are read-only.
- No cron, wrapper, or one-off chmod script. The fix lives in the component.
- No live PC step beyond this build: the bypass is fixture-provable (the recheck reproduced it with fixtures) and no live changes are authorized here.

## Tests (extend tests/test_state_dir.py in the tree, existing style)

New fixtures — the grader's symlink reproducer and a chain variant, under umask 022 with a fixture HOUSENODE_HOME and a loopback node as in the existing get/view fixtures. Each new fixture must FAIL on the baseline CLI for the grader's reason (the write lands inside the root but the root is left at 0755) and pass on your candidate:

- **get, output alias is a file symlink into a 0755 root:** the state root exists as a real 0755 directory; the requested output path is outside the root and its final component is a symlink to a file inside the root → the command succeeds, the fetched bytes land in the target file inside the root, and the root measures 0700 afterward.
- **view, output alias is a file symlink into a 0755 root:** same shape through cmd_view → succeeds, bytes land inside the root, root measures 0700 afterward.
- **get, symlink chain into a 0755 root:** the requested output path's final component is a symlink to a second symlink (outside the root) that points to a file inside the 0755 root → succeeds, bytes land inside the root, root measures 0700 afterward.
- **view, symlink chain into a 0755 root:** same chain shape through cmd_view → succeeds, bytes land inside the root, root measures 0700 afterward.

Paired suites, same runner, baseline tree (this package's inputs/) vs your candidate tree (work/), same commands the grades ran. Baseline (fix3 candidate) counts: `python -m unittest test_house_tools -v` 13/13; `python -m unittest discover -s tests -v` 208/208; `python tests/test_phase7.py` 20/20; `python -m unittest discover -s tests -p test_state_dir.py -v` 30/30. Your candidate must hold every baseline count and pass the 4 new fixtures on top (full discovery 212, focused 34), with failure/error/skip sets empty on both sides and every baseline test ID present.

Report both counts for every command with failure-set identity.

## Deliverables (in this package dir)

- work/ — the patched scripts/housenode tree (copy the staged baseline subtree, edit the copy; only hnode.py and tests/test_state_dir.py are expected to differ — any other changed file needs a stated reason in RESULTS.md).
- changes.patch — your changes vs this package's staged baseline, proven: `git apply --check` + apply on a clean copy of the baseline, and the applied tree matches work/ file for file.
- RESULTS.md — landing packet: the bypass and what changed (file:line); how judging containment on the fully resolved destination composes with fix2's normalization, fix3's equality refusal, and the seam; changed files with sha256; patch-applies-clean proof; paired suite counts with failure-set identity; the new fixture results one by one (including each fixture's baseline failure); re-pin implications (expected: none — homekey and live-config pins do not cover house-scripts; state so explicitly if you confirm it).
- result.txt in the package dir with first line DONE when RESULTS.md is complete.

## Follow-on (already decided, do not do it yourself)

On your finish, a focused recheck launches automatically: the symlink class (the file-symlink and chain cases, get and view) plus the full check-3 fixture set from the earlier rounds plus the destination-equals-root set, run by a seat that touched no round of this package (not any handheld seat, not PC seat 2, and not your seat). The recheck staging follows the corrected manifest rule: GRADE-INPUTS.sha256 covers every package-staged input including the grade brief itself, with no self-entry for the manifest; the driver's own .codex-rc-*/ folder inside the grade dir is a launch artifact, excluded from the manifest, and its brief.txt is verified byte-identical (cmp) to the pinned grade brief. On ACCEPT, Five lands everything (the round 1 + fix1 + fix2 + fix3 + fix4 final tree) via the PC git route and lands capture_hold.py with its named limit recorded (a standalone hold call creates an absent root at 0700 but leaves an existing wider root unrepaired until a component runs). On NOT ACCEPT, findings return to Five. You do not commit, push, deploy, grade, or land anything.
