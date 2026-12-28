#!/bin/bash
# ZV-E10 II (firmware 1.02): put back ogfilesi2560_zve10m2_v1 (SI20: restore stock XAVC S-I 4K 3840x2160).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply xavcsi-putback "$@"
