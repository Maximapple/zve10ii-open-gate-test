#!/bin/bash
# ZV-E10 II (firmware 1.02): read-only check of nrmenu_zve10m2_v1 (Video NR Custom Key menu + 2560p classifiers). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# READ-ONLY: nothing in the camera's memory or settings is changed. Extra options are passed on, e.g.  --dry-run  --selftest
cd "$(dirname "$0")" || exit 1
case " $* " in
  *" --dry-run "*|*" --selftest "*) exec "$PWD/run.sh" run NR36 "$@" ;;
esac
read -r -p "Firmware version shown in the camera's menu (Setup, Version), e.g. 1.02: " FWV
exec "$PWD/run.sh" run NR36 --go --firmware-shown "$FWV" "$@"
