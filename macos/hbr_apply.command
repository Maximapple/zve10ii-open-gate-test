#!/bin/bash
# ZV-E10 II (firmware 1.02): Higher bitrates 200/300 Mbps for 40 4K Long-GOP profiles (hbr_zve10m2_v1, step B19). OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02).
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II higher bitrates apply - kit $VERSION"
echo "==== ZV-E10 II higher bitrates apply, kit $VERSION: zve10m2_apply.py hbr; check c9b06323 B19 baf591b9 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply hbr "$@"
rc=$?
echo "(ZV-E10 II higher bitrates apply, kit $VERSION, finished)"
exit $rc
