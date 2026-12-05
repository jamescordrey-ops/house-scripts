#!/usr/bin/env python3
"""Drive the unified Chrome on bazzite-pc over CDP (SSH forward on VM :9222).

One-browser rules: agents ATTACH to James's running Chrome and work only in
tabs they open themselves; never navigate or close his tabs.

Usage:
  one-chrome.py tabs                              list open tabs
  one-chrome.py attach-eval <url> '<js>' [wait]   open own tab, eval JS, close tab
  one-chrome.py attach-shot <url> <out.png> [wait] open own tab, screenshot, close tab

Requires the forward up (pc-chrome-up.sh) and ~/workspace/cdp-venv.
Added 2026-11-08 (one-browser build).
"""
import base64, json, sys, time, urllib.parse, urllib.request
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
    def close(self):
        try: self.ws.close()
        except Exception: pass
        # /json/close is a no-op in Chrome 157; Target.closeTarget on the
        # browser endpoint is the reliable close.
        try:
            ver = http("/json/version")
            bws = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
            bws.send(json.dumps({"id": 1, "method": "Target.closeTarget", "params": {"targetId": self.info["id"]}}))
            bws.recv()
            bws.close()
        except Exception:
            pass

def open_own_tab(url, wait=2.0):
    info = http("/json/new?" + urllib.parse.quote(url, safe=""), method="PUT")
    tab = Tab(info)
    tab.call("Page.enable", timeout=10)
    # Poll readyState instead of relying on the load event (it can fire before attach).
    deadline = time.time() + 35
    while time.time() < deadline:
        r = tab.call("Runtime.evaluate", {"expression": "document.readyState", "returnByValue": True}, timeout=10)
        val = ((r or {}).get("result", {}).get("result", {}) or {}).get("value")
        if val == "complete":
            break
        time.sleep(1)
    if wait:
        time.sleep(wait)
    return tab

def evaluate(tab, expr):
    r = tab.call("Runtime.evaluate", {"expression": expr, "returnByValue": True, "awaitPromise": True})
    result = (r or {}).get("result", {})
    if "exceptionDetails" in result:
        return "EVAL-EXCEPTION: " + json.dumps(result["exceptionDetails"])[:600]
    res = result.get("result", {})
    if "value" in res:
        return res["value"]
    return json.dumps(r)[:1000]

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tabs"
    if cmd == "tabs":
        for t in http("/json/list"):
            if t.get("type") == "page":
                print(t.get("title", "")[:60], "|", t.get("url", "")[:100])
    elif cmd == "attach-eval":
        url, expr = sys.argv[2], sys.argv[3]
        wait = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
        tab = open_own_tab(url, wait)
        try:
            print(json.dumps(evaluate(tab, expr)))
        finally:
            tab.close()
    elif cmd == "attach-shot":
        url, out = sys.argv[2], sys.argv[3]
        wait = float(sys.argv[4]) if len(sys.argv) > 4 else 2.0
        tab = open_own_tab(url, wait)
        try:
            r = tab.call("Page.captureScreenshot", {"format": "png"})
            data = (r or {}).get("result", {}).get("data")
            if not data:
                print("screenshot failed", file=sys.stderr); sys.exit(1)
            open(out, "wb").write(base64.b64decode(data))
            print(out)
        finally:
            tab.close()
    else:
        print("unknown command", file=sys.stderr); sys.exit(2)
