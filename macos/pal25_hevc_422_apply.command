#!/bin/bash
# ZV-E10 II (firmware 1.02): apply pal25_hevc_422_zve10m2_v1 (PAL 25p XAVC S 4K 4:2:2 10-bit HEVC VPC 2->7). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply pal25-hevc422 "$@"
