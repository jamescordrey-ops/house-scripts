# house-scripts

House scripts: housenode remote desktop, wake tooling, and household automation. Public scrubbed snapshot.

![License](https://img.shields.io/badge/license-MIT-blue)
![Last commit](https://img.shields.io/github/last-commit/jamescordrey-ops/house-scripts)
![Top language](https://img.shields.io/github/languages/top/jamescordrey-ops/house-scripts)
![Stars](https://img.shields.io/github/stars/jamescordrey-ops/house-scripts)

Golden copies of the house working scripts. The ThinkCentre watchdog compares the live files against this repo every 5 minutes and restores any that drift. Edit here (via the PC), never on the live copies.

Layout:
- shield-cue/ : Shield playlist cue chain (ThinkCentre /srv/shield-cue)
- audiobook-stack/ : ReadMeABook stuck-request autofix (ThinkCentre /srv/archive/audiobook-stack)
- pc-shield/ : AIOStreams search helper (PC ~/shield)
- watchdog/ : the watchdog script + manifest
