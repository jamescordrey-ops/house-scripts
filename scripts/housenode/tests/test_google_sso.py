"""Offline Google session and desktop checks (2026-11-09)."""
import sys
from pathlib import Path
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import site_login
import house


class AccountRowsTests(unittest.TestCase):
    def test_exact(self):
        self.assertEqual(site_login.pick_account_row(
            [{'text': 'other@gmail.com'}, {'text': 'james@gmail.com'}],
            'james@gmail.com'), 1)

    def test_case(self):
        self.assertEqual(site_login.pick_account_row(
            [{'text': 'JAMES@GMAIL.COM'}], ' james@gmail.com '), 0)

    def test_long_text(self):
        self.assertEqual(site_login.pick_account_row(
            [{'text': 'James Cordrey user@example.com'}],
            'user@example.com'), 0)

    def test_no_match(self):
        self.assertIsNone(site_login.pick_account_row([{'text': 'other'}], 'wanted'))

    def test_empty(self):
        self.assertIsNone(site_login.pick_account_row([{'text': 'x'}], ' '))

    def test_first(self):
        self.assertEqual(site_login.pick_account_row(
            [{'text': 'x@gmail.com'}, {'text': 'x@gmail.com'}], 'x@gmail.com'), 0)


class GoogleStateTests(unittest.TestCase):
    def test_password(self):
        self.assertEqual(site_login.classify_google_page({
            'has_password': True, 'rows': [{}], 'text': 'Check your phone'}),
            'password_stop')

    def test_verification(self):
        for text in ["Verify it's you", 'VERIFY ITS YOU', '2-step verification',
                     'Enter the code', 'Check your phone', 'Enter your password']:
            with self.subTest(text=text):
                self.assertEqual(site_login.classify_google_page({
                    'text': text, 'rows': [{}]}), 'verification_stop')

    def test_chooser(self):
        self.assertEqual(site_login.classify_google_page({
            'rows': [{}], 'has_continue': True}), 'chooser')

    def test_consent(self):
        self.assertEqual(site_login.classify_google_page({
            'has_continue': True}), 'consent')

    def test_unknown(self):
        self.assertEqual(site_login.classify_google_page({}), 'unknown')


class FreshstartTests(unittest.TestCase):
    def setUp(self):
        self.chrome = dict(normal=True, cls='google-chrome', cap='Chrome',
                           here=True, full=False, max=3, min=False, active=True,
                           x=0, y=0, w=1920, h=1080, dock=False, desktop=False)

    @patch.object(house, 'debug_port_pid', return_value=None)
    def test_clean(self, _pid):
        self.assertTrue(house.freshstart_report([self.chrome], [], {})['clean'])

    @patch.object(house, 'debug_port_pid', return_value=None)
    def test_obstructed(self, _pid):
        other = dict(self.chrome, cls='editor', cap='Notes', w=400, h=400)
        report = house.freshstart_report([self.chrome, other], [], {})
        self.assertFalse(report['clean'])
        self.assertEqual(report['obstructing_windows'],
                         [{'title': 'Notes', 'class': 'editor'}])

    @patch.object(house, 'debug_port_pid', return_value=None)
    def test_shell_window_is_never_obstructing(self, _pid):
        shell = dict(self.chrome, cls='org.kde.plasmashell',
                     cap='plasmashell')
        report = house.freshstart_report([self.chrome, shell], [], {})
        self.assertEqual(report['obstructing_windows'], [])
        self.assertEqual([w['class'] for w in
                          report['windows_above_chrome']],
                         ['org.kde.plasmashell'])

    @patch.object(house, 'debug_port_pid', return_value=None)
    def test_ledger_only(self, _pid):
        report = house.freshstart_report([self.chrome],
            [{'id': 'mine'}, {'id': 'personal'}],
            {'site_login': {'example.com': ['mine', 'stale']}})
        self.assertFalse(report['clean'])
        self.assertEqual([t['id'] for t in report['leftover_tool_tabs']], ['mine'])


