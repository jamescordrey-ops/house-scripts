"""Run the staged admission suite with the baseline test inventory on either tree."""
from pathlib import Path
import runpy
import sys
import unittest

sys.path.insert(0, str(Path.cwd()))
baseline_tests = Path(__file__).resolve().parents[1] / 'inputs/conveyor/tests'
modules = {p.stem for p in baseline_tests.glob('test_*.py')}
original = unittest.defaultTestLoader.discover

def discover(*args, **kwargs):
    suite = original(*args, **kwargs)

    def baseline_only(tests):
        for test in tests:
            if isinstance(test, unittest.TestSuite):
                yield from baseline_only(test)
            elif test.id().split('.')[0] in modules:
                yield test

    return unittest.TestSuite(baseline_only(suite))

unittest.defaultTestLoader.discover = discover
runpy.run_path('run_admission_suite.py', run_name='__main__')
