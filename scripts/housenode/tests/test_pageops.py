"""Offline contracts for Phase 4 captures and page operations."""
import copy
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import patch

HERE = Path(__file__).resolve().parent
HOUSENODE = HERE.parent
sys.path.insert(0, str(HOUSENODE))
import pageops

try:
    import yaml
except ImportError:
    yaml = None


def fixture(name):
    return json.loads((HERE / 'fixtures' / (name + '.json')).read_text())


class ReconTests(unittest.TestCase):
    def test_all_fixture_maps(self):
        expected = {'biller': 'unknown', 'okta': 'okta',
                    'codeonly': 'code-only', 'twostep': 'two-step',
                    'wall': 'unknown', 'canvas': 'unknown',
                    'forum': 'unknown', 'loginwall': 'single-form'}
        for name, family in expected.items():
            with self.subTest(fixture=name):
                capture = fixture(name)
                result = pageops.build_recon_map(capture)
                self.assertEqual(result['family'], family)
                self.assertEqual(result['final_url'], capture['final_url'])
                self.assertEqual(result['title'], capture['title'])
                self.assertLessEqual(len(result['interactive']), 80)
                pairs = [(x['role'], x['name']) for x in result['interactive']]
                self.assertEqual(len(pairs), len(set(pairs)))
                self.assertTrue(all(set(x) == {'role', 'name'} for x in result['interactive']))
        biller = pageops.build_recon_map(fixture('biller'))
        self.assertTrue(biller['probe_possible'])
        self.assertTrue(biller['signin_signals']['sign_out_control'])
        self.assertFalse(biller['signin_signals']['password_field_present'])
        self.assertEqual(biller['signin_signals']['account_name'], 'Example Customer')
        self.assertEqual(biller['data_calls'], [{'url': 'https://billing.example.test/api/billing',
                                                  'status': 200, 'mime': 'application/json'}])
        wall = pageops.build_recon_map(fixture('wall'))['wall_signals']
        self.assertTrue(wall['challenge'])
        self.assertTrue(wall['captcha_frame'])
        self.assertEqual(pageops.build_recon_map(fixture('canvas'))['app_kind'], 'canvas')
        forum = pageops.build_recon_map(fixture('forum'))
        self.assertEqual(forum['app_kind'], 'dom')
        self.assertIn({'role': 'button', 'name': 'PayPal'}, forum['interactive'])
        login = pageops.build_recon_map(fixture('loginwall'))
        self.assertTrue(login['wall_signals']['login_wall'])
        self.assertFalse(login['probe_possible'])

    def test_outline_cap_and_deduplication(self):
        capture = fixture('forum')
        capture['ax_tree'] = ([{'role': 'button', 'name': 'Repeated', 'value': 'secret'}] * 5
                              + [{'role': 'link', 'name': f'Link {i}'} for i in range(100)])
        outline = pageops.build_recon_map(capture)['interactive']
        self.assertEqual(len(outline), 80)
        self.assertEqual(outline[0], {'role': 'button', 'name': 'Repeated'})
        self.assertEqual(outline[-1], {'role': 'link', 'name': 'Link 78'})

    def test_empty_capture_has_full_shape(self):
        result = pageops.build_recon_map({})
        self.assertEqual(set(result), {'host', 'final_url', 'redirects', 'title', 'frames',
                                      'forms', 'interactive', 'signin_signals', 'wall_signals',
                                      'app_kind', 'family', 'data_calls', 'probe_possible'})
        self.assertEqual(set(result['signin_signals']), {'sign_out_control', 'account_name', 'password_field_present', 'google_sso'})
        self.assertEqual(set(result['wall_signals']), {'challenge', 'captcha_frame', 'login_wall'})
        self.assertEqual(result['family'], 'unknown')

    def test_detect_family(self):
        for name, family in [('okta', 'okta'), ('codeonly', 'code-only'), ('twostep', 'two-step')]:
            with self.subTest(name=name):
                self.assertEqual(pageops.detect_family(fixture(name)), family)
        single = {'forms': [{'action': '/login', 'inputs': [
            {'name': 'username', 'type': 'text', 'label': 'Username', 'autocomplete': 'username'},
            {'name': 'password', 'type': 'password', 'label': 'Password', 'autocomplete': 'current-password'}]}]}
        self.assertEqual(pageops.detect_family(single), 'single-form')
        single['network'] = [{'url': 'https://cdn.example.test/gigya/widget.js'}]
        self.assertEqual(pageops.detect_family(single), 'gigya')


