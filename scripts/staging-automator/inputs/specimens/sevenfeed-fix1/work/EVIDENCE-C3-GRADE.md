# C3 grade evidence (conveyor-c3-1, graded 2026-11-14, settled REJECT by Five)

Verdict: NOT ACCEPT (Astra, independent, one pass). 6 of 7 check
groups pass: full suite 93/94 with the sole failure the accepted
test_shipped_constants baseline; grade-folder allowlist exact;
post-grade mutation voids the grade and parks blocked; the
safety-path family rule refuses Sol and Terra with zero attempts
and launches Astra; grandfathered records complete unchanged;
deploy manifest hashes all match.

F1 (fix now, the rejection cause): patched/register.py adds
`grade_folder` to the record before comparing the submitted
work_order_pin, and the C3 pin projection includes that field.
A submission carrying a valid pre-C3 pin (which cannot include
grade_folder) is therefore rejected with "work_order_pin
mismatch: submitted record differs from its pin". Trigger: Five
re-registers an archived package, or any package, carrying its
existing valid pin under a fresh package ID. This breaks the
brief's compatibility rule (previously valid submissions stay
valid) and the C1 semantic freeze. Ordinary unpinned submissions
and already-registered legacy records are unaffected.

The grade's focused verification list for the correction:
1. A valid legacy carried pin is accepted.
2. An actually altered carried-pin submission is still rejected.
3. The newly minted C3 pin stored on the record includes
   grade_folder.
4. Unpinned registration is preserved.
5. Legacy driving is preserved.

N1 (notate and move on, named limit): the grade-folder allowlist
is enforced at preparation, not rescanned at launch; an outside
writer adding a file to the prepared folder in the dispatch
window leaves it visible to the grade. No conveyor path copies
files there; the prepared folder is owned by the grade workflow.
Not a fix-round item.
