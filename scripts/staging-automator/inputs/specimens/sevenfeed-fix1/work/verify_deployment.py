"""ThinkCentre-local deployment self-check. Does not change the stack."""
import hashlib
import json
from pathlib import Path
import sys
import time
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


root = Path('/srv/archive/windmill-stack/pilot/conveyor')
src = Path(__file__).resolve().parent
content = assemble_driver(src)
token = call('POST', '/auth/login', body={'email': 'admin@windmill.dev', 'password': Path('/srv/archive/windmill-stack/admin-password.txt').read_text().strip()})
script = call('GET', '/w/%s/scripts/get/p/f/agent_browser_pipeline/conveyor_drive' % WS, token=token)
shadow = call('GET', '/w/%s/scripts/get/p/f/agent_browser_pipeline/shadow_reconcile' % WS, token=token)
flow = call('GET', '/w/%s/flows/get/f/agent_browser_pipeline/conveyor' % WS, token=token)
sched = call('GET', '/w/%s/schedules/get/f/agent_browser_pipeline/shadow_reconcile_every_2min' % WS, token=token)
checks = {'deployed_conveyor_matches_source': script['content'] == content,
          'deployed_shadow_matches_source': shadow['content'] == (src.parent / 'shadow_reconcile.py').read_text(),
          'flow_calls_conveyor': flow['value']['modules'][0]['value']['modules'][0]['value']['path'] == 'f/agent_browser_pipeline/conveyor_drive',
          'existing_schedule_unchanged': sched['schedule'] == '0 */2 * * * *' and sched['enabled'] is True}
report = {'ts': time.time(), 'checks': checks, 'passed': sum(checks.values()), 'total': len(checks),
          'script_hash': script['hash'], 'shadow_hash': shadow['hash'], 'source_sha256': hashlib.sha256(content.encode()).hexdigest()}
(root / 'deployment-checks.json').write_text(json.dumps(report, indent=2))
print(json.dumps(report))