class GoogleSSOTests(unittest.TestCase):
    def test_fixtures_detect_google_sso(self):
        for name in ('googlesso', 'googlesso_dom', 'googlesso_provider'):
            with self.subTest(fixture=name):
                capture = fixture(name)
                self.assertEqual(pageops.detect_family(capture), 'google-sso')
                recon = pageops.build_recon_map(capture)
                self.assertEqual(recon['family'], 'google-sso')
                self.assertIs(recon['signin_signals']['google_sso'], True)

    def test_dom_fixture_has_no_gsi_frame(self):
        self.assertEqual(fixture('googlesso_dom')['frames'], [])

    def test_provider_name_requires_button(self):
        self.assertEqual(fixture('googlesso_provider')['frames'], [])
        for role in ('link', 'heading', 'textbox'):
            with self.subTest(role=role):
                self.assertNotEqual(pageops.detect_family(
                    {'ax_tree': [{'role': role, 'name': 'Google'}]}), 'google-sso')
        self.assertNotEqual(pageops.detect_family(
            {'ax_tree': [{'role': 'button', 'name': 'Sign in to Google Drive'}]}),
            'google-sso')

    def test_control_prefixes_and_roles(self):
        for name in ('Sign in with Google', 'CONTINUE WITH GOOGLE', 'Log in with Google',
                     'Login with Google', 'Sign up with Google', ' Continue with Google. '):
            with self.subTest(name=name):
                self.assertEqual(pageops.detect_family(
                    {'ax_tree': [{'role': 'link', 'name': name}]}), 'google-sso')
        # A non-interactive node with the same name does not count.
        self.assertNotEqual(pageops.detect_family(
            {'ax_tree': [{'role': 'heading', 'name': 'Sign in with Google'}]}), 'google-sso')

    def test_frame_urls(self):
        for url in ('https://accounts.google.com/gsi/button?x=1',
                    'https://accounts.google.com/v3/signin/identifier',
                    'https://accounts.google.com/o/oauth2/auth?client_id=abc'):
            with self.subTest(url=url):
                self.assertEqual(pageops.detect_family(
                    {'frames': [{'url': url}]}), 'google-sso')
        self.assertNotEqual(pageops.detect_family(
            {'frames': [{'url': 'https://accounts.google.com/other'}]}), 'google-sso')

    def test_text_only_mention_is_not_sso(self):
        capture = fixture('googlesso_dom')
        capture['ax_tree'] = [{'role': 'textbox', 'name': 'Email'}]
        capture['text_sample'] = 'You can also sign in with Google or continue with Google.'
        capture['frames'] = []
        self.assertEqual(pageops.detect_family(capture), 'unknown')
        recon = pageops.build_recon_map(capture)
        self.assertIs(recon['signin_signals']['google_sso'], False)

    def test_hosted_providers_win(self):
        okta = fixture('okta')
        okta['ax_tree'].append({'role': 'button', 'name': 'Sign in with Google'})
        self.assertEqual(pageops.detect_family(okta), 'okta')
        gigya = fixture('googlesso')
        gigya['network'] = [{'url': 'https://cdn.example.test/gigya/widget.js'}]
        self.assertEqual(pageops.detect_family(gigya), 'gigya')

    def test_other_families_unchanged(self):
        self.assertEqual(pageops.detect_family(fixture('okta')), 'okta')
        self.assertEqual(pageops.detect_family(fixture('twostep')), 'two-step')

    def test_draft_card_account_user(self):
        sso = pageops.draft_card_yaml('openrouter.ai', pageops.build_recon_map(fixture('googlesso')))
        lines = sso.splitlines()
        self.assertIn('family: google-sso', lines)
        self.assertEqual(lines[lines.index('family: google-sso') + 1], 'account_user: ""')
        self.assertIn('Google account chooser', sso)
        if yaml is not None:
            self.assertEqual(yaml.safe_load(sso)['account_user'], '')
        single = pageops.draft_card_yaml('portal.example.test', pageops.build_recon_map(fixture('loginwall')))
        self.assertIn('family: single-form', single)
        self.assertNotIn('account_user', single)


