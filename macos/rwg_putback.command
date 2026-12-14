#!/bin/bash
# ZV-E10 II (firmware 1.02): put back stock S-Gamut3.Cine Table A matrices (RW17).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II rwg-putback - kit $VERSION"
echo "==== ZV-E10 II rwg-putback, kit $VERSION: zve10m2_apply.py rwg-putback (c7d264cd3e68); RW17 3b66ec96 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply rwg-putback "$@"
rc=$?
echo "(ZV-E10 II rwg-putback, kit $VERSION, finished)"
exit $rc
