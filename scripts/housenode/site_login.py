#!/usr/bin/env python3
"""site_login.py - general saved-login picker for James's PC Chrome.

The hybrid driver behind the FSSA login_pick method, generalized:
no per-site profiles. Everything is derived on the visit.

Mechanical parts (exact, repeatable):
  - Find the login form from the page itself: a visible password
    box, plus the username box in the same form. If no password
    box exists, open the form through the page's own sign-in
    control (page clicks are fine for that part).
  - Box positions come from the page: each box's on-page rect,
    scaled to screen pixels. Nothing is hand-measured.
  - Open Chrome's saved-login popup the way a person does:
    hardware-click the password box first, then the username box
    (the focus change is what opens the full list), then approach
    the row in small steps. One big pointer teleport kills the
    popup; small steps keep it alive.
  - Walk the recency-ordered list one learned row at a time,
    reading the fields back through CDP after every click (exact
    username, password LENGTH, :-webkit-autofill flags). Password
    values are never read.

Judgment parts stay with the calling agent (Five): which account
is wanted, whether a strange page is really a login, and what to
do when this driver reports a stop case.

Two-step sites (username on one screen, password after a Next
button, James's note 2026-11-09) are handled: pick the account
on the username screen the same popup way, click Next, then work
the password screen. That screen opens its own popup EMPTY
(James's walkthrough on AmWater's Okta screens, 2026-11-09), so
the row picked on the username screen is clicked again there.
When the password screen shows no username box, readiness rests
on the account name showing on that screen plus Chrome's
autofill flag on the password box. Row clicks land at a fixed
inset from the field's LEFT edge, where the popup hangs; a
center-based offset fell outside the popup on narrow fields.

Stop cases reported, never forced: no password field (with a
code-flow hint when the page smells like a one-time-code sign-in),
a two-step flow that stalls, or a username that fills with two
different password lengths in one visit (a mixed pair in the
making; the run stops).

Safety shape: a wrong row click only fills the form with another
complete saved pair. Submitting happens only with --submit, and
only when the filled username matches the requested account, both
boxes carry Chrome's autofill flag, and the length matches what
that username showed earlier in the same visit.

Usage:
  site_login.py --url https://example.com/login \
      --account name@example.com [--submit] [--map-only]
--map-only walks and lists every account Chrome offers, no pick.
Prints one JSON verdict line.
"""
import argparse
import atexit
import json
import re
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cdp  # noqa: E402

HNODE = str(Path.home() / ".local/bin/hnode")
GAIN = (1.272, 1.316)
ROW_FIRST_DY = 41     # first row center below the field's bottom edge
ROW_STEP = 64
ROW_X_IN = 160        # row click x, in from the field's LEFT edge
                      # (the popup hangs off the left edge; a
                      # center-based offset fell outside the popup
                      # on AmWater's narrow field, 2026-11-09)
SIGNIN_TEXT = ["SIGN IN TO MY ACCOUNT", "SIGN IN", "LOG IN", "LOGIN",
               "SIGNIN", "MY ACCOUNT"]
SUBMIT_TEXT = ["LOG IN", "LOGIN", "SIGN IN", "SIGNIN", "SUBMIT"]
NEXT_TEXT = ["LET'S GO", "NEXT", "CONTINUE", "SIGN IN", "LOG IN",
             "LOGIN"]


def drive(steps):
    job = json.dumps({"steps": steps, "timeout_s": 120})
    out = subprocess.run([HNODE, "drive", "pc", job],
                         capture_output=True, text=True, timeout=180)
    try:
        return json.loads(out.stdout[out.stdout.index("{"):])
    except Exception:
        return {"ok": False, "error": "drive output unparseable",
                "raw": out.stdout[-300:], "err": out.stderr[-300:]}


def inp(actions):
    if any(action.get("do") == "glide_to" for action in actions):
        try:
            return drive(actions)
        except (OSError, subprocess.TimeoutExpired):
            return {"ok": False}
    out = subprocess.run([HNODE, "input", "pc", json.dumps(actions)],
                         capture_output=True, text=True, timeout=60)
    return {"ok": out.returncode == 0}


def ev(ws, expr):
    m = cdp.call(ws, "Runtime.evaluate",
                 {"expression": expr, "returnByValue": True,
                  "awaitPromise": True})
    res = m.get("result", {})
    if "exceptionDetails" in res:
        raise RuntimeError(str(res["exceptionDetails"])[:300])
    return res.get("result", {}).get("value")


def close_own_tab(tab_id, tool, host):
    """Phase 2 (James's rule, 2026-11-09): a tab this tool opened
    closes when the job ends. Registered with atexit by fresh_tab,
    and the ledger entry is pruned here too. The Phase 0 ledger
    sweep at the next run stays as the backstop for processes that
    were killed before atexit could run. Never touches a tab this
    tool did not open."""
    try:
        import websocket
        ver = cdp.http("/json/version")
        bws = websocket.create_connection(ver["webSocketDebuggerUrl"],
                                          timeout=5,
                                          suppress_origin=True)
        seq = [0]

        def bcall(method, params):
            seq[0] += 1
            bws.send(json.dumps({"id": seq[0], "method": method,
                                 "params": params}))
            while True:
                m = json.loads(bws.recv())
                if m.get("id") == seq[0]:
                    return m

        bcall("Target.closeTarget", {"targetId": tab_id})
        bws.close()
    except Exception:
        pass
    state_path = Path.home() / ".cache" / "login-tools-tabs.json"
    try:
        state = json.loads(state_path.read_text())
        mine = state.get(tool, {}).get(host, [])
        if tab_id in mine:
            mine.remove(tab_id)
            state_path.write_text(json.dumps(state))
    except Exception:
        pass


def fresh_tab(url, keep=False):
    import websocket
    ver = cdp.http("/json/version")
    bws = websocket.create_connection(ver["webSocketDebuggerUrl"],
                                      timeout=5, suppress_origin=True)
    seq = [0]

    def bcall(method, params):
        seq[0] += 1
        bws.send(json.dumps({"id": seq[0], "method": method,
                             "params": params}))
        while True:
            m = json.loads(bws.recv())
            if m.get("id") == seq[0]:
                return m

    host = re.sub(r"^https?://", "", url).split("/")[0]
    # Phase 0 (2026-11-09): close only tabs this tool created on
    # earlier runs, never James's own tabs on the site. Created
    # target ids are recorded per tool + host in a small state file.
    state_path = Path.home() / ".cache" / "login-tools-tabs.json"
    try:
        state = json.loads(state_path.read_text())
    except Exception:
        state = {}
    mine = state.setdefault("site_login", {}).setdefault(host, [])
    live = {t["id"] for t in cdp.http("/json/list")}
    for tid in list(mine):
        if tid in live:
            bcall("Target.closeTarget", {"targetId": tid})
        mine.remove(tid)
    tab = cdp.http("/json/new?" + url, method="PUT")
    mine.append(tab["id"])
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state))
    except Exception:
        pass
    bcall("Target.activateTarget", {"targetId": tab["id"]})
    if not keep:
        atexit.register(close_own_tab, tab["id"], "site_login", host)
    bws.close()
    return tab


# Shared shadow-DOM-aware search (Reddit's faceplate-text-input keeps
# its login inputs inside open shadow roots, which document
# .querySelectorAll never sees). deepAll(sel, root) returns the
# matches in root (default document) followed by those inside every
# open shadow root below it, recursively; for an element root the
# element itself is included when it matches. On a page with no
# shadow roots it equals [...root.querySelectorAll(sel)] in order.
# Every JS snippet below carries the __DEEP__ placeholder, which
# _deep() swaps for this text. It holds no percent signs, so it is
# safe inside the %-formatted snippets.
DEEP_ALL_JS = """const deepAll = (sel, root) => {
    const out = [];
    const walk = (r, top) => {
      try {
        if (top && r.nodeType === 1 && r.matches(sel)) out.push(r);
        out.push(...r.querySelectorAll(sel));
        const hosts = r.nodeType === 1 ? [r] : [];
        hosts.push(...r.querySelectorAll('*'));
        for (const h of hosts) if (h.shadowRoot) walk(h.shadowRoot, 0);
      } catch (e) {}
    };
    walk(root || document, 1);
    return out; };
  const deepOne = (sel, root) => deepAll(sel, root)[0] || null;"""


