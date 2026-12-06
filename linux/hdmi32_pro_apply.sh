#!/bin/bash
# ZV-E10 II (firmware 1.02): HDMI Cinema OSD / VDF & chunk 0x17 3:2 OSD preservation (Q47, hdmi32_pro_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II hdmi32-pro apply - kit $VERSION"
echo "==== ZV-E10 II hdmi32-pro apply, kit $VERSION: zve10m2_apply.py hdmi32-pro; check c9b06323 Q47 575a9c5a ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply hdmi32-pro "$@"
rc=$?
echo "(ZV-E10 II hdmi32-pro apply, kit $VERSION, finished)"
exit $rc
