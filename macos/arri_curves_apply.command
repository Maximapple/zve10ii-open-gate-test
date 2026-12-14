#!/bin/bash
# ZV-E10 II (firmware 1.02): apply ARRI LogC4 + AWG4 (LC16 + AW16).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II arri-curves - kit $VERSION"
echo "==== ZV-E10 II arri-curves, kit $VERSION: zve10m2_apply.py arri-curves (c7d264cd3e68); LC16 cc2ebb8d; AW16 c4f219ea ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply arri-curves "$@"
rc=$?
echo "(ZV-E10 II arri-curves, kit $VERSION, finished)"
exit $rc