def _deep(js):
    return js.replace("__DEEP__", DEEP_ALL_JS)


PROBE_JS = _deep("""(() => {
  __DEEP__
  const markers = %s;
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 30 && r.height > 10 && s.display !== 'none' &&
           s.visibility !== 'hidden'; };
  const t = (document.body?.innerText || '').toLowerCase();
  return {url: location.href, title: document.title,
          ready: document.readyState,
          has_pw: deepAll('input[type=password]')
                    .filter(vis).length > 0,
          markers_found: markers.filter(m =>
            t.includes(m.toLowerCase())),
          expired: /session (has )?expired|timed out|been logged out|been signed out/.test(t)}; })()""")


FIND_FORM_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 30 && r.height > 10 && s.display !== 'none' &&
           s.visibility !== 'hidden'; };
  const pws = deepAll('input[type=password]')
    .filter(vis);
  if (!pws.length) return null;
  const pw = pws[0];
  const form = pw.form;
  const scope = form || document;
  const types = ['email', 'text', 'tel'];
  let users = deepAll('input', scope).filter(el =>
    types.includes(el.type) && vis(el) && el !== pw);
  if (!users.length && !form) {
    users = deepAll('input', document).filter(el =>
      types.includes(el.type) && vis(el) &&
      el.getBoundingClientRect().top <
        pw.getBoundingClientRect().top);
  }
  if (!users.length) return null;
  const user = users[0];
  user.setAttribute('data-five-user', '1');
  pw.setAttribute('data-five-pass', '1');
  const geo = el => {
    const r = el.getBoundingClientRect();
    const dpr = window.devicePixelRatio || 1;
    const top = window.outerHeight - window.innerHeight;
    return {cx: Math.round((window.screenX + r.left + r.width / 2) *
                           dpr),
            cy: Math.round((window.screenY + top + r.top +
                            r.height / 2) * dpr),
            left: Math.round((window.screenX + r.left) * dpr),
            bottom: Math.round((window.screenY + top + r.bottom) *
                               dpr)}; };
  return {user: geo(user), pass: geo(pw)}; })()""")

READ_STATE_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    return r.width > 30 && r.height > 10; };
  const u = deepOne('[data-five-user]') ||
    deepAll('input').filter(el =>
      ['email', 'text', 'tel'].includes(el.type) && vis(el))[0];
  const p = deepOne('[data-five-pass]') ||
    deepAll('input[type=password]')
      .filter(vis)[0];
  const af = el => { try {
      return el.matches(':-webkit-autofill'); }
      catch (e) { return null; } };
  return {user: u ? u.value : null,
          pwlen: p ? p.value.length : null,
          af_user: u ? af(u) : null,
          af_pass: p ? af(p) : null}; })()""")


FIND_USER_ONLY_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 30 && r.height > 10 && s.display !== 'none' &&
           s.visibility !== 'hidden'; };
  const inputs = deepAll('input').filter(el =>
    ['email', 'text', 'tel'].includes(el.type) && vis(el));
  if (!inputs.length) return null;
  const el = inputs[0];
  el.setAttribute('data-five-user', '1');
  const r = el.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const top = window.outerHeight - window.innerHeight;
  const geoOf = b => ({
    cx: Math.round((window.screenX + b.left + b.width / 2) * dpr),
    cy: Math.round((window.screenY + top + b.top + b.height / 2) *
                   dpr),
    left: Math.round((window.screenX + b.left) * dpr),
    bottom: Math.round((window.screenY + top + b.bottom) * dpr)});
  const head = deepAll('h1,h2,legend')
    .filter(vis)[0];
  return {...geoOf(r),
          neutral: head ? geoOf(head.getBoundingClientRect()) :
                   null}; })()""")

READ_USER_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    return r.width > 30 && r.height > 10; };
  const u = deepOne('[data-five-user]') ||
    deepAll('input').filter(el =>
      ['email', 'text', 'tel'].includes(el.type) && vis(el))[0];
  const af = el => { try {
      return el.matches(':-webkit-autofill'); }
      catch (e) { return null; } };
  return {user: u ? u.value : null,
          af_user: u ? af(u) : null}; })()""")

FIND_PASS_ONLY_JS = _deep("""((want) => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 30 && r.height > 10 && s.display !== 'none' &&
           s.visibility !== 'hidden'; };
  const pws = deepAll('input[type=password]')
    .filter(vis);
  if (!pws.length) return null;
  const pw = pws[0];
  pw.setAttribute('data-five-pass', '1');
  const r = pw.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const top = window.outerHeight - window.innerHeight;
  const inInputs = deepAll('input').some(el =>
    (el.value || '').trim().toLowerCase() === want);
  const inText = ((document.body?.innerText || '').toLowerCase())
    .includes(want);
  return {cx: Math.round((window.screenX + r.left + r.width / 2) *
                          dpr),
          cy: Math.round((window.screenY + top + r.top +
                          r.height / 2) * dpr),
          left: Math.round((window.screenX + r.left) * dpr),
          bottom: Math.round((window.screenY + top + r.bottom) *
                             dpr),
          shows_account: inInputs || inText}; })(%s)""")

