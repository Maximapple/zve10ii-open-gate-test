#!/bin/bash
# ZV-E10 II (firmware 1.02): put back stock S-Gamut3.Cine Table A matrices (AW17).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II awg4-putback - kit $VERSION"
echo "==== ZV-E10 II awg4-putback, kit $VERSION: zve10m2_apply.py awg4-putback (c7d264cd3e68); AW17 5b72be00 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply awg4-putback "$@"
rc=$?
echo "(ZV-E10 II awg4-putback, kit $VERSION, finished)"
exit $rc
