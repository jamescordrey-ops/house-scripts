"""Open and track one fix build for an opted-in seat grade."""
import base64
import json
import os
from pathlib import Path
import re
import stat
import subprocess

import fix_host
import grade_host as host
from grade_dispatcher import PACKAGE, parse_spec, replace_board, unique_fields


QUALIFYING = {'blocking', 'money', 'secrets', 'wrong-account', 'data-loss',
              'unapproved-commits', 'blocks-next-step'}
FINDING = re.compile(r'FINDING check=([0-9]+) class=([a-z][a-z-]*)')
CHECK = re.compile(r'^(?:Check[ \t]+)?([0-9]+)[.):]?[ \t]+(PASS|FAIL)\b', re.M)
RPC_ERRORS = (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError)


def parse_verdict(text):
    lines = text.replace('\r\n', '\n').split('\n') if isinstance(text, str) else []
    if not lines or lines[0] not in ('ACCEPT', 'NOT ACCEPT'):
        raise ValueError('invalid-verdict-word')
    checks = {}
    for number, outcome in CHECK.findall('\n'.join(lines[1:])):
        check = int(number)
        if check in checks:
            raise ValueError('duplicate-check')
        checks[check] = outcome
    findings = {}
    for line in lines[1:]:
        if not line.lstrip().startswith('FINDING'):
            continue
        mark = FINDING.fullmatch(line)
        if mark is None or mark[2] not in QUALIFYING | {'ordinary'}:
            raise ValueError('invalid-finding')
        check = int(mark[1])
        if check in findings:
            raise ValueError('duplicate-finding')
        if checks.get(check) != 'FAIL':
            raise ValueError('finding-without-failed-check')
        findings[check] = mark[2]
    return lines[0], findings


def decide(verdict_text, follow_on, consumed):
    def decision(action, reason):
        return dict(action=action, reason=reason, classes=classes, checks=checks)

    classes, checks = [], []
    try:
        word, findings = parse_verdict(verdict_text)
    except ValueError:
        return decision('park', 'invalid-verdict')
    if not isinstance(follow_on, dict) or follow_on.get('route', 'seat') != 'seat':
        if word == 'ACCEPT':
            return decision('none', 'accepted')
        return decision('park', 'not-seat-route')
    auto = follow_on.get('auto_fix')
    if isinstance(auto, dict) and 'round' in auto:
        root = auto.get('lineage')
        if type(auto['round']) is int and auto['round'] == 1 and isinstance(root, str):
            previous = consumed.get(root)
            if previous and previous['fix_package'] == follow_on.get('package'):
                return decision('record', 'fix-grade')
        return decision('park', 'fix-round')
    if word == 'ACCEPT':
        return decision('none', 'accepted')
    if not isinstance(auto, dict) or auto.get('enabled') is not True:
        return decision('park', 'not-enabled')
    package = follow_on.get('package')
    if 'lineage' in auto or not isinstance(package, str) or not PACKAGE.fullmatch(package):
        return decision('park', 'malformed-follow-on')
    checks = sorted(check for check, kind in findings.items() if kind in QUALIFYING)
    classes = sorted({findings[check] for check in checks})
    if not checks:
        return decision('park', 'no-qualifying-finding')
    if package in consumed and not consumed[package].get('pin_refused'):
        return decision('park', 'already-consumed')
    return decision('open', 'qualifying-finding')


def generate_fix_brief(package, fix_package):
    return f"""# Build brief: {fix_package} — auto-opened fix round for {package}

The parent grade returned NOT ACCEPT. Read the pinned verdict in
inputs/EVIDENCE-AUTO-FIX-GRADE-VERDICT.md. It governs the defect facts.
Read inputs/EVIDENCE-PARENT-BUILD-BRIEF.md. Its requirements still govern.
Fix only the failing checks named in the verdict. The auto-open covers
this one fix build and its independent grade.

The baseline/ tree is the parent's candidate. Deliver candidate/ with
the fixes, changes.patch against baseline/, and RESULTS.md with the
standard landing packet. Include changed-file hashes, clean patch
application proof, check counts and named outcomes, re-pin implications,
and limits. Five is the landing authority.

For review, rerun the checks in inputs/EVIDENCE-PARENT-GRADE-BRIEF.md
against this fix. Record the evidence and any checks you could not run.
"""


