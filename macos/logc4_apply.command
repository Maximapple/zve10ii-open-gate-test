#!/bin/bash
# ZV-E10 II (firmware 1.02): apply ARRI LogC4 in place of S-Log3 (LC16).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II logc4 - kit $VERSION"
echo "==== ZV-E10 II logc4, kit $VERSION: zve10m2_apply.py logc4 (c7d264cd3e68); LC16 cc2ebb8d ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply logc4 "$@"
rc=$?
echo "(ZV-E10 II logc4, kit $VERSION, finished)"
exit $rc