class GateTests(unittest.TestCase):
    def test_commit_and_benign_names(self):
        commits = ['Pay', 'Pay now', 'Pay $57.00', 'Place order', 'Buy', 'Send',
                   'Confirm transfer', 'Delete', 'Delete account']
        benign = ['PayPal', 'Buyer information', 'Sendai tours', 'Save', 'Next', 'Sign Out']
        page = fixture('forum')['final_url']
        for name in commits + benign:
            with self.subTest(name=name):
                commit = name in commits
                self.assertEqual(pageops.is_commit_control('button', name), commit)
                verdict = pageops.gate_decide('button', name, page)
                self.assertEqual(verdict['allow'], not commit)
                self.assertEqual(verdict['commit'], commit)
                self.assertEqual((verdict['role'], verdict['name'], verdict['page']), ('button', name, page))


class TicketGateTests(unittest.TestCase):
    """gate_decide delegates commit decisions to tickets.gate_check."""
    HOST = 'cubicutilitybilling.com'
    URL = 'https://cubicutilitybilling.com/portal/winchesterin/customerlogin.html'

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        patcher = patch.dict(os.environ, {'HOUSE_TICKETS_DIR': self.tmp.name})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.tickets = __import__('tickets')

    def mint(self, host=None, cents=5700, now=None):
        return self.tickets.create_ticket(host or self.HOST, cents, 'yes', now=now)

    def decide(self, ticket, cents, name='Pay now'):
        return pageops.gate_decide('button', name, self.URL, ticket=ticket,
                                   amount_cents=cents)

    def test_exact_amount_allows(self):
        tid = self.mint()['id']
        verdict = self.decide(tid, 5700)
        self.assertTrue(verdict['allow'])
        self.assertEqual(verdict['reason'], 'ok')
        self.assertEqual(verdict['ticket'], tid)
        self.assertTrue(verdict['commit'])

    def test_off_by_one_cent_refuses(self):
        tid = self.mint()['id']
        for cents in (5699, 5701):
            with self.subTest(cents=cents):
                verdict = self.decide(tid, cents)
                self.assertFalse(verdict['allow'])
                self.assertIn('amount differs', verdict['reason'])

    def test_amount_not_read_refuses(self):
        tid = self.mint()['id']
        verdict = self.decide(tid, None)
        self.assertFalse(verdict['allow'])
        self.assertIn('amount not read from the page', verdict['reason'])

    def test_no_ticket_refuses(self):
        verdict = self.decide(None, 5700)
        self.assertFalse(verdict['allow'])
        self.assertIn('no ticket', verdict['reason'])

    def test_wrong_biller_refuses(self):
        tid = self.mint(host='example.com')['id']
        verdict = self.decide(tid, 5700)
        self.assertFalse(verdict['allow'])
        self.assertIn('wrong biller', verdict['reason'])

    def test_expired_ticket_refuses(self):
        past = datetime.now(timezone.utc) - timedelta(days=30)
        tid = self.mint(now=past)['id']
        verdict = self.decide(tid, 5700)
        self.assertFalse(verdict['allow'])
        self.assertIn('ticket expired', verdict['reason'])

    def test_spent_ticket_refuses(self):
        tid = self.mint()['id']
        self.tickets.spend_ticket(tid)
        verdict = self.decide(tid, 5700)
        self.assertFalse(verdict['allow'])
        self.assertIn('ticket already spent', verdict['reason'])

    def test_non_commit_control_allows_without_ticket(self):
        tid = self.mint()['id']
        for ticket in (tid, None):
            with self.subTest(ticket=ticket):
                verdict = self.decide(ticket, None, name='Next')
                self.assertTrue(verdict['allow'])
                self.assertFalse(verdict['commit'])
                self.assertIsNone(verdict['ticket'])

    def test_gate_never_spends(self):
        tid = self.mint()['id']
        self.assertTrue(self.decide(tid, 5700)['allow'])
        self.assertTrue(self.decide(tid, 5700)['allow'])


