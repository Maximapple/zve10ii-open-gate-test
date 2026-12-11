#!/bin/bash
# ZV-E10 II (firmware 1.02): apply ogfilesih2560_zve10m2_v1 (XAVC S-I 4K HEVC 4:2:2 10-bit 3840x2560 on top of L19). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply xavc-sih "$@"
