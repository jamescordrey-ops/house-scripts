#!/usr/bin/env python3
"""Refresh API credit balances for the home dashboard.

Writes /srv/home-dashboard/credits.json. OpenRouter today (agent key, read
from altagent's dsh .env via sudo; the key itself never leaves this box).
Venice slot stays null until a Venice key exists.
"""
import json
import subprocess
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

OUT = Path("/srv/home-dashboard/credits.json")


def agent_key():
    raw = subprocess.run(
        ["sudo", "-n", "-u", "altagent", "cat", "/home/altagent/.dsh/.env"],
        capture_output=True, text=True, timeout=20,
    ).stdout
    for line in raw.splitlines():
        if line.startswith("OPENROUTER_AGENT_KEY="):
            return line.split("=", 1)[1].strip().strip("\"'")
    return None


def get(url, key):
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + key})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def main():
    data = {"updated_at": datetime.now(timezone.utc).isoformat(),
            "openrouter": None, "venice": None}
    key = agent_key()
    if key:
        credits = get("https://openrouter.ai/api/v1/credits", key)["data"]
        total = float(credits["total_credits"])
        used = float(credits["total_usage"])
        data["openrouter"] = {
            "label": "OpenRouter (backup agent key)",
            "total_credits": total,
            "total_usage": used,
            "left": round(total - used, 2),
        }
    OUT.write_text(json.dumps(data, indent=2))
    print("credits.json updated:", data["openrouter"])


if __name__ == "__main__":
    main()
