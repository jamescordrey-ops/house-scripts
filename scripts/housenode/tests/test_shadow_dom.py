"""Offline structural checks for shadow-DOM-aware login field search.

Reddit's faceplate-text-input keeps its login inputs in open shadow
roots, so document.querySelectorAll never sees them. site_login.py
now carries one shared JS helper (DEEP_ALL_JS: deepAll/deepOne) that
walks every open shadow root, and every field/button/password search
in the driver's JS goes through it.

These tests are structural only (no node, no browser): each affected
JS snippet, once rendered, must embed the helper and must call
deepAll/deepOne for its element searches instead of a document-level
querySelectorAll over inputs/buttons. Behavior on real shadow pages
(and the unchanged light-DOM order) is covered by the coordinator's
live proof, not here.
"""
import inspect
import re
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import site_login

# Searches that must never go through document.querySelectorAll
# directly (they would miss shadow roots).
LIGHT_ONLY = re.compile(
    r"document\.querySelector(All)?\(\s*['\"]"
    r"(input|\[data-five|button|h1)")


def capture_js(fn, *args):
    """Run fn with site_login.ev patched; return every JS string sent."""
    seen = []

    def fake_ev(ws, expr):
        seen.append(expr)
        return None

    with patch.object(site_login, "ev", fake_ev):
        fn(object(), *args)
    return seen


class HelperTests(unittest.TestCase):
    def test_helper_defines_both_functions(self):
        js = site_login.DEEP_ALL_JS
        self.assertIn("const deepAll = (sel, root)", js)
        self.assertIn("const deepOne = (sel, root)", js)

    def test_helper_walks_shadow_roots_with_guard(self):
        js = site_login.DEEP_ALL_JS
        self.assertIn("shadowRoot", js)
        self.assertIn("querySelectorAll(sel)", js)
        self.assertIn("querySelectorAll('*')", js)
        self.assertIn("catch", js)
        # recursion into nested roots
        self.assertIn("walk(h.shadowRoot", js)

    def test_helper_includes_scope_element_itself(self):
        js = site_login.DEEP_ALL_JS
        self.assertIn("r.matches(sel)", js)
        self.assertIn("nodeType === 1", js)

    def test_helper_defaults_to_document(self):
        self.assertIn("root || document", site_login.DEEP_ALL_JS)

    def test_helper_has_no_percent(self):
        # It is embedded in %-formatted snippets.
        self.assertNotIn("%", site_login.DEEP_ALL_JS)

    def test_deep_replaces_placeholder(self):
        out = site_login._deep("a __DEEP__ b")
        self.assertNotIn("__DEEP__", out)
        self.assertIn(site_login.DEEP_ALL_JS, out)


class ConstantSnippetTests(unittest.TestCase):
    NAMES = ["PROBE_JS", "FIND_FORM_JS", "READ_STATE_JS",
             "FIND_USER_ONLY_JS", "READ_USER_JS", "FIND_PASS_ONLY_JS",
             "READ_PASS_JS", "SUBMIT_GEO_JS", "LANDED_JS", "CONFIRM_JS"]

    def test_each_embeds_helper_and_no_placeholder(self):
        for name in self.NAMES:
            js = getattr(site_login, name)
            with self.subTest(name):
                self.assertIn(site_login.DEEP_ALL_JS, js)
                self.assertNotIn("__DEEP__", js)
                self.assertIn("deepAll(", js)

    def test_each_rendered_still_has_helper(self):
        rendered = {
            "PROBE_JS": site_login.PROBE_JS % '["x"]',
            "FIND_PASS_ONLY_JS": site_login.FIND_PASS_ONLY_JS % '"x"',
            "CONFIRM_JS": site_login.CONFIRM_JS % '["x"]',
        }
        for name, js in rendered.items():
            with self.subTest(name):
                self.assertIn(site_login.DEEP_ALL_JS, js)
                self.assertIn("deepAll(", js)

    def test_no_light_only_field_searches(self):
        for name in self.NAMES:
            with self.subTest(name):
                self.assertIsNone(
                    LIGHT_ONLY.search(getattr(site_login, name)))

    def test_marked_elements_found_via_deepone(self):
        for name, mark in [("READ_STATE_JS", "data-five-user"),
                           ("READ_STATE_JS", "data-five-pass"),
                           ("READ_USER_JS", "data-five-user"),
                           ("READ_PASS_JS", "data-five-pass"),
                           ("SUBMIT_GEO_JS", "data-five-pass")]:
            with self.subTest(name + mark):
                self.assertIn("deepOne('[%s]')" % mark,
                              getattr(site_login, name))

    def test_marking_still_set(self):
        self.assertIn("setAttribute('data-five-user'",
                      site_login.FIND_FORM_JS)
        self.assertIn("setAttribute('data-five-pass'",
                      site_login.FIND_FORM_JS)
        self.assertIn("setAttribute('data-five-user'",
                      site_login.FIND_USER_ONLY_JS)
        self.assertIn("setAttribute('data-five-pass'",
                      site_login.FIND_PASS_ONLY_JS)

    def test_find_form_scope_searches_are_deep(self):
        js = site_login.FIND_FORM_JS
        self.assertIn("deepAll('input[type=password]')", js)
        self.assertIn("deepAll('input', scope)", js)
        self.assertIn("deepAll('input', document)", js)

    def test_submit_geo_scoped_and_document_search_deep(self):
        js = site_login.SUBMIT_GEO_JS
        self.assertIn("'button[type=submit],input[type=submit]', scope)", js)
        self.assertIn("deepAll(\n      'button,input[type=submit]", js)

    def test_landed_and_confirm_password_gone_deep(self):
        for name in ("LANDED_JS", "CONFIRM_JS"):
            with self.subTest(name):
                self.assertIn("!deepAll(\n    'input[type=password]')",
                              getattr(site_login, name))


class InlineSnippetTests(unittest.TestCase):
    def test_click_text(self):
        (js,) = capture_js(site_login.click_text, ["LOG IN"])
        self.assertIn(site_login.DEEP_ALL_JS, js)
        self.assertIn("deepAll(", js)
        self.assertNotIn("document.querySelectorAll(", js)

    def test_open_form_via_signin(self):
        js = capture_js(site_login.open_form_via_signin)[0]
        self.assertIn(site_login.DEEP_ALL_JS, js)
        self.assertIn("deepAll(", js)
        self.assertNotIn("document.querySelectorAll(", js)

    def test_page_hints_two_step(self):
        (js,) = capture_js(site_login.page_hints)
        self.assertIn(site_login.DEEP_ALL_JS, js)
        self.assertIn("deepOne('input[type=email],input[type=text]')", js)
        self.assertIn("deepAll('input[type=password]')", js)
        self.assertNotIn("document.querySelector", js)

    def test_main_inline_snippets_use_deep(self):
        # The submit-scroll, back-to-sign-in, and requestSubmit
        # snippets live inside larger flows; check their source.
        src = inspect.getsource(site_login)
        self.assertNotRegex(src, r"document\.querySelector\(\s*'\[data-five")
        self.assertNotIn("document.querySelectorAll(\n"
                         "                    'button,input[type=submit]", src)
        self.assertNotIn("document.querySelectorAll(\n"
                         "                    'a,button')", src)


if __name__ == "__main__":
    unittest.main()