class GoogleFlowSafetyTests(unittest.TestCase):
    def run_stop(self, state, aria_label_only=False):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        site = {'id': 'site', 'url': 'https://site.test',
                'webSocketDebuggerUrl': 'ws://site'}
        google = {'id': 'popup', 'url': 'https://accounts.google.com',
                  'webSocketDebuggerUrl': 'ws://popup'}
        evaluations = []

        def evaluate(ws, expression):
            evaluations.append(expression)
            if expression == 'location.href':
                return site['url']
            if expression == site_login.SSO_LANDED_JS:
                return dict(url=site['url'], google_control=True, email_field=False)
            if expression == site_login.GOOGLE_STATE_JS:
                return state
            if expression == 'window.__houseGoogleControl.click()':
                return None
            if aria_label_only:
                self.assertIn("e.getAttribute('aria-label')", expression)
                self.assertIn("e.getAttribute('title')", expression)
                self.assertIn('labels(e).some(text => matches(e, text))', expression)
                return {'kind': 'dom', 'text': 'Continue with Google',
                        'cx': 100, 'cy': 100}
            return {'kind': 'dom'}

        verdict = {'ready': False}
        with patch.object(site_login.cdp, 'http', side_effect=[
                [site], [site, google]]), patch.object(
                site_login.cdp, 'connect', return_value=MagicMock()), patch.object(
                site_login.cdp, 'call'), patch.object(
                site_login, 'ev', side_effect=evaluate):
            site_login.try_google_sso(MagicMock(), site,
                SimpleNamespace(account='wanted@gmail.com', expect_url='',
                                expect_markers=''), verdict)
        self.assertEqual(len(evaluations), 6)
        return verdict

    def test_password_stops_without_google_click(self):
        self.assertEqual(self.run_stop({'has_password': True}, aria_label_only=True)['error'],
                         'google demands a fresh password; nothing was typed')

    def test_verification_stops_without_google_click(self):
        self.assertEqual(self.run_stop({'text': 'Check your phone'})['error'],
                         'google verification step required: Check your phone')

    def test_wrong_account_stops_without_google_click(self):
        verdict = self.run_stop({'rows': [
            {'text': 'other@gmail.com', 'email': 'other@gmail.com'}]})
        self.assertEqual(verdict['error'], 'wanted account not offered in google chooser')
        self.assertEqual(verdict['chooser_seen'], ['other@gmail.com'])


    def run_instant_return(self, *, reconnect=False, retry=False,
                           unchanged=False, expect_url='site.test/app',
                           google_control=False, email_field=False):
        from types import SimpleNamespace
        from unittest.mock import MagicMock
        site = {'id': 'site', 'url': 'https://site.test/login',
                'webSocketDebuggerUrl': 'ws://site'}
        landed = 'https://site.test/app'
        site_ws = MagicMock()
        fresh_ws = MagicMock()
        urls = iter(([landed] if unchanged else [site['url']]) +
                    ([RuntimeError('socket closed')] if reconnect else []) +
                    [landed] * 20)

        def evaluate(ws, expression):
            if expression == 'location.href':
                value = next(urls)
                if isinstance(value, Exception):
                    raise value
                return value
            if expression == site_login.SSO_LANDED_JS:
                return dict(url=landed, google_control=google_control,
                            email_field=email_field)
            if expression == 'window.__houseGoogleControl.click()':
                return None
            if 'window.__houseGoogleControl = e' in expression:
                return {'kind': 'dom'}
            self.fail('unexpected chooser/consent evaluation')

        snapshot = {'url': landed, 'title': 'Signed in'}
        confirmations = ([(False, {}), (True, snapshot)] if retry else
                         [(True, snapshot)])
        verdict = {'ready': False}
        # Advancing the clock bounds negative cases without a real 12 s wait.
        with patch.object(site_login.cdp, 'http', return_value=[site]), \
                patch.object(site_login.cdp, 'find_target', return_value=site) as find, \
                patch.object(site_login.cdp, 'connect', return_value=fresh_ws), \
                patch.object(site_login.cdp, 'call'), \
                patch.object(site_login, 'ev', side_effect=evaluate), \
                patch.object(site_login, 'confirm_landed',
                             side_effect=confirmations) as confirm, \
                patch.object(site_login.time, 'sleep'), \
                patch.object(site_login.time, 'monotonic',
                             side_effect=range(100)):
            site_login.try_google_sso(site_ws, site,
                SimpleNamespace(account='wanted@gmail.com',
                                expect_url=expect_url, expect_markers='Welcome'),
                verdict)
        if unchanged or google_control or email_field:
            confirm.assert_not_called()
            self.assertFalse(verdict['ready'])
            self.assertEqual(verdict['error'],
                             'google page in an unrecognized state; stopped')
        else:
            self.assertEqual(verdict, dict(
                ready=True, found=True, via='google-sso', instant_return=True,
                chooser_picked=None, login_confirmed=True,
                landed_url=landed, landed_title='Signed in'))
            self.assertEqual(confirm.call_count, 2 if retry else 1)
            confirm.assert_called_with(fresh_ws if reconnect else site_ws,
                                       6, expect_url, 'Welcome')
        if reconnect:
            find.assert_called_once_with('site')
            fresh_ws.close.assert_called_once_with()
        else:
            find.assert_not_called()

    def test_instant_return_without_google_target(self):
        self.run_instant_return()

    def test_instant_return_reconnects_dead_site_socket(self):
        self.run_instant_return(reconnect=True)

    def test_instant_return_keeps_polling_until_confirmed(self):
        self.run_instant_return(retry=True)

    def test_unchanged_site_url_does_not_confirm(self):
        self.run_instant_return(unchanged=True)

    def test_instant_return_with_empty_expected_url(self):
        self.run_instant_return(expect_url='')

    def test_instant_return_rejects_google_login_ui(self):
        self.run_instant_return(expect_url='site.test', google_control=True)

    def test_instant_return_rejects_email_login_ui(self):
        self.run_instant_return(expect_url='site.test', email_field=True)


class SsoLandedTests(unittest.TestCase):
    def check(self, *, url='https://site.test/app', google=False,
              email=False, expect='site.test', expected=False):
        self.assertEqual(site_login.sso_landed_ok(
            dict(url=url, google_control=google, email_field=email),
            expect, 'https://site.test/login'), expected)

    def test_google_control_rejects_changed_login_url(self):
        self.check(url='https://site.test/login?oauth=1', google=True)

    def test_email_field_rejected(self):
        self.check(email=True)

    def test_unchanged_url_rejected(self):
        self.check(url='https://site.test/login')

    def test_clean_app_accepted(self):
        self.check(expected=True)

    def test_empty_expect_accepted(self):
        self.check(expect='', expected=True)

    def test_expected_url_mismatch_rejected(self):
        self.check(expect='other.test')
