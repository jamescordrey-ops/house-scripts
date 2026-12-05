# Grade brief: conveyor C3 fix round (carried-pin compatibility)

## What you are grading

A focused verification of the F1 correction to conveyor C3, not
a re-grade of C3. The c3-1 grade (staged as EVIDENCE-C3-GRADE.md)
passed 6 of 7 groups; this grade covers the correction and the
regression surface around it. One pass, Astra.

## Checks

1. The five focused verifications, run independently:
   a valid legacy carried pin registers; an altered carried pin
   is rejected; the stored record's minted pin includes
   grade_folder; an unpinned submission registers; a legacy
   record drives to completion unchanged.
2. The original F1 repro, rerun both ways: the baseline register
   script and the patched one against the same valid carried-pin
   input now agree (both queue it), and against an altered input
   both refuse.
3. Full suite fresh: green except the accepted
   test_shipped_constants baseline failure; the 18 C3 tests pass;
   frozen files (test_conveyor.py, test_probe.py,
   test_history.py) byte-identical; C1/C2 test files unchanged
   from the c3-1 payload.
4. Diff confinement: against the staged c3-1 payload, only the
   pin comparison and its tests differ. Any other semantic change
   is a finding.
5. Deploy manifest: hashes match the new payload; the deploy
   steps and rollback are C3's, with the records warning updated.

## Rules

N1 is a named limit from the c3-1 grade; do not re-litigate it.
State the real-world trigger for any new finding; a finding with
no plausible real trigger is a note, not a blocker. Write the
verdict as the first line of CONVEYOR-C3-2-GRADE.md: ACCEPT or
NOT ACCEPT, then the evidence.
