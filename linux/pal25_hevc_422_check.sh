#!/bin/bash
# ZV-E10 II (firmware 1.02): read-only check of pal25_hevc_422_zve10m2_v1 (PAL 25p XAVC S 4K 4:2:2 HEVC sites). OFFLINE-EMULATED ONLY — not yet tested on physical hardware.
# READ-ONLY: nothing in the camera's memory or settings is changed. Extra options are passed on, e.g.  --dry-run  --selftest
cd "$(dirname "$0")" || exit 1
case " $* " in
  *" --dry-run "*|*" --selftest "*) exec "$PWD/run.sh" run HEV36 "$@" ;;
esac
read -r -p "Firmware version shown in the camera's menu (Setup, Version), e.g. 1.02: " FWV
exec "$PWD/run.sh" run HEV36 --go --firmware-shown "$FWV" "$@"
