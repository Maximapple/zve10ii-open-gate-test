#!/bin/bash
# ZV-E10 II (firmware 1.02): Put back HDMI Cinema OSD (Q48, hdmi32_pro_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II hdmi32-pro putback - kit $VERSION"
echo "==== ZV-E10 II hdmi32-pro putback, kit $VERSION: zve10m2_apply.py hdmi32-pro-putback; Q48 4c76d829 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply hdmi32-pro-putback "$@"
rc=$?
echo "(ZV-E10 II hdmi32-pro putback, kit $VERSION, finished)"
exit $rc
