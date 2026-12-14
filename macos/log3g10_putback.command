#!/bin/bash
# ZV-E10 II (firmware 1.02): put back stock S-Log3 gamma LUTs (LG17).
# OFFLINE-EMULATED ONLY -- not yet tested on physical hardware. WRITES into the camera's volatile memory (Gamma LUTs: 100% volatile RAM; Table A: 0x02a4000d in coprocessor RAM, run putback to restore).
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II log3g10-putback - kit $VERSION"
echo "==== ZV-E10 II log3g10-putback, kit $VERSION: zve10m2_apply.py log3g10-putback (c7d264cd3e68); LG17 d83f7a21 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply log3g10-putback "$@"
rc=$?
echo "(ZV-E10 II log3g10-putback, kit $VERSION, finished)"
exit $rc
