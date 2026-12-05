"""Disposable drill fixtures only. Run inside the existing Windmill worker."""
import base64
import hashlib
import json
from pathlib import Path
import sys
sys.path.insert(0, '/tmp')
import pilot_launch

fixtures = json.loads(Path('/tmp/drill-fixtures.json').read_text())
program = 'import base64,json,os\nf=json.loads(base64.b64decode(' + repr(base64.b64encode(json.dumps(fixtures['files']).encode()).decode()) + '))\nfor p,s in f.items():\n os.makedirs(os.path.dirname(p),exist_ok=True)\n open(p,"w").write(s)\nprint(json.dumps({"staged":len(f)}))\n'
print(pilot_launch.hh_run(program))
root = Path('/pilot/conveyor/packages')
for p in fixtures['packages']:
    path = root / (p['package_id'] + '.json')
    if path.exists():
        raise ValueError('drill already exists')
    path.write_text(json.dumps(p, indent=2))