def generate_fix_grade_brief(package, fix_package):
    return f"""# Grade brief: {fix_package} — independent grade of the fix for {package}

Read inputs/EVIDENCE-PARENT-GRADE-BRIEF.md and rerun its checks
against the fix candidate. Use this package's baseline/ as the baseline
tree. It is the parent's candidate. The parent verdict and build brief
are also pinned evidence. Verify the fix against the reported failures.

For the parent's verbatim landing-instruction check, compare the fix packet's
"Landing instructions for Five" section with the landing_instruction in
inputs/EVIDENCE-PARENT-FOLLOW-ON.json. Compare the "Fix round routing instruction"
section with the landing_instruction in the staged follow-on.json.

Write GRADE-VERDICT.md in this grade directory. The first line must be
exactly ACCEPT or NOT ACCEPT. Write one numbered PASS or FAIL line
per parent check with evidence. Append one line of the exact form
FINDING check=<n> class=<class> for each FAIL. Use blocking, money,
secrets, wrong-account, data-loss, unapproved-commits, blocks-next-step,
or ordinary. Five receives the verdict and landing packet and decides
the landing. This grade cannot open a second automatic round.
"""


def generate_follow_on(parent, package, fix_grade, seat, seats, fix_dir=None):
    excluded = {parent['builder_seat'], seat}
    grader = min(set(seats) - excluded, default=None)
    inventory = ('baseline', 'candidate', 'build-brief.md', 'changes.patch', 'RESULTS.md',
                 'BASELINE.sha256', 'follow-on.json',
                 *fix_host.FIX_EVIDENCE, *fix_host.parent_evidence(parent.get('grade_inputs')))
    grade_inputs = {name: name for name in inventory}
    if fix_dir is not None and (fix_dir / fix_host.CHECKLIST).is_file():
        grade_inputs[fix_host.CHECKLIST] = fix_host.CHECKLIST
    return dict(package=package, route='seat', builder_seat=seat, grade_seat=grader,
                grade_excluded_seats=sorted(excluded),
                grade_model=parent['grade_model'], grade_effort=parent['grade_effort'],
                grade_staging_dir=str(fix_grade), grade_brief_path=str(fix_grade / 'grade-brief.md'),
                grade_inputs=grade_inputs,
                landing_instruction=(
                    "On ACCEPT: the verdict and standard landing packet go to Five. Five verifies "
                    "and lands under the parent package's landing instruction. On NOT ACCEPT: "
                    "the verdict returns to Five. The router cannot open a second round."),
                auto_fix={'lineage': parent['package'], 'round': 1})


def note_now(path, row):
    path = Path(path).expanduser().resolve()
    with path.open() as original:
        text = original.read()
        mode = stat.S_IMODE(os.fstat(original.fileno()).st_mode)
    heading = f"## {row['fix_package']} — fix round verdict"
    if heading in text.splitlines():
        return
    note = (f"{heading}\n\n- Parent {row['package']}. Verdict {row['verdict']}. "
            f"{row['pass_count']} PASS, {row['fail_count']} FAIL. Five rules on the landing.\n")
    replace_board(path, text, text.rstrip('\n') + '\n\n' + note, mode, prefix='.NOW-fix-')


