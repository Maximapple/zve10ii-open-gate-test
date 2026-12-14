#!/bin/bash
# Sony ZV-E10 II (firmware 1.02): unlock 16:9 Aspect Marker (val=8, 16/16 options; Variable Shutter already stock).
# OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# 100% volatile RAM-only appFw.so patch (zero flash, NAND, Backup.bin, or sdboot-loader writes).
echo "==== ZV-E10 II Aspect Markers Apply (16 options, RAM-only) ===="
echo "OFFLINE-EMULATED ONLY — not yet tested on physical hardware."
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply aspect-markers "$@"