READ_PASS_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    return r.width > 30 && r.height > 10; };
  const p = deepOne('[data-five-pass]') ||
    deepAll('input[type=password]')
      .filter(vis)[0];
  const af = el => { try {
      return el.matches(':-webkit-autofill'); }
      catch (e) { return null; } };
  return {pwlen: p ? p.value.length : null,
          af_pass: p ? af(p) : null}; })()""")


def click_text(ws, texts):
    return ev(ws, _deep("""(() => {
      __DEEP__
      const els = deepAll(
        'button,input[type=submit],a,[role=button]');
      for (const txt of %s) {
        const cands = els.filter(e =>
          (e.textContent || e.value || '').trim().toUpperCase() ===
          txt);
        if (cands.length) {
          cands.sort((a, b) =>
            a.querySelectorAll('*').length -
            b.querySelectorAll('*').length);
          cands[0].click(); return txt; }
      }
      return null; })()""") % json.dumps(texts))


def gentle_click(ux, uy, tx, ty):
    """Approach (tx, ty) from (ux, uy) in small steps, then click.
    One big teleport closes Chrome's popup; small steps keep it
    alive (the v4 FSSA lesson)."""
    if not inp([{"do": "glide_to", "x": tx, "y": ty},
                {"do": "click"}]).get("ok"):
        dx = (tx - ux) / GAIN[0]
        dy = (ty - uy) / GAIN[1]
        for _ in range(6):
            inp([{"do": "move_rel", "dx": round(dx / 6),
                  "dy": round(dy / 6)}])
            time.sleep(0.15)
        time.sleep(0.2)
        inp([{"do": "click"}])
    # Phase 3a: the post-click dwell is short now; callers wait on
    # the field read-back actually changing (wait_read_change)
    # instead of a fixed pause after every row click.
    time.sleep(0.2)


def try_two_step(ws, want, verdict):
    """Username screen first, password after Next. Picks the
    account on the username screen with the same popup walk, then
    clicks Next. Returns a full-form geo dict when the password
    screen has both boxes, ("pass_only", geo) when it has only
    the password box, or None when the flow stalls."""
    ug = None
    # Phase 3a: poll for the username screen instead of ten 2 s
    # steps (20 s+ when it never came). Same checkpoints, timed:
    # the Okta pass-only/back check early, the sign-in openers
    # spread across the wait, 9 s cap.
    t_start = time.time()
    end = t_start + 9.0
    tried_back = False
    open_marks = [2.0, 4.5]
    while time.time() < end:
        ug = ev(ws, FIND_USER_ONLY_JS)
        if ug:
            break
        elapsed = time.time() - t_start
        if not tried_back and elapsed >= 0.8:
            tried_back = True
            # Okta can resume a pending transaction straight at
            # the password step (seen after earlier attempts left
            # one cookied). Go back to the username screen and
            # run the normal pick instead of guessing rows blind.
            pg0 = ev(ws, FIND_PASS_ONLY_JS % json.dumps(want))
            if pg0:
                ev(ws, _deep("""(() => {
                  __DEEP__
                  const c = deepAll(
                    'a,button').filter(e =>
                    /back to sign in/i.test(e.textContent || ''));
                  if (c.length) { c[0].click(); return true; }
                  return false; })()"""))
        while open_marks and elapsed >= open_marks[0]:
            open_marks.pop(0)
            open_form_via_signin(ws)
        time.sleep(0.4)
    if not ug:
        return None
    ux, uy, bottom = ug["cx"], ug["cy"], ug["bottom"]

    def read_user():
        return ev(ws, READ_USER_JS)

    st = read_user()
    # A prefill only counts when CHROME made it (autofill flag).
    # Okta's own remembered username looks identical in the box
    # but Next bounces it (proved live 2026-11-09); the value has
    # to come from a popup row click, so anything else walks.
    picked = (bool(st["user"]) and
              st["user"].strip().lower() == want and
              st["af_user"] is True)
    seen = set()
    stall = 0
    row = 0
    while not picked and row < 8:
        steps = ([{"do": "calibrate"}] if row == len(seen) else [])
        if ug.get("neutral"):
            steps += [{"do": "move_to", "x": ug["neutral"]["cx"],
                       "y": ug["neutral"]["cy"]},
                      {"do": "click"}, {"do": "wait", "ms": 250}]
        steps += [{"do": "mark"},
                  {"do": "move_to", "x": ux, "y": uy},
                  {"do": "click"}, {"do": "wait", "ms": 500},
                  {"do": "expect_region", "x": max(0, ux - 340),
                   "y": bottom, "w": 480, "h": 430, "min": 0.006,
                   "timeout_ms": 2500}]
        if not drive(steps).get("ok"):
            verdict["popup_closed"] = True
            return None
        before = read_user()
        gentle_click(ux, uy, ug["left"] + ROW_X_IN,
                     bottom + ROW_FIRST_DY + row * ROW_STEP)
        st = wait_read_change(read_user, before)
        val = (st["user"] or "").strip()
        if val and val.lower() not in seen:
            seen.add(val.lower())
            verdict["seen"].append(val)
            stall = 0
        else:
            stall += 1
            if stall >= 2:
                break
        picked = val.lower() == want
        if picked:
            verdict["picked_row"] = row
        row += 1
    if not picked:
        verdict["last_user_read"] = st
        if not seen:
            verdict["no_saved_login"] = True
        return None
    sg = ev(ws, SUBMIT_GEO_JS)
    if sg:
        drive([{"do": "move_to", "x": sg["cx"], "y": sg["cy"]},
               {"do": "wait", "ms": 250}, {"do": "click"}])
    elif not click_text(ws, NEXT_TEXT):
        return None
    # Phase 3a: wait for the password screen (full form or
    # pass-only) by polling, capped at 12 s (was a 4 s sleep plus
    # ten 2 s steps).
    end = time.time() + 12.0
    while time.time() < end:
        geo = find_form(ws)
        if geo:
            verdict["flow"] = "two-step"
            return geo
        pg = ev(ws, FIND_PASS_ONLY_JS % json.dumps(want))
        if pg:
            verdict["flow"] = "two-step"
            return ("pass_only", pg)
        time.sleep(0.4)
    return None


SUBMIT_GEO_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 10 && r.height > 8 && s.display !== 'none' &&
           s.visibility !== 'hidden'; };
  const p = deepOne('[data-five-pass]');
  const form = p ? p.form : null;
  const scope = form || document;
  let el = deepAll(
    'button[type=submit],input[type=submit]', scope).filter(vis)[0];
  if (!el) {
    const cands = deepAll(
      'button,input[type=submit],a,[role=button],flt-semantics')
      .filter(e => vis(e) &&
        %s.includes((e.textContent || e.value || '')
          .trim().toUpperCase()));
    // The widest match wins: Flutter apps (GEICO) render the
    // real button as a wide bar, while headings and labels with
    // the same words are narrow spans.
    cands.sort((a, b) =>
      b.getBoundingClientRect().width -
      a.getBoundingClientRect().width);
    el = cands[0];
  }
  if (!el) return null;
  const r = el.getBoundingClientRect();
  const dpr = window.devicePixelRatio || 1;
  const top = window.outerHeight - window.innerHeight;
  return {cx: Math.round((window.screenX + r.left + r.width / 2) *
                          dpr),
          cy: Math.round((window.screenY + top + r.top +
                          r.height / 2) * dpr),
          text: (el.textContent || el.value || '').trim()}; })()""") \
    % json.dumps(SUBMIT_TEXT + ["GO"])


def find_form(ws):
    return ev(ws, FIND_FORM_JS)


def wait_form(ws, timeout_s=12):
    """Poll for the form. Some sites (Frontier's Gigya screens,
    for one) render the login boxes seconds after the page
    itself loads, so a single early look misses them. Phase 3a:
    short polls instead of 2 s steps, and the cap is 12 s (was
    26 s of fixed-step polling)."""
    end = time.time() + timeout_s
    tried_open = False
    while time.time() < end:
        geo = find_form(ws)
        if geo:
            return geo
        if not tried_open and time.time() > end - timeout_s + 1.5:
            tried_open = True
            if open_form_via_signin(ws):
                continue
        time.sleep(0.4)
    return find_form(ws)


def open_form_via_signin(ws):
    clicked = ev(ws, _deep("""(() => {
      __DEEP__
      const els = deepAll(
        'a,button,[role=button],span,div,li');
      for (const txt of %s) {
        const cands = els.filter(e =>
          (e.textContent || '').trim().toUpperCase() === txt);
        if (cands.length) {
          cands.sort((a, b) =>
            a.querySelectorAll('*').length -
            b.querySelectorAll('*').length);
          cands[0].click(); return txt; }
      }
      return null; })()""") % json.dumps(SIGNIN_TEXT))
    if clicked:
        # Phase 3a: wait for the form (or the two-step username
        # screen) to actually appear, capped at the old 3.5 s.
        end = time.time() + 3.5
        while time.time() < end:
            if find_form(ws) or ev(ws, FIND_USER_ONLY_JS):
                break
            time.sleep(0.4)
    return clicked


def page_hints(ws):
    return ev(ws, _deep("""(() => {
      __DEEP__
      const t = (document.body?.innerText || '').toLowerCase();
      return {code_flow: /verification code|one[- ]time code|text me a code|we sent a code/.test(t),
              two_step: !!deepOne('input[type=email],input[type=text]') &&
                        !deepAll('input[type=password]').length,
              title: document.title,
              url: location.href}; })()"""))


# ------------------------------------------------ Phase 3a waits
# Fixed sleeps became condition waits. Every helper polls a page
# signal and stops the moment it is true; the old sleep survives
# only as the hard cap. Nothing here is site-specific: the same
# waits serve every site the driver touches, in the book or not.

