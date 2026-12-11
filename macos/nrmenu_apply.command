#!/bin/bash
# ZV-E10 II (firmware 1.02): apply nrmenu_zve10m2_v1 (v2 async Video NR Custom Key Shooting slot 5 leaf 1007 + 2560p classifiers). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply nrmenu "$@"
