#!/bin/bash
# ZV-E10 II (firmware 1.02): apply ARRI Wide Gamut 4 in place of S-Gamut3.Cine (AW16).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II awg4 - kit $VERSION"
echo "==== ZV-E10 II awg4, kit $VERSION: zve10m2_apply.py awg4 (c7d264cd3e68); AW16 c4f219ea ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply awg4 "$@"
rc=$?
echo "(ZV-E10 II awg4, kit $VERSION, finished)"
exit $rc
