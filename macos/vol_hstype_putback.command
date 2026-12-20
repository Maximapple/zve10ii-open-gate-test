#!/bin/bash
# ZV-E10 II (firmware 1.02): OFFLINE-EMULATED ONLY — not yet tested on physical hardware:
# Volatile Movie-only HsTypeToIndex putback (VH42).
# WRITES into camera RAM only (zero writes to 0x015ff090 / BKID 0x00030072). A cold boot returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply vol-hstype-putback "$@"
