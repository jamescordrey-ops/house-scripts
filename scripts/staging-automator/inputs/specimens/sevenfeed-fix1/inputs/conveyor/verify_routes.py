"""ThinkCentre: verify both routes inside an actual Windmill job sandbox."""
import json
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy_windmill import call, WS

token = call('POST', '/auth/login', body={'email':'admin@windmill.dev','password':Path('/srv/archive/windmill-stack/admin-password.txt').read_text().strip()})
content = '''import importlib.util
spec = importlib.util.spec_from_file_location('conveyor', '/pilot/conveyor/source/conveyor/conveyor.py')
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
def main():
    out = {}
    for machine in ('handheld', 'pc'):
        try:
            out[machine] = module.run_program("import json,socket;print(json.dumps({'host':socket.gethostname()}))", machine)
        except Exception as e:
            out[machine] = {'error':str(e)}
    return out
'''
p='f/agent_browser_pipeline/conveyor_route_check'
b={'path':p,'summary':'Check conveyor pinned routes from actual job sandbox','content':content,'language':'python3','schema':{'type':'object','properties':{}}}
try:b['parent_hash']=call('GET','/w/%s/scripts/get/p/%s'%(WS,p),token=token)['hash']
except Exception:pass
call('POST','/w/%s/scripts/create'%WS,token=token,body=b)
for _ in range(20):
    status = call('GET','/w/%s/scripts/get/p/%s'%(WS,p),token=token)
    if status.get('lock') is not None:
        break
    time.sleep(1)
else:
    raise RuntimeError('route-check script dependency lock unavailable')
print(json.dumps(call('POST','/w/%s/jobs/run_wait_result/p/%s'%(WS,p),token=token,body={})))
