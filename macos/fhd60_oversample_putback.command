#!/bin/bash
# ZV-E10 II (firmware 1.02): put back 6K-oversampled 1080p 50p/60p (FHD42: restore stock 0x0B20 readout).
# WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II 6K-oversampled 1080p 50p/60p putback - kit $VERSION"
echo "==== ZV-E10 II 6K-oversampled 1080p 50p/60p putback, kit $VERSION: zve10m2_apply.py fhd60-oversample-putback ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply fhd60-oversample-putback "$@"
rc=$?
echo "(ZV-E10 II 6K-oversampled 1080p 50p/60p putback, kit $VERSION, finished)"
exit $rc
