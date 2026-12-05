#!/usr/bin/env python3
"""Merged stream search across all of James's Stremio stream sources.

Queries every source's standard Stremio stream endpoint in parallel,
merges and dedupes the results, ranks them (resolution, then size, then
seeders), prints a table, and saves the auto-pick's playback URL to
~/shield/play_url.txt (same convention as aio_search.py), plus a second
line stamping the pick's average bitrate and its playback ROUTE (FETCH
through the ThinkCentre fetcher, or DIRECT) from the title's runtime.

Usage:
    multi_search.py movie tt33764258
    multi_search.py series tt0944947:1:1
    multi_search.py movie tt15239678 --no-pick
    multi_search.py movie tt15239678 --source torrentio

Sources and their URL files (files hold full manifest URLs, mode 600,
never printed): Duck Streams, AIOStreams (ElfHosted), Torrentio TB,
Comet RD, Easynews++. A source that errors or times out is reported on
stderr and never blocks the merge. Comet is slow, so it gets a short
timeout and may drop out of a given search.
"""

import argparse
import json
import re
import sys
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SHIELD_DIR = Path("/home/bazzite/shield")

# (label, url file, timeout seconds)
SOURCES = [
    ("duck", "aiostreams_url.txt", 60),
    ("torrentio", "torrentio_url.txt", 45),
    ("elfhosted", "aiostreams_elfhosted_url.txt", 60),
    ("comet", "comet_url.txt", 25),
    ("easynews", "easynews_url.txt", 45),
]

SIZE_RE = re.compile(r"(\d+(?:\.\d+)?)\s*(GB|MB|TB)", re.IGNORECASE)
SEED_RE = re.compile(r"👤\s*(\d+)")

# Playback routing rule (James, 2026-11-08): a pick whose average bitrate
# is over the line goes through the ThinkCentre fetcher (pull, bank, serve
# locally); under it fires direct. Remote delivery into the player
# measured ~67 Mbps, so the line sits at 40 with margin. With no runtime
# to divide by, size alone decides. Every agent reads the ROUTE stamp
# instead of redoing this math.
FETCH_MBPS_LINE = 40.0
FETCH_SIZE_LINE = 20e9
CINEMETA = "https://v3-cinemeta.strem.io/meta"


def fetch_runtime(media_type: str, media_id: str) -> int | None:
    """Runtime in seconds from Cinemeta, or None. Never blocks the search."""
    base_id = media_id.split(":")[0]
    url = f"{CINEMETA}/{media_type}/{base_id}.json"
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urllib.request.urlopen(req, timeout=15) as resp:
            meta = json.load(resp).get("meta") or {}
    except Exception:
        return None
    m = re.search(r"(\d+)", str(meta.get("runtime") or ""))
    return int(m.group(1)) * 60 if m else None


def route_for(size, runtime_s) -> tuple[str | None, str]:
    """(average Mbps or None, route) for one stream."""
    if size and runtime_s:
        mbps = size * 8 / runtime_s / 1e6
        return mbps, ("FETCH" if mbps > FETCH_MBPS_LINE else "DIRECT")
    if size:
        return None, ("FETCH" if size > FETCH_SIZE_LINE else "DIRECT")
    return None, "DIRECT"


def stream_base(manifest_url: str) -> str:
    suffix = "/manifest.json"
    if manifest_url.endswith(suffix):
        return manifest_url[: -len(suffix)]
    return manifest_url


def fetch_streams(source, media_type: str, media_id: str) -> list[dict]:
    label, filename, timeout = source
    base = stream_base((SHIELD_DIR / filename).read_text().strip())
    url = f"{base}/stream/{media_type}/{media_id}.json"
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.load(resp)
    results = []
    for raw in data.get("streams", []):
        parsed = parse_stream(label, raw)
        if parsed is not None:
            results.append(parsed)
    return results


