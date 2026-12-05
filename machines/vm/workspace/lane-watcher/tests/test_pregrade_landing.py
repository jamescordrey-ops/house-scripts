import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

import grade_host


EFFORT_HEADER = 'Effort: medium (minimum)'
ORDER = {'model': 'gpt-6.2-sol', 'effort': 'medium', 'effort_evidence': {}}
STATUS = 'STATUS OK job=/fixtures/build model=gpt-6.2-sol effort=medium secs=183 rc=1 session=fixture\n'
UNIT_PATCH = ('diff --git a/module.py b/module.py\n'
              '--- a/module.py\n'
              '+++ b/module.py\n'
              '@@ -1 +1 @@\n'
              '-old\n'
              '+new\n')


class LandingPacketTests(unittest.TestCase):
    def setUp(self):
        workspace = tempfile.TemporaryDirectory()
        self.addCleanup(workspace.cleanup)
        self.parent = Path(workspace.name).resolve()
        self.brief = Path('grade-brief.md')

    def write(self, name, value):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(value, encoding='utf-8')

    def packet(self, layout='src', name='grade'):
        self.root = self.parent / name
        self.args = {'staging_root': str(self.parent), 'staging': str(self.root),
                     'brief': str(self.brief), 'verify_pin': True}
        self.write(self.brief, 'Independent grade\n')
        self.write('build-brief.md', '# Build\n' + EFFORT_HEADER + '\n')
        self.write('baseline/module.py', 'old\n')
        self.write(f'{layout}/module.py', 'new\n')
        self.write('changes.patch', UNIT_PATCH)
        self.digest = grade_host.sha(b'new\n')
        self.results = f'{EFFORT_HEADER}\n\n| Path | SHA-256 |\n| --- | --- |\n| `{layout}/module.py` | `{self.digest}` |\n'
        self.write('RESULTS.md', self.results)

    def seal(self):
        payload = grade_host.manifest(self.root)
        (self.root / grade_host.PIN).write_bytes(payload)
        return grade_host.sha(payload)

    def stage_locked(self):
        fd = os.open(self.parent, os.O_RDONLY | os.O_DIRECTORY)
        try:
            return grade_host.stage_locked(self.args, self.root, fd)
        finally:
            os.close(fd)

    def assert_passes(self):
        pin = self.seal()
        grade_host.validate_inventory(self.root, self.brief)
        self.assertEqual({'present': True, 'pin': pin}, grade_host.staging_probe(self.args))
        self.assertEqual({'pin': pin}, self.stage_locked())
        self.assertEqual(pin, grade_host.verify(self.root))
        self.assertEqual([], list(self.parent.glob('.grade-patch-*')))

    def assert_refuses(self, reason):
        expected = '^' + reason
        before = grade_host.manifest(self.root)
        for check in (lambda: grade_host.validate_inventory(self.root, self.brief),
                      lambda: grade_host.staging_probe(self.args), self.stage_locked):
            with self.assertRaisesRegex(grade_host.Hold, expected):
                check()
            self.assertEqual(before, grade_host.manifest(self.root))
            self.assertFalse((self.root / grade_host.PIN).exists())
            self.assertEqual([], list(self.parent.glob('.grade-patch-*')))
        pin = self.seal()
        with self.assertRaisesRegex(grade_host.Hold, expected):
            self.stage_locked()
        self.assertEqual(pin, grade_host.verify(self.root))

    def test_src_layout_accepts_table_and_list_with_both_path_conventions(self):
        self.packet()
        self.write('src/helper script.py', 'helper\n')
        helper_hash = grade_host.sha(b'helper\n')
        self.write('RESULTS.md', self.results + f'\n- `helper script.py` — `{helper_hash}`\n')
        self.assert_passes()

    def test_flat_layout_uses_baseline_or_parent_candidate(self):
        self.packet('candidate')
        self.assert_passes()
        self.write('parent-candidate/module.py', 'old\n')
        self.write('baseline/module.py', 'unrelated\n')
        self.assert_passes()

    def test_src_layout_only_uses_baseline(self):
        self.packet()
        self.write('parent-candidate/module.py', 'old\n')
        self.write('baseline/module.py', 'unrelated\n')
        self.assert_refuses(r'patch-apply-failed: .*baseline.*module\.py')

    def test_unarmed_paths_preserve_inventory_checks(self):
        for case in ('no packet', 'no patch', 'no layout', 'both layouts'):
            with self.subTest(case=case):
                self.packet(name=case)
                if case == 'no packet':
                    (self.root / 'RESULTS.md').unlink()
                    self.write('LANDING.md', 'Legacy landing\n')
                elif case == 'no patch':
                    (self.root / 'changes.patch').unlink()
                    self.write('RESULTS.md', 'Legacy results\n')
                elif case == 'no layout':
                    (self.root / 'src').rename(self.root / 'other')
                    self.write('changes.patch', 'unchecked legacy patch\n')
                else:
                    self.write('candidate/module.py', 'also present\n')
                    self.write('changes.patch', 'unchecked ambiguous layout\n')
                self.assert_passes()

    def test_verbatim_effort_line_required(self):
        self.packet()
        self.write('RESULTS.md', self.results.replace(EFFORT_HEADER, 'Prefix ' + EFFORT_HEADER))
        self.assert_refuses('results-effort-header-missing$')

    def test_results_without_an_effort_reference_are_refused(self):
        self.packet()
        (self.root / 'build-brief.md').unlink()
        self.assert_refuses('results-effort-header-missing$')

    def test_generated_flat_fix_without_an_effort_contract_keeps_legacy_behavior(self):
        self.packet('candidate')
        self.write('build-brief.md', '# Build brief: example-fix1 — auto-opened fix round for example\n')
        self.write('follow-on.json', json.dumps({
            'package': 'example-fix1', 'auto_fix': {'lineage': 'example', 'round': 1},
        }))
        for name in ('BASELINE.sha256', 'inputs/EVIDENCE-AUTO-FIX-GRADE-VERDICT.md',
                     'inputs/EVIDENCE-PARENT-BUILD-BRIEF.md', 'inputs/EVIDENCE-PARENT-GRADE-BRIEF.md',
                     'inputs/EVIDENCE-PARENT-FOLLOW-ON.json'):
            self.write(name, 'staged fixture\n')
        self.write('RESULTS.md', 'Legacy fix packet\n')
        self.write('changes.patch', 'fixture patch\n')
        self.assert_passes()
        (self.root / grade_host.PIN).unlink()
        self.write('EVIDENCE-build-order.json', json.dumps(ORDER))
        self.write('EVIDENCE-build-status.txt', STATUS)
        self.assert_refuses('results-effort-header-missing$')

    def test_changed_file_hash_and_missing_rows_are_refused(self):
        for case, results, reason in (
                ('missing', '| src/missing.py | ' + '0' * 64 + ' |', '.*src/missing\\.py'),
                ('mismatch', '| src/module.py | ' + '0' * 64 + ' |', '.*src/module\\.py'),
                ('no rows', 'No hashes', '.*RESULTS\\.md')):
            with self.subTest(case=case):
                self.packet(name=case)
                self.write('RESULTS.md', EFFORT_HEADER + '\n\n' + results)
                self.assert_refuses('results-hash-mismatch: ' + reason)

    def test_truncated_patch_names_each_attempted_base(self):
        self.packet('candidate')
        self.write('parent-candidate/module.py', 'old\n')
        self.write('changes.patch', UNIT_PATCH.removesuffix('+new\n'))
        self.assert_refuses(r'patch-apply-failed: .*baseline: .*corrupt patch.*parent-candidate: .*corrupt patch')

    def test_build_order_status_pair_supplies_effort_reference(self):
        self.packet()
        (self.root / 'build-brief.md').unlink()
        self.write('EVIDENCE-build-order.json', json.dumps(ORDER))
        self.write('EVIDENCE-build-status.txt', STATUS.replace('effort=medium', 'effort=xhigh'))
        self.assert_passes()

    def test_status_evidence_mutations_are_named_bounces(self):
        for case, status, reason in (
                ('absent', None, 'build-status-missing$'),
                ('wrong model', STATUS.replace('gpt-6.2-sol', 'gpt-6.2-astra'), 'build-model-mismatch$'),
                ('low effort', STATUS.replace('effort=medium', 'effort=low'),
                 'build-effort-insufficient: observed=low required=medium$')):
            with self.subTest(case=case):
                self.packet(name=case)
                self.write('EVIDENCE-build-order.json', json.dumps(ORDER))
                if status is not None:
                    self.write('EVIDENCE-build-status.txt', status)
                self.assert_refuses(reason)

    def test_top_level_order_fields_required(self):
        for field, reason in (
                ('model', 'build-model-mismatch$'),
                ('effort', 'build-effort-insufficient: observed=medium required=missing$')):
            with self.subTest(field=field):
                self.packet(name=field)
                order = {key: value for key, value in ORDER.items() if key != field}
                order['effort_evidence'] = ORDER
                self.write('EVIDENCE-build-order.json', json.dumps(order))
                self.write('EVIDENCE-build-status.txt', STATUS)
                self.assert_refuses(reason)

    def test_missing_scratch_copy_is_a_named_bounce(self):
        self.packet()
        with patch.object(grade_host.shutil, 'copytree', side_effect=FileNotFoundError):
            self.assert_refuses(r'patch-apply-failed: changes.patch.*baseline')
