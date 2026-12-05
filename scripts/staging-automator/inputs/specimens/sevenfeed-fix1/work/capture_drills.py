"""Capture and independently recheck the disposable artifacts. Run inside worker."""
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, '/tmp')
import pilot_launch
root = Path('/pilot/conveyor')
paths = []
for name in ['drill-a', 'drill-b', 'drill-kill3', 'drill-trust']:
    base = '/home/bazzite/windmill-generalize/drills/' + name
    paths.extend(base + '/' + n for n in ['input.txt', 'build-results.md', 'findings.md'])
program = '''import hashlib,json,os
paths=__PATHS__
files={}
for p in paths:
 if os.path.isfile(p):
  data=open(p,'rb').read()
  files[p]={'text':data.decode(),'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)}
print(json.dumps(files))
'''.replace('__PATHS__', repr(paths))
files = pilot_launch.hh_run(program)
checks = []
packages = {p.stem: json.loads(p.read_text()) for p in (root / 'packages').glob('*.json')}
for name in ['drill-a', 'drill-b', 'drill-kill3', 'drill-trust']:
    base = '/home/bazzite/windmill-generalize/drills/' + name
    digest = hashlib.sha256(files[base + '/input.txt']['text'].encode()).hexdigest()
    stages = [('build', 'build-results.md')]
    if packages[name]['grade_follows']:
        stages.append(('grade', 'findings.md'))
    for stage, result in stages:
        artifact = files[base + '/' + result]
        actual = hashlib.sha256(artifact['text'].encode()).hexdigest()
        checks.append({'check': name + ':' + stage + ':input-hash', 'passed': digest in artifact['text'] and 'CHECKS: 1/1' in artifact['text']})
        expected = packages[name]['work_orders'][stage]['evidence']['deliverables'][result]['sha256']
        checks.append({'check': name + ':' + stage + ':flow-artifact-hash', 'passed': expected == actual == artifact['sha256']})
report = {'captured_at': __import__('time').time(), 'checks': checks, 'passed': sum(c['passed'] for c in checks),
          'total': len(checks), 'files': files, 'packages': packages}
(root / 'artifact-checks.json').write_text(json.dumps(report, indent=2))
print(json.dumps({k: report[k] for k in ['captured_at', 'passed', 'total', 'checks']}))
