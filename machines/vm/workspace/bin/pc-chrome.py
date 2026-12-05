#!/usr/bin/env python3
"""Drive the debug Chrome on bazzite-pc (Linux) over CDP via the SSH forward on :9222.
Usage:
  pc-chrome.py tabs                 list open tabs
  pc-chrome.py eval '<js>'          evaluate JS in the first page tab, print value
  pc-chrome.py goto <url>           navigate the first page tab
Requires the forward up (pc-chrome-up.sh) and ~/workspace/cdp-venv.
"""
import json, sys, urllib.request
sys.path.insert(0, "/home/hatch/workspace/cdp-venv/lib/python3.12/site-packages")
import websocket

BASE = "http://127.0.0.1:9222"

def http(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method)
    return json.load(urllib.request.urlopen(req, timeout=10))

def page_tab():
    tabs = [t for t in http("/json/list") if t.get("type") == "page"]
    if not tabs:
        return http("/json/new?about:blank", method="PUT")
    return tabs[0]

def evaluate(tab, expr):
    ws = websocket.create_connection(tab["webSocketDebuggerUrl"], timeout=20, suppress_origin=True)
    ws.send(json.dumps({"id": 1, "method": "Runtime.evaluate",
                        "params": {"expression": expr, "returnByValue": True, "awaitPromise": True}}))
    while True:
        m = json.loads(ws.recv())
        if m.get("id") == 1:
            ws.close()
            r = m["result"].get("result", {})
            if "value" in r:
                return r["value"]
            return json.dumps(m["result"])[:2000]

if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "tabs"
    if cmd == "tabs":
        for t in http("/json/list"):
            if t.get("type") == "page":
                print(t.get("title", "")[:60], "|", t.get("url", "")[:100])
    elif cmd == "goto":
        print(evaluate(page_tab(), f"location.href={json.dumps(sys.argv[2])}; 'going'"))
    elif cmd == "eval":
        print(evaluate(page_tab(), sys.argv[2]))
    else:
        print("unknown command", file=sys.stderr); sys.exit(2)