LANDED_JS = _deep("""(() => {
  __DEEP__
  const vis = el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0; };
  const pwGone = !deepAll(
    'input[type=password]').some(vis);
  const signOut = [...document.querySelectorAll(
    'a,button,[role=button]')].some(e =>
    /sign out|log out|logout/i.test(e.textContent || ''));
  return {pw_gone: pwGone, sign_out: signOut,
          url: location.href}; })()""")


def wait_landed(ws, url_before, timeout_s):
    """After a submit click: wait until the page shows it landed
    (password box gone AND a sign-out control present), capped
    at timeout_s (the old fixed settle). A URL change with the
    password gone means the submit landed but the page is still
    settling (the account menu renders after the dashboard), so
    polling continues to the cap rather than reading the
    confirmation too early."""
    end = time.time() + timeout_s
    last = {}
    while True:
        try:
            last = ev(ws, LANDED_JS) or {}
        except Exception:
            last = {}
        if last.get("pw_gone") and last.get("sign_out"):
            return last
        if time.time() >= end:
            return last
        time.sleep(0.35)


CONFIRM_JS = _deep("""(() => {
  __DEEP__
  const markers = %s;
  const vis = el => {
    const r = el.getBoundingClientRect();
    return r.width > 0 && r.height > 0; };
  const pwGone = !deepAll(
    'input[type=password]').some(vis);
  const signOut = [...document.querySelectorAll(
    'a,button,[role=button]')].some(e =>
    /sign out|log out|logout/i.test(e.textContent || ''));
  const text = document.body ? document.body.innerText : '';
  const marker = markers.some(m => text.includes(m));
  return {pw_gone: pwGone, sign_out: signOut, marker: marker,
          url: location.href, title: document.title}; })()""")


def confirm_landed(ws, timeout_s, expect_url="", expect_markers=""):
    """One bounded confirmation operation (Sol review, 2026-11-09).
    The old flow waited for one landed sample, threw it away, then
    re-read the page twice more; a transient miss in the re-read
    discarded a real sign-in (the OVG/Xfinity unconfirmed runs).
    Now the predicate must hold on three consecutive samples from
    the same document/route, and the accepted snapshot IS the
    evidence: the verdict and the landed title/URL come from it,
    never from a separate re-read. A failed or empty read counts
    as unknown and resets the streak; it never confirms and never
    resubmits. The predicate is the password box gone AND positive
    authenticated evidence: a sign-out control, or, when the
    site's card supplies an expected URL, landing on that URL
    (the same two signals the signed-in probe trusts: expected
    URL plus no password box). Xfinity hides sign-out behind its
    avatar menu and its account page carries none of the card's
    marker texts (proven 2026-11-09: the probe's marker signal
    reads false there), so markers inform the probe but do not
    gate this confirmation."""
    markers = [m.strip() for m in (expect_markers or "").split(",")
               if m.strip()]
    js = CONFIRM_JS % json.dumps(markers)
    end = time.time() + timeout_s
    last = {}
    streak = 0
    streak_url = None
    while True:
        try:
            snap = ev(ws, js)
        except Exception:
            snap = None
        if isinstance(snap, dict) and snap:
            last = snap
            ok = bool(snap.get("pw_gone")) and (
                bool(snap.get("sign_out")) or
                (bool(expect_url)
                 and expect_url in (snap.get("url") or "")))
            if ok and snap.get("url") == streak_url:
                streak += 1
            elif ok:
                streak = 1
                streak_url = snap.get("url")
            else:
                streak = 0
                streak_url = None
            if streak >= 3:
                return True, last
        else:
            streak = 0
            streak_url = None
        if time.time() >= end:
            return False, last
        time.sleep(0.35)


def _state_key(st):
    if not isinstance(st, dict):
        return str(st)
    return tuple(sorted((k, str(v)) for k, v in st.items()))


def wait_read_change(read_fn, before, timeout_s=1.5):
    """After a row click: wait until the field read-back differs
    from `before` (a fill landed), capped at timeout_s. The
    read-back after every click stays; only the fixed pause
    between rows is gone."""
    end = time.time() + timeout_s
    last = before
    while True:
        try:
            last = read_fn()
        except Exception:
            pass
        if _state_key(last) != _state_key(before):
            return last
        if time.time() >= end:
            return last
        time.sleep(0.15)


def wait_page_ready(ws, timeout_s=12.0):
    """Page settle after opening a tab (was a fixed 4.5 s sleep
    plus a 26 s form wait). Polls until one of the page's own
    states shows: the login form, a two-step username screen, a
    one-time-code flow, a signed-in page, or an error page.
    Returns (state, geo); geo is set only for "form"."""
    end = time.time() + timeout_s
    tried_open = False
    candidate = None
    while True:
        geo = find_form(ws)
        if geo:
            if candidate and all(abs(geo["user"][axis] -
                                     candidate["user"][axis]) <= 6
                                 for axis in ("cx", "cy")):
                return "form", geo
            candidate = geo
            if time.time() >= end:
                return "form", candidate
            # Confirm on a later poll, after the layout has had
            # time to settle, rather than trusting its first rect.
            time.sleep(0.4)
            continue
        hints = page_hints(ws) or {}
        if hints.get("code_flow"):
            return "code", None
        landed = ev(ws, LANDED_JS) or {}
        # The signed-in read is only trusted once the page has
        # finished loading: global headers can flash a sign-out
        # element mid-load on a signed-out page (Xfinity's login
        # page did exactly that), and a transient read must never
        # be the reason a login is skipped.
        if landed.get("pw_gone") and landed.get("sign_out") and \
                ev(ws, "document.readyState") == "complete":
            return "signed_in", None
        if hints.get("two_step"):
            return "two_step", None
        if re.search(r"404|not found", hints.get("title") or "",
                     re.I):
            return "error", None
        if not tried_open and time.time() > end - timeout_s + 1.5:
            tried_open = True
            if open_form_via_signin(ws):
                continue
        if time.time() >= end:
            if candidate:
                return "form", candidate
            return "timeout", None
        time.sleep(0.4)



# Google SSO (2026-11-09): use Google's existing session only. These
# reads and guarded clicks never put credentials into a page.
GOOGLE_VERIFY = re.compile(
    r"verify it'?s you|2-step verification|enter the code|check your phone|enter your password",
    re.I)


def pick_account_row(rows, want):
    want = (want or "").strip().lower()
    if not want:
        return None
    return next((i for i, row in enumerate(rows)
                 if want in row.get("text", "").lower()), None)


def classify_google_page(state):
    if state.get("has_password"):
        return "password_stop"
    if GOOGLE_VERIFY.search(state.get("text", "")):
        return "verification_stop"
    if state.get("rows"):
        return "chooser"
    if state.get("has_continue"):
        return "consent"
    return "unknown"


GOOGLE_STATE_JS = r"""(() => {
  const vis = e => { const r = e.getBoundingClientRect();
    const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden'
      && s.display !== 'none'; };
  const email = /[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}/i;
  const identified = [...document.querySelectorAll('[data-identifier]')]
    .filter(vis);
  const fallback = [...document.querySelectorAll('li,div')].filter(e =>
    vis(e) && email.test(e.innerText || '') &&
    ![...e.children].some(c => email.test(c.innerText || '')));
  const rows = identified.length ? identified : fallback;
  const buttons = [...document.querySelectorAll('button,[role=button]')];
  const cont = buttons.find(e => vis(e) &&
    (e.innerText || '').trim() === 'Continue');
  return {has_password: !!document.querySelector('input[type=password]'),
    text: (document.body?.innerText || '').slice(0,800),
    rows: rows.map(e => ({text: e.innerText || '',
      email: ((e.innerText || '').match(email) || [''])[0]})),
    has_continue: !!cont}; })()"""