def parse_stream(source_label: str, raw: dict) -> dict | None:
    play_url = raw.get("url")
    if not play_url:
        return None
    hints = raw.get("behaviorHints") or {}
    name = raw.get("name") or ""
    title = raw.get("title") or ""
    description = raw.get("description") or ""

    filename = (
        hints.get("filename")
        or (title.split("\n")[0].strip() if title else "")
        or (description.split("\n")[0].strip() if description else "")
        or name.replace("\n", " ")
    )

    size_bytes = hints.get("videoSize") or hints.get("folderSize")
    if not isinstance(size_bytes, (int, float)) or size_bytes <= 0:
        size_bytes = None
        m = SIZE_RE.search(title + " " + description)
        if m:
            value = float(m.group(1))
            unit = m.group(2).upper()
            factor = {"MB": 1e6, "GB": 1e9, "TB": 1e12}[unit]
            size_bytes = int(value * factor)

    haystack = (name + " " + filename + " " + title).lower()
    if "2160p" in haystack or "4k" in haystack or "uhd" in haystack:
        resolution = 4
    elif "1080p" in haystack:
        resolution = 3
    elif "720p" in haystack:
        resolution = 2
    else:
        resolution = 1

    seed_match = SEED_RE.search(title)
    seeders = int(seed_match.group(1)) if seed_match else 0

    return {
        "source": source_label,
        "filename": filename,
        "size": size_bytes,
        "resolution": resolution,
        "seeders": seeders,
        "url": play_url,
    }


SOURCE_PRIORITY = {"torrentio": 0, "duck": 1, "elfhosted": 2, "comet": 3, "easynews": 4}


def rank_key(entry: dict) -> tuple:
    return (
        entry["resolution"],
        entry["size"] or 0,
        entry["seeders"],
        -SOURCE_PRIORITY.get(entry["source"], 9),
    )


def size_str(size) -> str:
    if not size:
        return "?"
    if size >= 1e9:
        return f"{size / 1e9:.1f}GB"
    return f"{size / 1e6:.0f}MB"


def main() -> int:
    parser = argparse.ArgumentParser(description="Merged all-sources stream search")
    parser.add_argument("type", choices=["movie", "series"])
    parser.add_argument("id", help="IMDb id, episode form tt..:S:E for series")
    parser.add_argument("--no-pick", action="store_true", help="list only, do not save a pick")
    parser.add_argument("--source", help="only query this source label")
    args = parser.parse_args()

    sources = [s for s in SOURCES if not args.source or s[0] == args.source]
    if not sources:
        print(f"unknown source: {args.source}", file=sys.stderr)
        return 2

    merged: list[dict] = []
    with ThreadPoolExecutor(max_workers=len(sources)) as pool:
        futures = {pool.submit(fetch_streams, s, args.type, args.id): s[0] for s in sources}
        for future, label in futures.items():
            try:
                found = future.result()
                print(f"{label}: {len(found)} streams", file=sys.stderr)
                merged.extend(found)
            except Exception as exc:  # a dead source never blocks the merge
                print(f"{label}: ERROR {exc!r:.80}", file=sys.stderr)

    # Dedupe by normalized filename, keeping the best-ranked copy.
    best_by_name: dict[str, dict] = {}
    for entry in merged:
        key = re.sub(r"\s+", " ", entry["filename"].lower()).strip()
        current = best_by_name.get(key)
        if current is None or rank_key(entry) > rank_key(current):
            best_by_name[key] = entry
    ranked = sorted(best_by_name.values(), key=rank_key, reverse=True)

    runtime_s = fetch_runtime(args.type, args.id)
    for entry in ranked:
        entry["mbps"], entry["route"] = route_for(entry["size"], runtime_s)

    print(f"merged: {len(ranked)} unique streams")
    res_label = {4: "2160p", 3: "1080p", 2: "720p", 1: "?"}
    for i, entry in enumerate(ranked[:15]):
        mbps = f"{entry['mbps']:.0f}Mbps" if entry["mbps"] else "?Mbps"
        print(
            f"[{i}] {res_label[entry['resolution']]} {size_str(entry['size'])} "
            f"~{mbps} {entry['route']} ({entry['source']}) {entry['filename']}"
        )
    if not ranked:
        return 1
    if not args.no_pick:
        pick = ranked[0]
        mbps = f"{pick['mbps']:.0f}" if pick["mbps"] else "?"
        stamp = (
            f"ROUTE={pick['route']} MBPS={mbps} "
            f"SIZE={pick['size'] or '?'} RUNTIME_S={runtime_s or '?'}"
        )
        # Line 1 stays the bare URL (existing readers); line 2 is the stamp.
        (SHIELD_DIR / "play_url.txt").write_text(pick["url"] + "\n" + stamp + "\n")
        print(
            f"pick 0 saved: ({pick['source']}) {pick['filename']} "
            f"{size_str(pick['size'])} [{stamp}]"
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
