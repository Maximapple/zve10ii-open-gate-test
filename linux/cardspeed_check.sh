#!/bin/bash
# ZV-E10 II (firmware 1.02): Read-only check of full card-speed check off (F36, cardspeed_off_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02). Writes nothing.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II cardspeed check - kit $VERSION"
echo "==== ZV-E10 II cardspeed check, kit $VERSION: zve10m2_apply.py cardspeed-check; F36 c72cb36b ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply cardspeed-check "$@"
rc=$?
echo "(ZV-E10 II cardspeed check, kit $VERSION, finished)"
exit $rc
