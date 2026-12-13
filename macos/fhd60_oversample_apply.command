#!/bin/bash
# ZV-E10 II (firmware 1.02): OPTIONAL, OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# Redirects 1080p 59.94p/50p from 0x0B20 (1984x1116 3x3 skip) to 0x0830 (5952x3348 uncropped 6K 1:1 readout, FHD41). Incompatible with Open Gate L5/W5.
# WRITES into coprocessor RAM only (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II 6K-oversampled 1080p 50p/60p apply - kit $VERSION"
echo "==== ZV-E10 II 6K-oversampled 1080p 50p/60p apply, kit $VERSION: zve10m2_apply.py fhd60-oversample ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply fhd60-oversample "$@"
rc=$?
echo "(ZV-E10 II 6K-oversampled 1080p 50p/60p apply, kit $VERSION, finished)"
exit $rc
