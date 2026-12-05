"""Offline checks for the exact single-file Windmill driver payload."""
import ast
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from deploy_conveyor import assemble_driver


SOURCE = Path(__file__).resolve().parents[1]

# Run only the uploaded module's import and helper functions, never the driver.
PROBE = r"""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import sys
import tempfile

cwd = Path.cwd()
payload = cwd / 'uploaded_conveyor.py'
assert set(cwd.iterdir()) == {payload}
assert not (cwd / 'brief_preflight.py').exists()
assert 'PYTHONPATH' not in os.environ
assert importlib.util.find_spec('brief_preflight') is None
spec = importlib.util.spec_from_file_location('uploaded_conveyor', payload)
driver = importlib.util.module_from_spec(spec)
sys.modules[spec.name] = driver
spec.loader.exec_module(driver)
helper = driver.brief_preflight

assert helper.HEADING == '## Baseline claims (machine-readable)'
for name in ('ClaimsError', 'parse_claims', 'screen_conflicts', 'compare_suite',
             'canonical', 'claims_hash', 'direct_reference'):
    assert callable(getattr(helper, name)), name

suite = dict(cwd='source/conveyor', command=['python3', '-m', 'unittest'],
             tests_run=1, passed=1, failed=0, errors=0, skipped=0, failures=[])
claims = dict(suite=suite, gates=[], frozen_tests=['test_fixture.py'],
              behavior_changes=[dict(id='change', code_paths=['fixture.py'],
                                     affected_tests=['test_fixture.py'])])
brief = helper.HEADING + '\n```json\n' + json.dumps(claims) + '\n```\n'
assert helper.parse_claims(brief) == claims
try:
    helper.parse_claims(helper.HEADING + '\n```json\n{broken}\n```\n')
except helper.ClaimsError as exc:
    assert helper.ClaimsError.__bases__ == (ValueError,)
    assert exc.category == 'baseline-claims-malformed'
    assert isinstance(exc.__cause__, json.JSONDecodeError)
else:
    raise AssertionError('malformed claims block was accepted')

with tempfile.TemporaryDirectory() as temp:
    tree = Path(temp)
    code = tree / 'fixture.py'
    test = tree / 'test_fixture.py'
    code.write_text('def checked(): pass\n', encoding='utf-8')
    test.write_text('import fixture\nfixture.checked()\n', encoding='utf-8')
    hits = helper.screen_conflicts(claims, tree)
    assert {hit['reason'] for hit in hits} == {
        'frozen affected test lacks reconciliation',
        'direct frozen-test reference lacks reconciliation',
    }, hits
    claims['behavior_changes'][0]['reconciliations'] = {'test_fixture.py': 'reviewed'}
    assert helper.screen_conflicts(claims, tree) == []
    assert helper.direct_reference(test, code)
    assert helper.claims_hash(code) == hashlib.sha256(code.read_bytes()).hexdigest()

assert helper.compare_suite(suite, suite) == []
assert helper.compare_suite(suite, dict(suite, skipped=1)) == [
    {'path': 'suite.skipped', 'expected': 0, 'actual': 1},
]
canonical = helper.canonical({'z': ('x',), 'a': 1})
assert list(canonical) == ['a', 'z'] and canonical == {'a': 1, 'z': ['x']}
assert set(cwd.iterdir()) == {payload}
"""


class UploadedDriverTests(unittest.TestCase):
    def test_uploaded_driver_has_only_stdlib_top_level_imports(self):
        payload = assemble_driver(SOURCE)
        tree = ast.parse(payload)
        modules = set()
        embedded = {}
        for node in tree.body:
            if isinstance(node, ast.Import):
                modules.update(alias.name.split('.')[0] for alias in node.names)
            elif isinstance(node, ast.ImportFrom):
                self.assertEqual(node.level, 0, 'uploaded driver cannot use relative imports')
                modules.add(node.module.split('.')[0])
            elif isinstance(node, ast.Assign):
                for target in node.targets:
                    if isinstance(target, ast.Name) and target.id in {
                        'LANE_CODE', 'BRIEF_PREFLIGHT_CODE',
                    }:
                        embedded[target.id] = ast.literal_eval(node.value)
        self.assertTrue(modules, 'expected a nonempty driver import list')
        self.assertEqual(modules - sys.stdlib_module_names, set())
        self.assertEqual(embedded, {
            'LANE_CODE': (SOURCE / 'lane_ctl.py').read_text(),
            'BRIEF_PREFLIGHT_CODE': (SOURCE / 'brief_preflight.py').read_text(),
        })

    def test_verifier_reconstructs_exact_deployer_bytes(self):
        path = SOURCE / 'verify_deployment.py'
        tree = ast.parse(path.read_text(), filename=str(path))
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef)
                     and node.name == 'assemble_driver']
        assignments = [node.value for node in tree.body if isinstance(node, ast.Assign)
                       and any(isinstance(target, ast.Name) and target.id == 'content'
                               for target in node.targets)]
        self.assertEqual(len(functions), 1)
        self.assertEqual(len(assignments), 1)
        self.assertEqual(ast.dump(assignments[0]), ast.dump(
            ast.parse('assemble_driver(src)', mode='eval').body))
        # Never import or execute the verifier module: its top level does live I/O.
        namespace = {'src': SOURCE, '__builtins__': {
            'any': any, 'repr': repr, 'ValueError': ValueError,
        }}
        isolated_function = ast.Module(body=functions, type_ignores=[])
        exec(compile(isolated_function, str(path), 'exec'), namespace)
        verified = eval(compile(ast.Expression(assignments[0]), str(path), 'eval'), namespace)
        self.assertEqual(verified.encode('utf-8'), assemble_driver(SOURCE).encode('utf-8'))

    def test_single_file_import_exercises_embedded_preflight(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            self.assertEqual(list(root.iterdir()), [])
            (root / 'uploaded_conveyor.py').write_bytes(assemble_driver(SOURCE).encode('utf-8'))
            env = os.environ.copy()
            env.pop('PYTHONPATH', None)
            env['PYTHONDONTWRITEBYTECODE'] = '1'
            result = subprocess.run(
                [sys.executable, '-I', '-S', '-B', '-c', PROBE], cwd=root, env=env,
                capture_output=True, text=True, timeout=15,
            )
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertFalse((root / 'brief_preflight.py').exists())
