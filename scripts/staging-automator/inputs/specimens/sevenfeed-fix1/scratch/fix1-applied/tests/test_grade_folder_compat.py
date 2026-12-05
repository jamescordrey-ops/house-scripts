"""F1 self-checks: scratch queues, local file copies, simulated launches only."""
import copy
import json
import hashlib
import re
import sys
import types
from pathlib import Path
from unittest.mock import patch

import conveyor as c
import lane_ctl as lane
from tests.test_conveyor import Scratch
from tests.test_core_hardening import launch, evidence
from tests.test_grade_independence import sha
from tests.test_pin_compat import pre_c3_pin

# Untouched C3 registration, validation, and pin sources are embedded below.
# Only the queue root is redirected; all writes stay in the scratch tree.


class GradeFolderCompatibilityTests(Scratch):
    def setUp(self):
        super().setUp()
        self.work = self.root / 'work'
        self.work.mkdir()
        # Recreate the grader's preserved submission, changing scratch paths only.
        self.p = copy.deepcopy(F1_SUBMISSION)
        old_work = self.p['work_dir']
        self.p['work_dir'] = str(self.work)
        for name, content in F1_WORK.items():
            (self.work / name).write_text(content)
        for w in self.p['work_orders'].values():
            w['brief_path'] = w['brief_path'].replace(old_work, str(self.work))
            if 'work_dir' in w:
                w['work_dir'] = str(self.work)
        self.now = 100
        self.calls = []

    def register(self, p, source=None):
        legacy = source is None
        source = C3_REGISTER if legacy else source
        submission = self.root / 'submission.json'
        submission.write_text(json.dumps(p))
        source = source.replace("root = Path('/srv/archive/windmill-stack/pilot/conveyor')",
                                'root = Path(' + repr(str(self.root)) + ')')
        module = c
        if legacy:
            module = types.ModuleType('conveyor')
            module.__dict__.update(Path=Path, re=re, json=json, hashlib=hashlib,
                                   ROUTES=c.ROUTES, atomic=c.atomic)
            exec(C3_VALIDATE + '\n' + C3_PIN, module.__dict__)
        with patch.dict(sys.modules, conveyor=module), \
                patch('sys.argv', ['register.py', str(submission)]), patch('builtins.print'):
            exec(compile(source, 'fixture-register.py', 'exec'), {})
        return json.loads(self.path.read_text())

    def fixture(self, cfg):
        self.calls.append(copy.deepcopy(cfg))
        if cfg['op'] in ('prepare-grade', 'rehash-grade'):
            with patch.object(lane, 'run', side_effect=AssertionError('process forbidden')):
                return lane.action(cfg, self.root, self.root)
        if cfg['op'] == 'launch':
            return launch(cfg, self.now)
        self.assertEqual(cfg['op'], 'probe')
        ev = evidence(True)
        ev['deliverables'] = {}
        for name in cfg['result_paths']:
            path = Path(cfg['work_dir']) / name
            ev['deliverables'][name] = dict(exists=True, size=path.stat().st_size,
                                            sha256=sha(path), first_line=path.read_text().splitlines()[0],
                                            mtime=path.stat().st_mtime)
        return ev

    def finish(self, p):
        with patch.object(c, 'remote', side_effect=self.with_brief(self.fixture)), \
                patch.object(c.time, 'time', side_effect=lambda: self.now), \
                patch.object(c, 'run_program', side_effect=AssertionError('transport forbidden')):
            for now in (100, 101, 147, 148, 149, 195):
                self.now = now
                folder = Path(p.get('grade_folder', p['work_dir']))
                if folder.exists():
                    (folder / 'GRADE.md').write_text('ACCEPT fixture')
                c.drive(p, set())
                self.assertNotEqual(p['state'], 'blocked', p.get('blocked_reason'))
        self.assertEqual(p['state'], 'grading')
        self.assertTrue(p['awaiting_five'])

    def test_c3_registered_source_directory(self):
        p = self.register(self.p)
        p['model'] = 'gpt-6.2-sol'
        p['work_order_pin'] = c.work_order_pin(p)
        pin = p['work_order_pin']
        self.assertNotEqual(p['grade_folder'], p['work_dir'])
        self.finish(p)
        self.assertEqual(p['work_order_pin'], pin)
        self.assertEqual(c.work_order_pin(p), pin)
        self.assertEqual((p['state'], p['awaiting_five']), F1_BASELINE_STAGE)
        self.assertEqual([x['op'] for x in self.calls], F1_BASELINE_OPS)
        self.assertTrue(p['work_orders']['grade']['folder_prepared'])
        self.assertEqual(p['deliverable_rehash']['outcome'], 'match')
        grade_launch = [x for x in self.calls if x['op'] == 'launch'][-1]
        self.assertEqual(grade_launch['work_dir'], p['grade_folder'])
        self.assertEqual(grade_launch['seat'], 2)
        self.assertEqual([x['op'] for x in self.calls],
                         ['launch', 'probe', 'probe', 'prepare-grade', 'launch', 'probe', 'probe', 'rehash-grade'])

    def test_older_pinned_snapshot_explicit_source(self):
        p = copy.deepcopy(self.p)
        p['model'] = 'gpt-6.2-sol'
        p['work_order_pin'] = pre_c3_pin(p)
        pin = p['work_order_pin']
        self.finish(p)
        self.assertEqual(p['work_order_pin'], pin)
        self.assertNotIn('grade_folder', p)
        self.assertEqual(p['deliverable_rehash']['outcome'], 'match')
        self.assertEqual([x['op'] for x in self.calls],
                         ['launch', 'probe', 'probe', 'launch', 'probe', 'probe', 'rehash-grade'])

    def test_new_overlap_and_symlink_refused_at_registration(self):
        source = Path(c.__file__).with_name('register.py').read_text()
        link = self.root / 'grade-link'
        link.symlink_to(self.work, target_is_directory=True)
        for field in ('grade_folder', 'work_dir'):
            for folder in (self.work, self.work / 'grade', self.root, link):
                with self.subTest(field=field, folder=str(folder)):
                    p = copy.deepcopy(self.p)
                    p['model'] = 'gpt-6.2-sol'
                    p['work_orders']['grade'].pop('work_dir')
                    if field == 'grade_folder':
                        p[field] = str(folder)
                    else:
                        p['work_orders']['grade'][field] = str(folder)
                    with self.assertRaisesRegex(ValueError, 'overlaps|symlink'):
                        self.register(p, source)
                    self.assertFalse(self.path.exists())
        p = copy.deepcopy(self.p)
        p['model'] = 'gpt-6.2-sol'
        p['work_orders']['grade'].pop('work_dir')
        saved = self.register(p, source)
        self.assertNotEqual(saved['grade_folder'], str(self.work))

    def test_grandfathered_carried_and_altered_pins(self):
        for shape in ('c3', 'older'):
            with self.subTest(shape=shape):
                p = copy.deepcopy(self.p)
                if shape == 'c3':
                    p = self.register(p)
                p['model'] = 'gpt-6.2-sol'
                p['work_order_pin'] = c.work_order_pin(p) if shape == 'c3' else pre_c3_pin(p)
                pin = p['work_order_pin']
                with patch.object(c, 'remote', side_effect=self.with_brief(self.fixture)):
                    c.drive(p, set())
                self.assertEqual(p['state'], 'building')
                self.assertEqual(p['work_order_pin'], pin)
                altered = copy.deepcopy(p)
                altered['timeout_s'] += 1
                with patch.object(c, 'remote', side_effect=AssertionError('altered pin must not launch')):
                    c.drive(altered, set())
                self.assertEqual(altered['state'], 'blocked')
                self.assertIn('work_order_pin mismatch', altered['blocked_reason'])


