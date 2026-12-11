#!/bin/bash
# ZV-E10 II (firmware 1.02): put back pal25_hevc_422_zve10m2_v1 to stock.
# WRITES into the camera's memory (not firmware, not settings). A cold boot (battery out for 10 seconds) returns it to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply pal25-hevc422-putback "$@"