class BillTests(unittest.TestCase):
    def setUp(self):
        self.read = {'amount': 61.66, 'due': 'Nov 23, 2026', 'account_ending': '4321'}

    def test_agree_and_disagree(self):
        result = pageops.verify_bill_read(self.read, copy.deepcopy(self.read))
        self.assertTrue(result['verified'])
        self.assertEqual(result['flags'], [])
        for field, value, expected in [('amount', 62.66, 'amount'), ('account_ending', '9876', 'account ending')]:
            with self.subTest(field=field):
                changed = dict(self.read, **{field: value})
                result = pageops.verify_bill_read(self.read, changed)
                self.assertFalse(result['verified'])
                self.assertTrue(any(expected in flag for flag in result['flags']))
                self.assertEqual(result[field], value)

    def test_historical_change_requires_both_thresholds(self):
        for previous, big in [(30, True), (55, False), (40, False)]:
            with self.subTest(previous=previous):
                result = pageops.verify_bill_read(self.read, self.read, {'amount': previous})
                self.assertEqual(any('big change' in flag for flag in result['flags']), big)


class OutputTests(unittest.TestCase):
    def public_capture(self, account_name=None, controls=None):
        return {
            'url': 'https://public.example.test/',
            'final_url': 'https://public.example.test/',
            'title': 'Welcome', 'redirects': [], 'frames': [],
            'markers': {'account_name': account_name},
            'ax_tree': controls or [], 'forms': [], 'network': [],
            'text_sample': 'Welcome to our public page',
        }

    def assert_no_probe(self, capture):
        recon = pageops.build_recon_map(capture)
        self.assertIs(recon['probe_possible'], False)
        # Older recon maps can claim a probe is possible without strong evidence.
        for possible in (False, True):
            recon['probe_possible'] = possible
            card = pageops.draft_card_yaml('public.example.test', recon)
            self.assertIn('signed_in: null  # no probe possible (recon)', card.splitlines())
            if yaml is not None:
                self.assertIsNone(yaml.safe_load(card)['signed_in'])

    def test_generic_account_names_have_no_probe(self):
        generic_names = (
            'continue', 'next', 'back', 'cancel', 'submit', 'ok', 'done',
            'skip', 'menu', 'home', 'search', 'close', 'help', 'support',
            'sign in', 'log in', 'login', 'sign up', 'join', 'subscribe',
            'follow', 'get started', 'learn more', 'see more', 'download',
            'app', 'post', 'create account', '', 'A', '   ',
        )
        for name in generic_names:
            with self.subTest(name=name):
                self.assert_no_probe(self.public_capture(
                    ' \t' + name.upper().replace(' ', ' \n ') + '  '))

    def test_public_page_without_markers_has_no_probe(self):
        capture = self.public_capture()
        capture['markers'] = {}
        self.assert_no_probe(capture)

    def test_sign_out_control_has_strong_probe(self):
        capture = self.public_capture('Continue', [{'role': 'link', 'name': 'Log out'}])
        recon = pageops.build_recon_map(capture)
        self.assertIs(recon['probe_possible'], True)
        card = pageops.draft_card_yaml('public.example.test', recon)
        self.assertIn('signed_in:', card.splitlines())
        self.assertIn('    - Sign Out', card.splitlines())
        self.assertNotIn('    - Continue', card.splitlines())
        if yaml is not None:
            self.assertEqual(yaml.safe_load(card)['signed_in'],
                             {'url_contains': '/', 'markers': ['Sign Out']})

    def test_account_name_alone_has_strong_probe(self):
        recon = pageops.build_recon_map(self.public_capture('Example Customer'))
        self.assertIs(recon['probe_possible'], True)
        card = pageops.draft_card_yaml('public.example.test', recon)
        self.assertIn('    - Example Customer', card.splitlines())
        if yaml is not None:
            self.assertEqual(yaml.safe_load(card)['signed_in'],
                             {'url_contains': '/', 'markers': ['Example Customer']})

    def test_draft_card(self):
        result = pageops.draft_card_yaml('billing.example.test', pageops.build_recon_map(fixture('biller')))
        if yaml is not None:
            card = yaml.safe_load(result)
            self.assertEqual(card['site'], 'billing.example.test')
            self.assertEqual(card['family'], 'unknown')
            self.assertIn('https://billing.example.test/api/billing', card['data_calls'])
        else:
            self.assertIn('site: billing.example.test', result)
            self.assertIn('family: unknown', result)
            self.assertIn('https://billing.example.test/api/billing', result)
        login = pageops.draft_card_yaml('portal.example.test', pageops.build_recon_map(fixture('loginwall')))
        self.assertIn('signed_in: null  # no probe possible (recon)', login.splitlines())
        if yaml is not None:
            self.assertIsNone(yaml.safe_load(login)['signed_in'])

    def test_distill_recipe(self):
        recipe = pageops.distill_recipe('forum.example.test', [
            {'verb': 'click', 'role': 'button', 'name': 'Pay'},
            {'verb': 'click', 'role': 'button', 'name': 'Reply'}])
        self.assertEqual(recipe['steps'][0]['gate'], 'ticket-required')
        self.assertNotIn('gate', recipe['steps'][1])

    def test_journal_counts(self):
        events = [{'tool_call': True}, {'screenshot': True},
                  {'tool_call': True, 'screenshot': True}, {},
                  {'tool_call': False, 'screenshot': False},
                  {'tool_call': 1, 'screenshot': 'true'}]
        self.assertEqual(pageops.journal_counts(events), {'tool_calls': 2, 'screenshots': 2})


