#!/bin/bash
# Sony ZV-E10 II (firmware 1.02): read-only check for 16:9 Aspect Marker (AS36) and Backup_write@PLT+8 clamp (AB36).
# OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
echo "==== ZV-E10 II Aspect Markers Check (read-only) ===="
echo "OFFLINE-EMULATED ONLY — not yet tested on physical hardware."
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply aspect-markers-check "$@"