C3_REGISTER = '"""On ThinkCentre: python3 register.py package.json. The flow reads this queue."""\nimport fcntl\nimport json\nfrom pathlib import Path\nimport sys\nfrom conveyor import validate, atomic, work_order_pin\n\nroot = Path(\'/srv/archive/windmill-stack/pilot/conveyor\')\np = json.loads(Path(sys.argv[1]).read_text())\nvalidate(p)\n# New registrations opt into C3. Existing snapshots retain their old shape.\nif p[\'grade_follows\']:\n    p[\'grade_folder\'] = p[\'work_dir\'].rstrip(\'/\') + \'-grade-\' + p[\'package_id\']\npin = work_order_pin(p)\nif \'work_order_pin\' in p and p[\'work_order_pin\'] != pin:\n    # Carried pre-C3 pins omit grade_folder. Accept that exact projection,\n    # then store the newly minted C3 pin below for all lifecycle checks.\n    legacy = {k: v for k, v in p.items() if k != \'grade_folder\'}\n    if p[\'work_order_pin\'] != work_order_pin(legacy):\n        raise ValueError(\'work_order_pin mismatch: submitted record differs from its pin\')\np[\'work_order_pin\'] = pin\nif p.get(\'driver\') not in (\'windmill\', \'sweep\', \'five\'):\n    raise ValueError(\'driver must be windmill, sweep, or five\')\nwith open(root / \'drive.lock\', \'a\') as lock:\n    fcntl.flock(lock, fcntl.LOCK_EX)\n    path = root / \'packages\' / (p[\'package_id\'] + \'.json\')\n    if path.exists():\n        raise ValueError(\'package already registered; existing records are never overwritten\')\n    p.setdefault(\'state\', \'queued\')\n    atomic(path, p)\nprint(p[\'package_id\'])\n'