@unittest.skipUnless('--from-capture' in (HOUSENODE / 'house.py').read_text(),
                     'house.py does not yet support --from-capture')
class OfflineCLITests(unittest.TestCase):
    def run_house(self, home, *args):
        env = dict(os.environ, HOUSE_HOME=home)
        return subprocess.run([sys.executable, str(HOUSENODE / 'house.py'), *args],
                              capture_output=True, text=True, env=env, timeout=15)

    def journal(self, home):
        files = list((Path(home) / 'journal').rglob('*.json'))
        self.assertEqual(len(files), 1)
        return json.loads(files[0].read_text())

    def test_recon(self):
        with tempfile.TemporaryDirectory() as home:
            proc = self.run_house(home, 'recon', '--from-capture', str(HERE / 'fixtures/forum.json'))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertEqual(self.journal(home)['screenshots'], 0)

    def test_read_carries_text(self):
        # Regression: the read verdict must carry the page text under
        # the key "text" as well as "text_sample"; a consumer reading
        # "text" once graded a healthy read as 0 chars on a JS-app page.
        with tempfile.TemporaryDirectory() as home:
            proc = self.run_house(home, "read", "--from-capture",
                                  str(HERE / "fixtures/forum.json"))
            self.assertEqual(proc.returncode, 0, proc.stderr)
            verdict = json.loads(proc.stdout.strip().splitlines()[-1])
            self.assertEqual(verdict["outcome"], "read")
            self.assertEqual(verdict["screenshots"], 0)
            self.assertIn("blue button", verdict["text"])
            self.assertEqual(verdict["text"], verdict["text_sample"])

    def test_click_commit_refused(self):
        with tempfile.TemporaryDirectory() as home:
            proc = self.run_house(home, 'click', '--from-capture', str(HERE / 'fixtures/forum.json'),
                                  '--role', 'button', '--name', 'Pay')
            self.assertEqual(proc.returncode, 2, proc.stderr)
            verdict = json.loads(proc.stdout.strip().splitlines()[-1])
            record = self.journal(home)
            self.assertEqual(verdict['outcome'], 'refused_commit_gate')
            self.assertEqual(record['outcome'], 'refused_commit_gate')
            self.assertEqual(record['control']['name'], 'Pay')


if __name__ == '__main__':
    unittest.main()
