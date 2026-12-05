"""Interrupt only drill-kill's first job. Never used by the conveyor."""
import json
from pathlib import Path
import sys
sys.path.insert(0, '/tmp')
import pilot_launch
p = json.loads(Path('/pilot/conveyor/packages/drill-kill3.json').read_text())
j = p['work_orders']['build']['job']
program = '''import json,os,subprocess,time
work='/home/bazzite/windmill-generalize/drills/drill-kill3'
job=__JOB__
started=os.path.exists(work+'/kill-once.txt')
if not started:
 print(json.dumps({'interrupted':False,'reason':'waiting for build sleep marker'}))
else:
 sess=open(job['job_dir']+'/tmux-session.txt').read().strip()
 subprocess.run(['systemctl','--user','kill','--signal=SIGKILL',job['unit']],capture_output=True)
 subprocess.run(['tmux','send-keys','-t',sess,'C-c'])
 time.sleep(2)
 subprocess.run(['tmux','kill-session','-t',sess],capture_output=True)
 print(json.dumps({'interrupted':True,'killed_at':time.time(),'job_id':job['job_id'],'unit':job['unit'],'status_exists':os.path.exists(job['job_dir']+'/status.txt'),'result_exists':os.path.exists(job['job_dir']+'/result.txt')}))
'''.replace('__JOB__', repr(j))
r = pilot_launch.hh_run(program)
print(json.dumps(r))
if r.get('interrupted'):
    Path('/pilot/conveyor/drill-kill3-evidence.json').write_text(json.dumps(r, indent=2))
