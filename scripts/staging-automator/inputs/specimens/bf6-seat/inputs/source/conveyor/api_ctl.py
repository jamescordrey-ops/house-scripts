"""ThinkCentre-local API helper. Never emits authentication material."""
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy_windmill import call, WS


def main():
    token = call('POST', '/auth/login', body={'email': 'admin@windmill.dev', 'password': Path('/srv/archive/windmill-stack/admin-password.txt').read_text().strip()})
    op = sys.argv[1]
    root = Path('/srv/archive/windmill-stack/pilot/conveyor')
    if op == 'start':
        running = root / 'running-flow.json'
        if running.exists():
            previous = json.loads(running.read_text())['job_id']
            current = call('GET', '/w/%s/jobs_u/get/%s' % (WS, previous), token=token)
            if current.get('type') == 'QueuedJob':
                print(json.dumps({'job_id': previous, 'already_running': True}))
                return
        job = call('POST', '/w/%s/jobs/run/f/f/agent_browser_pipeline/conveyor' % WS, token=token, body={})
        (root / 'running-flow.json').write_text(json.dumps({'job_id': job}))
        print(json.dumps({'job_id': job}))
    elif op == 'cycle':
        trigger = None
        raw = sys.argv[2] if len(sys.argv) > 2 else os.environ.get('CONVEYOR_TRIGGER_JSON')
        if raw:
            trigger = json.loads(raw)
        body = {} if trigger is None else {'trigger': trigger}
        print(call('POST', '/w/%s/jobs/run_wait_result/p/f/agent_browser_pipeline/conveyor_drive' % WS, token=token, body=body))
    elif op == 'status':
        job = json.loads((root / 'running-flow.json').read_text())['job_id']
        r = call('GET', '/w/%s/jobs_u/get/%s' % (WS, job), token=token)
        modules = (r.get('flow_status') or {}).get('modules', [])
        loop = modules[0] if modules else {}
        success = loop.get('flow_jobs_success', [])
        print(json.dumps({'id': r.get('id'), 'type': r.get('type'), 'running': r.get('running'),
                          'success': r.get('success'), 'iteration': loop.get('iterator', {}).get('index'),
                          'completed_cycles': sum(x is True for x in success),
                          'failed_cycles': sum(x is False for x in success), 'latest_job': loop.get('job'),
                          'result': r.get('result') if r.get('type') == 'CompletedJob' else None}))
    elif op == 'cancel':
        job = json.loads((root / 'running-flow.json').read_text())['job_id']
        print(call('POST', '/w/%s/jobs_u/queue/cancel/%s' % (WS, job), token=token, body={'reason': 'conveyor deployment update'}))


if __name__ == '__main__':
    main()