C3_VALIDATE = "def validate(p):\n    if 'safety_path' in p and type(p['safety_path']) is not bool:\n        raise ValueError('safety_path must be boolean')\n    if not re.fullmatch(r'[a-zA-Z0-9_-]{1,80}', p['package_id']):\n        raise ValueError('invalid package id')\n    if p.get('driver') not in ('windmill', 'sweep', 'five'):\n        raise ValueError('driver must be windmill, sweep, or five')\n    if type(p.get('grade_follows')) is not bool or type(p.get('timeout_s')) is not int or p['timeout_s'] <= 0:\n        raise ValueError('grade_follows must be boolean; timeout_s must be a positive integer')\n    if not Path(p['work_dir']).is_absolute():\n        raise ValueError('work_dir must be absolute')\n    if p['effort'] not in ('low', 'medium', 'high', 'xhigh', 'max', 'ultra'):\n        raise ValueError('unsupported effort')\n    if p['machine'] not in ROUTES:\n        raise ValueError('machine must be handheld or pc')\n    if 'sandbox' in p and p['sandbox'] not in ('read-only', 'workspace-write', 'danger-full-access'):\n        raise ValueError('unsupported sandbox')\n    seats = p['seat_pool']\n    if not seats or any(type(s) is not int or s not in range(1, 6) for s in seats):\n        raise ValueError('seat_pool must name seats 1 through 5 for the selected machine')\n    if p['grade_follows'] and len(set(seats)) < 2:\n        raise ValueError('grade requires a different seat')\n    if p.get('requires_owner'):\n        raise ValueError('owner gate requires Five')\n    for stage in ['build'] + (['grade'] if p['grade_follows'] else []):\n        w = p['work_orders'][stage]\n        if w.get('model', p['model']) not in ('gpt-6.1-sol', 'gpt-6-astra', 'gpt-6.1-terra'):\n            raise ValueError('unsupported model')\n        for key in ('brief_path', 'brief_sha256', 'dependencies', 'result_paths'):\n            if key not in w:\n                raise ValueError(stage + ' missing ' + key)\n        if not w['result_paths'] or any(Path(n).is_absolute() or '..' in Path(n).parts for n in w['result_paths']):\n            raise ValueError('result_paths must be relative to work_dir')\n        for d in [{'sha256': w['brief_sha256']}] + w['dependencies']:\n            if not re.fullmatch('[a-f0-9]{64}', d['sha256']):\n                raise ValueError('expected sha256 required')"
C3_PIN = 'def work_order_pin(record):\n    """Hash registered inputs, accounting only for receipted grade additions.\n\n    A hand edit parks the record. Only Five may re-register or clear its pin.\n    Runtime state and evidence are deliberately outside this projection.\n    """\n    projection = {k: record.get(k) for k in (\n        \'driver\', \'machine\', \'sandbox\', \'model\', \'effort\', \'timeout_s\',\n        \'grade_follows\', \'seat_pool\', \'work_dir\')}\n    # Absent fields preserve the exact C1 pin of grandfathered records.\n    if \'safety_path\' in record:\n        projection[\'safety_path\'] = record[\'safety_path\']\n    if \'grade_folder\' in record:\n        projection[\'grade_folder\'] = record[\'grade_folder\']\n    orders = {}\n    for stage, w in record[\'work_orders\'].items():\n        deps = w[\'dependencies\']\n        if stage == \'grade\':\n            receipt = w.get(\'bound_dependencies\', [])\n            count = len(deps) - len(receipt)\n            # Compare full pairs with multiplicity: no missing or extra receipt.\n            encode = lambda pair: json.dumps(pair, sort_keys=True, separators=(\',\', \':\'))\n            if count < 0 or sorted(map(encode, deps[count:])) != sorted(map(encode, receipt)):\n                raise ValueError(\'grade dependency binding receipt mismatch\')\n            deps = deps[:count]\n        order = {k: w[k] for k in (\'brief_path\', \'brief_sha256\', \'result_paths\')}\n        if \'model\' in w:\n            order[\'model\'] = w[\'model\']\n        order[\'dependency_count\'] = len(deps)\n        order[\'dependencies\'] = [{k: d[k] for k in (\'path\', \'sha256\')} for d in deps]\n        orders[stage] = order\n    projection[\'work_orders\'] = orders\n    return hashlib.sha256(json.dumps(projection, sort_keys=True, separators=(\',\', \':\')).encode()).hexdigest()'

