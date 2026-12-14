#!/bin/bash
# ZV-E10 II (firmware 1.02): apply REDWideGamutRGB in place of S-Gamut3.Cine (RW16).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II rwg - kit $VERSION"
echo "==== ZV-E10 II rwg, kit $VERSION: zve10m2_apply.py rwg (c7d264cd3e68); RW16 14213f04 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply rwg "$@"
rc=$?
echo "(ZV-E10 II rwg, kit $VERSION, finished)"
exit $rc
