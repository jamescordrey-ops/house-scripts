"""Run inside the worker with a reviewed bundle {package: record, files: {absolute_path: text}}.
Stages only the named work folders. Does not register or launch anything.
"""
import base64
import hashlib
import json
from pathlib import Path
import sys
from conveyor import run_program, validate

bundle = json.loads(Path(sys.argv[1]).read_text())
p = bundle['package']
validate(p)
roots = [p['work_dir']] + [w['work_dir'] for w in p['work_orders'].values() if w.get('work_dir')]
program = '''import base64,hashlib,json,os
from pathlib import Path
bundle=json.loads(base64.b64decode(__BUNDLE__))
roots=[Path(p).resolve() for p in bundle['roots']]
checked=[]
for name,text in bundle['files'].items():
 p=Path(name).resolve()
 if not any(root in p.parents for root in roots): raise ValueError('file outside work folders')
 data=text.encode()
 if p.exists() and p.read_bytes()!=data: raise ValueError('existing file differs: '+str(p))
 checked.append((p,data))
for p,data in checked:
 p.parent.mkdir(parents=True,exist_ok=True)
 p.write_bytes(data)
print(json.dumps({'staged':[{'path':str(p),'sha256':hashlib.sha256(data).hexdigest(),'bytes':len(data)} for p,data in checked]}))
'''.replace('__BUNDLE__', repr(base64.b64encode(json.dumps({'roots': roots, 'files': bundle['files']}).encode()).decode()))
print(json.dumps(run_program(program, p['machine'])))
