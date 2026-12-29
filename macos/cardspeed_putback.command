#!/bin/bash
# ZV-E10 II (firmware 1.02): Put back full card-speed check (F38, cardspeed_off_zve10m2_v1) to stock.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II cardspeed putback - kit $VERSION"
echo "==== ZV-E10 II cardspeed putback, kit $VERSION: zve10m2_apply.py cardspeed-putback; F38 13f0b5a7 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply cardspeed-putback "$@"
rc=$?
echo "(ZV-E10 II cardspeed putback, kit $VERSION, finished)"
exit $rc
