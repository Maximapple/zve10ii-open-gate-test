#!/bin/bash
# ZV-E10 II (firmware 1.02): apply True Shutter Angle 3.0 (C37, shutterangle3_zve10m2_v1).
# OFFLINE-EMULATED ONLY — NOT YET TESTED ON PHYSICAL HARDWARE.
# Writes TEMPORARY bytes into appFw.so in main-processor memory. 100% volatile RAM only; cold boot (battery out 10s) returns to stock.
cd "$(dirname "$0")" || exit 1
exec "$PWD/run.sh" apply shutterangle3 "$@"
