"""Registration staging guard checks; all queue writes use scratch directories."""
import copy
import hashlib
import json
import os
import time

import registration_validator as rv
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import conveyor as c
from tests.test_core_hardening import record


class RegistrationValidatorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        network = patch.object(c, 'remote', side_effect=AssertionError('network forbidden'))
        network.start()
        self.addCleanup(network.stop)
        self.root = Path(self.tmp.name)
        (self.root / 'packages').mkdir()
        self.work = self.root / 'work'
        self.work.mkdir()
        self.machine = 'pc'
        self.p = record('validator', machine=self.machine)
        self.p['work_dir'] = str(self.work)
        for stage, w in self.p['work_orders'].items():
            brief = self.work / (stage + '.md')
            brief.write_text('# ' + stage.title() + ' brief\n')
            w['brief_path'] = str(brief)
            w['brief_sha256'] = hashlib.sha256(brief.read_bytes()).hexdigest()
            w['dependencies'] = []
        self.p['work_orders']['build']['result_paths'] = ['RESULTS.md', 'artifact']
        self.p['work_orders']['grade']['result_paths'] = ['GRADE.md']

    def register(self, p, baseline=False):
        submission = self.root / 'submission.json'
        submission.write_text(json.dumps(p))
        source_path = Path(c.__file__).parent / ('tests/fixtures/register.py' if baseline else 'register.py')
        source = source_path.read_text().replace(
            "root = Path('/srv/archive/windmill-stack/pilot/conveyor')", 'root = Path(' + repr(str(self.root)) + ')')
        with (patch('sys.argv', ['register.py', str(submission)]),
              patch('builtins.print'),
              patch.object(rv, 'local_machine', return_value=self.machine)):
            exec(compile(source, 'register.py', 'exec'), {})
        return json.loads((self.root / 'packages' / (p['package_id'] + '.json')).read_text())

    def refused(self, p, code):
        before = {x: hashlib.sha256(x.read_bytes()).hexdigest() for x in self.root.rglob('*') if x.is_file() and x.name != 'submission.json'}
        with self.assertRaisesRegex(ValueError, 'registration refused:.*' + code):
            self.register(p)
        self.assertEqual({x for x in before if x.parent == self.root / 'packages'},
                         set((self.root / 'packages').glob('*.json')))
        after = {x: hashlib.sha256(x.read_bytes()).hexdigest() for x in self.root.rglob('*') if x.is_file() and x.name != 'submission.json'}
        self.assertEqual(before, after)

    def success(self, p):
        # Run the unchanged integrated baseline registration on the same inputs.
        self.register(p, baseline=True)
        target = self.root / 'packages' / (p['package_id'] + '.json')
        expected = target.read_bytes()
        target.unlink()  # Scratch-only record; immediately re-created below.
        saved = self.register(p)
        self.assertEqual(target.read_bytes(), expected)
        target.unlink()
        self.assertEqual(saved['state'], 'built' if 'manifest_path' in saved['work_orders']['build'] else 'queued')
        self.assertEqual(saved['work_order_pin'], c.work_order_pin(saved))
        if saved['grade_follows']:
            self.assertEqual(saved['grade_folder'], p.get('grade_folder', saved['work_dir'] + '-grade-' + saved['package_id']))

    def test_machine_identity_uses_host_and_pinned_local_interfaces(self):
        import subprocess
        with patch.object(rv.socket, 'gethostname', return_value='bazzite-pc'):
            self.assertEqual(rv.local_machine(), 'pc')
        with patch.object(rv.socket, 'gethostname', return_value='other-host'):
            for address, expected in (('192.168.1.10', 'handheld'), ('192.168.1.10', 'pc'),
                                      ('100.64.0.1', 'handheld'), ('100.64.0.1', 'pc'),
                                      ('192.168.1.10', None)):
                reply = subprocess.CompletedProcess([], 0, json.dumps([{'addr_info': [{'local': address}]}]), '')
                with patch.object(rv.subprocess, 'run', return_value=reply):
                    self.assertEqual(rv.local_machine(), expected)
            with patch.object(rv.subprocess, 'run', side_effect=OSError('ip unavailable')):
                self.assertIsNone(rv.local_machine())

    def test_relative_brief_path_both_ways(self):
        bad = copy.deepcopy(self.p); bad['work_orders']['grade']['brief_path'] = 'grade.md'
        self.refused(bad, 'relative-brief-path'); self.success(copy.deepcopy(self.p))

    def test_build_authored_dependency_both_ways(self):
        bad = copy.deepcopy(self.p); bad['work_orders']['grade']['dependencies'] = [{'path':'RESULTS.md','sha256':'b'*64}]
        self.refused(bad, 'build-authored-dependency'); self.success(copy.deepcopy(self.p))

    def test_forbidden_pin_both_ways(self):
        bad = copy.deepcopy(self.p); bad['work_orders']['grade']['dependencies'] = [{'path':'package.json','sha256':'b'*64}]
        self.refused(bad, 'forbidden-pin-file'); self.success(copy.deepcopy(self.p))

    def test_evidence_name_both_ways(self):
        bad = copy.deepcopy(self.p); bad['work_orders']['grade']['dependencies'] = [{'path':'old-RESULTS.md','sha256':'b'*64}]
        self.refused(bad, 'evidence-name')
        good = copy.deepcopy(self.p); good['work_orders']['grade']['dependencies'] = [{'path':'EVIDENCE-old-RESULTS.md','sha256':'b'*64}]
        self.success(good)

    def test_snapshot_contamination_both_ways(self):
        d=self.work/'patched'; d.mkdir(); (d/'package.json').write_text('{}')
        self.refused(copy.deepcopy(self.p), 'baseline-snapshot-contamination')
        (d/'package.json').unlink(); d.rmdir(); self.success(copy.deepcopy(self.p))

    def test_brief_identity_and_collision_both_ways(self):
        bad=copy.deepcopy(self.p); bad['work_orders']['grade']['brief_sha256']='a'*64
        self.refused(bad, 'brief-identity'); self.success(copy.deepcopy(self.p))
        bad=copy.deepcopy(self.p); bad['package_id']='collision'; same=self.work/'same.md'; same.write_bytes(Path(bad['work_orders']['build']['brief_path']).read_bytes())
        bad['work_orders']['grade']['brief_path']=str(same)
        self.refused(bad, 'brief-identity-collision')

    def test_derived_pin_both_ways(self):
        bad = copy.deepcopy(self.p)
        original = copy.deepcopy(bad)
        original['work_orders']['build']['result_paths'] = ['different']
        bad['work_order_pin'] = c.work_order_pin(original)
        bad['events'] = []; bad['work_orders']['build']['attempts'] = []
        self.refused(bad, 'derived-work-order-pin')
        for legacy in (False, True):
            good = copy.deepcopy(self.p)
            if not legacy:
                good['grade_folder'] = str(self.work) + '-grade-' + good['package_id']
            good['work_order_pin'] = c.work_order_pin(good)
            good['events'] = []; good['work_orders']['build']['attempts'] = []
            self.success(good)

    def test_manifest_order_without_brief_fields_passes(self):
        p=copy.deepcopy(self.p); manifest=self.work/'deliverables.json'; manifest.write_text('{"artifact":"'+'b'*64+'"}')
        p['work_orders']['build']={'manifest_path':str(manifest),'manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()}
        # Remote manifest verification is baseline behavior; isolate the scope check.
        with patch.object(c, 'remote', return_value={'ok':True,'manifest':{'artifact':'b'*64},'manifest_sha256':hashlib.sha256(manifest.read_bytes()).hexdigest()}):
            self.success(p)

    def test_external_staging_and_time_both_ways(self):
        p=copy.deepcopy(self.p); p.update(driver='external', family='claude', model='opus')
        job=self.root/'job'; job.mkdir(); (job/'status.txt').write_text('RUNNING fixture\n'); (job/'result.txt').write_text('result\n')
        w=p['work_orders']['build']; w.update(job_root=str(job),job_started_at=1)
        # Keep grade order local to the normal external fixture shape.
        p['work_orders']['grade'].update(job_root=str(job),job_started_at=1)
        self.success(p)
        bad=copy.deepcopy(p); bad['package_id']='external-empty'; empty=self.root/'empty'; empty.mkdir()
        bad['work_orders']['build']['job_root']=str(empty)
        self.refused(bad, 'external-job-root-not-staged')
        bad=copy.deepcopy(p); bad['package_id']='external-status'; (job/'status.txt').write_text('DONE\n')
        self.refused(bad, 'external-job-root-not-staged')
        (job/'status.txt').write_text('RUNNING fixture\n')
        bad=copy.deepcopy(p); bad['package_id']='external-future'; bad['work_orders']['build']['job_started_at']=9999999999
        self.refused(bad, 'job-started-at-is-registration-time')

    def test_source_manifest_and_top_level_brief(self):
        bad=copy.deepcopy(self.p); bad['brief_path']='relative.md'
        self.refused(bad, 'relative-brief-path')
        # Declared staging requires independent source identity.
        (self.work/'baseline').mkdir()
        self.refused(copy.deepcopy(self.p), 'brief-source-manifest-missing')

    def dep(self, path, source=None):
        dep = {'path': str(path), 'sha256': 'b' * 64}
        if source is not None:
            dep['source_path'] = str(source)
        return dep

    def test_authored_paths_source_and_manifest_both_ways(self):
        for path, source in [('RESULTS.md', None), ('nested/RESULTS.md', None),
                             (str(self.work / 'RESULTS.md'), None),
                             ('EVIDENCE-input.md', self.work / 'RESULTS.md')]:
            with self.subTest(path=path, source=source):
                bad = copy.deepcopy(self.p)
                bad['work_orders']['grade']['dependencies'] = [self.dep(path, source)]
                self.refused(bad, 'build-authored-dependency')
                bad['work_orders']['grade']['dependencies'] = [self.dep('EVIDENCE-input.md')]
                self.success(bad)
        # A same basename outside the build work dir is not build-authored.
        good = copy.deepcopy(self.p)
        good['work_orders']['grade']['dependencies'] = [self.dep(self.root / 'artifact')]
        with self.assertRaisesRegex(ValueError, 'evidence-name') as raised:
            self.register(good)
        self.assertNotIn('build-authored-dependency', str(raised.exception))
        good['work_orders']['grade']['dependencies'] = [self.dep('EVIDENCE-artifact')]
        self.success(good)
        manifest = self.work / 'manifest.json'
        manifest.write_text(json.dumps({'nested/manifest-output': 'b' * 64}))
        bad = copy.deepcopy(self.p)
        bad['work_orders']['build'] = {'manifest_path': str(manifest),
            'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}
        bad['work_orders']['grade']['dependencies'] = [self.dep('manifest-output')]
        self.refused(bad, 'build-authored-dependency')
        bad['work_orders']['grade']['dependencies'] = []
        with patch.object(c, 'remote', return_value={'ok': True, 'manifest': {'nested/manifest-output': 'b'*64},
                'manifest_sha256': hashlib.sha256(manifest.read_bytes()).hexdigest()}):
            self.success(bad)

    def test_receipts_full_pairs_tail_multiplicity_and_stage(self):
        bound = self.dep('artifact')
        good = copy.deepcopy(self.p)
        grade = good['work_orders']['grade']
        grade.update(dependencies=[bound, bound], bound_dependencies=[bound, bound])
        self.success(good)
        other = self.dep('RESULTS.md')
        grade.update(dependencies=[bound, other], bound_dependencies=[dict(reversed(list(other.items()))), bound])
        self.success(good)
        for deps, receipt, stage in [([bound], [self.dep('other')], 'grade'),
                ([bound], [dict(bound, sha256='c'*64)], 'grade'),
                ([bound], [bound, bound], 'grade'),
                ([bound, self.dep('input')], [bound], 'grade'),
                ([bound, bound], [bound], 'grade'),
                ([bound], [bound], 'build')]:
            with self.subTest(deps=deps, receipt=receipt, stage=stage):
                bad = copy.deepcopy(self.p)
                bad['work_orders'][stage].update(dependencies=deps, bound_dependencies=receipt)
                self.refused(bad, 'build-authored-dependency')
                self.refused(bad, 'evidence-name')
        # A valid receipt does not clear the forbidden file class.
        bad = copy.deepcopy(self.p); dep = self.dep('package.json')
        bad['work_orders']['grade'].update(dependencies=[dep], bound_dependencies=[dep])
        self.refused(bad, 'forbidden-pin-file')

    def test_forbidden_brief_and_source_both_ways(self):
        for path, source in [('build-brief.md', None), ('grade-brief.md', None),
                (self.p['work_orders']['build']['brief_path'], None),
                ('input.md', self.work / 'package.json'),
                ('input.md', self.p['work_orders']['grade']['brief_path'])]:
            bad = copy.deepcopy(self.p)
            bad['work_orders']['grade']['dependencies'] = [self.dep(path, source)]
            self.refused(bad, 'forbidden-pin-file')
            bad['work_orders']['grade']['dependencies'] = [self.dep('input.md')]
            self.success(bad)

    def test_forbidden_symlink_name_and_target(self):
        target = self.work / 'input.md'; target.write_text('input')
        alias = self.work / 'package.json'; alias.symlink_to(target)
        bad = copy.deepcopy(self.p)
        bad['work_orders']['grade']['dependencies'] = [self.dep(alias)]
        self.refused(bad, 'forbidden-pin-file')
        alias.unlink()
        alias = self.work / 'alias.md'; alias.symlink_to(self.work / 'build.md')
        bad['work_orders']['grade']['dependencies'] = [self.dep(alias)]
        self.refused(bad, 'forbidden-pin-file')
        bad['work_orders']['grade']['dependencies'] = [self.dep(target)]
        self.success(bad)

    def test_evidence_classes_locations_and_duplicates_both_ways(self):
        for name in ('prior-RESULTS.md', 'GRADE-old.md', 'verdict.json', 'settlement.txt', 'audit.json'):
            for path in (name, 'nested/EVIDENCE-' + name):
                bad = copy.deepcopy(self.p)
                bad['work_orders']['grade']['dependencies'] = [self.dep(path)]
                self.refused(bad, 'evidence-name')
                bad['work_orders']['grade']['dependencies'] = [self.dep('EVIDENCE-' + name)]
                self.success(bad)
        bad = copy.deepcopy(self.p)
        bad['work_orders']['grade']['dependencies'] = [self.dep('EVIDENCE-audit.json'), self.dep(self.root / 'EVIDENCE-audit.json')]
        self.refused(bad, 'evidence-name')
        bad['work_orders']['grade']['dependencies'][1] = self.dep('EVIDENCE-other-audit.json')
        self.success(bad)
        bad = copy.deepcopy(self.p)
        bad['work_orders']['grade']['dependencies'] = [self.dep('input.md', self.root / 'audit.json')]
        self.refused(bad, 'evidence-name')
        bad['work_orders']['grade']['dependencies'][0]['path'] = 'EVIDENCE-input.md'
        self.success(bad)

    def stage_manifest(self):
        manifest = {'briefs': {stage: {'title_line': Path(w['brief_path']).read_text().splitlines()[0],
                    'sha256': w['brief_sha256']} for stage, w in self.p['work_orders'].items()}}
        (self.work / 'EVIDENCE-staging-manifest.json').write_text(json.dumps(manifest))

    def test_snapshots_all_names_both_ways(self):
        self.stage_manifest()
        for dirname in ('baseline', 'patched', 'nested/baseline'):
            snap = self.work / dirname; snap.mkdir(parents=True)
            for name in ('build-brief.md', 'grade-brief.md', 'package.json'):
                file = snap / name; file.write_text('old')
                self.refused(copy.deepcopy(self.p), 'baseline-snapshot-contamination')
                file.unlink(); self.success(copy.deepcopy(self.p))

    def test_brief_missing_title_hash_pair_and_collision_repairs(self):
        for change in ('missing', 'hash', 'title', 'path-only', 'hash-only', 'collision'):
            bad = copy.deepcopy(self.p); w = bad['work_orders']['grade']
            original = (self.work / 'grade.md').read_bytes()
            if change == 'missing': w['brief_path'] = str(self.work / 'absent.md')
            elif change == 'hash': w['brief_sha256'] = 'a'*64
            elif change == 'title':
                (self.work / 'grade.md').write_text('No title\n')
                w['brief_sha256'] = hashlib.sha256((self.work / 'grade.md').read_bytes()).hexdigest()
            elif change == 'path-only': del w['brief_sha256']
            elif change == 'hash-only': del w['brief_path']
            else:
                (self.work / 'grade.md').write_bytes((self.work / 'build.md').read_bytes())
                w['brief_sha256'] = self.p['work_orders']['build']['brief_sha256']
            self.refused(bad, 'brief-identity-collision' if change == 'collision' else 'brief-identity')
            (self.work / 'grade.md').write_bytes(original)
            self.success(copy.deepcopy(self.p))

    def test_source_manifest_title_hash_missing_repairs(self):
        (self.work / 'baseline').mkdir()
        self.refused(copy.deepcopy(self.p), 'brief-source-manifest-missing')
        self.stage_manifest(); self.success(copy.deepcopy(self.p))
        path = self.work / 'EVIDENCE-staging-manifest.json'
        for key in ('title_line', 'sha256'):
            data = json.loads(path.read_text()); data['briefs']['grade'][key] = 'wrong'
            path.write_text(json.dumps(data))
            self.refused(copy.deepcopy(self.p), 'brief-identity')
            self.stage_manifest(); self.success(copy.deepcopy(self.p))

    def external(self):
        p = copy.deepcopy(self.p); p.update(driver='external', family='claude', model='opus')
        for stage, w in p['work_orders'].items():
            job = self.work / (stage + '-job'); job.mkdir(exist_ok=True)
            (job / 'status.txt').write_text('RUNNING fixture\n')
            (job / 'result.txt').write_text('started\n')
            w.update(job_root=str(job), job_started_at=time.time() - 1)
        return p

    def test_twelve_minute_carriers_and_future_both_ways(self):
        p = self.external(); now = time.time()
        job = Path(p['work_orders']['build']['job_root'])
        for carrier in (job / 'status.txt', job / 'result.txt', job):
            os.utime(carrier, (now - 720, now - 720))
        p['work_orders']['build']['job_started_at'] = now
        self.refused(p, 'job-started-at-is-registration-time')
        self.refused(p, 'external-job-root-not-staged')
        p['work_orders']['build']['job_started_at'] = now - 721
        self.success(p)
        p['work_orders']['build']['job_started_at'] = now + 720
        self.refused(p, 'job-started-at-is-registration-time')
        p['work_orders']['build']['job_started_at'] = now - 720
        self.success(p)

    def test_external_root_and_carrier_repairs(self):
        for shape in ('missing', 'file', 'empty', 'status-missing', 'result-missing', 'done'):
            p = self.external(); job = Path(p['work_orders']['build']['job_root'])
            if shape in ('missing', 'file', 'empty'):
                other = self.work / ('root-' + shape)
                if shape == 'file': other.write_text('not a directory')
                if shape == 'empty': other.mkdir()
                p['work_orders']['build']['job_root'] = str(other)
            elif shape == 'status-missing': (job / 'status.txt').unlink()
            elif shape == 'result-missing': (job / 'result.txt').unlink()
            else: (job / 'status.txt').write_text('DONE\n')
            self.refused(p, 'external-job-root-not-staged')
            self.success(self.external())

    def test_pin_reuse_kept_markers_and_unreadable_allowlists(self):
        p = copy.deepcopy(self.p); p['work_order_pin'] = c.work_order_pin(p)
        saved = self.root / 'packages' / 'other.json'
        saved.write_text(json.dumps(dict(package_id='other', work_order_pin=p['work_order_pin'])))
        self.refused(p, 'derived-work-order-pin'); saved.unlink(); self.success(p)
        for stage in (None, 'build', 'grade'):
            bad = copy.deepcopy(p)
            (bad if stage is None else bad['work_orders'][stage])['events'] = []
            fields = rv._kept_fields()
            kept = (fields[0] | {'events'}, fields[1] | {'events'})
            with patch.object(rv, '_kept_fields', return_value=kept):
                self.refused(bad, 'derived-work-order-pin')
            with patch.object(rv, '_kept_fields', return_value=None):
                self.refused(bad, 'derived-work-order-pin')
            self.success(bad)

    def test_allowlist_extraction_uses_current_source_and_fails_closed(self):
        for source, expected in [(
                "PACKAGE_INPUTS = {'events'}\nORDER_INPUTS = {'attempts'}\n", ({'events'}, {'attempts'})),
                ("PACKAGE_INPUTS = dynamic()\nORDER_INPUTS = {'attempts'}", None),
                ("PACKAGE_INPUTS = {'events'}", None),
                ('invalid python source', None)]:
            with self.subTest(source=source), patch.object(Path, 'read_text', return_value=source):
                self.assertEqual(rv._kept_fields(), expected)
        with patch.object(Path, 'read_text', side_effect=OSError('unreadable')):
            self.assertIsNone(rv._kept_fields())

    def test_clean_driver_template_and_explicit_folder_controls(self):
        for driver in ('windmill', 'conveyor', 'five', 'sweep'):
            p = copy.deepcopy(self.p); p['driver'] = driver
            self.success(p)
        p = copy.deepcopy(self.p)
        p['grade_folder'] = str(self.root / 'isolated-grade')
        self.success(p)
        # Fill the shipped template with exact, independently staged input bytes.
        p = json.loads(Path(c.__file__).with_name('package-template.json').read_text())
        p.update(package_id='template', work_dir=str(self.work), machine=self.p['machine'], sandbox='workspace-write')
        dep = self.work / 'dependency.txt'; dep.write_text('immutable input\n')
        for stage, order in p['work_orders'].items():
            brief = self.work / (stage + '-brief.md')
            brief.write_text('# Template ' + stage + '\n')
            order.update(brief_path=str(brief), brief_sha256=hashlib.sha256(brief.read_bytes()).hexdigest())
            order['dependencies'][0]['sha256'] = hashlib.sha256(dep.read_bytes()).hexdigest()
        p['brief_path'] = p['work_orders']['build']['brief_path']
        self.success(p)
        good = copy.deepcopy(self.p)
        # A source filename containing a class word is not a result artifact.
        good['work_orders']['grade']['dependencies'] = [self.dep('upgrade.py')]
        self.success(good)

    def test_shipped_template_supplies_required_registration_sandbox(self):
        p = json.loads(Path(c.__file__).with_name('package-template.json').read_text())
        p.update(package_id='explicit-template', work_dir=str(self.work), machine=self.p['machine'])
        dep = self.work / 'dependency.txt'
        dep.write_text('immutable input\n')
        for stage, order in p['work_orders'].items():
            brief = self.work / (stage + '-template-brief.md')
            brief.write_text('# Template ' + stage + '\n')
            order.update(brief_path=str(brief), brief_sha256=hashlib.sha256(brief.read_bytes()).hexdigest())
            order['dependencies'][0]['sha256'] = hashlib.sha256(dep.read_bytes()).hexdigest()
        p['brief_path'] = p['work_orders']['build']['brief_path']
        self.success(p)
        for defect in ('missing', 'empty'):
            with self.subTest(sandbox=defect):
                invalid = copy.deepcopy(p)
                if defect == 'missing':
                    invalid.pop('sandbox')
                else:
                    invalid['sandbox'] = ''
                self.refused(invalid, 'missing-sandbox: record sandbox')

    def test_real_queue_unreadable_unparseable_and_reused_pin(self):
        p = copy.deepcopy(self.p)
        p['work_order_pin'] = c.work_order_pin(p)
        saved = self.root / 'packages/old.json'
        original = json.dumps(dict(p, package_id='old')).encode()
        for content, mode in ((original, 0o600), (original, 0), (b'{broken', 0o600), (b'[]', 0o600)):
            with self.subTest(mode=mode, content=content):
                saved.write_bytes(content)
                saved.chmod(mode)
                try:
                    with self.assertRaisesRegex(ValueError, 'registration refused:.*derived-work-order-pin'):
                        self.register(p)
                    self.assertFalse((self.root / 'packages/validator.json').exists())
                finally:
                    saved.chmod(0o600)
                self.assertEqual(saved.read_bytes(), content)
        saved.write_text(json.dumps(dict(package_id='other', work_order_pin='0' * 64)))
        self.success(p)  # A clean carried pin with no reuse still stores.
        saved.chmod(0)
        try:
            self.success(copy.deepcopy(self.p))  # Unpinned clean registrations need no pin scan.
        finally:
            saved.chmod(0o600)

    def test_real_shared_evidence_build_grade_and_both(self):
        evidence = self.work / 'EVIDENCE-CHARTER.md'
        evidence.write_text('# Earlier charter\n')
        dep = {'path': evidence.name, 'sha256': hashlib.sha256(evidence.read_bytes()).hexdigest()}
        for stages in (('build',), ('grade',), ('build', 'grade')):
            p = copy.deepcopy(self.p)
            for stage in stages:
                p['work_orders'][stage]['dependencies'] = [copy.deepcopy(dep)]
            self.success(p)
        # A lexical alias of the same resolved file is still one staged file.
        p['work_orders']['grade']['dependencies'] = [dict(dep, path='./' + evidence.name)]
        self.success(p)
        other = self.root / evidence.name
        other.write_text('# Distinct earlier charter\n')
        for across_orders in (False, True):
            p = copy.deepcopy(self.p)
            if across_orders:
                p['work_orders']['build']['dependencies'] = [dep]
                p['work_orders']['grade']['dependencies'] = [self.dep(other)]
            else:
                p['work_orders']['grade']['dependencies'] = [dep, self.dep(other)]
            with self.assertRaisesRegex(ValueError, 'duplicate EVIDENCE basename'):
                self.register(p)
            self.assertFalse((self.root / 'packages/validator.json').exists())

    def test_real_complete_conveyor_source_tree_and_prior_results(self):
        import shutil
        source_tree = Path(c.__file__).parent
        dependencies = []
        for source in sorted(source_tree.rglob('*')):
            if not source.is_file() or source.suffix not in ('.py', '.md', '.json'):
                continue
            if (source.name in ('package.json', 'build-brief.md', 'grade-brief.md')
                    or (source.parent == source_tree and source.match('*RESULTS*.md'))):
                continue  # The brief excludes these workdir-artifact files from input pins.
            relative = source.relative_to(source_tree)
            target = self.work / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(source, target)
            dependencies.append({'path': str(relative), 'sha256': hashlib.sha256(target.read_bytes()).hexdigest()})
        self.assertTrue({'tests/test_grade_independence.py', 'tests/test_grade_folder_compat.py',
                         'tests/test_lane_families.py'}.issubset({d['path'] for d in dependencies}))
        p = copy.deepcopy(self.p)
        for order in p['work_orders'].values():
            order['dependencies'] = copy.deepcopy(dependencies)
        self.success(p)
        old = self.work / 'prior-RESULTS.md'; old.write_text('# Prior results\n')
        p['work_orders']['grade']['dependencies'].append(self.dep(old.name))
        self.refused(p, 'evidence-name')

    def test_real_per_build_work_dir_and_source_resolution(self):
        for per_order in (False, True):
            p = copy.deepcopy(self.p)
            build_root = self.root / 'build-root' if per_order else self.work
            build_root.mkdir(exist_ok=True)
            if per_order:
                p['work_orders']['build']['work_dir'] = str(build_root)
            prior = build_root / 'RESULTS.md'; prior.write_text('# Prior build results\n')
            (self.work / 'EVIDENCE-prior-results.md').write_bytes(prior.read_bytes())
            for source in (prior, Path('RESULTS.md')):
                dep = self.dep('EVIDENCE-prior-results.md', source)
                dep['sha256'] = hashlib.sha256(prior.read_bytes()).hexdigest()
                p['work_orders']['grade']['dependencies'] = [dep]
                self.refused(p, 'build-authored-dependency')
            p['work_orders']['grade']['dependencies'] = [self.dep('EVIDENCE-prior-results.md', self.root / 'prior/RESULTS.md')]
            self.success(p)

    def test_real_manifest_fail_closed_with_verify_ok(self):
        p = copy.deepcopy(self.p)
        build_root = self.root / 'manifest-build'; build_root.mkdir()
        manifest = build_root / 'manifest.json'
        p['work_orders']['build'] = {'work_dir': str(build_root), 'manifest_path': 'manifest.json',
                                    'manifest_sha256': 'a' * 64}
        reply = {'ok': True, 'manifest': {'artifact': 'b' * 64}, 'manifest_sha256': 'a' * 64}
        with patch.object(c, 'remote', return_value=reply) as transport:
            for content, mode in ((b'{broken', 0o600), (b'[]', 0o600), (b'{"artifact":"' + b'b' * 64 + b'"}', 0)):
                manifest.write_bytes(content); manifest.chmod(mode)
                try:
                    # Verify failure is the authored-set read, before verify_manifest.
                    with self.assertRaisesRegex(ValueError, 'registration refused:.*manifest-authored-set'):
                        self.register(p)
                    self.assertFalse((self.root / 'packages/validator.json').exists())
                finally:
                    manifest.chmod(0o600)
                self.assertEqual(manifest.read_bytes(), content)
            manifest.unlink()
            with self.assertRaisesRegex(ValueError, 'manifest-authored-set'):
                self.register(p)
            self.assertEqual(transport.call_count, 0)
            manifest.write_text(json.dumps({'artifact': 'b' * 64}))
            p['work_orders']['grade']['dependencies'] = [self.dep('EVIDENCE-prior.md', build_root / 'artifact')]
            self.refused(p, 'build-authored-dependency')
            p['work_orders']['grade']['dependencies'] = []
            p['work_orders']['build']['manifest_path'] = str(manifest)
            self.success(p)
            self.assertGreater(transport.call_count, 0)



import tests.test_conveyor as scratch_tests


class CrossMachineStagingTests(scratch_tests.Scratch):
    def register(self, p):
        submission = self.root / 'submission.json'
        submission.write_text(json.dumps(p))
        source = Path(c.__file__).with_name('register.py').read_text().replace(
            "root = Path('/srv/archive/windmill-stack/pilot/conveyor')", 'root = Path(' + repr(str(self.root)) + ')')
        with patch('sys.argv', ['register.py', str(submission)]), patch('builtins.print'):
            exec(compile(source, 'register.py', 'exec'), {})
        return json.loads((self.root / 'packages' / (p['package_id'] + '.json')).read_text())

    def staged_record(self):
        # ThinkCentre registration of paths present only on the record's PC.
        remote_work = '/home/bazzite/agent-browser-prep/' + self.scratch_root.name
        self.assertFalse(Path(remote_work).exists())
        self.staged = self.root / 'remote-work'; self.staged.mkdir()
        self.scratch_mappings[remote_work] = self.staged
        p = record('remote', machine='pc')
        p.update(work_dir=remote_work, driver='external', family='claude', model='opus')
        for stage, order in p['work_orders'].items():
            brief = self.staged / (stage + '.md'); brief.write_text('# Remote ' + stage + '\n')
            job = self.staged / (stage + '-job'); job.mkdir()
            (job / 'status.txt').write_text('RUNNING remote fixture\n')
            (job / 'result.txt').write_text('started\n')
            order.update(brief_path=remote_work + '/' + brief.name,
                         brief_sha256=hashlib.sha256(brief.read_bytes()).hexdigest(), dependencies=[],
                         job_root=remote_work + '/' + job.name, job_started_at=1)
        return p

    def test_cross_machine_real_staging_and_refusals(self):
        import lane_ctl
        p = self.staged_record()
        with patch.object(rv, 'local_machine', return_value=None), \
                patch.object(lane_ctl, 'registration_staging', wraps=lane_ctl.registration_staging) as observe:
            saved = self.register(p)
            self.assertEqual(saved['work_order_pin'], c.work_order_pin(saved))
            self.assertEqual(saved['work_orders']['build']['brief_path'], p['work_orders']['build']['brief_path'])
            self.assertEqual(observe.call_count, 1)
            self.assertTrue(c.remote.called)
            self.assertEqual(c.remote.call_args.args[0]['mode'], 'registration-staging')
            (self.root / 'packages/remote.json').unlink()
            for shape, code in (('brief', 'brief-identity'), ('snapshot', 'baseline-snapshot-contamination'),
                                ('external', 'external-job-root-not-staged')):
                with self.subTest(shape=shape):
                    if shape == 'brief':
                        bad = copy.deepcopy(p); bad['work_orders']['build']['brief_sha256'] = 'a' * 64
                    else:
                        bad = copy.deepcopy(p)
                        if shape == 'snapshot':
                            snap = self.staged / 'baseline'; snap.mkdir(); (snap / 'package.json').write_text('{}')
                        else:
                            (self.staged / 'build-job/status.txt').write_text('DONE\n')
                    with self.assertRaisesRegex(ValueError, 'registration refused:.*' + code):
                        self.register(bad)
                    self.assertFalse((self.root / 'packages/remote.json').exists())
                    if shape == 'snapshot':
                        (snap / 'package.json').unlink(); snap.rmdir()
            # A missing same-machine path fails locally, without any transport.
            c.remote.reset_mock()
            with patch.object(rv, 'local_machine', return_value='pc'):
                with self.assertRaisesRegex(ValueError, 'brief-identity'):
                    self.register(p)
            self.assertFalse(c.remote.called)

    def test_cross_machine_manifest_authored_set(self):
        p = self.staged_record()
        remote_work = p['work_dir']
        manifest = self.staged / 'manifest.json'
        manifest.write_text(json.dumps({'artifact': 'b' * 64}))
        p['work_orders']['build'] = {'manifest_path': 'manifest.json', 'manifest_sha256': 'a' * 64}
        p['work_orders']['grade']['dependencies'] = [{'path': 'EVIDENCE-prior.md', 'sha256': 'b' * 64,
                                                     'source_path': remote_work + '/artifact'}]
        with patch.object(rv, 'local_machine', return_value=None):
            with self.assertRaisesRegex(ValueError, 'build-authored-dependency'):
                self.register(p)
            manifest.chmod(0)
            try:
                with self.assertRaisesRegex(ValueError, 'manifest-authored-set'):
                    self.register(p)
            finally:
                manifest.chmod(0o600)
        self.assertFalse((self.root / 'packages/remote.json').exists())
        # Readable real remote verification and valid absolute manifest shape store.
        artifact = self.staged / 'artifact'; artifact.write_text('finished artifact')
        manifest.write_text(json.dumps({'artifact': hashlib.sha256(artifact.read_bytes()).hexdigest()}))
        p['work_orders']['build'].update(manifest_path=remote_work + '/manifest.json',
                                        manifest_sha256=hashlib.sha256(manifest.read_bytes()).hexdigest())
        p['work_orders']['grade']['dependencies'] = []
        with patch.object(rv, 'local_machine', return_value=None):
            saved = self.register(p)
        self.assertEqual(saved['state'], 'built')
        self.assertTrue(saved['manifest_verification']['ok'])
        self.assertEqual({call.args[0]['op'] for call in c.remote.call_args_list},
                         {'external-probe', 'verify-manifest'})
        copied = copy.deepcopy(saved)
        copied['package_id'] = 'remote-copy'
        copied.pop('work_order_pin')
        with patch.object(rv, 'local_machine', return_value=None):
            stored_copy = self.register(copied)
        self.assertEqual(stored_copy['work_orders']['grade']['bound_dependencies'],
                         saved['work_orders']['grade']['bound_dependencies'])

    def test_scratch_outside_symlink_and_unsupported_refusals(self):
        p = self.staged_record()
        cfg = {'op': 'external-probe', 'mode': 'registration-staging', 'machine': 'pc', 'record': p}
        outside = copy.deepcopy(cfg); outside['record']['work_dir'] = '/outside-scratch'
        with self.assertRaisesRegex(AssertionError, 'outside scratch'):
            self.scratch_transport(outside)
        traversal = copy.deepcopy(cfg)
        traversal['record']['work_orders']['build']['brief_path'] = str(self.scratch_root / '../escaped.md')
        with self.assertRaisesRegex(AssertionError, 'outside scratch'):
            self.scratch_transport(traversal)
        traversal = copy.deepcopy(cfg)
        traversal['record']['work_orders']['build']['dependencies'] = [{'path': '../../../escaped', 'sha256': 'b' * 64}]
        with self.assertRaisesRegex(AssertionError, 'outside scratch'):
            self.scratch_transport(traversal)
        link = self.staged / 'escape'; link.symlink_to('/etc')
        with self.assertRaisesRegex(AssertionError, 'outside scratch'):
            self.scratch_transport(cfg)
        link.unlink()
        with self.assertRaisesRegex(AssertionError, 'unsupported scratch operation'):
            self.scratch_transport({'op': 'launch'})

    def test_trusted_brief_setup_hashes_and_copied_shape(self):
        self.assertEqual(len(self.staged_hashes), 2)
        for row in self.staged_hashes:
            self.assertEqual(row['source_sha256'], row['staged_sha256'])
            self.assertTrue(Path(row['staged']).resolve().is_relative_to(self.scratch_root))
        # Same trusted briefs as the unchanged copied-registration fixture.
        p = record('trusted')
        with patch.object(rv, 'local_machine', return_value='pc'):
            saved = self.register(p)
        self.assertEqual(saved['work_orders']['build']['brief_path'], p['work_orders']['build']['brief_path'])
        self.assertEqual(saved['work_order_pin'], c.work_order_pin(saved))




if __name__ == '__main__': unittest.main()
