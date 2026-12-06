#!/bin/bash
# ZV-E10 II (firmware 1.02): De-Squeeze AF & Tracking box bounds fix (A50, desqueeze_af_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II desqueeze-af apply - kit $VERSION"
echo "==== ZV-E10 II desqueeze-af apply, kit $VERSION: zve10m2_apply.py desqueeze-af; check c9b06323 A50 e722aaf5 ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply desqueeze-af "$@"
rc=$?
echo "(ZV-E10 II desqueeze-af apply, kit $VERSION, finished)"
exit $rc