# Preserved F1 fixture inputs and C3 outcome, embedded for portable reruns.
F1_SUBMISSION = {'package_id': 'pkg', 'driver': 'windmill', 'machine': 'handheld', 'model': 'gpt-6.1-sol', 'effort': 'medium', 'timeout_s': 1000, 'sandbox': 'workspace-write', 'seat_pool': [1, 2], 'grade_follows': True, 'state': 'queued', 'work_dir': '/var/home/bazzite/agent-browser-prep/conveyor-c4-grade-2/grade-fixtures/test_c3_registered_source_directory/work', 'work_orders': {'build': {'brief_path': '/var/home/bazzite/agent-browser-prep/conveyor-c4-grade-2/grade-fixtures/test_c3_registered_source_directory/work/build.md', 'brief_sha256': 'c8d99b5117a3fbc81c6e0d11a2da699b75f8d2a5d63dbae24071edcc5fd260b1', 'dependencies': [], 'result_paths': ['artifact.txt']}, 'grade': {'brief_path': '/var/home/bazzite/agent-browser-prep/conveyor-c4-grade-2/grade-fixtures/test_c3_registered_source_directory/work/grade.md', 'brief_sha256': 'dce14e3f5a6d8df4f734fb81ad153f804c089ea00c7f9010d3c26dd3bf793b59', 'dependencies': [], 'result_paths': ['GRADE.md'], 'work_dir': '/var/home/bazzite/agent-browser-prep/conveyor-c4-grade-2/grade-fixtures/test_c3_registered_source_directory/work'}}}
F1_WORK = {'build.md': '# Independent build brief\n', 'grade.md': '# Independent grade brief\n', 'artifact.txt': 'Legacy source-directory deliverable'}
F1_BASELINE_STAGE = ('grading', True)
F1_BASELINE_OPS = ['launch', 'probe', 'probe', 'prepare-grade', 'launch', 'probe', 'probe', 'rehash-grade']
