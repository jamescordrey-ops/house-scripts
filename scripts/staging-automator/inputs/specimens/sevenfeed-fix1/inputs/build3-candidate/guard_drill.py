"""Run on ThinkCentre. Two live cycles with a sweep-owned sentinel."""
import hashlib
import json
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy_windmill import call, WS
root = Path('/srv/archive/windmill-stack/pilot/conveyor')
p = root / 'packages/drill-sweep.json'
sha = lambda: hashlib.sha256(p.read_bytes()).hexdigest()
before = {'sha256': sha(), 'mtime_ns': p.stat().st_mtime_ns}
token = call('POST', '/auth/login', body={'email': 'admin@windmill.dev', 'password': Path('/srv/archive/windmill-stack/admin-password.txt').read_text().strip()})
checks = []
for i in range(2):
    r = call('POST', '/w/%s/jobs/run_wait_result/p/f/agent_browser_pipeline/conveyor_drive' % WS, token=token, body={})
    after = {'sha256': sha(), 'mtime_ns': p.stat().st_mtime_ns}
    checks.append({'cycle': i+1, 'ts': time.time(), 'unchanged': before == after, **after, 'cycle_result': r})
report = {'before': before, 'cycles': checks, 'passed': sum(c['unchanged'] for c in checks), 'total': 2}
(root / 'drill3-evidence.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report))
