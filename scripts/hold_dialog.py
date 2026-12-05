#!/usr/bin/env python3
"""Hold the FSSA Log In dialog open in an own tab for ~5 minutes while the
shell side steers the REAL pointer (ydotool) onto the username field and
clicks. Prints field state every 10s (username + password LENGTH/autofill
flags only). NEVER submits. Closes its tab at the end.
"""
import json, sys, time, urllib.parse, urllib.request
sys.path.insert(0, "/home/hatch/workspace/cdp-venv/lib/python3.12/site-packages")
import websocket

BASE = "http://127.0.0.1:9222"

def http(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method)
    return json.load(urllib.request.urlopen(req, timeout=15))

class Tab:
    def __init__(self, info):
        self.info = info
        self.ws = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=5, suppress_origin=True)
        self.seq = 0
    def call(self, method, params=None, timeout=30):
        self.seq += 1
        mid = self.seq
        self.ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
        deadline = time.time() + timeout
        while time.time() < deadline:
            try:
                m = json.loads(self.ws.recv())
            except websocket.WebSocketTimeoutException:
                continue
            if m.get("id") == mid:
                return m
        return None
    def eval(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
        result = (r or {}).get("result", {})
        if "exceptionDetails" in result:
            return "EXC: " + json.dumps(result["exceptionDetails"])[:400]
        return result.get("result", {}).get("value")
    def click_at(self, x, y):
        for t in ("mousePressed", "mouseReleased"):
            self.call("Input.dispatchMouseEvent", {"type": t, "x": x, "y": y, "button": "left", "clickCount": 1}, timeout=10)
        time.sleep(0.6)

INSPECT = """
(() => {
  const u = document.querySelector('#username');
  const p = document.querySelector('#password');
  if (!u || !p) return 'no-fields';
  const af = el => { try { return el.matches(':-webkit-autofill'); } catch(e) { return null; } };
  return JSON.stringify({user: u.value, userAutofill: af(u), passLen: p.value.length, passAutofill: af(p), focused: document.activeElement && document.activeElement.id});
})()
"""

SIGNIN_RECT = """
(() => {
  const all = [...document.querySelectorAll('*')].filter(el => (el.textContent || '').trim() === 'SIGN IN TO MY ACCOUNT');
  if (!all.length) return null;
  const el = all[all.length - 1];
  el.scrollIntoView({block: 'center'});
  const r = el.getBoundingClientRect();
  return JSON.stringify({x: r.x + r.width / 2, y: r.y + r.height / 2});
})()
"""

def main():
    info = http("/json/new?" + urllib.parse.quote("https://fssabenefits.in.gov/", safe=""), method="PUT")
    tab = Tab(info)
    try:
        tab.call("Page.enable", timeout=10)
        for _ in range(30):
            if tab.eval("document.readyState") == "complete":
                break
            time.sleep(1)
        time.sleep(4)
        rect = tab.eval(SIGNIN_RECT)
        if not rect:
            print("sign-in element not found", flush=True)
            return
        time.sleep(1)
        pt = json.loads(tab.eval(SIGNIN_RECT))
        tab.click_at(pt["x"], pt["y"])
        time.sleep(5)
        print("before:", tab.eval(INSPECT), flush=True)
        print("READY-HOLD", flush=True)
        for i in range(90):
            time.sleep(10)
            print(f"hold-{i}:", tab.eval(INSPECT), flush=True)
    finally:
        try:
            ver = http("/json/version")
            bws = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
            bws.send(json.dumps({"id": 1, "method": "Target.closeTarget", "params": {"targetId": info["id"]}}))
            bws.recv()
            bws.close()
        except Exception as e:
            print("close failed:", e, flush=True)

if __name__ == "__main__":
    main()
