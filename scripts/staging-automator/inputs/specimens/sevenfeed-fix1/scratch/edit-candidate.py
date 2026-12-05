import ast
from pathlib import Path

path = Path('work/conveyor.py')
content = path.read_text()
node = next(node for node in ast.parse(content).body if isinstance(node, ast.Assign)
            and isinstance(node.targets[0], ast.Name) and node.targets[0].id == 'CHIEF_INGEST_CODE')
source = ast.literal_eval(node.value)

def embedded(old, new):
    global source
    assert source.count(old) == 1, old
    source = source.replace(old, new)

embedded("    if str(p) != path or _stream(home, str(p.parent)) != stream or not REPORT.fullmatch(p.name):",
         """    agy = home == HOMES[AGY_HOME][0]
    valid_report = (AGY_STAMP.fullmatch(stream) and p.name == 'status.txt'
                    if agy else REPORT.fullmatch(p.name))
    if str(p) != path or _stream(home, str(p.parent)) != stream or not valid_report:""")
embedded("            return {'snapshot': _read_home(home, key)}",
         """            if (machine, chief) == AGY_HOME:
                return {'snapshot': _agy_read_home(home, RING_LOG[machine])}
            return {'snapshot': _read_home(home, key)}""")
embedded("    for machine, chief in HOMES:\n        home, key = HOMES[machine, chief]",
         """    for machine, chief in HOMES:
        if (machine, chief) == AGY_HOME:
            continue
        home, key = HOMES[machine, chief]""")
embedded("                if not historical:\n                    evidence['chief_ring']",
         """                # The driver's watcher already rang for this finish.
                if not historical and (machine, chief) != AGY_HOME:
                    evidence['chief_ring']""")
embedded("def _bounded_read_home(home, key):\n    budget",
         """def _bounded_read_home(home, key):
    if (home, key) == HOMES[AGY_HOME]:
        return _agy_read_home(home, RING_LOG[AGY_HOME[0]])
    budget""")
lines = content.splitlines(keepends=True)
start = node.lineno - 1
end = node.end_lineno
lines[start:end] = ['CHIEF_INGEST_CODE = ' + repr(source) + '\n',
                    'CHIEF_INGEST_CODE += r\'\'\'' + Path('scratch/agy-source.py').read_text() + "'''\n"]
content = ''.join(lines)

def edit(old, new):
    global content
    assert content.count(old) == 1, old
    content = content.replace(old, new)

edit('CHIEF_ROLLOUT_PROFILE = {', '''CHIEF_GEN6_HOMES = (('pc', 'seven'), ('pc', 'eight'), ('handheld', 'seven'),
                    ('handheld', 'eight'), ('handheld', 'nine'), ('handheld', 'ten'))
CHIEF_ROLLOUT_PROFILE = {''')
edit("""    'homes': [('pc', 'seven'), ('pc', 'eight'), ('handheld', 'seven'),
              ('handheld', 'eight'), ('handheld', 'nine'), ('handheld', 'ten')],""",
     """    # Generation 7 adds the agy preview while retaining gen-6 checkpoint authority.
    'homes': (*CHIEF_GEN6_HOMES, chief_ingest.AGY_HOME),
    'home_overrides': {**{home: {'generation': 6} for home in CHIEF_GEN6_HOMES},
                       chief_ingest.AGY_HOME: {'ingest': 'shadow'}},""")
edit("    'generation': 6,\n}", "    'generation': 7,\n}")
edit("or set(raw) - (required | {'generation'})):", "or set(raw) - (required | {'generation', 'home_overrides'})):")
edit("    return {**raw, 'homes': homes, 'generation': generation}", """    overrides = raw.get('home_overrides', {})
    if type(overrides) is not dict:
        return None
    for home, override in overrides.items():
        if (home not in homes or type(override) is not dict
                or set(override) - {'ingest', 'generation'}
                or override.get('ingest', raw['ingest']) not in ('shadow', 'enabled')
                or type(override.get('generation', generation)) is not int
                or not 1 <= override.get('generation', generation) <= generation):
            return None
    return {**raw, 'homes': homes, 'generation': generation, 'home_overrides': overrides}""")
edit("    snap = chief_ingest._rows(raw, home, key)", """    parse = chief_ingest._agy_rows if (machine, chief) == chief_ingest.AGY_HOME else chief_ingest._rows
    snap = parse(raw, home, key)""")
edit("    preview = profile['ingest'] == 'shadow'\n    transport = transport or remote",
     """    shadow_only = profile['ingest'] == 'shadow' and all(
        override.get('ingest', 'shadow') == 'shadow' for override in profile['home_overrides'].values())
    transport = transport or remote""")
edit("        if not preview:\n            errors['chief-ingest']", "        if not shadow_only:\n            errors['chief-ingest']")
edit("    if not preview and (ROOT / 'chief-ingest.json').exists():", "    if not shadow_only and (ROOT / 'chief-ingest.json').exists():")
edit("        label = machine + '-' + chief\n        tok = _CHIEF_RPC_DEADLINE.set(deadline)",
     """        label = machine + '-' + chief
        home_profile = {**profile, **profile['home_overrides'].get((machine, chief), {})}
        preview = home_profile['ingest'] == 'shadow'
        tok = _CHIEF_RPC_DEADLINE.set(deadline)""")
edit("journal['policy_generation'] != profile['generation']", "journal['policy_generation'] != home_profile['generation']")
edit("_chief_load_checkpoint(location, label, profile, now, preview=preview)", "_chief_load_checkpoint(location, label, home_profile, now, preview=preview)")
edit("_chief_collect(profile, machine, chief, transport, deadline, monotonic)\n            if raw", "_chief_collect(home_profile, machine, chief, transport, deadline, monotonic)\n            if raw")
edit("'home': label, 'policy_generation': profile['generation'], 'at': now", "'home': label, 'policy_generation': home_profile['generation'], 'at': now")
edit("    if not preview:\n        packages[:] = indexed.values()", "    if not shadow_only:\n        packages[:] = indexed.values()")
path.write_text(content)