SSO_LANDED_JS = r"""(() => {
  const vis = e => { const r = e.getBoundingClientRect();
    const s = getComputedStyle(e);
    return r.width > 0 && r.height > 0 &&
      s.visibility !== 'hidden' && s.display !== 'none'; };
  const labels = e => [e.innerText || '',
    e.getAttribute('aria-label') || '', e.getAttribute('title') || ''];
  const pattern = /sign in with google|continue with google|log in with google|sign up with google/i;
  const matches = (e, text) => pattern.test(text) ||
    (text.trim().toLowerCase() === 'google' &&
      (e.tagName === 'BUTTON' || e.getAttribute('role') === 'button'));
  const googleControl = [...document.querySelectorAll(
    'button,a,[role=button],div[role=button]')].some(e => vis(e) &&
    labels(e).some(text => matches(e, text))) ||
    [...document.querySelectorAll(
      'iframe[src*="accounts.google.com"]')].some(vis);
  const emailField = [...document.querySelectorAll('input')].some(e =>
    vis(e) && (e.type === 'email' || /email|username/i.test([
      e.autocomplete || '', e.name || '', e.getAttribute('aria-label') || '',
      e.getAttribute('label') || '',
      ...[...(e.labels || [])].map(label => label.innerText || '')
    ].join(' '))));
  return {url: location.href, google_control: googleControl,
          email_field: emailField}; })()"""


def sso_landed_ok(snap, expect_url, start_url):
    """Require a changed site URL and no visible SSO login UI."""
    return bool((not expect_url or expect_url in snap['url']) and
                snap['url'] != start_url and not snap['google_control'] and
                not snap['email_field'])


