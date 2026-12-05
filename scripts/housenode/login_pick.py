#!/usr/bin/env python3
"""login_pick.py - canned FSSA autofill pick: all clicks, CDP verify.

v4, 2026-11-09, built from a morning of live probes after James
corrected the method (clicks only, no arrow keys). The recipe that
works on this Chrome, proven 2 of 3 runs in the final probe battery
(fresh tab each time, read-back verified James's pair):

  1. Fresh portal tab, open the Log In dialog.
  2. Hardware-click the PASSWORD field, then the USERNAME field.
     The dialog auto-focuses the username field, and a click in an
     already-focused field opens nothing; the password click is a
     real focus change, so the username click GAINS focus and the
     full saved-login popup opens (all rows visible on screen).
  3. Approach the row GENTLY: many small relative moves (about
     30 px each, ~150 ms apart). One big teleport (the drive
     runner's move_to, or a single large move_rel) kills the popup
     before the click lands; small steps keep it alive. The row
     highlights and previews as the pointer crosses it.
  4. Click the row, then read the fields back through CDP (exact
     username, password LENGTH, :-webkit-autofill flags). Password
     values are never read.

Finding the right row: the list is in recency order and reshuffles
after every pick (the clicked account jumps to the top). The job
walks the list: it always clicks the first row whose account it
has not learned yet this run, reads back who that was, and repeats
(pre-fill counts as row 0 learned). Each trial teaches exactly one
new account, so the target turns up within a few trials. A wrong
click only fills the form with another complete saved pair; it is
never submitted, and the ready check (username + the password
length on file + both autofill flags) is what gates any submit.

HAZARD kept from v2: never clear the username field; clearing
leaves the other account's password in the box (a mixed pair). The
length guard makes a mixed pair unable to pass.

Also fixed in the drive runner the same day: a move_to step in a
fresh job used to fail with "pointer position unknown" unless the
job began with calibrate/slam, which silently killed v2's hover
jobs. drive.py now slams to the corner itself when position is
unknown.

Accounts on file (username -> password length). family-user is NOT
a portal account and is refused as a target on purpose.

Usage:
  login_pick.py --account user@example.com [--submit]
Prints one JSON verdict line. Submits only with --submit, and only
after an exact verified match.
"""
import argparse
import json
import subprocess
import atexit
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import cdp  # noqa: E402

PORTAL_URL = "https://fssabenefits.in.gov/bp/#/"
SIGNIN_TEXTS = ["SIGN IN TO MY ACCOUNT", "SIGN IN"]
ACCOUNTS = {"user@example.com": 16, "family@example.com": 18}
HNODE = str(Path.home() / ".local/bin/hnode")
FIELD = (960, 407)          # username field center, 1920x1080 frame
PW_FIELD = (960, 545)       # password field center
ROW_X = 850
ROW_YS = [478, 543, 608, 670, 733, 795]  # row centers when popup open
GAIN = (1.272, 1.316)       # measured pointer gain on this PC
MAX_TRIALS = 7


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


