#!/bin/bash
# ZV-E10 II (firmware 1.02): Put back clean 3:2 HDMI & uncropped anamorphic HDMI de-squeeze (M45, hdmi32_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II hdmi32 putback - kit $VERSION"
echo "==== ZV-E10 II hdmi32 putback, kit $VERSION: zve10m2_apply.py hdmi32-putback; M45 6be959e6 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply hdmi32-putback "$@"
rc=$?
echo "(ZV-E10 II hdmi32 putback, kit $VERSION, finished)"
exit $rc
