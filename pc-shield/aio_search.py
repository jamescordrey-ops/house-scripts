import json, re, sys, base64, urllib.request, urllib.error

# usage: python aio_search.py movie tt1375666 [pick_index]
typ, tid = sys.argv[1], sys.argv[2]
pick = int(sys.argv[3]) if len(sys.argv) > 3 else -1

url = open(r"/var/home/bazzite/shield/aiostreams_url.txt").read().strip()
m = re.match(r"(https://[^/]+)/stremio/([0-9a-f-]{36})/(.+?)/manifest\.json", url)
base, uuid, cfg = m.group(1), m.group(2), m.group(3)
auth = base64.b64encode(f"{uuid}:{cfg}".encode()).decode()

req = urllib.request.Request(
    f"{base}/api/v1/search?type={typ}&id={tid}",
    headers={"User-Agent": "Mozilla/5.0", "Authorization": f"Basic {auth}"})
with urllib.request.urlopen(req, timeout=120) as r:
    data = json.load(r)

results = data.get("data", {}).get("results", [])
print(f"results: {len(results)}  filtered: {data.get('data', {}).get('filtered')}")
if results:
    print("entry keys:", sorted(results[0].keys()))
for i, e in enumerate(results[:15]):
    name = e.get("filename") or e.get("name") or e.get("title") or "?"
    res = e.get("resolution") or e.get("quality") or "?"
    size = e.get("size")
    size_s = f"{size/1e9:.1f}GB" if isinstance(size, (int, float)) else "?"
    print(f"[{i}] {res} {size_s} {name}")
if pick >= 0 and pick < len(results):
    open(r"/var/home/bazzite/shield/play_url.txt", "w").write(results[pick].get("url", ""))
    print(f"pick {pick} playback URL saved")
