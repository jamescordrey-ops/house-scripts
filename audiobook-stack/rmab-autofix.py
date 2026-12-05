#!/usr/bin/env python3
"""ReadMeABook stuck-request autofix.
Finds requests stuck in awaiting_search/failed after repeated searches,
strips trailing 'Book N' wording from the Audible title (which breaks
MyAnonamouse search), sets it as custom search terms, and re-triggers
the search. Prints one line per fixed request; silent when none."""
import json, re, subprocess, sys, urllib.request, urllib.error

BASE = 'http://127.0.0.1:3030/api'

def creds():
    out = subprocess.run(['sudo', '-n', 'grep', '-i', '^ReadMeABook admin',
                          '/srv/archive/audiobook-stack/CREDENTIALS.txt'],
                         capture_output=True, text=True).stdout
    m = re.search(r'james\s*/\s*(\S+)', out)
    return m.group(1) if m else None

def call(method, path, tok=None, body=None):
    data = json.dumps(body).encode() if body is not None else None
    headers = {'Content-Type': 'application/json'}
    if tok: headers['Authorization'] = 'Bearer ' + tok
    req = urllib.request.Request(BASE + path, data=data, method=method, headers=headers)
    with urllib.request.urlopen(req, timeout=60) as r:
        raw = r.read().decode()
        return json.loads(raw) if raw.strip() else {}

def clean(title):
    t = title.strip()
    t = re.sub(r'[,\s]*\(?\s*Book\s+\d+\s*\)?\s*$', '', t).strip()
    t = re.sub(r'[,\s]+Book\s+\d+\s*[:\-].*$', '', t).strip()
    return t

if '--selftest' in sys.argv:
    for s in ["Harry Potter and the Sorcerer's Stone, Book 1",
              "Dungeon Crawler Carl", "A Game of Thrones (Book 1)"]:
        print(f'{s!r} -> {clean(s)!r}')
    sys.exit(0)

pw = creds()
if not pw:
    print('autofix: could not read RMAB credentials'); sys.exit(1)
tok = call('POST', '/auth/local/login', body={'username': 'james', 'password': pw})['accessToken']
d = call('GET', '/requests?limit=100', tok=tok)
items = d if isinstance(d, list) else (d.get('requests') or d.get('data') or [])
for r in items:
    if r.get('status') not in ('awaiting_search', 'failed'):
        continue
    if (r.get('searchAttempts') or 0) < 3 or r.get('customSearchTerms'):
        continue
    det = call('GET', f"/requests/{r['id']}", tok=tok).get('request', {})
    title = (det.get('audiobook') or {}).get('title') or ''
    terms = clean(title)
    if not terms or terms == title:
        continue
    res = call('PATCH', f"/admin/requests/{r['id']}/search-terms", tok=tok,
               body={'searchTerms': terms, 'triggerSearch': True})
    if res.get('success'):
        print(f"Fixed stuck request: {title} -> searching '{terms}'")
