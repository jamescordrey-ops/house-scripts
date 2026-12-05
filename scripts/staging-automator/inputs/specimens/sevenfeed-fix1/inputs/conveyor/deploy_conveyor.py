"""Called by deploy_windmill.py --conveyor ON the ThinkCentre only."""
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from deploy_windmill import call, WS


def assemble_driver(src):
    """Build the single Python script uploaded to the Windmill worker."""
    content = (src / 'conveyor.py').read_text()
    lane_ref = "LANE_SOURCE = Path(__file__).with_name('lane_ctl.py')"
    lane_read = 'LANE_SOURCE.read_text()'
    helper_ref = "BRIEF_PREFLIGHT_SOURCE = Path(__file__).with_name('brief_preflight.py')"
    helper_read = "BRIEF_PREFLIGHT_SOURCE.read_text(encoding='utf-8')"
    if any(content.count(anchor) != 1 for anchor in (lane_ref, lane_read, helper_ref, helper_read)):
        raise ValueError('unexpected conveyor driver source references')
    content = content.replace(lane_read, 'LANE_CODE').replace(helper_read, 'BRIEF_PREFLIGHT_CODE')
    content = content.replace(lane_ref, 'LANE_CODE = ' + repr((src / 'lane_ctl.py').read_text()))
    return content.replace(helper_ref, 'BRIEF_PREFLIGHT_CODE = ' + repr(
        (src / 'brief_preflight.py').read_text(encoding='utf-8')))


def main():
    token = call('POST', '/auth/login', body={'email': 'admin@windmill.dev', 'password': Path('/srv/archive/windmill-stack/admin-password.txt').read_text().strip()})
    root = Path('/srv/archive/windmill-stack/pilot/conveyor')
    (root / 'packages').mkdir(parents=True, exist_ok=True)
    root.chmod(0o777)
    (root / 'packages').chmod(0o777)
    for name in ['drive.lock', 'events.jsonl', 'history.jsonl']:
        (root / name).touch(exist_ok=True)
        (root / name).chmod(0o666)
    src = Path(__file__).resolve().parent
    content = assemble_driver(src)
    path = 'f/agent_browser_pipeline/conveyor_drive'
    body = {'path': path, 'summary': 'Owned package conveyor: composite watch, independent grade, one dead-launch retry',
            'content': content, 'language': 'python3', 'schema': {'type': 'object', 'properties': {'run_seconds': {'type': 'integer', 'default': 0}}}}
    try:
        body['parent_hash'] = call('GET', '/w/%s/scripts/get/p/%s' % (WS, path), token=token)['hash']
    except Exception:
        pass
    result = call('POST', '/w/%s/scripts/create' % WS, token=token, body=body)
    print('conveyor script deployed', result)
    # A flow iteration ends before sleeping. No worker is held between cycles.
    value = {'modules': [{'id': 'loop', 'value': {'type': 'whileloopflow', 'modules': [
        {'id': 'drive', 'value': {'type': 'script', 'path': path, 'input_transforms': {'run_seconds': {'type': 'static', 'value': 0}}},
         'sleep': {'type': 'static', 'value': 10}}
    ]}}]}
    fp = 'f/agent_browser_pipeline/conveyor'
    fb = {'path': fp, 'summary': 'Standing conveyor. No schedules changed. Five owns closure.', 'value': value, 'schema': {'type': 'object', 'properties': {}}}
    try:
        cur = call('GET', '/w/%s/flows/get/%s' % (WS, fp), token=token)
    except Exception:
        print('conveyor flow created', call('POST', '/w/%s/flows/create' % WS, token=token, body=fb))
    else:
        if cur['value']['modules'][0]['value']['type'] != 'whileloopflow' or cur['value']['modules'][0]['value']['modules'][0]['value']['path'] != path:
            raise RuntimeError('existing conveyor flow differs; deployment stopped')
    Path('/srv/archive/windmill-stack/pilot/conveyor/deployment.json').write_text(json.dumps({'script_hash': result, 'flow': fp}))
    return 0


if __name__ == '__main__':
    sys.exit(main())
