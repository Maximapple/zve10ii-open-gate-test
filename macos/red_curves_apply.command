#!/bin/bash
# ZV-E10 II (firmware 1.02): apply RED Log3G10 + RWG (LG16 + RW16).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II red-curves - kit $VERSION"
echo "==== ZV-E10 II red-curves, kit $VERSION: zve10m2_apply.py red-curves (c7d264cd3e68); LG16 c80382ab; RW16 14213f04 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply red-curves "$@"
rc=$?
echo "(ZV-E10 II red-curves, kit $VERSION, finished)"
exit $rc
