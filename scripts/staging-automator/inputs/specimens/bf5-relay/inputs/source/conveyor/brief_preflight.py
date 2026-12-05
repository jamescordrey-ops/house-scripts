"""Build-brief claims parsing and declared frozen-test conflict screening."""
import hashlib
import json
import re
import stat
from pathlib import Path

HEADING = '## Baseline claims (machine-readable)'


class ClaimsError(ValueError):
    def __init__(self, category, detail):
        self.category = category
        super().__init__(detail)


class FrozenTestUnavailable(ValueError):
    pass


def parse_claims(text):
    if HEADING not in text:
        if re.search(r'^#{1,6} .*baseline|^#{1,6} .*gate', text, re.I | re.M):
            raise ClaimsError('baseline-claims-missing', 'prose baseline or gates section has no canonical claims block')
        return None
    after = text.split(HEADING, 1)[1]
    match = re.search(r'```json\s*([\s\S]*?)```', after)
    if not match:
        raise ClaimsError('baseline-claims-malformed', 'canonical heading has no fenced JSON block')
    try:
        claims = json.loads(match.group(1))
    except (ValueError, TypeError) as exc:
        raise ClaimsError('baseline-claims-malformed', 'invalid canonical JSON: ' + str(exc)) from exc
    if not isinstance(claims, dict) or not isinstance(claims.get('suite'), dict) or not isinstance(claims.get('gates'), list):
        raise ClaimsError('baseline-claims-malformed', 'claims require suite and gates')
    suite = claims['suite']
    required = ('cwd', 'command', 'tests_run', 'passed', 'failed', 'errors', 'skipped', 'failures')
    if any(k not in suite for k in required) or not isinstance(suite['command'], list) or not isinstance(suite['failures'], list):
        raise ClaimsError('baseline-claims-malformed', 'suite schema is incomplete')
    claims.setdefault('frozen_tests', [])
    claims.setdefault('behavior_changes', [])
    if not isinstance(claims['frozen_tests'], list) or not isinstance(claims['behavior_changes'], list):
        raise ClaimsError('baseline-claims-malformed', 'frozen_tests and behavior_changes must be lists')
    if (not isinstance(suite['cwd'], str) or not all(type(suite.get(k)) is int and suite[k] >= 0
            for k in ('tests_run','passed','failed','errors','skipped'))):
        raise ClaimsError('baseline-claims-malformed', 'suite cwd and counts have invalid types')
    for failure in suite['failures']:
        if not isinstance(failure, dict) or not isinstance(failure.get('test'), str) or failure.get('kind') not in ('failure','error'):
            raise ClaimsError('baseline-claims-malformed', 'failure entries require test and failure/error kind')
        if 'reason_contains' in failure and not isinstance(failure['reason_contains'], str):
            raise ClaimsError('baseline-claims-malformed', 'reason_contains must be a string')
    for gate in claims['gates']:
        code_ref = gate.get('code_ref') if isinstance(gate, dict) else None
        if (not isinstance(gate, dict) or not isinstance(gate.get('name'), str)
                or 'expected' not in gate or not isinstance(code_ref, dict)
                or not isinstance(code_ref.get('path'), str) or not isinstance(code_ref.get('symbol'), str)):
            raise ClaimsError('baseline-claims-malformed', 'gate entries require name, expected, and code_ref path/symbol')
    for change in claims['behavior_changes']:
        if (not isinstance(change, dict) or not isinstance(change.get('id'), str)
                or not isinstance(change.get('code_paths'), list) or not isinstance(change.get('affected_tests'), list)
                or not isinstance(change.get('reconciliations', {}), dict)):
            raise ClaimsError('baseline-claims-malformed', 'behavior changes require id, code_paths, affected_tests, and reconciliations')
    return claims


def _screen_file(path):
    # Path.is_file can hide access errors, and opening a FIFO can hang.
    try:
        mode = path.stat().st_mode
    except (FileNotFoundError, NotADirectoryError):
        return False
    if stat.S_ISDIR(mode):
        return False
    if not stat.S_ISREG(mode):
        raise ValueError('unsupported conflict screen input')
    return True


def direct_reference(test_path, code_path, code_symbols=(), *, strict=False):
    test_path = Path(test_path)
    try:
        if strict and not stat.S_ISREG(test_path.stat().st_mode):
            raise ValueError('unsupported conflict screen input')
        text = test_path.read_text(errors='replace')
    except OSError:
        if strict:
            raise
        return False
    stem = Path(code_path).stem
    return (re.search(r'^\s*(?:from\s+' + re.escape(stem) + r'\s+import|import\s+' + re.escape(stem) + r'(?:\W|$))', text, re.M) is not None
            or Path(code_path).name in text
            or any(re.search(r'\b' + re.escape(s) + r'\b', text) for s in code_symbols))


def screen_conflicts(claims, tree, *, strict=False):
    hits = []
    frozen = set(claims.get('frozen_tests', []))
    for change in claims.get('behavior_changes', []):
        rec = change.get('reconciliations', {})
        paths = change.get('code_paths', [])
        for test in change.get('affected_tests', []):
            if test in frozen and not (isinstance(rec.get(test), str) and rec[test].strip()):
                hits.append({'change': change.get('id'), 'test': test, 'reason': 'frozen affected test lacks reconciliation'})
        for test in frozen:
            test_path = Path(tree) / test
            for code in paths:
                code_path = Path(tree) / code
                symbols = []
                code_is_file = _screen_file(code_path) if strict else code_path.is_file()
                if code_is_file:
                    try:
                        import ast
                        module = ast.parse(code_path.read_text(errors='replace'))
                        for node in module.body:
                            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                                symbols.append(node.name)
                            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                                targets = node.targets if isinstance(node, ast.Assign) else [node.target]
                                symbols.extend(t.id for t in targets if isinstance(t, ast.Name))
                    except SyntaxError:
                        pass
                try:
                    references = direct_reference(test_path, code, symbols, strict=strict)
                except (FileNotFoundError, NotADirectoryError, IsADirectoryError) as exc:
                    raise FrozenTestUnavailable(f'frozen test {test!r} unavailable: {type(exc).__name__}') from exc
                if references and not (isinstance(rec.get(test), str) and rec[test].strip()):
                    hits.append({'change': change.get('id'), 'test': test, 'code_path': code, 'reason': 'direct frozen-test reference lacks reconciliation'})
    return hits


def claims_hash(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def compare_suite(claim, actual):
    mismatches = []
    for key in ('tests_run', 'passed', 'failed', 'errors', 'skipped'):
        if claim.get(key) != actual.get(key):
            mismatches.append({'path': 'suite.' + key, 'expected': claim.get(key), 'actual': actual.get(key)})
    def norm(items):
        return sorted((x.get('test'), x.get('kind')) for x in items)
    if norm(claim.get('failures', [])) != norm(actual.get('failures', [])):
        mismatches.append({'path': 'suite.failures', 'expected': claim.get('failures', []), 'actual': actual.get('failures', [])})
    actual_by = {(x.get('test'), x.get('kind')): x for x in actual.get('failures', [])}
    for item in claim.get('failures', []):
        reason = item.get('reason_contains')
        if reason and reason not in actual_by.get((item.get('test'), item.get('kind')), {}).get('reason', ''):
            mismatches.append({'path': 'suite.failures.reason_contains', 'expected': reason, 'actual': actual_by.get((item.get('test'), item.get('kind')), {}).get('reason')})
    return mismatches


def canonical(value):
    return json.loads(json.dumps(value, sort_keys=True, separators=(',', ':')))