def fresh_tab(keep=False):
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

    # Phase 0 (2026-11-09): close only tabs this tool created on
    # earlier runs, never James's own tabs on the portal. Created
    # target ids are recorded per tool + host in a small state file.
    state_path = Path.home() / ".cache" / "login-tools-tabs.json"
    try:
        state = json.loads(state_path.read_text())
    except Exception:
        state = {}
    mine = state.setdefault("login_pick", {}).setdefault(
        "fssabenefits.in.gov", [])
    live = {t["id"] for t in cdp.http("/json/list")}
    for tid in list(mine):
        if tid in live:
            bcall("Target.closeTarget", {"targetId": tid})
        mine.remove(tid)
    tab = cdp.http("/json/new?" + PORTAL_URL, method="PUT")
    mine.append(tab["id"])
    try:
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(state))
    except Exception:
        pass
    bcall("Target.activateTarget", {"targetId": tab["id"]})
    if not keep:
        atexit.register(close_own_tab, tab["id"], "login_pick",
                        "fssabenefits.in.gov")
    bws.close()
    return tab


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--account", required=True)
    ap.add_argument("--submit", action="store_true")
    ap.add_argument("--keep-tab", action="store_true")
    args = ap.parse_args()
    want = args.account.strip().lower()
    t0 = time.time()
    verdict = {"account_wanted": args.account, "found": False,
               "ready": False, "submitted": False, "seen": []}
    if want not in ACCOUNTS:
        verdict["error"] = ("account not on file (no expected password "
                            "length); refusing to pick blind")
        print(json.dumps(verdict))
        return 1
    want_pwlen = ACCOUNTS[want]

    tab = fresh_tab(keep=args.keep_tab)
    time.sleep(5)
    ws = cdp.connect(tab["webSocketDebuggerUrl"])
    cdp.call(ws, "Runtime.enable")

    clicked = ev(ws, """(() => {
      const els = [...document.querySelectorAll('a,button,span,div,li')];
      for (const txt of %s) {
        const cands = els.filter(e => e.textContent.trim() === txt);
        if (cands.length) {
          cands.sort((a, b) =>
            a.querySelectorAll('*').length -
            b.querySelectorAll('*').length);
          cands[0].click(); return txt; }
      }
      return null; })()""" % json.dumps(SIGNIN_TEXTS))
    if not clicked:
        verdict["error"] = "sign-in control not found"
        print(json.dumps(verdict))
        return 1
    time.sleep(3.5)

    def read_state():
        return ev(ws, """(() => {
          const u = document.querySelector('input#username');
          const p = document.querySelector('input#password');
          const af = el => { try {
              return el.matches(':-webkit-autofill'); }
              catch (e) { return null; } };
          return {user: u ? u.value : null,
                  pwlen: p ? p.value.length : null,
                  af_user: u ? af(u) : null,
                  af_pass: p ? af(p) : null}; })()""")

    def note_seen(val):
        if val and (not verdict["seen"] or
                    verdict["seen"][-1].lower() != val.lower()):
            verdict["seen"].append(val)

    def is_ready(st):
        return (st["user"] and st["user"].lower() == want and
                st["pwlen"] == want_pwlen and
                st["af_user"] is True and st["af_pass"] is True)

    def finish(st, via):
        verdict.update({"found": True, "via": via,
                        "account_filled": st["user"],
                        "pwlen": st["pwlen"],
                        "autofill_user": st["af_user"],
                        "autofill_pass": st["af_pass"],
                        "ready": is_ready(st)})
        if args.submit and verdict["ready"]:
            r = ev(ws, """(() => {
              const els = [...document.querySelectorAll(
                'button,a,input[type=submit]')];
              const el = els.find(e => (e.textContent || e.value || '')
                                       .trim().toUpperCase() ===
                                       'LOG IN');
              if (el) { el.click(); return true; } return false; })()""")
            verdict["submitted"] = bool(r)
            time.sleep(5)
            verdict["landed_title"] = ev(ws, "document.title")
        verdict["elapsed_s"] = round(time.time() - t0, 1)
        print(json.dumps(verdict))
        ws.close()
        return 0 if verdict["ready"] else 1

    def open_popup(first=False):
        steps = ([{"do": "calibrate"}] if first else [])
        steps += [{"do": "move_to", "x": PW_FIELD[0], "y": PW_FIELD[1]},
                  {"do": "click"}, {"do": "wait", "ms": 350},
                  {"do": "move_to", "x": FIELD[0], "y": FIELD[1]},
                  {"do": "click"}, {"do": "wait", "ms": 400}]
        drive(steps)

    def gentle_click_row(row_idx):
        # Pointer sits in the username field after open_popup.
        tx, ty = ROW_X, ROW_YS[row_idx]
        if not inp([{"do": "glide_to", "x": tx, "y": ty},
                    {"do": "click"}]).get("ok"):
            dx = (tx - FIELD[0]) / GAIN[0]
            dy = (ty - FIELD[1]) / GAIN[1]
            steps = 6
            for _ in range(steps):
                inp([{"do": "move_rel", "dx": round(dx / steps),
                      "dy": round(dy / steps)}])
                time.sleep(0.15)
            time.sleep(0.2)
            inp([{"do": "click"}])
        time.sleep(0.6)

    st = read_state()
    note_seen(st["user"])
    if is_ready(st):
        return finish(st, "prefill")

    learned = []
    if st["user"]:
        learned.append(st["user"].lower())
    for trial in range(MAX_TRIALS):
        row = len(learned)
        if row >= len(ROW_YS):
            break
        open_popup(first=(trial == 0))
        gentle_click_row(row)
        st = read_state()
        note_seen(st["user"])
        if is_ready(st):
            return finish(st, "popup-click")
        if st["user"] and st["user"].lower() not in learned:
            learned.append(st["user"].lower())
        verdict["trials"] = trial + 1

    verdict["error"] = "account not picked after %d trials" % MAX_TRIALS
    verdict["elapsed_s"] = round(time.time() - t0, 1)
    print(json.dumps(verdict))
    ws.close()
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        # Phase 0 (2026-11-09): a dropped connection or crash still
        # yields a verdict line, never a bare traceback.
        print(json.dumps({"account_wanted": None, "found": False,
                          "ready": False, "submitted": False,
                          "seen": [],
                          "error": f"unhandled {type(exc).__name__}: "
                                   f"{exc}"[:300]}))
        sys.exit(1)
