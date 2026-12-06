#!/bin/bash
# ZV-E10 II (firmware 1.02): put back higher bitrates (hbr_zve10m2_v1, step B20) to stock.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) also returns it to stock.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II higher bitrates putback - kit $VERSION"
echo "==== ZV-E10 II higher bitrates putback, kit $VERSION: zve10m2_apply.py hbr-putback; B20 7aca360b ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply hbr-putback "$@"
rc=$?
echo "(ZV-E10 II higher bitrates putback, kit $VERSION, finished)"
exit $rc
