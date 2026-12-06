#!/bin/bash
# ZV-E10 II (firmware 1.02): Put back De-Squeeze AF & Tracking box bounds fix (A51, desqueeze_af_zve10m2_v1).
# OFFLINE-EMULATED ONLY — not yet tested on physical ZV-E10M2 (1.02), volatile RAM only.
VERSION="0.2"
printf '\033]0;%s\007' "ZV-E10 II desqueeze-af putback - kit $VERSION"
echo "==== ZV-E10 II desqueeze-af putback, kit $VERSION: zve10m2_apply.py desqueeze-af-putback; A51 302ecc3f ===="
cd "$(dirname "$0")" || exit 1
"$PWD/run.sh" apply desqueeze-af-putback "$@"
rc=$?
echo "(ZV-E10 II desqueeze-af putback, kit $VERSION, finished)"
exit $rc