class FixRouter:
    def __init__(self, watcher, dispatcher):
        self.watcher = watcher
        self.dispatcher = dispatcher
        self.config = watcher.config['fix_route']
        self.helper = dispatcher.helper + '\n' + Path(fix_host.__file__).read_text()
        dispatcher.helper = (self.helper + '\ndiscover = fix_discovery(discover, '
                             + repr(self.config['packages_root']) + ')\n')

    def rpc(self, source, operation, **args):
        args.update(home=self.dispatcher.config['home'],
                    staging_root=self.dispatcher.config['staging_root'],
                    packages_root=self.config['packages_root'])
        program = (self.helper + '\nprint(json.dumps(respond_fix(' + repr(operation)
                   + ', json.loads(' + repr(json.dumps(args)) + '))))\n')
        result = json.loads(self.dispatcher.remote(source, program))
        if 'error' in result:
            raise host.Hold(result['error'])
        return result

    def wake(self, event, kind, **fields):
        from lane_watcher import digest

        signal = dict(event, kind=kind, **fields)
        identity = digest(signal)
        state = self.watcher.state
        if identity not in state['seen']:
            state['seen'][identity] = self.watcher.clock()
            state['pending'][identity] = signal

    def park(self, event, package, reason, notify=False):
        if notify:
            self.wake(event, 'fix-route-parked', package=package, reason=reason)
            self.watcher.save()
        self.watcher.log('fix-route-parked', package=package, reason=reason)

    def budget(self):
        from lane_watcher import budget_allowed

        w = self.watcher
        try:
            readings = [dict(w.reader(spec), host=spec.get('host')) for spec in w.config['pools']]
            reading = max(readings, key=lambda value: value['mtime'])
            allowance = w.reader(w.config['allowance'])
            allowed, reason, latched = budget_allowed(
                reading, allowance, 'build', w.clock(), w.state['grades_only'])
        except RPC_ERRORS:
            raise host.Hold('budget-unavailable') from None
        w.state['grades_only'] = latched
        w.log('pool-reading', **reading, trigger='seat-fix-build', decision=reason)
        w.save()
        if not allowed:
            raise host.Hold(reason)

    def consider(self, row, found, source, conveyor=None):
        event = row['event']
        if source.get('host') != 'pclinux-ts':
            self.park(event, None, 'not-pc-grade')
            return
        try:
            context = self.rpc(source, 'fix_context', job_dir=str(Path(event['path']).parent))
        except host.Hold as error:
            self.park(event, None, str(error))
            return
        package = context['package']
        raw = context['follow_on']
        try:
            parent = json.loads(raw, object_pairs_hook=unique_fields)
        except (TypeError, ValueError):
            self.park(event, package, 'missing-or-malformed-follow-on')
            return
        if not isinstance(parent, dict) or parent.get('package') != package:
            self.park(event, package, 'malformed-follow-on')
            return

        consumed = self.watcher.state.get('fix_dispatch', {})
        result = decide(context['verdict'], parent, consumed)
        action = result['action']
        if action == 'none':
            return
        if action == 'park' and result['reason'] != 'already-consumed':
            if result['reason'] not in ('not-enabled', 'not-seat-route'):
                self.park(event, package, result['reason'])
            return
        try:
            builder = parent['builder_seat']
            spec = parse_spec(raw, builder, self.dispatcher.config['staging_root'])
            if not 1 <= builder <= 7 or spec['staging'] != context['grade_dir']:
                raise host.Hold('fix-parent-context-mismatch')
        except KeyError:
            self.park(event, package, 'malformed-follow-on')
            return
        except host.Hold as error:
            self.park(event, package, str(error))
            return

        if conveyor is not None and any(
                record['package_id'] == package
                or (record['machine'] == 'pc'
                    and host.canonical(record['work_dir']) == context['package_dir'])
                for record in conveyor):
            return
        if action == 'record':
            self.record(consumed[parent['auto_fix']['lineage']], context['verdict'], event)
            return
        if action == 'park' or conveyor is None:
            reason = result['reason'] if action == 'park' else 'conveyor-inventory-unavailable'
            self.park(event, package, reason, notify=True)
            return
        self.open(row, source, context, parent, result, spec)

    def open(self, row, source, context, parent, decision, spec):
        w = self.watcher
        package = context['package']
        event = row['event']
        fix_package = package + '-fix1'
        fix_dir = Path(context['package_dir']).with_name(fix_package)
        fix_grade = Path(context['grade_dir']).with_name(fix_package + '-grade')
        if not PACKAGE.fullmatch(fix_grade.name):
            self.park(event, package, 'fix-grade-name-too-long', notify=True)
            return
        seats = set(self.dispatcher.config['seats'])
        reserved = {other['attempts'][-1]['seat'] for other in self.dispatcher.jobs.values()
                    if other['phase'] in ('claimed', 'submitted')
                    and other['attempts'][-1]['host'] == source['host']}
        reserved.update(claim['seat'] for claim in w.state.get('fix_dispatch', {}).values()
                        if claim['phase'] in ('staged', 'opened'))
        available = sorted(seats - {parent['builder_seat']} - reserved)
        try:
            self.budget()
            if len(seats - {parent['builder_seat']}) < 2 or not available:
                raise host.Hold('no-seat')
            seat = self.dispatcher.rpc(row, 'free_seat', seats=available)['seat']
            if seat is None:
                raise host.Hold('no-seat')
            if type(seat) is not int or seat not in available:
                raise host.Hold('fix-seat-outside-selection')
        except RPC_ERRORS as error:
            reason = str(error) if isinstance(error, host.Hold) else 'fix-admission-' + type(error).__name__
            self.park(event, package, reason, notify=True)
            return

        unit = 'lane-fix-' + host.sha((package + fix_package).encode())[:32]
        args = dict(fix_package=fix_package, fix_dir=str(fix_dir), fix_grade_dir=str(fix_grade))
        claim = dict(args, phase='staging', package=package, classes=decision['classes'],
                     checks=decision['checks'], opened_at=w.clock(), seat=seat, unit=unit, event=event)
        w.state.setdefault('fix_dispatch', {})[package] = claim
        w.save()
        try:
            self.rpc(source, 'fix_stage', **args, package_dir=context['package_dir'],
                     grade_dir=context['grade_dir'], verdict_sha=host.sha(context['verdict'].encode()),
                     parent_brief=spec['brief'], parent_inputs=spec['inputs'],
                     build_brief_b64=base64.b64encode(generate_fix_brief(package, fix_package).encode()).decode(),
                     grade_brief_b64=base64.b64encode(generate_fix_grade_brief(package, fix_package).encode()).decode(),
                     follow_on_text=json.dumps(generate_follow_on(parent, fix_package, fix_grade, seat, seats)),
                     automator=self.config['automator'])
            claim.update(phase='staged', submitted_at=w.clock())
            w.save()
            launch = self.rpc(source, 'fix_launch', **args, unit=unit, seat=seat,
                              model=self.config['builder_model'], effort=self.config['builder_effort'],
                              timeout=self.config['build_timeout'])
            if launch.get('status') != 'submitted':
                raise host.Hold('fix-submission-unconfirmed')
        except RPC_ERRORS as error:
            claim['phase'] = 'uncertain' if claim['phase'] == 'staged' else 'parked'
            reason = str(error) if isinstance(error, host.Hold) else 'fix-open-' + type(error).__name__
            if claim['phase'] == 'parked' and reason == 'staging-hash-mismatch':
                # Keep the refusal visible. Pin checks precede staging and submission.
                claim['pin_refused'] = True
            self.park(event, package, reason, notify=True)
            return
        claim['phase'] = 'opened'
        self.wake(event, 'fix-round-opened', package=package, fix_package=fix_package,
                  seat=seat, classes=decision['classes'])
        w.save()

    def record(self, claim, text, event):
        if claim['phase'] in ('verdict-seen', 'verdict-pending'):
            return
        ticks = [match[2] for match in CHECK.finditer(text)]
        claim.update(phase='verdict-pending', verdict=parse_verdict(text)[0],
                     pass_count=ticks.count('PASS'), fail_count=ticks.count('FAIL'),
                     verdict_event=event)
        self.watcher.save()
        self.finish_record(claim)

    def finish_record(self, claim):
        try:
            note_now(self.dispatcher.config['now_path'], claim)
        except (OSError, ValueError) as error:
            self.watcher.log('fix-verdict-note-failed', error=type(error).__name__,
                             package=claim['fix_package'])
        else:
            claim['phase'] = 'verdict-seen'
        self.wake(claim['verdict_event'], 'fix-round-verdict', package=claim['package'],
                  fix_package=claim['fix_package'], verdict=claim['verdict'],
                  pass_count=claim['pass_count'], fail_count=claim['fail_count'])
        self.watcher.save()

    def tick(self):
        w = self.watcher
        for claim in w.state.get('fix_dispatch', {}).values():
            phase = claim['phase']
            if phase == 'verdict-pending':
                self.finish_record(claim)
                continue
            if phase == 'staging':
                claim['phase'] = 'uncertain'
                self.park(claim['event'], claim['package'], 'fix-staging-unconfirmed', notify=True)
                continue
            if phase not in ('staged', 'opened', 'building', 'uncertain'):
                continue
            submitted_at = claim.get('submitted_at', claim.get('opened_at'))
            if submitted_at is None:
                continue
            age = w.clock() - submitted_at
            if age < 120:
                continue
            try:
                source = self.dispatcher.sources[claim['event']['source']]
                status = self.rpc(source, 'fix_probe', **{key: claim[key] for key in
                                  ('unit', 'seat', 'fix_package', 'fix_dir', 'fix_grade_dir')})
            except RPC_ERRORS:
                if age <= 300 or phase == 'building':
                    continue
                status = {}
            if status.get('job'):
                if status['job_finished']:
                    phase = 'built'
                elif age > 300 and status.get('unit_state') in ('inactive', 'failed'):
                    phase = 'parked'
                else:
                    phase = 'building'
                if phase != claim['phase'] or claim.get('job') != status['job']:
                    claim.update(phase=phase, job=status['job'])
                    if phase == 'parked':
                        self.wake(claim['event'], 'fix-build-stopped', package=claim['package'],
                                  fix_package=claim['fix_package'], unit=claim['unit'])
                    w.save()
            elif (phase != 'uncertain' and age > 300
                  and status.get('unit_state') in (None, 'inactive', 'failed')):
                claim['phase'] = 'uncertain'
                self.wake(claim['event'], 'fix-launch-unconfirmed', package=claim['package'],
                          fix_package=claim['fix_package'], unit=claim['unit'])
                w.save()