def try_google_sso(ws, tab, args, verdict):
    want = (args.account or "").strip().lower()
    connections = {}

    def connect(target):
        tid = target['id']
        if tid not in connections:
            conn = cdp.connect(target['webSocketDebuggerUrl'])
            connections[tid] = conn
            cdp.call(conn, 'Runtime.enable')
        return connections[tid]

    def stopped(state):
        kind = classify_google_page(state)
        if kind == 'password_stop':
            verdict['error'] = 'google demands a fresh password; nothing was typed'
        elif kind == 'verification_stop':
            match = GOOGLE_VERIFY.search(state.get('text', ''))
            verdict['error'] = 'google verification step required: ' + match.group(0)
        return kind in ('password_stop', 'verification_stop')

    try:
        start_url = ev(ws, 'location.href')
        before = {t['id'] for t in cdp.http('/json/list')}
        find_control_js = r"""(() => {
          const vis = e => { const r = e.getBoundingClientRect();
            const s = getComputedStyle(e);
            return r.width > 0 && r.height > 0 &&
              s.visibility !== 'hidden' && s.display !== 'none'; };
          const labels = e => [e.innerText || '',
            e.getAttribute('aria-label') || '', e.getAttribute('title') || ''];
          const pattern = /sign in with google|continue with google|log in with google|sign up with google/i;
          const matches = (e, text) => pattern.test(text) ||
            (text.trim().toLowerCase() === 'google' &&
              (e.tagName === 'BUTTON' || e.getAttribute('role') === 'button'));
          const el = [...document.querySelectorAll(
            'button,a,[role=button],div[role=button]')].find(e => vis(e) &&
            labels(e).some(text => matches(e, text)));
          const frame = [...document.querySelectorAll(
            'iframe[src*="accounts.google.com"]')].find(vis);
          const e = el || frame;
          if (!e) return null;
          window.__houseGoogleControl = e;
          e.scrollIntoView({block:'center'});
          const r = e.getBoundingClientRect(), d = devicePixelRatio || 1;
          return {kind: el ? 'dom' : 'iframe', text: el ? labels(el).find(text => matches(el, text)) : e.innerText || '',
            cx: Math.round((screenX + r.left + r.width/2)*d),
            cy: Math.round((screenY + outerHeight-innerHeight + r.top+r.height/2)*d)};
        })()"""
        deadline = time.monotonic() + 10
        while True:
            control = ev(ws, find_control_js)
            if control or time.monotonic() >= deadline:
                break
            time.sleep(.4)
        if not control:
            verdict['error'] = 'no google sign-in control found on the page'
            return
        if control['kind'] == 'dom':
            ev(ws, 'window.__houseGoogleControl.click()')
        else:
            drive([{'do': 'move_to', 'x': control['cx'], 'y': control['cy']},
                   {'do': 'click'}])
        deadline = time.monotonic() + 12
        target = None
        site_ws = ws
        while time.monotonic() < deadline:
            targets = cdp.http('/json/list')
            target = next((t for t in targets
                           if 'accounts.google.com' in t.get('url', '') and
                           (t['id'] not in before or t['id'] == tab['id'])), None)
            try:
                site_url = ev(site_ws, 'location.href') or ''
            except Exception:
                old = connections.pop(tab['id'], None)
                if old:
                    old.close()
                site_ws = connect(cdp.find_target(tab['id']))
                site_url = ev(site_ws, 'location.href') or ''
            landed = ev(site_ws, SSO_LANDED_JS)
            if sso_landed_ok(landed, args.expect_url, start_url):
                ok, snap = confirm_landed(site_ws, 6, args.expect_url,
                                          args.expect_markers)
                if ok:
                    verdict.update(found=True, via='google-sso',
                                   instant_return=True, chooser_picked=None,
                                   login_confirmed=True,
                                   landed_url=snap.get('url'),
                                   landed_title=snap.get('title'), ready=True)
                    return
            if not target:
                try:
                    if 'accounts.google.com' in site_url:
                        target = cdp.find_target(tab['id'])
                except Exception:
                    pass
            if target:
                break
            time.sleep(.4)
        if not target:
            verdict['error'] = 'google page in an unrecognized state; stopped'
            return
        google_ws = connect(target)
        state = ev(google_ws, GOOGLE_STATE_JS) or {}
        if stopped(state):
            return
        if classify_google_page(state) == 'unknown':
            time.sleep(1.5)
            state = ev(google_ws, GOOGLE_STATE_JS) or {}
            if stopped(state):
                return
        kind = classify_google_page(state)
        if kind == 'unknown':
            verdict['error'] = 'google page in an unrecognized state; stopped'
            return
        if kind == 'chooser':
            idx = pick_account_row(state['rows'], want)
            if idx is None:
                verdict['chooser_seen'] = [r.get('email', '') for r in state['rows']]
                verdict['error'] = 'wanted account not offered in google chooser'
                return
            # Re-read the guards in the click's own evaluation so navigation
            # cannot turn a stale chooser snapshot into a password action.
            clicked = ev(google_ws, r"""((want) => {
              const state = %s;
              if (state.has_password || /verify it'?s you|2-step verification|enter the code|check your phone|enter your password/i.test(state.text)) return false;
              const vis = e => e.getBoundingClientRect().width > 0 &&
                e.getBoundingClientRect().height > 0;
              const rows = [...document.querySelectorAll('[data-identifier],li,div')];
              const matches = rows.filter(e => vis(e) &&
                (e.innerText || '').toLowerCase().includes(want));
              matches.sort((a,b) => a.querySelectorAll('*').length-b.querySelectorAll('*').length);
              if (!matches.length) return false;
              matches[0].click(); return true;
            })(%s)""" % (GOOGLE_STATE_JS, json.dumps(want)))
            if not clicked:
                state = ev(google_ws, GOOGLE_STATE_JS) or {}
                if not stopped(state):
                    verdict['error'] = 'wanted account not offered in google chooser'
                return
            verdict['chooser_picked'] = state['rows'][idx].get('email') or want
        else:
            verdict.update(chooser_picked=None, consent_only=True)
        verdict['consent_clicked'] = False
        start = time.monotonic()
        while time.monotonic() - start < 15:
            targets = cdp.http('/json/list')
            google = [t for t in targets if
                      'accounts.google.com' in t.get('url', '') and
                      (t['id'] not in before or t['id'] == tab['id'])]
            if not google:
                break
            for current in google:
                conn = connect(current)
                try:
                    state = ev(conn, GOOGLE_STATE_JS) or {}
                except Exception:
                    connections.pop(current['id']).close()
                    continue
                if stopped(state):
                    return
                if (time.monotonic() - start < 8 and
                        not verdict['consent_clicked'] and
                        classify_google_page(state) == 'consent'):
                    verdict['consent_clicked'] = bool(ev(conn, r"""(() => {
                      const s = %s;
                      if (s.has_password || /verify it'?s you|2-step verification|enter the code|check your phone|enter your password/i.test(s.text)) return false;
                      const e = [...document.querySelectorAll('button,[role=button]')]
                        .find(e => e.getBoundingClientRect().width > 0 &&
                          e.getBoundingClientRect().height > 0 &&
                          (e.innerText || '').trim() === 'Continue');
                      if (!e) return false;
                      e.click(); return true;
                    })()""" % GOOGLE_STATE_JS))
            time.sleep(.4)
        # Reconnect even for a same-tab redirect: the Google session may
        # still refer to the document before the site navigation.
        old = connections.pop(tab['id'], None)
        if old:
            old.close()
        site_ws = connect(cdp.find_target(tab['id']))
        ok, snap = confirm_landed(site_ws, 10, args.expect_url, args.expect_markers)
        if ok:
            landed = ev(site_ws, SSO_LANDED_JS)
            if landed['google_control'] or landed['email_field']:
                ok = False
        verdict.update(found=True, via='google-sso', login_confirmed=ok,
                       landed_url=snap.get('url'), landed_title=snap.get('title'),
                       ready=ok)
        if not ok:
            verdict['error'] = 'google sign-in did not confirm on the site'
    except Exception as exc:
        verdict['error'] = 'google sign-in stopped: ' + str(exc)[:200]
    finally:
        for conn in connections.values():
            conn.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--url", required=True)
    ap.add_argument("--account")
    ap.add_argument("--google-sso", action="store_true")
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--map-only", action="store_true")
    ap.add_argument("--probe-only", action="store_true")
    ap.add_argument("--keep-tab", action="store_true")
    ap.add_argument("--expect-url", default="")
    ap.add_argument("--expect-markers", default="")
    ap.add_argument("--max-rows", type=int, default=8)
    args = ap.parse_args()
    want = (args.account or "").strip().lower()
    t0 = time.time()
    verdict = {"url": args.url, "account_wanted": args.account,
               "found": False, "ready": False, "submitted": False,
               "seen": [], "lengths": {}}
    if (args.google_sso or (not args.map_only and not args.probe_only)) and not want:
        verdict["error"] = "--account is required unless --map-only"
        print(json.dumps(verdict))
        return 1

    tab = fresh_tab(args.url, keep=args.keep_tab)
    ws = cdp.connect(tab["webSocketDebuggerUrl"])
    cdp.call(ws, "Runtime.enable")

    if args.probe_only:
        # Phase 2 signed-in probe: read the page, derive the state,
        # never click anything. house supplies the card's test
        # (URL fragment + marker texts); two independent signals
        # are required before "signed_in" is reported.
        # Phase 3a: poll the probe read until it is decisive (a
        # password box, a found marker, or an expired note) instead
        # of a fixed 3 s sleep; 6 s cap.
        markers = [m.strip() for m in args.expect_markers.split(",")
                   if m.strip()]
        info = {}
        probe_end = time.time() + 6.0
        while True:
            info = ev(ws, PROBE_JS % json.dumps(markers)) or {}
            # Decisive = the state derivation below can already
            # answer: a password box (signed out), an expired
            # note (timed out), or the signed-in pair (expected
            # URL + no password box) once the page has loaded.
            url_hit = bool(args.expect_url) and \
                args.expect_url in (info.get("url") or "")
            if info.get("has_pw") or info.get("expired") or \
                    (url_hit and not info.get("has_pw") and
                     info.get("ready") == "complete"):
                break
            if time.time() >= probe_end:
                break
            time.sleep(0.4)
        url_ok = bool(args.expect_url) and \
            args.expect_url in (info.get("url") or "")
        found = info.get("markers_found") or []
        no_pw = not info.get("has_pw")
        signals = {"url": bool(url_ok), "marker": bool(found),
                   "no_password": bool(no_pw)}
        if url_ok and no_pw and sum(signals.values()) >= 2:
            state = "signed_in"
        elif info.get("expired"):
            state = "timed_out"
        elif info.get("has_pw"):
            state = "signed_out"
        else:
            state = "unknown"
        print(json.dumps({"probe": True, "state": state,
                          "signals": signals, "markers_found": found,
                          "url": info.get("url"),
                          "title": info.get("title"),
                          "elapsed_s": round(time.time() - t0, 1)}))
        ws.close()
        return 0

    if args.google_sso:
        try:
            try_google_sso(ws, tab, args, verdict)
        finally:
            ws.close()
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        return 0 if verdict["ready"] else 1

    # Phase 3a: the page settle is a condition wait now (form,
    # two-step screen, code flow, signed-in page, or error page),
    # not the old 4.5 s sleep + 26 s form wait.
    page_state, geo = wait_page_ready(ws)
    verdict["page_wait"] = page_state
    if page_state == "signed_in" and not args.map_only:
        verdict["error"] = ("stop case: the page already looks "
                            "signed in (sign-out control present, "
                            "no login form); no login attempted")
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        ws.close()
        return 1
    if not geo and want and not args.map_only and \
            page_state in ("two_step", "timeout"):
        # A landing-page LOGIN click can navigate cross-origin
        # (AmWater: login.amwater.com -> auth.amwater.com), which
        # strands the CDP session on the old page: every read
        # returns null forever. Reconnect before the two-step
        # walk so its reads hit the live page.
        try:
            ws.close()
        except Exception:
            pass
        ws = cdp.connect(tab["webSocketDebuggerUrl"])
        cdp.call(ws, "Runtime.enable")
        res = try_two_step(ws, want, verdict)
        if isinstance(res, tuple):
            pg = res[1]
            pcx, pcy = pg["cx"], pg["cy"]

            def pass_open():
                steps = [{"do": "mark"},
                         {"do": "move_to", "x": pcx, "y": pcy},
                         {"do": "click"}, {"do": "wait", "ms": 500},
                         {"do": "expect_region",
                          "x": max(0, pg["left"] - 10),
                          "y": pg["bottom"], "w": 520, "h": 430,
                          "min": 0.006}]
                return bool(drive(steps).get("ok"))

            # The password screen opens its popup empty (James's
            # walkthrough, 2026-11-09): the same row picked on the
            # username screen has to be clicked here too. Try that
            # row first, then walk the rest.
            picked_row = verdict.get("picked_row")
            order = ([picked_row] if picked_row is not None
                     else []) + [r for r in range(4)
                                 if r != picked_row]
            pst = ev(ws, READ_PASS_JS)
            if pst["pwlen"] and pst["af_pass"] is True:
                # Some sites land with the password already filled
                # by Chrome (Xfinity, per James 2026-11-09): no row
                # pick needed, just the submit.
                verdict["pass_prefill"] = True
            else:
                pst = {"pwlen": None, "af_pass": None}
                for r in order:
                    if not pass_open():
                        break
                    before = ev(ws, READ_PASS_JS)
                    gentle_click(pcx, pcy, pg["left"] + ROW_X_IN,
                                 pg["bottom"] + ROW_FIRST_DY +
                                 r * ROW_STEP)
                    pst = wait_read_change(
                        lambda: ev(ws, READ_PASS_JS), before)
                    if pst["pwlen"]:
                        verdict["pass_row"] = r
                        break
            verdict["found"] = True
            verdict["pwlen"] = pst["pwlen"]
            verdict["ready"] = bool(
                pg["shows_account"] and pst["af_pass"] is True and
                pst["pwlen"])
            verdict["guard"] = ("account shown on the password "
                                "screen + autofill flag (two-step)")
            if verdict["ready"]:
                # James's tip (2026-11-09, from his walkthrough):
                # hardware-click the password box once more after
                # the fill, before Verify.
                drive([{"do": "move_to", "x": pcx, "y": pcy},
                       {"do": "click"}, {"do": "wait", "ms": 300}])
                pst = ev(ws, READ_PASS_JS)
                verdict["pwlen"] = pst["pwlen"]
                verdict["ready"] = bool(
                    pg["shows_account"] and pst["af_pass"] is True
                    and pst["pwlen"])
            if args.submit and verdict["ready"]:
                url_before = ev(ws, "location.href")
                sg = ev(ws, SUBMIT_GEO_JS)
                if sg:
                    drive([{"do": "move_to", "x": sg["cx"],
                            "y": sg["cy"]},
                           {"do": "wait", "ms": 250},
                           {"do": "click"}])
                    verdict["submitted"] = True
                    verdict["submit_via"] = "hardware:" + sg["text"]
                else:
                    verdict["submitted"] = bool(
                        click_text(ws, SUBMIT_TEXT))
                # One atomic confirmation, same as finish().
                ok_c, snap = confirm_landed(ws, 6.5, args.expect_url,
                                            args.expect_markers)
                verdict["login_confirmed"] = ok_c
                verdict["landed_title"] = snap.get("title")
                verdict["landed_url"] = snap.get("url")
                if not verdict["login_confirmed"]:
                    # Okta's Verify ignored the first press once
                    # (the password sat filled, nothing moved);
                    # one more settled press landed it. Retry once
                    # only when the password is still in the box.
                    pst = ev(ws, READ_PASS_JS)
                    if pst["pwlen"]:
                        sg = ev(ws, SUBMIT_GEO_JS)
                        if sg:
                            drive([{"do": "move_to",
                                    "x": sg["cx"], "y": sg["cy"]},
                                   {"do": "wait", "ms": 250},
                                   {"do": "click"}])
                            verdict["submit_retried"] = True
                            ok_c, snap = confirm_landed(
                                ws, 6.5, args.expect_url,
                                args.expect_markers)
                            verdict["login_confirmed"] = ok_c
                            verdict["landed_title"] = snap.get(
                                "title")
                            verdict["landed_url"] = snap.get("url")
            verdict["elapsed_s"] = round(time.time() - t0, 1)
            print(json.dumps(verdict))
            ws.close()
            return 0 if verdict["ready"] else 1
        geo = res
    if not geo:
        hints = page_hints(ws)
        verdict.update(hints)
        if hints["code_flow"]:
            verdict["error"] = ("stop case: page looks like a "
                                "one-time-code sign-in, no password "
                                "field offered")
        elif verdict.get("popup_closed"):
            verdict["error"] = ("stop case: Chrome's saved-login "
                                "popup did not open on the username "
                                "screen; no row was clicked")
        elif verdict.get("no_saved_login"):
            verdict["error"] = ("stop case: Chrome offered no saved "
                                "login on this site's username "
                                "screen (nothing to pick)")
        elif hints["two_step"]:
            verdict["error"] = ("stop case: two-step flow stalled "
                                "(username screen did not advance)")
        elif page_state == "error":
            verdict["error"] = ("stop case: the sign-in address "
                                "landed on an error page; no login "
                                "form offered")
        else:
            verdict["error"] = "no login form found on the page"
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        ws.close()
        return 1

    ux, uy = geo["user"]["cx"], geo["user"]["cy"]
    px, py = geo["pass"]["cx"], geo["pass"]["cy"]
    verdict["field_at"] = [ux, uy]
    if not (0 < ux < 1920 and 0 < uy < 1080 and 0 < px < 1920 and
            0 < py < 1080):
        verdict["error"] = "field geometry off-screen; refusing"
        print(json.dumps(verdict))
        ws.close()
        return 1

    def read_state():
        return ev(ws, READ_STATE_JS)

    def note(st):
        if not st["user"]:
            return
        key = st["user"].strip().lower()
        if key not in verdict["lengths"]:
            verdict["lengths"][key] = st["pwlen"]
            verdict["seen"].append(st["user"].strip())
        elif verdict["lengths"][key] == 0 and st["pwlen"]:
            # An earlier empty fill (length 0) is not a password;
            # a later real fill for the same account replaces it
            # instead of tripping the mixed-pair guard.
            verdict["lengths"][key] = st["pwlen"]
        elif verdict["lengths"][key] != st["pwlen"]:
            raise RuntimeError(
                "mixed pair risk: %s filled with length %s, earlier "
                "this visit %s" % (st["user"], st["pwlen"],
                                   verdict["lengths"][key]))

    def is_ready(st):
        return (st["user"] and
                st["user"].strip().lower() == want and
                st["af_user"] is True and st["af_pass"] is True and
                verdict["lengths"].get(want) == st["pwlen"])

    def filled(st):
        """The wanted account and a password are sitting in the
        boxes, whatever the autofill flags say. Once this is
        true, NEVER click another row: extra picks can replace
        or clear a good fill (James, 2026-11-09, watching the
        walk re-try rows over already-filled fields)."""
        return bool(st["user"] and
                    st["user"].strip().lower() == want and
                    st["pwlen"] and
                    verdict["lengths"].get(want, st["pwlen"]) ==
                    st["pwlen"])

    def accept_fill(st, via):
        """Filled means stop: give the flags one settle + re-read,
        then accept a consistent fill and go straight to the
        submit step instead of clicking more rows."""
        if is_ready(st):
            return finish(st, via)
        # Phase 3a: poll for the autofill flags to settle instead
        # of a fixed 1.2 s sleep; same 1.2 s cap.
        st2 = st
        settle_end = time.time() + 1.2
        while time.time() < settle_end:
            time.sleep(0.2)
            st2 = read_state()
            if is_ready(st2) or filled(st2):
                break
        note(st2)
        if is_ready(st2):
            return finish(st2, via)
        if filled(st2):
            return finish(st2, via, force_ready=True)
        return None

    def popup_rect():
        return {"x": max(0, ux - 340), "y": geo["user"]["bottom"],
                "w": 480, "h": 430, "min": 0.006}

    def open_popup(first=False):
        """Open the saved-login popup and PROVE it opened (frame
        diff under the field) before any row click happens. A row
        click with the popup closed lands on page content (the
        AmWater /forgotLogin lesson), so a failed proof means no
        row is ever clicked."""
        steps = ([{"do": "calibrate"}] if first else [])
        steps += [{"do": "move_to", "x": px, "y": py},
                  {"do": "click"}, {"do": "wait", "ms": 350},
                  {"do": "mark"},
                  {"do": "move_to", "x": ux, "y": uy},
                  {"do": "click"}, {"do": "wait", "ms": 500},
                  dict({"do": "expect_region", "timeout_ms": 2500},
                       **popup_rect())]
        return bool(drive(steps).get("ok"))

    def gentle_click_row(row_idx):
        gentle_click(ux, uy, geo["user"]["left"] + ROW_X_IN,
                     geo["user"]["bottom"] + ROW_FIRST_DY +
                     row_idx * ROW_STEP)

    def finish(st, via, force_ready=False):
        verdict.update({"found": True, "via": via,
                        "account_filled": st["user"],
                        "pwlen": st["pwlen"],
                        "ready": is_ready(st) or force_ready})
        if args.submit and verdict["ready"]:
            sg = ev(ws, SUBMIT_GEO_JS)
            if sg and not (60 < sg["cy"] < 1000):
                # The button sits off-screen (Winchester sewage:
                # the Login button is below the fold, James
                # 2026-11-09). Scroll it into view and re-measure
                # before pressing; an off-screen press lands
                # nowhere.
                ev(ws, _deep("""(() => {
                  __DEEP__
                  const texts = %s;
                  const els = deepAll(
                    'button,input[type=submit],a,[role=button]');
                  const c = els.filter(e =>
                    texts.includes((e.textContent || e.value || '')
                      .trim().toUpperCase()) ||
                    e.type === 'submit');
                  c.sort((a, b) =>
                    b.getBoundingClientRect().width -
                    a.getBoundingClientRect().width);
                  if (c.length) c[0].scrollIntoView(
                    {block: 'center'});
                  return c.length; })()""") %
                   json.dumps(SUBMIT_TEXT))
                # Phase 3a: poll until the button re-measures
                # on-screen, capped at the old 0.8 s sleep.
                sg2 = None
                scroll_end = time.time() + 0.8
                while time.time() < scroll_end:
                    sg2 = ev(ws, SUBMIT_GEO_JS)
                    if sg2 and 60 < sg2["cy"] < 1000:
                        break
                    time.sleep(0.15)
                if sg2:
                    sg = sg2
                    verdict["submit_scrolled"] = True
            url_before = ev(ws, "location.href")
            if sg:
                # A real hardware click on the button, the way a
                # person presses it (James's OVG note: the GO
                # button has to be pressed; a page-level click did
                # not log him in). The short settle before the
                # click matters on Okta's Verify (2026-11-09).
                drive([{"do": "move_to", "x": sg["cx"],
                        "y": sg["cy"]}, {"do": "wait", "ms": 250},
                       {"do": "click"}])
                verdict["submitted"] = True
                verdict["submit_via"] = "hardware:" + sg["text"]
            else:
                r = ev(ws, _deep("""(() => {
                  __DEEP__
                  const p = deepOne('[data-five-pass]');
                  const form = p ? p.form : null;
                  if (form) { form.requestSubmit();
                              return 'form'; }
                  return null; })()"""))
                verdict["submitted"] = bool(r)
                verdict["submit_via"] = "form"
            # One atomic confirmation: the verdict and the
            # landed evidence come from the same stable snapshot
            # (confirm_landed), never from separate re-reads.
            ok_c, snap = confirm_landed(ws, 6.5, args.expect_url,
                                        args.expect_markers)
            verdict["login_confirmed"] = ok_c
            verdict["landed_title"] = snap.get("title")
            verdict["landed_url"] = snap.get("url")
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        ws.close()
        return 0 if (verdict["ready"] or args.map_only) else 1

    try:
        st = read_state()
        note(st)
        if not args.map_only and is_ready(st):
            return finish(st, "prefill")
        if not args.map_only and filled(st):
            r = accept_fill(st, "prefill")
            if r is not None:
                return r
        learned = len(verdict["seen"])
        stall = 0
        prev_state = st
        for row in range(learned, args.max_rows):
            if not args.map_only:
                st0 = read_state()
                note(st0)
                prev_state = st0
                if is_ready(st0):
                    return finish(st0, "popup-click")
                if filled(st0):
                    r = accept_fill(st0, "popup-click")
                    if r is not None:
                        return r
            if not (open_popup(first=(row == learned)) or
                    open_popup()):
                if args.map_only and verdict["seen"]:
                    # The map is already collected; a later
                    # re-open failing is not a map failure
                    # (Frontier regression, 2026-11-09).
                    break
                verdict["error"] = ("stop case: Chrome's saved-login "
                                    "popup did not open; no row "
                                    "was clicked")
                verdict["elapsed_s"] = round(time.time() - t0, 1)
                print(json.dumps(verdict))
                ws.close()
                return 1
            gentle_click_row(row)
            # Phase 3a: wait on the read-back changing (the fill
            # landing) instead of reading once after a fixed pause.
            st = wait_read_change(read_state, prev_state)
            prev_state = st
            before = len(verdict["seen"])
            note(st)
            if not args.map_only and is_ready(st):
                return finish(st, "popup-click")
            if not args.map_only and filled(st):
                r = accept_fill(st, "popup-click")
                if r is not None:
                    return r
            if len(verdict["seen"]) == before:
                stall += 1
                if stall >= 2:
                    break
            verdict["trials"] = row - learned + 1
    except RuntimeError as exc:
        verdict["error"] = str(exc)
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        ws.close()
        return 1

    # Password-anchored walk: some forms (Flutter GEICO, James
    # 2026-11-09) fill ONLY from the password box's own popup:
    # click each box independently and click the account row in
    # that box's popup. The user-box walk above filled usernames
    # with password length 0 the whole way, which is the
    # signature for needing this walk.
    if not args.map_only:
        try:
            def pass_popup_rect():
                return {"x": max(0, px - 340),
                        "y": geo["pass"]["bottom"],
                        "w": 480, "h": 430, "min": 0.006}

            def open_pass_popup():
                # Click the user box, then Escape: the user popup
                # rows hang down OVER the password box, so a click
                # aimed at the password box while that popup is
                # open hits a row instead (GEICO, 2026-11-09).
                # Escape closes the popup without filling; the
                # password click then gains focus cleanly and
                # opens its own popup.
                steps = [{"do": "move_to", "x": ux, "y": uy},
                         {"do": "click"}, {"do": "wait", "ms": 350},
                         {"do": "key", "keys": "esc"},
                         {"do": "wait", "ms": 250},
                         {"do": "mark"},
                         {"do": "move_to", "x": px, "y": py},
                         {"do": "click"}, {"do": "wait", "ms": 500},
                         dict({"do": "expect_region"},
                              **pass_popup_rect())]
                return bool(drive(steps).get("ok"))

            stall = 0
            for row in range(args.max_rows):
                if not (open_pass_popup() or open_pass_popup()):
                    break
                before_st = read_state()
                gentle_click(px, py,
                             geo["pass"]["left"] + ROW_X_IN,
                             geo["pass"]["bottom"] + ROW_FIRST_DY +
                             row * ROW_STEP)
                st = wait_read_change(read_state, before_st)
                before = len(verdict["seen"])
                note(st)
                verdict["pass_walk"] = True
                if st["user"] and \
                        st["user"].strip().lower() == want and \
                        st["pwlen"]:
                    # The mixed-pair guard in note() keys lengths
                    # by account; the user walk recorded 0 for
                    # this account from its own popup, so refresh
                    # the entry with the password-anchored fill.
                    verdict["lengths"][want] = st["pwlen"]
                    if is_ready(st):
                        return finish(st, "pass-popup-click")
                    # Autofill flags can lag on Flutter forms;
                    # a matching user + real password length from
                    # the account's own popup row is the fill.
                    if st["af_pass"] is not False:
                        return finish(st, "pass-popup-click",
                                      force_ready=True)
                if len(verdict["seen"]) == before:
                    stall += 1
                    if stall >= 3:
                        break
        except RuntimeError as exc:
            verdict["error"] = str(exc)
            verdict["elapsed_s"] = round(time.time() - t0, 1)
            print(json.dumps(verdict))
            ws.close()
            return 1

    if args.map_only:
        verdict["found"] = bool(verdict["seen"])
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        ws.close()
        return 0
    verdict["error"] = "account not offered by Chrome on this site"
    verdict["elapsed_s"] = round(time.time() - t0, 1)
    print(json.dumps(verdict))
    ws.close()
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # Phase 0 (2026-11-09): a dropped CDP/websocket connection
        # (or any other crash) still yields a verdict line, never a
        # bare traceback. The 21:39 PC run on 2026-11-09 died
        # silently exactly this way.
        print(json.dumps({"found": False, "ready": False,
                          "submitted": False,
                          "error": f"unhandled {type(exc).__name__}: "
                                   f"{exc}"[:300]}))
        sys.exit(1)
