#!/usr/bin/env python3
"""Eval JS in an EXISTING tab on James's PC Chrome (CDP :9222 forward).
Usage:
  pc-tab.py list
  pc-tab.py new <url>            -> prints target id, leaves tab open
  pc-tab.py eval <targetId>      -> JS read from stdin, prints result
  pc-tab.py close <targetId>
Never closes tabs it did not open itself except via explicit close.
"""
import json, sys, time, urllib.parse, urllib.request
sys.path.insert(0, "/home/hatch/workspace/cdp-venv/lib/python3.12/site-packages")
import websocket

BASE = "http://127.0.0.1:9222"

def http(path, method="GET"):
    req = urllib.request.Request(BASE + path, method=method)
    return json.load(urllib.request.urlopen(req, timeout=15))

def connect(info):
    ws = websocket.create_connection(info["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
    return ws

def call(ws, seq, method, params=None, timeout=30):
    ws.send(json.dumps({"id": seq, "method": method, "params": params or {}}))
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            m = json.loads(ws.recv())
        except websocket.WebSocketTimeoutException:
            continue
        if m.get("id") == seq:
            return m
    return None

def main():
    cmd = sys.argv[1]
    if cmd == "list":
        for t in http("/json/list"):
            if t.get("type") == "page":
                print(t["id"], "|", t.get("title", "")[:60], "|", t.get("url", "")[:110])
        return
    if cmd == "new":
        url = sys.argv[2]
        info = http("/json/new?" + urllib.parse.quote(url, safe=""), method="PUT")
        print(info["id"])
        ws = connect(info)
        call(ws, 1, "Page.enable", timeout=10)
        for i in range(30):
            r = call(ws, 2 + i, "Runtime.evaluate", {"expression": "document.readyState", "returnByValue": True}, timeout=10)
            val = ((r or {}).get("result", {}).get("result", {}) or {}).get("value")
            if val == "complete":
                break
            time.sleep(1)
        ws.close()
        return
    if cmd == "eval":
        target = sys.argv[2]
        js = sys.stdin.read()
        infos = [t for t in http("/json/list") if t["id"] == target]
        if not infos:
            print("NO-SUCH-TARGET"); return
        ws = connect(infos[0])
        call(ws, 1, "Page.enable", timeout=10)
        call(ws, 2, "Runtime.enable", timeout=10)
        r = call(ws, 3, "Runtime.evaluate", {"expression": js, "returnByValue": True, "awaitPromise": True}, timeout=60)
        ws.close()
        result = (r or {}).get("result", {})
        if "exceptionDetails" in result:
            print("EVAL-EXCEPTION:", json.dumps(result["exceptionDetails"])[:800]); return
        res = result.get("result", {})
        print(json.dumps(res.get("value")) if "value" in res else json.dumps(res)[:800])
        return
    if cmd == "close":
        target = sys.argv[2]
        ver = http("/json/version")
        bws = websocket.create_connection(ver["webSocketDebuggerUrl"], timeout=10, suppress_origin=True)
        bws.send(json.dumps({"id": 1, "method": "Target.closeTarget", "params": {"targetId": target}}))
        print(bws.recv()[:200])
        bws.close()
        return

if __name__ == "__main__":
    main()
